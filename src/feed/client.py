"""Requests to the balldontlie API. Errors never contain the key."""

import math
from datetime import date

import httpx

BASE_URL = "https://api.balldontlie.io"
TIMEOUT_SECONDS = 10.0
_PAGE_SIZE = 100


class FeedError(Exception):
    """The feed gave no usable answer, in words a person can act on."""

    def __init__(
        self,
        message: str,
        *,
        code: int | None = None,
        retry_after: float | None = None,
        fatal: bool = False,
    ):
        super().__init__(message)
        self.code = code  # the HTTP status, if there was one
        self.retry_after = retry_after
        self.fatal = fatal  # trying again will not help


class Client:
    def __init__(self, key: str, http: httpx.AsyncClient):
        key = key.strip()
        if not key:
            raise FeedError("BALLDONTLIE_API_KEY is empty. Add it to .env.", fatal=True)
        # Checked here because an illegal header makes httpx quote the key in its error.
        if not (key.isascii() and key.isprintable() and " " not in key):
            raise FeedError(
                "BALLDONTLIE_API_KEY has a space, line break or odd character in it.", fatal=True
            )
        self._key = key
        self._http = http

    async def games(self, day: date) -> list[dict]:
        return await self._all_pages("/v1/games", {"dates[]": day.isoformat()})

    async def game(self, game_id: int) -> dict:
        return await self._data(f"/v1/games/{game_id}", {}, dict)

    async def plays(self, game_id: int) -> list[dict]:
        return await self._data("/v1/plays", {"game_id": game_id}, list)

    async def players(self, team_ids: list[int]) -> list[dict]:
        return await self._all_pages("/v1/players/active", {"team_ids[]": team_ids})

    async def lineups(self, game_id: int) -> list[dict]:
        return await self._all_pages("/v1/lineups", {"game_ids[]": game_id})

    async def _all_pages(self, path: str, params: dict) -> list[dict]:
        found: list[dict] = []
        cursor = None
        while True:
            page = params | {"per_page": _PAGE_SIZE}
            if cursor is not None:
                page["cursor"] = cursor
            body = await self._get(path, page)
            found += _expect(body, list)
            following = (body.get("meta") or {}).get("next_cursor")
            if following is None or following == cursor:
                return found
            cursor = following

    async def _data[T](self, path: str, params: dict, kind: type[T]) -> T:
        return _expect(await self._get(path, params), kind)

    async def _get(self, path: str, params: dict) -> dict:
        try:
            response = await self._http.get(
                BASE_URL + path,
                params=params,
                headers={"Authorization": self._key},
                timeout=TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException:
            raise FeedError("The feed took too long to answer.") from None
        except httpx.HTTPError as error:
            # Only the kind of error: its text could quote the request.
            raise FeedError(f"The feed could not be reached ({type(error).__name__}).") from None
        _raise_for_status(response)
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise FeedError("The feed's reply could not be read.")
        return body


def _expect[T](body: dict, kind: type[T]) -> T:
    data = body.get("data")
    if not isinstance(data, kind):
        raise FeedError("The feed's reply could not be read.")
    return data


def _raise_for_status(response: httpx.Response) -> None:
    code = response.status_code
    if code == 200:
        return
    if code == 429:
        raise FeedError(
            "The feed says we are asking too often.",
            code=code,
            retry_after=_seconds(response.headers.get("Retry-After")),
        )
    if code in (401, 403):
        raise FeedError(
            f"The feed refused the key ({code}). Check BALLDONTLIE_API_KEY in .env, and that "
            "the plan includes this data.",
            code=code,
            fatal=True,
        )
    if code in (400, 404):
        raise FeedError(f"The feed does not know that game ({code}).", code=code, fatal=True)
    raise FeedError(f"The feed had a problem ({code}).", code=code)


def _seconds(header: str | None) -> float | None:
    try:
        seconds = float(header or "")
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None
