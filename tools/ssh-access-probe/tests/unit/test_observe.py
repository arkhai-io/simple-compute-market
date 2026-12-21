"""How what a connection did maps to an observation."""

from __future__ import annotations

import asyncio

import asyncssh
import pytest

from ssh_access_probe import KeyAnswer, ProbeError
from ssh_access_probe.probe import observe
from tests.keys import new_key


def test_a_pinned_key_that_was_accepted_is_accepted_whatever_ended_the_connection() -> None:
    key = new_key()

    seen = observe(key, pinned=True, accepted=True, outcome=asyncssh.PermissionDenied("ended"))

    assert seen.answer is KeyAnswer.ACCEPTED
    assert seen.pinned
    assert seen.server_key.fingerprint == key.get_fingerprint("sha256")
    assert seen.server_key.algorithm == "ssh-ed25519"


def test_a_failure_answer_is_a_refusal() -> None:
    seen = observe(new_key(), pinned=True, accepted=False, outcome=asyncssh.PermissionDenied("no"))

    assert seen.answer is KeyAnswer.REFUSED


@pytest.mark.parametrize("outcome", [
    asyncio.TimeoutError(),
    ConnectionResetError(),
    asyncssh.DisconnectError(2, "protocol error"),
    None,
], ids=["timeout", "reset", "disconnect", "nothing"])
def test_a_connection_that_ended_without_an_answer_has_none(outcome: BaseException | None) -> None:
    seen = observe(new_key(), pinned=True, accepted=False, outcome=outcome)

    assert seen.answer is KeyAnswer.NO_ANSWER


def test_an_unpinned_key_is_reported_and_nothing_was_asked() -> None:
    key = new_key()

    seen = observe(key, pinned=False, accepted=False, outcome=asyncssh.HostKeyNotVerifiable("no"))

    assert seen.answer is KeyAnswer.NOT_ASKED
    assert not seen.pinned
    assert seen.server_key.fingerprint == key.get_fingerprint("sha256")


def test_an_unpinned_key_is_never_reported_as_answered() -> None:
    seen = observe(new_key(), pinned=False, accepted=True, outcome=None)

    assert seen.answer is KeyAnswer.NOT_ASKED


def test_no_presented_key_is_a_probe_error_naming_its_cause() -> None:
    cause = ConnectionRefusedError()

    with pytest.raises(ProbeError) as raised:
        observe(None, pinned=False, accepted=False, outcome=cause)

    assert raised.value.__cause__ is cause
