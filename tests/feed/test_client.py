from datetime import date

import httpx
import pytest

from src.feed.client import Client, FeedError
from tests.feed.helpers import raw_play

KEY = "secret-key-123"


def client_for(handler, key=KEY):
    return Client(key, httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_plays_sends_the_key_and_game():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"data": [raw_play(1)]})

    assert await client_for(handler).plays(5) == [raw_play(1)]
    assert seen[0].headers["Authorization"] == KEY
    assert seen[0].url.path == "/v1/plays"
    assert seen[0].url.params["game_id"] == "5"


async def test_lists_follow_every_page():
    def handler(request):
        if "cursor" not in request.url.params:
            return httpx.Response(200, json={"data": [{"id": 1}], "meta": {"next_cursor": 9}})
        assert request.url.params["cursor"] == "9"
        return httpx.Response(200, json={"data": [{"id": 2}], "meta": {}})

    client = client_for(handler)
    assert await client.games(date(2026, 1, 14)) == [{"id": 1}, {"id": 2}]
    assert await client.players([1, 2]) == [{"id": 1}, {"id": 2}]
    assert await client.lineups(5) == [{"id": 1}, {"id": 2}]


async def test_rate_limit_carries_the_wait():
    client = client_for(lambda r: httpx.Response(429, headers={"Retry-After": "7"}))
    with pytest.raises(FeedError) as caught:
        await client.plays(5)
    assert caught.value.retry_after == 7.0
    assert not caught.value.fatal


@pytest.mark.parametrize("header", [{}, {"Retry-After": "soon"}, {"Retry-After": "-3"}])
async def test_rate_limit_without_a_usable_wait(header):
    with pytest.raises(FeedError) as caught:
        await client_for(lambda r: httpx.Response(429, headers=header)).plays(5)
    assert caught.value.retry_after is None


@pytest.mark.parametrize(("status", "fatal"), [(401, True), (403, True), (404, True), (503, False)])
async def test_only_hopeless_errors_are_fatal(status, fatal):
    with pytest.raises(FeedError) as caught:
        await client_for(lambda r: httpx.Response(status)).plays(5)
    assert caught.value.fatal is fatal


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="<html>busy</html>"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"data": None}),
    ],
)
async def test_nonsense_reply_is_a_feed_error(response):
    with pytest.raises(FeedError, match="could not be read"):
        await client_for(lambda r: response).plays(5)


async def test_key_never_appears_in_errors():
    def refuse(request):
        raise httpx.ConnectError(f"failed with {request.headers['Authorization']}")

    client = client_for(refuse)
    with pytest.raises(FeedError) as caught:
        await client.plays(5)
    error = caught.value
    assert "secret" not in f"{error} {error!r} {client!r}"
    assert error.__cause__ is None
    assert error.__suppress_context__


@pytest.mark.parametrize("key", ["secret\nkey", "secret key", "secret-k\u00e9y"])
def test_key_that_would_be_quoted_back_is_refused_early(key):
    with pytest.raises(FeedError) as caught:
        client_for(lambda r: httpx.Response(200), key=key)
    assert "secret" not in str(caught.value)


def test_empty_key_is_explained():
    with pytest.raises(FeedError, match="BALLDONTLIE_API_KEY"):
        client_for(lambda r: httpx.Response(200), key="  ")
