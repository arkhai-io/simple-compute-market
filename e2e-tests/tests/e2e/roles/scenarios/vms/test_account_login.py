"""Account login through the real buyer CLI in the VM lane.

The lane programs a fresh account in its private double and checks its registry's
issuer declaration; those two stages are the lane's alone. The shared stages then
prove the code grant, two rotations, and, past the grace and the clock bound, the
code-grant session's superseded token refused and its reuse revoking the session,
so the session's current token is refused too. A separate device grant uses the
lane's approval control, a stage of the lane's alone, then verifies the same
profile and key. The lane's own signed listing reads and broken-certificate
refusal test registry admission before logout proves revocation of the
device-grant session.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from lane_double_controls import AccountView, ControlClient
from market_identity import AccountIssuer, IdentityScheme

from core_buyer.account_login import AccountSettings
from e2e_harness.settings import settings
from tests.e2e.roles.buyer_cli import BuyerCli, MarketRun, _toml_quote, create_profiled_buyer_cli
from tests.e2e.roles.helpers.account_login_stages import (
    AccountLoginStages,
    ObservedSession,
    whole_seconds,
)
from tests.e2e.roles.helpers.domain_deal import require_state
from tests.e2e.roles.helpers.lane_time import LaneTime

pytestmark = [
    # These holds are taken before the module reads the stack and are released
    # after its last fixture. No background timer the scenario did not ask for
    # runs while it operates on the lane.
    pytest.mark.usefixtures(
        "storefront_loops_held", "alice_loops_held",
        "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held", "capacity_reservation_watchdog_held", "alice_provisioning_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources",
    ),
    pytest.mark.e2e_account_login,
]


@dataclass
class AccountLoginState:
    account: AccountView | None = None
    issuer_listed: bool = False
    code: ObservedSession | None = None
    first_refresh: ObservedSession | None = None
    second_refresh: ObservedSession | None = None
    reuse_refused: bool = False
    device_run: MarketRun | None = None
    device_code: str = field(default="", repr=False)
    device_approved: bool = False
    device: ObservedSession | None = None
    registry_accepted: bool = False
    registry_refused_bad_signature: bool = False


def _account_setting(name: str) -> str:
    value = str(settings.get(f"ACCOUNT.{name}", "") or "")
    if not value:
        pytest.fail(f"ACCOUNT.{name} is not configured for this lane")
    return value


def _account_seconds(name: str) -> int:
    try:
        return whole_seconds(f"ACCOUNT.{name}", settings.get(f"ACCOUNT.{name}"))
    except ValueError as error:
        pytest.fail(str(error))


@pytest.fixture(scope="module")
def account_state() -> Iterator[AccountLoginState]:
    state = AccountLoginState()
    try:
        yield state
    finally:
        if state.device_run is not None and not state.device_run.exited:
            state.device_run.terminate()


@pytest.fixture(scope="module")
def account_controls() -> Iterator[ControlClient]:
    with ControlClient(
        _account_setting("ISSUER"),
        token=_account_setting("CONTROL_TOKEN"),
        ca_bundle_path=_account_setting("CA_BUNDLE_PATH"),
    ) as controls:
        yield controls


@pytest.fixture(scope="module")
def account_buyer(buyer_cli_binary: Path, tmp_path_factory) -> BuyerCli:
    """A lane buyer with an isolated home and the account double as its issuer."""
    credential = str(getattr(settings.BUYER, "MARKETPLACE_CREDENTIAL", None) or "")
    if not credential:
        pytest.fail("BUYER.MARKETPLACE_CREDENTIAL is not configured for this lane")
    registry_url = str(settings.REGISTRY.API_URL).rstrip("/")
    return create_profiled_buyer_cli(
        binary=buyer_cli_binary,
        base=tmp_path_factory.mktemp("account_login_buyer"),
        domain_identity="vms.compute",
        marketplace_scheme=IdentityScheme(
            str(settings.BUYER.get("marketplace_scheme", "eip191") or "eip191")
        ),
        marketplace_credential=credential,
        registries=(registry_url,),
        registry_authorities={
            registry_url: {
                "authority": str(settings.REGISTRY.get("authority_id", "") or ""),
                "identities": [{
                    "scheme": str(settings.REGISTRY.get("authority_scheme", "eip191") or "eip191"),
                    "identifier": str(settings.REGISTRY.get("identifier", "") or ""),
                }],
            }
        },
        toml_sections=(
            "[Account]",
            f"issuer = {_toml_quote(_account_setting('ISSUER'))}",
            f"client_id = {_toml_quote(_account_setting('CLIENT_ID'))}",
            f"ca_bundle_path = {_toml_quote(_account_setting('CA_BUNDLE_PATH'))}",
            "",
        ),
        credential_variable="ARKHAI_E2E_BUYER_MARKETPLACE_CREDENTIAL",
    )


@pytest.fixture(scope="module")
def account_stages(account_buyer: BuyerCli, account_state: AccountLoginState,
                   lane_time: LaneTime | None) -> AccountLoginStages:
    require_state(account_state, "account")
    assert account_state.account is not None
    assert lane_time is not None, "the VM account-login lane needs its injected time"
    issuer = AccountIssuer.model_validate(settings.get("ACCOUNT.ISSUER_ENTRY"))
    return AccountLoginStages(
        account_buyer,
        AccountSettings(
            issuer=_account_setting("ISSUER"), client_id=_account_setting("CLIENT_ID"),
            ca_bundle_path=Path(_account_setting("CA_BUNDLE_PATH")),
        ),
        issuer=issuer, subject=account_state.account.subject,
        grace_seconds=_account_seconds("REFRESH_REUSE_GRACE_SECONDS"),
        clock_bound_seconds=_account_seconds("CLOCK_BOUND_SECONDS"), clock=lane_time,
    )


class TestStage00_Account:
    def test_00a_the_double_signs_in_a_fresh_account(self, account_controls, account_state):
        account_state.account = account_controls.program_account(str(uuid.uuid4()))

    def test_00b_the_registry_lists_the_double_as_an_account_issuer(self, registry_client, account_state):
        descriptor = registry_client.get_registry_descriptor()
        assert _account_setting("ISSUER") in descriptor.account_issuers
        account_state.issuer_listed = True


class TestStage01_CodeGrant:
    def test_01a_market_logs_in_through_the_browser(self, account_stages, account_state):
        completed = account_stages.code_login()
        assert completed.profile.primary_principal.identifier == account_state.account.key.x
        account_state.code = completed


class TestStage02_Rotation:
    def test_02a_refresh_rotates_the_session_token(self, account_stages, account_state):
        require_state(account_state, "code")
        account_state.first_refresh = account_stages.rotate(account_state.code)

    def test_02b_the_stored_replacement_can_refresh_again(self, account_stages, account_state):
        require_state(account_state, "first_refresh")
        account_state.second_refresh = account_stages.rotate(account_state.first_refresh)

    def test_02c_reuse_past_the_grace_is_refused_and_revokes_the_session(
        self, account_stages, account_state,
    ):
        require_state(account_state, "code", "first_refresh", "second_refresh")
        account_stages.prove_reuse_refused(account_state.code, account_state.first_refresh)
        account_state.reuse_refused = True


class TestStage03_DeviceGrant:
    def test_03a_market_requests_a_device_code(self, account_stages, account_state):
        require_state(account_state, "reuse_refused", "second_refresh")
        account_state.device_run, account_state.device_code = account_stages.start_device_login(
            account_state.second_refresh,
        )

    def test_03b_the_lane_approves_the_device_code(self, account_controls, account_state):
        require_state(account_state, "device_run", "device_code")
        account_controls.approve_device(account_state.device_code)
        account_state.device_approved = True

    def test_03c_the_device_grant_preserves_the_profile_and_key(self, account_stages, account_state):
        require_state(account_state, "device_run", "device_approved", "code", "second_refresh")
        completed = account_stages.finish_device_login(account_state.device_run)
        assert completed.profile == account_state.code.profile
        if completed.refresh_token == account_state.second_refresh.refresh_token:
            raise AssertionError("the device grant did not open a new session")
        account_state.device = completed


class TestStage04_Registry:
    def test_04a_a_signed_listing_read_carries_the_account_certificate(
        self, account_buyer, account_stages, account_state,
    ):
        require_state(account_state, "device", "issuer_listed")
        selected = account_buyer.run(["profile", "select", "account"])
        assert selected.returncode == 0, selected.stderr()
        read = account_buyer.run(["listing", "list", "--limit", "5"])
        assert read.returncode == 0, read.stderr()
        assert "[registry]" not in read.stderr(), read.stderr()
        assert "sending without the account certificate" not in read.stderr()
        cache = account_stages.cache(account_state.device.profile)
        if cache.load() != account_state.device.certificate:
            raise AssertionError("the read did not reuse the device-grant certificate")
        account_state.registry_accepted = True

    def test_04b_the_registry_refuses_the_certificate_with_a_broken_signature(
        self, account_buyer, account_stages, account_state,
    ):
        require_state(account_state, "device", "registry_accepted")
        cache = account_stages.cache(account_state.device.profile)
        certificate = cache.load()
        if certificate is None:
            raise AssertionError("the buyer has no cached account certificate")
        header, payload, signature = certificate.split(".")
        cache.store(f"{header}.{payload}.{'A' * len(signature)}")
        refused = account_buyer.run(["listing", "list", "--limit", "5"])
        # A read fanned in over registries reports a registry's refusal and goes on.
        assert refused.returncode == 0, refused.stderr()
        assert "HTTP 401" in refused.stderr(), refused.stderr()
        assert "account_certificate_refused" in refused.stderr()
        assert "No open listings found." in refused.stdout()

        cache.path.unlink()
        read = account_buyer.run(["listing", "list", "--limit", "5"])
        assert read.returncode == 0, read.stderr()
        assert "[registry]" not in read.stderr(), read.stderr()
        assert "sending without the account certificate" not in read.stderr()
        restored = cache.load()
        if restored is None or restored.split(".")[2] == "A" * len(signature):
            raise AssertionError("the retry did not restore a valid cached certificate")
        account_state.registry_refused_bad_signature = True


class TestStage05_Logout:
    def test_05a_market_logout_revokes_the_device_grant_session(self, account_stages, account_state):
        require_state(account_state, "device", "registry_refused_bad_signature")
        account_stages.logout()
