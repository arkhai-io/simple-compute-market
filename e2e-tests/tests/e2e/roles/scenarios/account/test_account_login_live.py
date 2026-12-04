"""Live verification: the account login against the hosted account service.

Extends ``e2e_account_login`` in the live verification form, on wall time, in no
lane. The run's buyer, in a fresh home whose ``[Account]`` names the hosted issuer
and no CA bundle, runs the stages the lane twin shares
(``helpers/account_login_stages.py``), in the twin's order: the code-grant login;
on its session, a refresh storing a new token, the next refresh succeeding, and,
once the issuer's reuse grace and the bound by which its clock may trail the
runner's have passed after the ``iat`` of the certificate the rotating refresh
issued, the superseded token refused and then the session's current token
refused, the session revoked; the device-grant login, which the module does not
approve; and logout on the device-grant session, its revoked token refused. Each
login's certificate is held to the twin's shared assertion. The last stage, the
module's alone, verifies the hosted web client's signed request under the CLI's
principal and the market authority's signed answer to it
(``helpers/web_client_evidence.py``). No registry stage runs and no endpoint
outside the published contract is called.

The module makes five observations, each requiring its own stages and logged
made, failed or unproven at its end (``helpers/qualification.py``); a stage whose
prerequisite an earlier stage did not leave is a skip, so the observation it
serves is unproven rather than failed. A login nothing approved — still waiting
at LIVE.POLL_BOUND_SECONDS, or given up by ``market`` as its own wait ran out —
with no answer but a page awaiting a person is a blocked skip naming the
topology's approval policy. Its settings and
topology requirements are ``e2e-tests/README.md``'s "Live verification".
"""

from __future__ import annotations

import logging
import ssl
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import NoReturn

import httpx
import pytest
from market_identity.records import principal_text

from core_buyer.account_login import AccountServiceClient, AccountSettings
from tests.e2e.roles.buyer_cli import BuyerCli, MarketRun, _toml_quote, proxy_environment
from tests.e2e.roles.helpers import live_verification
from tests.e2e.roles.helpers.account_login_stages import (
    AccountLoginStages,
    LoginUnapproved,
    ObservedSession,
)
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.helpers.lane_time import MAX_CLOCK_WAIT, LaneTime, wait_until
from tests.e2e.roles.helpers.live_verification import AccountLiveSettings, AccountProvenance
from tests.e2e.roles.helpers.web_client_evidence import (
    read_web_client_evidence,
    verify_web_client_evidence,
)

log = logging.getLogger(__name__)

CODE_GRANT = "the code-grant login"
DEVICE_GRANT = "the device-grant login"
ROTATION = "rotation"
LOGOUT = "logout"
WEB_CLIENT = "the web client"
OBSERVATIONS = (CODE_GRANT, DEVICE_GRANT, ROTATION, LOGOUT, WEB_CLIENT)
#: What a login the topology does not approve in time leaves unmet.
APPROVAL_REQUIREMENT = (
    "the topology's approval policy signs the test account in for the test client by "
    'both grants within LIVE.POLL_BOUND_SECONDS (e2e-tests/README.md, "Live verification")'
)

pytestmark = [
    # The prerequisites first — the settings, the provenance and the reuse wait —
    # so a run missing a setting fails naming it, and one that cannot label its
    # evidence is a blocked skip naming what it lacks, before any login.
    pytest.mark.usefixtures("account_live", "account_provenance", "reuse_wait_fits"),
    pytest.mark.e2e_account_login_live,
]


@dataclass
class LiveAccountState:
    labelled: bool = False
    code: ObservedSession | None = None
    first_refresh: ObservedSession | None = None
    second_refresh: ObservedSession | None = None
    device_run: MarketRun | None = None
    device: ObservedSession | None = None
    device_code: str = field(default="", repr=False)


@pytest.fixture(scope="module")
def account_live() -> AccountLiveSettings:
    return live_verification.account_live_settings()


@pytest.fixture(scope="module")
def account_provenance() -> AccountProvenance:
    """The provenance the run's evidence is labelled with, or a blocked skip
    naming what it lacks."""
    return live_verification.account_provenance()


@pytest.fixture(scope="module")
def approval_bound() -> float:
    """How long the topology's approval policy has to complete a login."""
    return float(live_verification.poll_bound_seconds())


@pytest.fixture(scope="module")
def reuse_wait_fits(account_live: AccountLiveSettings) -> None:
    """The reuse probe's wall-clock wait, bounded by the lane-time helper's own
    bound, reaches past the grace and the clock bound, or the module fails
    naming both before its first stage."""
    live_verification.require_reuse_wait(account_live, bound=MAX_CLOCK_WAIT)


@pytest.fixture(scope="module")
def live_clock(lane_time: LaneTime | None) -> LaneTime:
    """Wall time, waited through the wall-time helper, with no party to read: a
    run whose profile names a ``lane_time`` section fails."""
    if lane_time is not None:
        pytest.fail("a live account login runs on wall time against no party, and the "
                    'run names a lane_time section (e2e-tests/README.md, "Live verification")')
    return LaneTime("wall", [], wait=wait_until)


@pytest.fixture(scope="module")
def live_state() -> Iterator[LiveAccountState]:
    state = LiveAccountState()
    try:
        yield state
    finally:
        if state.device_run is not None and not state.device_run.exited:
            state.device_run.terminate()


@pytest.fixture(scope="module")
def live_buyer(
    buyer_cli_binary: Path, tmp_path_factory, account_live: AccountLiveSettings,
) -> BuyerCli:
    """A buyer in a fresh home whose configuration names the hosted issuer and
    the test client, and no CA bundle, so its login trusts the system roots.

    The module runs no registry stage, so the configuration names no registry
    and the buyer holds no profile until it logs in. With PROXY_URL the buyer's
    processes, and the browser command its login starts, reach the issuer
    through it.
    """
    base = tmp_path_factory.mktemp("account_login_live_buyer")
    directories = {name: base / name for name in ("home", "state", "data")}
    config_dir = base / "config" / "arkhai"
    for directory in (*directories.values(), config_dir):
        directory.mkdir(parents=True, exist_ok=True)
    config_path = config_dir / "buyer.toml"
    config_path.write_text(
        "[Account]\n"
        f"issuer = {_toml_quote(account_live.issuer)}\n"
        f"client_id = {_toml_quote(account_live.client_id)}\n",
        encoding="utf-8",
    )
    return BuyerCli(
        binary=buyer_cli_binary, config_path=config_path,
        state_dir=directories["state"], data_dir=directories["data"],
        home_dir=directories["home"], credential_env=proxy_environment(account_live.proxy_url),
    )


def _client_factory(account: AccountLiveSettings,
                    service: AccountSettings) -> Callable[[], AccountServiceClient] | None:
    """The harness's own account service client, through PROXY_URL when the run
    names one, verifying the issuer under the system roots as the CLI does;
    ``None``, the stages' default client, otherwise."""
    if account.proxy_url is None:
        return None
    proxy = account.proxy_url
    return lambda: AccountServiceClient(
        service, transport=httpx.HTTPTransport(proxy=proxy, verify=ssl.create_default_context()),
    )


@pytest.fixture(scope="module")
def live_stages(live_buyer: BuyerCli, account_live: AccountLiveSettings,
                live_clock: LaneTime) -> AccountLoginStages:
    service = AccountSettings(issuer=account_live.issuer, client_id=account_live.client_id,
                              ca_bundle_path=None)
    return AccountLoginStages(
        live_buyer, service, issuer=account_live.issuer_entry, subject=account_live.subject,
        grace_seconds=account_live.grace_seconds,
        clock_bound_seconds=account_live.clock_bound_seconds, clock=live_clock,
        client=_client_factory(account_live, service),
    )


def _unapproved(error: LoginUnapproved) -> NoReturn:
    pytest.skip(f"blocked: {error}, and {APPROVAL_REQUIREMENT}")


class TestLive00_LabelledLiveEvidence:
    def test_l00_the_run_is_labelled_live_evidence_with_its_provenance(
        self, account_live: AccountLiveSettings, account_provenance: AccountProvenance,
        approval_bound: float, live_state: LiveAccountState,
    ):
        """The run's log carries the live-evidence label and its public-safe
        provenance, beside the test account and the timings the run states."""
        provenance = account_provenance
        log.info("[l00] Live evidence: source revision %s, target %s, account service "
                 "revision %s, web client revision %s; subject %s, reuse grace %ss, clock "
                 "bound %ss, approval bound %ss",
                 provenance.source_revision, provenance.target_alias,
                 provenance.account_service_revision, provenance.web_client_revision,
                 account_live.subject, account_live.grace_seconds,
                 account_live.clock_bound_seconds, approval_bound)
        live_state.labelled = True


class TestLive01_CodeGrant:
    observations = (CODE_GRANT,)

    def test_01a_market_logs_in_through_the_browser(self, live_stages, live_state, approval_bound):
        require_state(live_state, "labelled")
        try:
            live_state.code = live_stages.code_login(bound=approval_bound)
        except LoginUnapproved as error:
            _unapproved(error)


class TestLive02_Rotation:
    observations = (ROTATION,)

    def test_02a_refresh_rotates_the_session_token(self, live_stages, live_state):
        require_state(live_state, "code")
        live_state.first_refresh = live_stages.rotate(live_state.code)

    def test_02b_the_stored_replacement_can_refresh_again(self, live_stages, live_state):
        require_state(live_state, "first_refresh")
        live_state.second_refresh = live_stages.rotate(live_state.first_refresh)

    def test_02c_reuse_past_the_grace_is_refused_and_revokes_the_session(
        self, live_stages, live_state,
    ):
        require_state(live_state, "code", "first_refresh", "second_refresh")
        live_stages.prove_reuse_refused(live_state.code, live_state.first_refresh)


class TestLive03_DeviceGrant:
    observations = (DEVICE_GRANT,)

    def test_03a_market_requests_a_device_code(self, live_stages, live_state):
        require_state(live_state, "code")
        live_state.device_run, live_state.device_code = live_stages.start_device_login(
            live_state.code,
        )

    def test_03b_the_device_grant_preserves_the_profile_and_key(
        self, live_stages, live_state, approval_bound,
    ):
        require_state(live_state, "device_run", "code")
        try:
            completed = live_stages.finish_device_login(live_state.device_run, bound=approval_bound)
        except LoginUnapproved as error:
            _unapproved(error)
        refreshed = [session for session in (live_state.first_refresh, live_state.second_refresh)
                     if session is not None]
        live_stages.assert_new_session(completed, live_state.code, *refreshed)
        live_state.device = completed


class TestLive04_Logout:
    observations = (LOGOUT,)

    def test_04a_market_logout_revokes_the_device_grant_session(self, live_stages, live_state):
        require_state(live_state, "device")
        live_stages.logout()


class TestLive05_WebClient:
    observations = (WEB_CLIENT,)

    def test_05a_the_web_clients_request_verifies_under_the_clis_principal(
        self, live_stages, live_state, account_live: AccountLiveSettings,
    ):
        """The CLI's certificate's ``sub`` is the test account, which the topology
        states the web client acts for (the code-grant login's assertion); this
        stage shows the web client signs with the key the CLI holds."""
        require_state(live_state, "code")
        document = read_web_client_evidence(account_live.web_client_evidence)
        principal = live_stages.written_back_principal(live_state.code.profile)
        observed = verify_web_client_evidence(
            document, principal=principal, authority=account_live.web_client_authority,
        )
        log.info("[05a] web client request %s (%s) by %s answered %s by %s",
                 observed.request.request_id, observed.request.operation,
                 principal_text(observed.request.principal), observed.response.status,
                 principal_text(observed.response.principal))
