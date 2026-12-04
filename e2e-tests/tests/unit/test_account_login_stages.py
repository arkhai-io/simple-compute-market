"""The shared account stages use the issuer's recorded time, probe the session's
revocation on reuse, and redact session tokens.

The reuse probe runs over stand-ins for the profile service, the account service
client and the lane clock, injected through the stages' constructor.
"""

from __future__ import annotations

import hashlib
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core_buyer.account_login import AccountLoginError, AccountSettings
from tests.e2e.roles.helpers.account_login_stages import (
    AccountLoginStages,
    ObservedSession,
    grace_end,
    log_refresh_token,
    whole_seconds,
)

_ISSUED_AT = 1_800_000_000


@pytest.mark.parametrize(("grace", "clock_bound", "expected"), [
    (0, 0, _ISSUED_AT + 1),
    (10, 0, _ISSUED_AT + 11),
    (60, 5, _ISSUED_AT + 66),
])
def test_the_reuse_probe_targets_the_first_second_past_grace_and_clock_bound(
    grace: int, clock_bound: int, expected: int,
) -> None:
    assert grace_end(_ISSUED_AT, grace, clock_bound) == expected


@pytest.mark.parametrize("value", [0, 60])
def test_a_whole_number_of_seconds_is_read(value: int) -> None:
    assert whole_seconds("ACCOUNT.CLOCK_BOUND_SECONDS", value) == value


@pytest.mark.parametrize(
    "value", [None, -1, 1.5, "5", True],
    ids=["missing", "negative", "fraction", "text", "bool"],
)
def test_a_setting_that_is_not_whole_seconds_fails_naming_it(value: object) -> None:
    with pytest.raises(ValueError, match="CLOCK_BOUND_SECONDS must be a whole number of seconds"):
        whole_seconds("ACCOUNT.CLOCK_BOUND_SECONDS", value)


class _Clock:
    def __init__(self, presented: list[str]) -> None:
        self.presented = presented

    def reach(self, instant: int, *, fixed_by_agreement: bool, recorded_by_authority: bool) -> int:
        assert (fixed_by_agreement, recorded_by_authority) == (False, True)
        self.presented.append(f"reach {instant}")
        return instant


class _Client:
    """The account service as the probe meets it: each token refused with the error
    ``refusals`` names, or answered when it names none."""

    def __init__(self, presented: list[str], refusals: dict[str, str],
                 unreachable: bool = False) -> None:
        self.presented = presented
        self.refusals = refusals
        self.unreachable = unreachable

    def metadata(self) -> object:
        if self.unreachable:
            raise AccountLoginError("the account service https://issuer.test could not be reached")
        return SimpleNamespace(issuer="https://issuer.test")

    def access_token(self, metadata: object, refresh_token: str, resource: str) -> object:
        self.presented.append(refresh_token)
        if refresh_token in self.refusals:
            raise AccountLoginError(
                f"the account service https://issuer.test refused the refresh token: "
                f"{self.refusals[refresh_token]}")
        return SimpleNamespace(value="certificate", refresh_token="rotated")


def _probe(refusals: dict[str, str], *, stored: bytes = b"current",
           unreachable: bool = False) -> tuple[list[str], AssertionError | None]:
    presented: list[str] = []
    profiles = MagicMock()
    profiles.bound_profile.return_value = (MagicMock(), MagicMock(session="session-reference"))
    profiles.load_secret.return_value = stored
    stages = AccountLoginStages(
        SimpleNamespace(environment=lambda: {}),  # type: ignore[arg-type]
        AccountSettings(
            issuer="https://issuer.test", client_id="arkhai-market-cli", ca_bundle_path=None,
        ),
        issuer=MagicMock(), subject="7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
        grace_seconds=60, clock_bound_seconds=5, clock=_Clock(presented),  # type: ignore[arg-type]
        profiles=profiles,
        client=lambda: _Client(  # type: ignore[arg-type,return-value]
            presented, refusals, unreachable),
    )
    superseded = ObservedSession(MagicMock(), _ISSUED_AT - 1, "superseded", "code certificate")
    refresh = ObservedSession(MagicMock(), _ISSUED_AT, "first replacement", "refresh certificate")
    try:
        stages.prove_reuse_refused(superseded, refresh)
    except AssertionError as error:
        return presented, error
    return presented, None


def test_the_probe_presents_the_superseded_token_then_the_current_one_past_the_bound() -> None:
    presented, failure = _probe({"superseded": "invalid_grant", "current": "invalid_grant"})

    assert failure is None
    assert presented == [f"reach {_ISSUED_AT + 66}", "superseded", "current"]


def test_a_current_token_still_answered_fails_naming_the_session_as_not_revoked() -> None:
    presented, failure = _probe({"superseded": "invalid_grant"})

    assert presented[1:] == ["superseded", "current"]
    assert "did not revoke the session" in str(failure)


def test_a_superseded_token_answered_fails_before_the_current_one_is_presented() -> None:
    presented, failure = _probe({"current": "invalid_grant"})

    assert presented[1:] == ["superseded"]
    assert "did not refuse the superseded token" in str(failure)


def test_a_current_token_refused_otherwise_fails_naming_the_error() -> None:
    _presented, failure = _probe({"superseded": "invalid_grant", "current": "invalid_client"})

    assert "current token with invalid_client" in str(failure)


def test_a_session_still_holding_the_superseded_token_fails() -> None:
    presented, failure = _probe({"superseded": "invalid_grant"}, stored=b"superseded")

    assert presented[1:] == ["superseded"]
    assert "still holds the superseded token" in str(failure)


def test_an_issuer_failing_without_a_refusal_fails_without_its_url() -> None:
    _presented, failure = _probe({}, unreachable=True)

    assert failure is not None
    assert "failed without an OAuth refusal" in str(failure)
    assert "issuer.test" not in str(failure) and failure.__cause__ is None


def test_account_stage_logs_only_the_fingerprint_of_the_token(caplog) -> None:
    token = "synthetic-refresh-token-for-this-unit-test"
    caplog.set_level(logging.INFO)
    log_refresh_token("rotating refresh", token)
    expected = hashlib.sha256(token.encode()).hexdigest()[:16]
    assert f"rotating refresh refresh token fingerprint {expected}" in caplog.text
    assert token not in caplog.text
