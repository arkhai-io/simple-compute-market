"""Account login in the VM lane — a buyer logs in through the account lane double.

The lane runs the account lane double at ``ACCOUNT.ISSUER`` under the lane CA, and
both VM registries pin its issuer key. The scenario programs a fresh account at
the double through its controls, then drives the buyer's own ``market`` CLI as a
subprocess, as a buyer on a machine with no browser does:

  00  the double signs in a fresh account; the registry's signed descriptor lists
      the double's issuer
  01  ``market login --device`` signs in by the device authorization grant: the
      CLI prints a user code, the scenario approves it through the double's
      control, as the buyer would on another device, and the CLI's polling
      receives its tokens
  02  the written-back key lands in an account-bound profile, ``account``, whose
      binding names the double's issuer and the programmed subject and holds a
      session, and whose key is the account's key
  03  with the account profile selected, a signed listing read through ``market``
      refreshes and caches the account certificate and warns of none it could not
      attach; with that cached certificate's signature then broken, the next read
      carries it to the registry, which refuses it with ``account_certificate_refused``,
      so the CLI's reads reach the registry with the cached certificate and the
      registry verifies it; with the cache removed, a read refreshes a valid
      certificate again and the registry answers it

The code grant's browser step is proven in process against the double
(``core/buyer``'s login tests); here no browser is involved.
"""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from lane_double_controls import AccountView, ControlClient
from market_identity import IdentityScheme, create_signer

from e2e_harness.settings import settings
from tests.e2e.roles.buyer_cli import BuyerCli, MarketRun, _toml_quote, create_profiled_buyer_cli
from tests.e2e.roles.helpers.domain_deal import require_state

pytestmark = [
    # Listed first, so the holds are taken before, and released after, every
    # other fixture of the module; the lane's cleanup follows them. Every VM-lane
    # module holds the lane's timers, so no cycle the scenario did not ask for
    # runs while it reads the stack.
    pytest.mark.usefixtures(
        "storefront_loops_held", "alice_loops_held",
        "fulfillment_convergence_held", "lease_watchdog_held",
        "event_delivery_held", "capacity_reservation_watchdog_held", "alice_provisioning_held",
        "ensure_storefront_resumed", "reap_buyer_settle_subprocess", "release_reserved_resources",
    ),
    pytest.mark.e2e_account_login,
]

#: What ``market login --device`` prints on standard error before the user code.
_DEVICE_PROMPT = "and enter the code "
#: How long the CLI may take to print its code, and then to finish once approved:
#: the double's polling interval is a few seconds.
_PROMPT_SECONDS = 30
_LOGIN_SECONDS = 60


@dataclass
class AccountLoginState:
    subject: str = ""
    account: AccountView | None = None
    issuer_listed: bool = False
    logged_in: bool = False
    profile: dict = field(default_factory=dict)
    certificate_cached: bool = False


def _account_setting(name: str) -> str:
    value = str(settings.get(f"ACCOUNT.{name}", "") or "")
    if not value:
        pytest.fail(f"ACCOUNT.{name} is not configured for this lane")
    return value


@pytest.fixture(scope="module")
def account_state() -> AccountLoginState:
    return AccountLoginState()


@pytest.fixture(scope="module")
def account_controls() -> Iterator[ControlClient]:
    controls = ControlClient(
        _account_setting("ISSUER"),
        token=_account_setting("CONTROL_TOKEN"),
        ca_bundle_path=_account_setting("CA_BUNDLE_PATH"),
    )
    yield controls
    controls.close()


@pytest.fixture(scope="module")
def account_buyer(buyer_cli_binary: Path, tmp_path_factory) -> BuyerCli:
    """A lane buyer whose configuration names the account double as its account
    service, beside its locally held profile."""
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


def _user_code(run: MarketRun) -> str:
    """The user code the running ``market login --device`` prints, read within a
    bound; the lines it printed are kept for a failure's message."""
    printed: list[str] = []
    found = threading.Event()

    def read() -> None:
        for line in run.popen.stderr:
            printed.append(line)
            if _DEVICE_PROMPT in line:
                found.set()
                return

    threading.Thread(target=read, daemon=True).start()
    if not found.wait(_PROMPT_SECONDS):
        run.terminate()
        pytest.fail("market login --device printed no user code; it printed:\n" + "".join(printed))
    return printed[-1].split(_DEVICE_PROMPT, 1)[1].strip()


def _shown_profile(buyer: BuyerCli, name: str) -> dict:
    shown = buyer.run(["profile", "show", name, "--json"])
    assert shown.returncode == 0, shown.stderr()
    return json.loads(shown.stdout())


class TestStage00_Account:
    def test_00a_the_double_signs_in_a_fresh_account(self, account_controls, account_state):
        subject = str(uuid.uuid4())
        account_state.account = account_controls.program_account(subject)
        account_state.subject = subject

    def test_00b_the_registry_lists_the_double_as_an_account_issuer(
        self, registry_client, account_state,
    ):
        descriptor = registry_client.get_registry_descriptor()
        assert _account_setting("ISSUER") in descriptor.account_issuers
        account_state.issuer_listed = True


class TestStage01_Login:
    def test_01a_market_login_by_the_device_grant(
        self, account_controls, account_buyer, account_state,
    ):
        require_state(account_state, "subject")
        secrets = account_buyer.home_dir / "secrets"
        secrets.mkdir(mode=0o700)
        key_file = (secrets / "account.key").absolute()
        login = account_buyer.run(
            ["login", "--device", "--credential-file", str(key_file)], background=True,
        )
        try:
            account_controls.approve_device(_user_code(login))
            assert login.wait(_LOGIN_SECONDS) == 0, login.stderr()
        finally:
            if not login.exited:
                login.terminate()
        account_state.logged_in = True


class TestStage02_Profile:
    def test_02a_the_account_profile_holds_the_account_s_key(self, account_buyer, account_state):
        require_state(account_state, "logged_in", "account")
        profile = _shown_profile(account_buyer, "account")
        assert profile["account"]["issuer"] == _account_setting("ISSUER")
        assert profile["account"]["subject"] == account_state.subject
        assert profile["account"]["session"]["provider"] == "secret_file.v1"
        assert profile["primary_principal"] == {
            "scheme": "ed25519", "identifier": account_state.account.key.x,
        }
        key_file = account_buyer.home_dir / "secrets" / "account.key"
        assert create_signer(IdentityScheme.ED25519, key_file.read_bytes()).identity.identifier == (
            account_state.account.key.x
        )
        account_state.profile = profile


class TestStage03_SignedRead:
    def test_03a_a_listing_read_carries_the_account_certificate(
        self, account_buyer, account_state,
    ):
        require_state(account_state, "profile", "issuer_listed")
        selected = account_buyer.run(["profile", "select", "account"])
        assert selected.returncode == 0, selected.stderr()
        read = account_buyer.run(["listing", "list", "--limit", "5"])
        assert read.returncode == 0, read.stderr()
        assert "sending without the account certificate" not in read.stderr()
        # The CLI caches a certificate only when it refreshes one to attach.
        cached = _cached_certificate(account_buyer, account_state)
        assert cached.is_file()
        account_state.certificate_cached = True

    def test_03b_the_registry_verifies_the_certificate_the_read_carries(
        self, account_buyer, account_state,
    ):
        require_state(account_state, "certificate_cached")
        cached = _cached_certificate(account_buyer, account_state)
        header, payload, signature = cached.read_text().split(".")
        # The same claims, so the CLI sends it unrefreshed, under a signature that
        # cannot verify; written in place, the file keeps its owner-only mode.
        cached.write_text(f"{header}.{payload}.{'A' * len(signature)}")
        refused = account_buyer.run(["listing", "list", "--limit", "5"])
        # A read fanned in over the configured registries reports a registry's
        # refusal and goes on, so the refusal is read from what the CLI printed.
        assert refused.returncode == 0, refused.stderr()
        assert "HTTP 401" in refused.stderr(), refused.stderr()
        assert "account_certificate_refused" in refused.stderr(), refused.stderr()
        assert "No open listings found." in refused.stdout()

        cached.unlink()
        read = account_buyer.run(["listing", "list", "--limit", "5"])
        assert read.returncode == 0, read.stderr()
        assert "account_certificate_refused" not in read.stderr()
        assert "sending without the account certificate" not in read.stderr()
        assert cached.is_file()
        assert cached.read_text().split(".")[2] != "A" * len(signature)


def _cached_certificate(buyer: BuyerCli, state: AccountLoginState) -> Path:
    return buyer.state_dir / "arkhai" / "buyer" / "certificates" / (
        f"{state.profile['profile_id']}.jwt"
    )
