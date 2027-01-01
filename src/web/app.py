"""The web page's server: the page itself, the game list, Start, Stop and the live link.

It runs on the owner's computer and spends the owner's credit, so other websites open in
the same browser must not be able to use it. See `OnlyThisPage`.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from pathlib import Path

import anyio
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.datastructures import Headers, MutableHeaders

from src.types import GameInfo
from src.web.hub import Hub, Tab, TooSlowError, game_summary

ADDRESS = "127.0.0.1"
OUR_NAMES = ("127.0.0.1", "localhost")
STATIC = Path(__file__).parent / "static"
TRY_AGAIN_LATER = 1013  # WebSocket close code
PAGE_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

log = logging.getLogger(__name__)


class OnlyThisPage:
    """Refuses requests that other websites could make through the owner's browser.

    A foreign `Origin` means another site's page sent it. A foreign `Host` means another
    site's name was pointed at this computer (DNS rebinding), which would make the origin
    look right. WebSockets and anything but a read must carry our own origin.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if not self._allowed(scope):
            if scope["type"] == "websocket":
                await WebSocket(scope, receive, send).close()
            else:
                answer = _problem(403, "This page can only be used from its own address.")
                await answer(scope, receive, send)
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(PAGE_HEADERS)
            await send(message)

        await self.app(scope, receive, send_with_headers)

    @staticmethod
    def _allowed(scope) -> bool:
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if host.partition(":")[0] not in OUR_NAMES:
            return False
        ours = f"http://{host}"
        if scope["type"] == "http" and scope["method"] in ("GET", "HEAD"):
            if not scope["path"].startswith("/api/"):
                return True
            # Listing games uses up the feed's allowance. Not every read names its origin.
            sent_by = headers.get("sec-fetch-site", "same-origin")
            return headers.get("origin", ours) == ours and sent_by in ("same-origin", "none")
        return headers.get("origin") == ours


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    game_id: int


def create_app(
    hub: Hub,
    list_games: Callable[[], Awaitable[Sequence[GameInfo]]],
    start: Callable[[int], Awaitable[None]],
    stop: Callable[[], Awaitable[None]],
) -> FastAPI:
    """Build the page's server.

    `start` returns once the game is under way, not when it is over, and leaves nothing
    running if it raises. `stop` returns once the booth will send nothing more. The page
    calls `hub.begin` and `hub.finish` around them. When a game ends by itself, whoever
    ran it calls `hub.finish()`.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(OnlyThisPage)
    app.mount("/static", StaticFiles(directory=STATIC))
    games: dict[int, GameInfo] = {}
    one_at_a_time = asyncio.Lock()

    async def refresh_games() -> None:
        found = await list_games()
        games.clear()
        games.update((game.game_id, game) for game in found)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_request, _error):
        # FastAPI's own answer repeats what was sent.
        return _problem(422, "The page sent something the booth does not understand.")

    @app.get("/")
    async def page():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/games")
    async def get_games():
        try:
            await refresh_games()
        except Exception as error:
            return _failed("list the games", error, "The list of games could not be loaded.")
        return [game_summary(game) for game in games.values()]

    @app.post("/api/start")
    async def post_start(request: StartRequest):
        async with one_at_a_time:
            if hub.running:
                return _problem(409, "A game is already on. Stop it before starting another.")
            if request.game_id not in games:
                try:
                    await refresh_games()
                except Exception as error:
                    return _failed("list the games", error, "The game could not be looked up.")
            game = games.get(request.game_id)
            if game is None:
                return _problem(404, "That game is no longer on the list. Refresh the list.")
            hub.begin(game)
            try:
                await start(game.game_id)
            except Exception as error:
                hub.finish(silence=True)
                return _failed("start", error, "The game could not be started. Try again.")
        return {"message": "Started."}

    @app.post("/api/stop")
    async def post_stop():
        async with one_at_a_time:
            if hub.running:
                try:
                    await stop()
                except Exception as error:
                    return _failed("stop", error, "The game could not be stopped. Try again.")
                hub.finish(silence=True)
        return {"message": "Stopped."}

    @app.websocket("/ws")
    async def live(socket: WebSocket):
        await socket.accept()
        tab = hub.join()

        async def end_link_after(job: Awaitable) -> None:
            await job
            link.cancel_scope.cancel()

        try:
            async with anyio.create_task_group() as link:
                link.start_soon(end_link_after, _deliver(socket, tab))
                link.start_soon(end_link_after, _listen(socket, tab, hub))
                # `_deliver` can be stuck sending to a page that stopped reading.
                link.start_soon(end_link_after, tab.too_slow.wait())
        finally:
            hub.leave(tab)
        if tab.too_slow.is_set():
            with suppress(TimeoutError, RuntimeError, WebSocketDisconnect):
                async with asyncio.timeout(1):
                    await socket.close(TRY_AGAIN_LATER)

    return app


async def serve(app: FastAPI, port: int) -> None:
    """Run the page on this computer only, until cancelled or interrupted."""
    config = uvicorn.Config(
        app,
        host=ADDRESS,
        port=port,
        log_level="warning",
        ws_max_size=4096,  # pages only send short reports
        ws_per_message_deflate=False,  # sound barely compresses
        timeout_graceful_shutdown=2,
    )
    await uvicorn.Server(config).serve()


async def _deliver(socket: WebSocket, tab: Tab) -> None:
    with suppress(TooSlowError, WebSocketDisconnect, RuntimeError):  # RuntimeError: closed
        while True:
            message = await tab.next_message()
            if isinstance(message, bytes):
                await socket.send_bytes(message)
            else:
                await socket.send_text(message)


async def _listen(socket: WebSocket, tab: Tab, hub: Hub) -> None:
    async for text in socket.iter_text():
        hub.receive(tab, text)


def _problem(status: int, message: str) -> JSONResponse:
    return JSONResponse({"message": message}, status)


def _failed(what: str, error: Exception, message: str) -> JSONResponse:
    # Only the kind of error is logged: its text might hold a key.
    log.warning("Could not %s: %s", what, type(error).__name__)
    return _problem(502, message)
