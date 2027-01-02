"""What the probe asks of the SSH client, and what it makes of each way that call ends.

`asyncssh.connect` is a double built from the function, so no connection is made. What
the options do is `asyncssh`'s documented contract. Of `SSHClientConnectionOptions`: an
`agent_path` of `None` uses no agent, explicit `client_keys` load no default key, and
`gss_auth` is on unless turned off. Of `connect`: a `config` of `None` loads no
configuration file, where leaving it out tries `~/.ssh/config`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import create_autospec

import asyncssh
import pytest

from ssh_access_probe import Endpoint, KeyAnswer, Observation, ProbeError, probe
from tests.keys import new_key, public_line

ENDPOINT = Endpoint("198.51.100.7", 2222, "tenant")


def _connect_double(monkeypatch: pytest.MonkeyPatch, behaviour: Callable[..., Any]) -> Any:
    """Replace `asyncssh.connect`; `behaviour` gets the options and plays the connection."""
    double = create_autospec(asyncssh.connect)

    async def run(host: str, port: int, **options: Any) -> Any:
        return behaviour(options)

    double.side_effect = run
    monkeypatch.setattr(asyncssh, "connect", double)
    return double


def _raising(error: BaseException, *, presented: asyncssh.SSHKey | None) -> Callable[..., Any]:
    def behaviour(options: dict[str, Any]) -> Any:
        if presented is not None:
            client = options["client_factory"]()
            client.validate_host_public_key(ENDPOINT.address, ENDPOINT.address, ENDPOINT.port, presented)
        raise error

    return behaviour


async def _probe(pin: asyncssh.SSHKey, asked: asyncssh.SSHKey) -> Observation:
    return await probe(ENDPOINT, [public_line(pin)], public_line(asked), timeout=5.0)


async def test_the_request_offers_the_unsigned_key_and_nothing_else(monkeypatch: pytest.MonkeyPatch) -> None:
    server, asked = new_key(), new_key()
    connect = _connect_double(monkeypatch, _raising(asyncssh.PermissionDenied("no"), presented=server))

    await _probe(server, asked)

    connect.assert_called_once()
    assert connect.call_args.args == (ENDPOINT.address, ENDPOINT.port)
    options = dict(connect.call_args.kwargs)
    client_keys = options.pop("client_keys")
    assert [key.public_data for key in client_keys] == [asked.public_data]
    assert callable(options.pop("client_factory"))
    assert options.pop("server_host_key_algs") == "^ssh-ed25519"
    assert options == {
        "username": "tenant",
        "preferred_auth": "publickey",
        "password_auth": False,
        "kbdint_auth": False,
        "gss_auth": False,
        "agent_path": None,
        "known_hosts": ([], [], []),
        "config": None,
        "connect_timeout": 5.0,
        "login_timeout": 5.0,
    }


@pytest.mark.parametrize(("error", "answer"), [
    (asyncssh.PermissionDenied("no"), KeyAnswer.REFUSED),
    (asyncssh.ConnectionLost("gone"), KeyAnswer.NO_ANSWER),
    (asyncssh.DisconnectError(2, "protocol error"), KeyAnswer.NO_ANSWER),
    (ConnectionResetError(), KeyAnswer.NO_ANSWER),
    (asyncio.TimeoutError(), KeyAnswer.NO_ANSWER),
], ids=["denied", "lost", "disconnect", "reset", "timeout"])
async def test_a_library_error_after_the_pinned_key_is_an_answer(
    monkeypatch: pytest.MonkeyPatch, error: BaseException, answer: KeyAnswer,
) -> None:
    server = new_key()
    _connect_double(monkeypatch, _raising(error, presented=server))

    seen = await _probe(server, new_key())

    assert seen.pinned
    assert seen.answer is answer


async def test_a_refused_host_key_is_reported_unpinned(monkeypatch: pytest.MonkeyPatch) -> None:
    server = new_key()
    _connect_double(monkeypatch, _raising(asyncssh.HostKeyNotVerifiable("no"), presented=server))

    seen = await _probe(new_key(), new_key())

    assert not seen.pinned
    assert seen.answer is KeyAnswer.NOT_ASKED
    assert seen.server_key.fingerprint == server.get_fingerprint("sha256")


@pytest.mark.parametrize("error", [
    asyncssh.ConnectionLost("gone"),
    asyncssh.KeyExchangeFailed("no common algorithm"),
    ConnectionRefusedError(),
    asyncio.TimeoutError(),
], ids=["lost", "key-exchange", "refused", "timeout"])
async def test_a_library_error_before_any_server_key_is_a_probe_error(
    monkeypatch: pytest.MonkeyPatch, error: BaseException,
) -> None:
    _connect_double(monkeypatch, _raising(error, presented=None))

    with pytest.raises(ProbeError) as raised:
        await _probe(new_key(), new_key())

    assert raised.value.__cause__ is error


async def test_a_signing_request_is_an_acceptance_and_is_never_signed(monkeypatch: pytest.MonkeyPatch) -> None:
    server = new_key()

    def behaviour(options: dict[str, Any]) -> Any:
        client = options["client_factory"]()
        client.validate_host_public_key(ENDPOINT.address, ENDPOINT.address, ENDPOINT.port, server)
        with pytest.raises(ValueError):
            options["client_keys"][0].sign(b"request")
        raise asyncssh.PermissionDenied("ended")

    _connect_double(monkeypatch, behaviour)

    seen = await _probe(server, new_key())

    assert seen.answer is KeyAnswer.ACCEPTED
