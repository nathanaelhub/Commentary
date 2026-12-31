import asyncio
import socket

import httpx
import pytest

from tests.conftest import NetworkBlockedError


def test_outside_network_is_blocked():
    with socket.socket() as sock, pytest.raises(NetworkBlockedError):
        sock.connect(("93.184.216.34", 80))
    with pytest.raises(NetworkBlockedError):
        httpx.get("https://example.com")


async def test_outside_network_is_blocked_in_async_code():
    with pytest.raises(NetworkBlockedError):
        await asyncio.open_connection("93.184.216.34", 80)


async def test_local_connections_still_work():
    server = await asyncio.start_server(lambda reader, writer: writer.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    _, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.close()
    await writer.wait_closed()
    server.close()
    await server.wait_closed()
