"""The shared account stages use the issuer's recorded time, probe the session's
revocation on reuse, bound each login, and redact session tokens.

The reuse probe runs over stand-ins for the profile service, the account service
client and the lane clock, injected through the stages' constructor; each login
over a stand-in buyer whose `market` never exits.
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core_buyer.account_login import AccountLoginError, AccountSettings
from tests.e2e.roles.helpers.account_login_stages import (
    AccountLoginStages,
    LoginUnapproved,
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


class _UnfinishedRun:
    """A `market` login no approval completes: its wait passes its bound."""

    exited = False

    def __init__(self) -> None:
        self.waited: list[float] = []
        self.terminated = False

    def wait(self, timeout: float) -> int:
        self.waited.append(timeout)
        raise subprocess.TimeoutExpired("market", timeout)

    def terminate(self) -> None:
        self.terminated = True


def _login_stages(buyer: object) -> AccountLoginStages:
    return AccountLoginStages(
        buyer,  # type: ignore[arg-type]
        AccountSettings(issuer="https://issuer.test", client_id="arkhai-market-cli",
                        ca_bundle_path=None),
        issuer=MagicMock(), subject="7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
        grace_seconds=60, clock_bound_seconds=5, clock=MagicMock(), profiles=MagicMock(),
    )


def test_a_device_login_unapproved_within_its_bound_is_named_and_stopped() -> None:
    run = _UnfinishedRun()
    stages = _login_stages(SimpleNamespace(environment=lambda: {}))

    with pytest.raises(LoginUnapproved, match="not approved within 90 seconds"):
        stages.finish_device_login(run, bound=90)  # type: ignore[arg-type]
    assert run.waited == [90] and run.terminated


class _ExitedRun:
    """A `market` login that exited ``returncode`` within its bound, having printed
    ``stderr``."""

    exited = True

    def __init__(self, returncode: int, stderr: str) -> None:
        self.returncode, self._stderr = returncode, stderr

    def wait(self, timeout: float) -> int:
        return self.returncode

    def stderr(self) -> str:
        return self._stderr

    def terminate(self) -> None:
        raise AssertionError("an exited run is not terminated")


@pytest.mark.parametrize("printed", [
    "the device sign-in at https://issuer.test was not approved before its code expired",
    "the account service https://issuer.test refused the device sign-in: expired_token",
], ids=["at the CLI's deadline", "as the token endpoint's refusal"])
def test_a_device_code_that_expired_unapproved_is_unapproved(printed: str) -> None:
    stages = _login_stages(SimpleNamespace(environment=lambda: {}))

    with pytest.raises(LoginUnapproved, match="code expired unapproved$"):
        stages.finish_device_login(_ExitedRun(2, printed + "\n"), bound=900)  # type: ignore[arg-type]


def test_a_device_login_the_service_refused_fails() -> None:
    stages = _login_stages(SimpleNamespace(environment=lambda: {}))
    printed = "the account service https://issuer.test refused the device sign-in: access_denied\n"

    with pytest.raises(AssertionError, match="device-grant login exited 2: the account service "
                                             "<issuer> refused the device sign-in: "
                                             "access_denied$") as failed:
        stages.finish_device_login(_ExitedRun(2, printed), bound=90)  # type: ignore[arg-type]
    assert not isinstance(failed.value, LoginUnapproved)
    assert "issuer.test" not in str(failed.value)


def _code_login_timing_out(tmp_path: Path, stderr: bytes | str | None,
                           timeouts: list[float]) -> AccountLoginStages:
    """Stages whose `market login` reaches its bound having printed ``stderr``."""

    def run(args: list[str], *, timeout: float, extra_environment: dict[str, str]) -> object:
        timeouts.append(timeout)
        assert extra_environment["BROWSER"].endswith(" %s")
        raise subprocess.TimeoutExpired("market", timeout, stderr=stderr)

    return _login_stages(SimpleNamespace(environment=lambda: {}, home_dir=tmp_path, run=run))


_PROMPT = "Sign in to https://issuer.test in your browser: https://issuer.test/authorize?state=s\n"


def test_a_code_login_awaiting_a_person_at_its_bound_is_unapproved(tmp_path: Path) -> None:
    timeouts: list[float] = []
    stderr = (_PROMPT + "no loopback redirect at https://issuer.test (status 200)\n").encode()
    stages = _code_login_timing_out(tmp_path, stderr, timeouts)

    with pytest.raises(LoginUnapproved, match="did not complete within 90 seconds"):
        stages.code_login(bound=90)
    assert timeouts == [90]


_TRACEBACK = ("Traceback (most recent call last):\n"
              '  File "account_browser.py", line 1, in <module>\n'
              "ModuleNotFoundError: No module named 'httpx'\n")


@pytest.mark.parametrize("stderr", [None, _PROMPT, _PROMPT + _TRACEBACK],
                         ids=["nothing", "the prompt alone", "a traceback"])
def test_a_code_login_whose_browser_step_reported_nothing_at_its_bound_fails_naming_it(
    tmp_path: Path, stderr: str | None,
) -> None:
    stages = _code_login_timing_out(tmp_path, stderr, [])

    with pytest.raises(AssertionError, match="did not complete within 90 seconds; its "
                                             "browser step printed no outcome$") as failed:
        stages.code_login(bound=90)
    assert not isinstance(failed.value, LoginUnapproved)


@pytest.mark.parametrize(("printed", "named"), [
    ("no loopback redirect at https://issuer.test (status 400)",
     "no loopback redirect (status 400)"),
    ("sign-in request failed at https://issuer.test (status unavailable)",
     "sign-in request failed (status unavailable)"),
    ("invalid sign-in URL at <unavailable> (status unavailable)",
     "invalid sign-in URL (status unavailable)"),
    ("could not load the browser's trusted CA bundle at <unavailable> (status unavailable)",
     "could not load the browser's trusted CA bundle (status unavailable)"),
], ids=["an error page", "no answer", "an invalid sign-in URL", "no trust roots"])
def test_a_code_login_the_service_refused_fails_naming_reason_and_status(
    tmp_path: Path, printed: str, named: str,
) -> None:
    stages = _code_login_timing_out(tmp_path, _PROMPT + printed + "\n", [])

    with pytest.raises(AssertionError) as failed:
        stages.code_login(bound=90)
    assert not isinstance(failed.value, LoginUnapproved)
    assert f"browser step failed: {named}" in str(failed.value)
    assert "issuer.test" not in str(failed.value)


def _code_login_exiting(tmp_path: Path, stderr: str) -> AccountLoginStages:
    """Stages whose `market login` exits 2 within its bound, having printed ``stderr``."""

    def run(args: list[str], *, timeout: float, extra_environment: dict[str, str]) -> object:
        return _ExitedRun(2, stderr)

    return _login_stages(SimpleNamespace(environment=lambda: {}, home_dir=tmp_path, run=run))


_GAVE_UP = "no sign-in reached http://127.0.0.1:41234/callback within 300 seconds\n"


def test_a_code_login_market_gave_up_on_awaiting_a_person_is_unapproved(tmp_path: Path) -> None:
    printed = _PROMPT + "no loopback redirect at https://issuer.test (status 200)\n" + _GAVE_UP
    stages = _code_login_exiting(tmp_path, printed)

    with pytest.raises(LoginUnapproved, match="gave up waiting for its browser step's "
                                              "loopback callback; its browser step ended on "
                                              "a page answered 200 with no loopback redirect$"):
        stages.code_login(bound=900)


def test_a_code_login_market_gave_up_on_with_no_browser_outcome_fails_naming_it(
    tmp_path: Path,
) -> None:
    stages = _code_login_exiting(tmp_path, _PROMPT + _GAVE_UP)

    with pytest.raises(AssertionError, match="gave up waiting for its browser step's loopback "
                                             "callback; its browser step printed no "
                                             "outcome$") as failed:
        stages.code_login(bound=900)
    assert not isinstance(failed.value, LoginUnapproved)


def test_a_code_login_market_gave_up_on_after_a_refusal_fails_naming_it(tmp_path: Path) -> None:
    printed = _PROMPT + "no loopback redirect at https://issuer.test (status 403)\n" + _GAVE_UP
    stages = _code_login_exiting(tmp_path, printed)

    with pytest.raises(AssertionError, match=r"browser step failed: no loopback redirect "
                                             r"\(status 403\)") as failed:
        stages.code_login(bound=900)
    assert not isinstance(failed.value, LoginUnapproved)


def test_a_code_login_exiting_with_another_error_fails_on_its_exit(tmp_path: Path) -> None:
    stages = _code_login_exiting(
        tmp_path, "the account service https://issuer.test refused the sign-in: invalid_scope\n")

    with pytest.raises(AssertionError, match="code-grant login exited 2: the account service "
                                             "<issuer> refused the sign-in: invalid_scope$") as failed:
        stages.code_login(bound=90)
    assert not isinstance(failed.value, LoginUnapproved)
    assert "issuer.test" not in str(failed.value)


_LOGOUT_FAILED = ("Logout did not complete: https://issuer.test could not be reached to revoke "
                  "the session ({}). Nothing was changed. Run `market logout` again, or "
                  "`market logout --local` to end the session on this machine alone.\n")


@pytest.mark.parametrize(("printed", "named"), [
    ("", "market logout exited 1$"),
    (_LOGOUT_FAILED.format("timed out"),
     r"market logout exited 1: Logout did not complete: <issuer> could not be reached to "
     r"revoke the session \(timed out\)\. Nothing was changed\."),
    (_LOGOUT_FAILED.format("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
                           "Hostname mismatch, certificate is not valid for 'issuer.test'"),
     "certificate is not valid for '<issuer host>'"),
    ("Sign in to https://issuer.test in your browser: "
     "https://login.issuer.test/authorize?client_id=c&state=synthetic-state\n",
     r"Sign in to <issuer> in your browser: <url>$"),
], ids=["nothing printed", "an unreachable issuer", "a hostname mismatch", "a sign-in prompt"])
def test_a_failed_logout_is_named_with_its_last_printed_line_naming_no_deployment(printed: str, named: str) -> None:
    stages = _login_stages(SimpleNamespace(environment=lambda: {},
                                           run=lambda args: _ExitedRun(1, printed)))
    stages.profiles.bound_profile.return_value = (MagicMock(), SimpleNamespace(session="session"))
    stages.profiles.load_secret.return_value = b"synthetic-refresh-token"

    with pytest.raises(AssertionError, match=named) as failed:
        stages.logout()
    assert "issuer.test" not in str(failed.value)
    assert "synthetic-state" not in str(failed.value)


def _session(profile: object, token: str) -> ObservedSession:
    return ObservedSession(profile, _ISSUED_AT, token, "certificate")  # type: ignore[arg-type]


def test_a_device_login_on_the_same_profile_with_a_token_of_its_own_is_a_new_session() -> None:
    stages = _login_stages(SimpleNamespace(environment=lambda: {}))
    code, rotated = _session("profile", "code token"), _session("profile", "rotated token")

    stages.assert_new_session(_session("profile", "device token"), code, rotated)


@pytest.mark.parametrize(("device", "named"), [
    (_session("profile", "rotated token"), "did not open a new session"),
    (_session("profile", "code token"), "did not open a new session"),
    (_session("another profile", "device token"), "changed the profile"),
], ids=["a rotated token", "the code-grant token", "another profile"])
def test_a_device_login_reusing_the_session_or_changing_the_profile_fails(
    device: ObservedSession, named: str,
) -> None:
    stages = _login_stages(SimpleNamespace(environment=lambda: {}))

    with pytest.raises(AssertionError, match=named):
        stages.assert_new_session(device, _session("profile", "code token"),
                                  _session("profile", "rotated token"))
