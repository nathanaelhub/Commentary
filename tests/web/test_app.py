import asyncio
import json
import re
import socket
from pathlib import Path

import pytest
import websockets
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import src.web.app
from src.types import Status
from src.web.app import create_app, serve
from src.web.hub import Hub
from tests.web.helpers import GAME, chunk, line

HOST = "127.0.0.1:8000"
OURS = {"origin": f"http://{HOST}"}
FOREIGN = [
    {"origin": "https://evil.example"},
    {"origin": "http://127.0.0.1:9999"},  # another program on this computer
    {"origin": "null"},
    {},
]
SECRET = "sk-secret-123"


class Booth:
    """Stands in for the real start and stop, and remembers what was asked."""

    def __init__(self):
        self.calls = []
        self.fails = False

    async def list_games(self):
        if self.fails:
            raise RuntimeError(f"bad key {SECRET}")
        return [GAME]

    async def start(self, game_id):
        self.calls.append(("start", game_id))
        if self.fails:
            raise RuntimeError(f"bad key {SECRET}")

    async def stop(self):
        self.calls.append(("stop",))
        if self.fails:
            raise RuntimeError(f"bad key {SECRET}")


@pytest.fixture
def booth():
    return Booth()


@pytest.fixture
def hub():
    return Hub()


@pytest.fixture
def client(hub, booth):
    app = create_app(hub, booth.list_games, booth.start, booth.stop)
    with TestClient(app, base_url=f"http://{HOST}") as client:
        yield client


def connect(client, headers=OURS):
    # TestClient would otherwise send "testserver" as the host of a WebSocket.
    return client.websocket_connect("/ws", headers={"host": HOST, **headers})


def test_feed_failure_is_shown_in_words(client, hub):
    with connect(client) as page:
        assert page.receive_json()["type"] == "snapshot"
        assert page.receive_json()["type"] == "sound"
        words = "The play feed is not answering. Trying again."
        client.portal.call(hub.send, Status("feed", False, words))
        assert page.receive_json() == {
            "type": "status",
            "part": "feed",
            "ok": False,
            "message": words,
        }
        client.portal.call(hub.send, Status("feed", True, "The play feed is back."))
        assert page.receive_json()["ok"] is True


@pytest.mark.parametrize("headers", FOREIGN)
def test_foreign_origin_is_refused(client, booth, headers):
    with pytest.raises(WebSocketDisconnect), connect(client, headers):
        pass
    assert client.post("/api/start", json={"game_id": 5}, headers=headers).status_code == 403
    assert client.post("/api/stop", headers=headers).status_code == 403
    assert booth.calls == []


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "127.0.0.1.evil.example"])
def test_foreign_host_is_refused(client, booth, host):
    """DNS rebinding: the attacker's own name points at 127.0.0.1, so origin matches host."""
    headers = {"host": host, "origin": f"http://{host}"}
    with pytest.raises(WebSocketDisconnect), connect(client, headers):
        pass
    assert client.get("/", headers=headers).status_code == 403
    assert client.get("/api/games", headers=headers).status_code == 403
    assert client.post("/api/start", json={"game_id": 5}, headers=headers).status_code == 403
    assert booth.calls == []


def test_feed_text_is_escaped(client, hub):
    """Text crosses as JSON data, and no script on the page can turn it into markup.

    The scripts are searched because Python can't run them; the policy is the second lock.
    """
    nasty = '<img src=x onerror="alert(1)"></script>'
    with connect(client) as page:
        page.receive_json()
        page.receive_json()
        client.portal.call(hub.send, line(1, nasty))
        assert page.receive_json()["text"] == nasty

    static = Path(src.web.app.__file__).parent / "static"
    scripts = list(static.glob("*.js"))
    assert scripts
    risky = r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|srcdoc"
    for script in scripts:
        assert not re.search(risky, script.read_text()), script.name
    policy = client.get("/").headers["content-security-policy"]
    assert "default-src 'none'" in policy
    assert "unsafe" not in policy


def test_page_asks_nothing_of_other_sites(client):
    static = Path(src.web.app.__file__).parent / "static"
    for file in static.iterdir():
        text = file.read_text().replace("http://www.w3.org/2000/svg", "")
        assert not re.search(r"(https?:)?//[a-z0-9-]+\.[a-z]", text), file.name
    # FastAPI's own documentation pages load scripts from a CDN.
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_page_and_its_files_are_served(client):
    page = client.get("/")
    assert page.status_code == 200
    files = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
    assert len(files) >= 2
    for file in files:
        assert client.get(file).status_code == 200


def test_games_are_listed(client):
    [game] = client.get("/api/games").json()
    assert (game["id"], game["home"]["name"], game["state"]) == (5, "Herons", "live")


def test_start_and_stop(client, hub, booth):
    assert client.post("/api/start", json={"game_id": 5}, headers=OURS).status_code == 200
    assert hub.running
    again = client.post("/api/start", json={"game_id": 5}, headers=OURS)
    assert again.status_code == 409
    assert "already" in again.json()["message"]
    assert client.post("/api/stop", headers=OURS).status_code == 200
    assert not hub.running
    assert client.post("/api/stop", headers=OURS).status_code == 200  # harmless twice
    assert booth.calls == [("start", 5), ("stop",)]


def test_only_a_listed_game_can_start(client, booth):
    answer = client.post("/api/start", json={"game_id": 6}, headers=OURS)
    assert answer.status_code == 404
    assert booth.calls == []


def test_failures_are_in_words_and_never_show_the_error(client, hub, booth, caplog):
    client.get("/api/games")
    booth.fails = True
    answers = [
        client.get("/api/games"),
        client.post("/api/start", json={"game_id": 5}, headers=OURS),
    ]
    assert not hub.running
    hub.begin(GAME)
    answers.append(client.post("/api/stop", headers=OURS))
    assert hub.running  # it may well still be running, so Stop stays available
    for answer in answers:
        assert answer.status_code == 502
        assert answer.json()["message"].endswith(".")
        assert SECRET not in answer.text
    assert SECRET not in caplog.text
    assert "RuntimeError" in caplog.text


def test_no_endpoint_accepts_a_key(client, booth):
    body = {"game_id": 5, "api_key": SECRET}
    answer = client.post("/api/start", json=body, headers=OURS)
    assert answer.status_code == 422
    assert SECRET not in answer.text
    assert booth.calls == []


async def test_real_server_drops_a_browser_that_stops_reading(hub, booth):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = create_app(hub, booth.list_games, booth.start, booth.stop)
    server = asyncio.create_task(serve(app, port))
    address = f"ws://127.0.0.1:{port}/ws"
    origin = f"http://127.0.0.1:{port}"
    try:
        async with asyncio.timeout(5):
            while True:
                try:
                    slow = await websockets.connect(address, origin=origin, max_queue=1)
                    break
                except OSError:
                    await asyncio.sleep(0.02)
            await slow.send(json.dumps({"type": "listen", "on": True}))
            while hub.position(1) is None:  # noqa: ASYNC110 (the hub has no event for this)
                await asyncio.sleep(0.01)
            hub.begin(GAME)
            for _ in range(300):
                await hub.send(chunk(1, bytes(100_000)))
            assert hub.position(1) is None

            async with websockets.connect(address, origin=origin) as other:
                assert json.loads(await other.recv())["type"] == "snapshot"
    finally:
        slow.transport.abort()
        server.cancel()
        await asyncio.gather(server, return_exceptions=True)


@pytest.mark.parametrize(
    "headers", ({"origin": "https://evil.example"}, {"sec-fetch-site": "cross-site"})
)
def test_another_website_cannot_use_up_the_feed_allowance(headers):
    asked = []

    async def list_games():
        asked.append(1)
        return []

    app = create_app(Hub(), list_games, None, None)
    with TestClient(app, base_url=f"http://{HOST}") as client:
        assert client.get("/api/games", headers=headers).status_code == 403
        assert not asked
        assert client.get("/api/games", headers={"sec-fetch-site": "same-origin"}).is_success
