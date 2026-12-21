"""The probe against a real `sshd`: external-process integration.

Each test asks the server and then reads the server's own log: whatever the probe
reported, the server never completed an authentication or opened a session.
"""

from __future__ import annotations

import asyncio
import re

import asyncssh

from ssh_access_probe import Endpoint, KeyAnswer, probe
from tests.keys import new_key, public_line
from tests.sshd.conftest import Sshd


def endpoint(server: Sshd) -> Endpoint:
    return Endpoint(address="127.0.0.1", port=server.port, user=server.user)


async def assert_nothing_was_authenticated(server: Sshd) -> None:
    # The server logs a connection's end after the client closes it; the log is read
    # only once it has, so a late line cannot be missed.
    for _ in range(100):
        if re.search(r"Connection (closed|reset)|Disconnected|Received disconnect", server.log_text()):
            break
        await asyncio.sleep(0.1)
    else:
        raise AssertionError("sshd never logged the connection's end:\n" + server.log_text())
    log = server.log_text()
    assert not re.search(r"Accepted (publickey|password|keyboard)", log)
    assert not re.search(r"session opened|Starting session|channel \d+: new|pam_session", log)


async def test_the_authorized_key_is_answered_accepted(sshd: Sshd) -> None:
    seen = await probe(endpoint(sshd), [sshd.server_key_line], sshd.authorized_key_line)

    assert seen.answer is KeyAnswer.ACCEPTED
    assert seen.pinned
    assert seen.server_key.algorithm == "ssh-ed25519"
    assert seen.server_key.fingerprint == asyncssh.import_public_key(sshd.server_key_line).get_fingerprint("sha256")
    assert "publickey" in sshd.log_text()
    await assert_nothing_was_authenticated(sshd)


async def test_another_key_is_refused(sshd: Sshd) -> None:
    seen = await probe(endpoint(sshd), [sshd.server_key_line], public_line(new_key()))

    assert seen.answer is KeyAnswer.REFUSED
    assert seen.pinned
    await assert_nothing_was_authenticated(sshd)


async def test_another_server_key_is_refused_before_any_query(sshd: Sshd) -> None:
    other = public_line(new_key())

    seen = await probe(endpoint(sshd), [other], sshd.authorized_key_line)

    assert seen.answer is KeyAnswer.NOT_ASKED
    assert not seen.pinned
    presented = asyncssh.import_public_key(sshd.server_key_line)
    assert seen.server_key.fingerprint == presented.get_fingerprint("sha256")
    assert seen.server_key.fingerprint != asyncssh.import_public_key(other).get_fingerprint("sha256")
    assert not re.search(r"userauth-request|userauth_pubkey|Postponed", sshd.log_text())
    await assert_nothing_was_authenticated(sshd)


async def test_a_pin_among_several_matches(sshd: Sshd) -> None:
    seen = await probe(endpoint(sshd), [public_line(new_key()), sshd.server_key_line],
                       sshd.authorized_key_line)

    assert seen.answer is KeyAnswer.ACCEPTED
    await assert_nothing_was_authenticated(sshd)


async def test_another_user_is_refused_though_the_key_is_authorized_for_the_server(sshd: Sshd) -> None:
    seen = await probe(Endpoint("127.0.0.1", sshd.port, "nobody-by-this-name"), [sshd.server_key_line],
                       sshd.authorized_key_line)

    assert seen.answer is KeyAnswer.REFUSED
    await assert_nothing_was_authenticated(sshd)
