"""Tests run with no keys and no outside network."""

import socket

import pytest

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", None}
API_KEYS = ("ANTHROPIC_API_KEY", "BALLDONTLIE_API_KEY", "ELEVENLABS_API_KEY", "INWORLD_API_KEY")


class NetworkBlockedError(RuntimeError):
    """A test tried to reach the outside network."""


@pytest.fixture(autouse=True)
def no_outside_network(monkeypatch):
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def refuse_outside(address):
        # Unix sockets use a path, not a (host, port) pair.
        if isinstance(address, tuple) and address[0] not in LOCAL_HOSTS:
            raise NetworkBlockedError(f"Tests may not connect to {address[0]}")

    def connect(self, address):
        refuse_outside(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        refuse_outside(address)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        refuse_outside((host,))
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.fixture(autouse=True)
def no_api_keys(monkeypatch):
    for name in API_KEYS:
        monkeypatch.delenv(name, raising=False)
