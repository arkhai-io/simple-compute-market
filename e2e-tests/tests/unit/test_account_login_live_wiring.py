"""The live account login module's wiring: its marker, stages and observations.

Read from the module itself, which needs a hosted account service no lane has:
it is registered under its own marker and selected by no lane, sits outside the
VM scenarios so their host registration does not run for it, takes its
prerequisites first among its declared fixtures, calls the lane twin's shared
stages in the order the twin's source calls them, then the web client's, each
stage requiring its own observation, and turns an unapproved login into a
blocked skip naming the approval policy, which leaves only the observations its
stages serve unproven.
Reading its settings and provenance is ``test_account_live_settings.py``'s.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.e2e.roles.helpers.qualification import (
    StageResult,
    declared_stages,
    observation_outcomes,
    stage_observations,
)
from tests.e2e.roles.scenarios.account import test_account_login_live as live

PROJECT = Path(__file__).resolve().parents[2]
MARKER = "e2e_account_login_live"


def _registered_markers() -> set[str]:
    config = tomllib.loads((PROJECT / "pyproject.toml").read_text())
    return {line.split(":", 1)[0] for line in config["tool"]["pytest"]["ini_options"]["markers"]}


def _lane_selections() -> list[str]:
    """Every marker expression the e2e Makefile runs a lane or the buyer machine with."""
    makefile = (PROJECT / "Makefile").read_text().replace("\\\n", " ")
    return re.findall(r"^(?:E2E_\w*MODULE|BUYER_MODULE)\s*\?=\s*(.*)$", makefile,
                      flags=re.MULTILINE)


def test_the_module_is_registered_under_its_marker_and_in_no_lane() -> None:
    assert MARKER in _registered_markers()
    assert any(mark.name == MARKER for mark in live.pytestmark)
    selections = _lane_selections()
    assert selections
    for expression in selections:
        assert MARKER not in re.findall(r"[\w]+", expression), expression


def test_the_module_sits_outside_the_vm_scenarios() -> None:
    assert "vms" not in Path(live.__file__).relative_to(PROJECT).parts


def test_the_readme_says_how_a_deployment_runs_it() -> None:
    readme = (PROJECT / "README.md").read_text()
    assert f"make test-module MODULE={MARKER}" in readme


def test_the_prerequisites_are_declared_first() -> None:
    (uses,) = [mark for mark in live.pytestmark if mark.name == "usefixtures"]
    assert uses.args == ("account_live", "account_provenance", "reuse_wait_fits")


def test_the_module_names_its_five_observations() -> None:
    assert live.OBSERVATIONS == ("the code-grant login", "the device-grant login", "rotation",
                                 "logout", "the web client")


_SHARED_STAGE = re.compile(r"_stages\.(code_login|rotate|prove_reuse_refused|start_device_login"
                           r"|finish_device_login|assert_new_session|logout)\(")


def test_the_shared_stages_run_in_the_twins_order() -> None:
    """Read from both modules' sources: the shared stages each calls, in order."""
    twin = PROJECT / "tests/e2e/roles/scenarios/vms/test_account_login.py"
    called = [_SHARED_STAGE.findall(Path(path).read_text()) for path in (live.__file__, twin)]
    assert called[0] == called[1] == [
        "code_login", "rotate", "rotate", "prove_reuse_refused", "start_device_login",
        "finish_device_login", "assert_new_session", "logout",
    ]


def test_each_stage_requires_its_own_observation() -> None:
    stages = [(cls.__name__, name, stage_observations(live, cls))
              for cls, name in declared_stages(live)]
    assert stages == [
        ("TestLive00_LabelledLiveEvidence",
         "test_l00_the_run_is_labelled_live_evidence_with_its_provenance", live.OBSERVATIONS),
        ("TestLive01_CodeGrant", "test_01a_market_logs_in_through_the_browser",
         ("the code-grant login",)),
        ("TestLive02_Rotation", "test_02a_refresh_rotates_the_session_token", ("rotation",)),
        ("TestLive02_Rotation", "test_02b_the_stored_replacement_can_refresh_again",
         ("rotation",)),
        ("TestLive02_Rotation",
         "test_02c_reuse_past_the_grace_is_refused_and_revokes_the_session", ("rotation",)),
        ("TestLive03_DeviceGrant", "test_03a_market_requests_a_device_code",
         ("the device-grant login",)),
        ("TestLive03_DeviceGrant", "test_03b_the_device_grant_preserves_the_profile_and_key",
         ("the device-grant login",)),
        ("TestLive04_Logout", "test_04a_market_logout_revokes_the_device_grant_session",
         ("logout",)),
        ("TestLive05_WebClient",
         "test_05a_the_web_clients_request_verifies_under_the_clis_principal",
         ("the web client",)),
    ]


def test_a_skipped_device_stage_and_logout_leave_only_their_observations_unproven() -> None:
    """From the stages' declarations: the device stage skipping, and logout, which
    needs its session, skipping after it, the other observations are made."""
    skipped = {"test_03b_the_device_grant_preserves_the_profile_and_key",
               "test_04a_market_logout_revokes_the_device_grant_session"}
    results = [
        StageResult(name, frozenset(stage_observations(live, cls)),
                    "skipped" if name in skipped else "passed",
                    "skipped" if name in skipped else "")
        for cls, name in declared_stages(live)
    ]
    outcomes = {outcome.observation: outcome.outcome
                for outcome in observation_outcomes(live.OBSERVATIONS, results)}
    assert outcomes == {"the code-grant login": "made", "the device-grant login": "unproven",
                        "rotation": "made", "logout": "unproven", "the web client": "made"}


class _Unapproved:
    """Shared stages whose logins the topology's policy never completes."""

    def __init__(self) -> None:
        self.bounds: list[float] = []

    def code_login(self, *, bound: float) -> object:
        self.bounds.append(bound)
        raise live.LoginUnapproved(
            f"market code-grant login did not complete within {bound:g} seconds")

    def finish_device_login(self, run: object, *, bound: float) -> object:
        self.bounds.append(bound)
        raise live.LoginUnapproved(
            f"market device-grant login was not approved within {bound:g} seconds")


def test_an_unapproved_code_grant_login_is_a_blocked_skip_naming_the_policy() -> None:
    stages, state = _Unapproved(), live.LiveAccountState(labelled=True)

    with pytest.raises(pytest.skip.Exception,
                       match="blocked: market code-grant login did not complete within 90 seconds, "
                             "and the topology's approval policy"):
        live.TestLive01_CodeGrant().test_01a_market_logs_in_through_the_browser(stages, state, 90.0)
    assert stages.bounds == [90.0] and state.code is None


def test_an_unapproved_device_grant_login_is_a_blocked_skip_and_logout_then_skips() -> None:
    stages = _Unapproved()
    state = live.LiveAccountState(labelled=True, code=SimpleNamespace(),
                                  device_run=SimpleNamespace())

    with pytest.raises(pytest.skip.Exception,
                       match="blocked: market device-grant login was not approved within 90 "
                             "seconds, and the topology's approval policy.*POLL_BOUND_SECONDS"):
        live.TestLive03_DeviceGrant().test_03b_the_device_grant_preserves_the_profile_and_key(
            stages, state, 90.0)
    assert state.device is None
    with pytest.raises(pytest.skip.Exception, match="Prerequisite not satisfied.*device"):
        live.TestLive04_Logout().test_04a_market_logout_revokes_the_device_grant_session(
            stages, state)
