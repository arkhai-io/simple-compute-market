"""The harness's registry client holds what a real server answers to the registry's API
specification.

Integration across a real boundary: a loopback HTTP server answers in the registry's
place, with no stack.
"""

from __future__ import annotations

from typing import Any

import pytest
from market_identity import TrustedIdentitySet, create_signer
from market_signed_http.fixtures.answer_check import AnswerDisagrees

from tests.helpers.loopback import answering
from tests.helpers.registry import checked_registry_client

# A deterministic offline fixture key; never use it on a public network.
SIGNER = create_signer("eip191", "0x" + "11" * 32)


@pytest.fixture(autouse=True)
def ignore_ambient_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "*")


def _check_health(body: dict[str, Any]) -> Any:
    trusted = TrustedIdentitySet(identities=(SIGNER.identity,))
    with (
        answering(body) as url,
        checked_registry_client(url, signer=SIGNER, role="buyer", trusted=trusted) as client,
    ):
        return client.check_health_sync()


def test_an_answer_the_specification_declares_is_read() -> None:
    health = _check_health({"status": "ok", "checks": {"api": "ok", "database": "ok"}})

    assert (health.status, health.checks.database) == ("ok", "ok")


def test_an_answer_the_specification_does_not_declare_fails_naming_its_operation() -> None:
    with pytest.raises(AnswerDisagrees, match="check_health: 200 has a body its schema refuses"):
        _check_health({"status": "ok"})
