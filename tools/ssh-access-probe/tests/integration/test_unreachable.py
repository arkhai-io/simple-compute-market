"""A server that cannot be reached: library integration over a real loopback socket."""

from __future__ import annotations

import socket

import pytest

from ssh_access_probe import Endpoint, ProbeError, probe
from tests.keys import new_key, public_line


def _closed_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def test_a_port_nothing_listens_on_is_a_probe_error() -> None:
    with pytest.raises(ProbeError):
        await probe(Endpoint("127.0.0.1", _closed_port(), "tenant"), [public_line(new_key())],
                    public_line(new_key()), timeout=2)


async def test_a_listener_that_never_speaks_ends_at_the_timeout_as_a_probe_error() -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = int(listener.getsockname()[1])

        with pytest.raises(ProbeError):
            await probe(Endpoint("127.0.0.1", port, "tenant"), [public_line(new_key())],
                        public_line(new_key()), timeout=0.5)
