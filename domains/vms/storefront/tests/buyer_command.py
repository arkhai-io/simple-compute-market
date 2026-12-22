"""The production VM buyer command, driven against the served storefront.

A test serves the composed storefront on loopback (``tests.loopback.served``),
publishes its listing, and runs the buyer's ``market`` commands through Typer's
runner against it. The buyer CLI's collaborators are replaced at the names it
resolves them through, some of them imported names and one inside core, as the
VM buyer CLI's tests do until its command modules own factory seams
(``docs/development/ROADMAP.md`` records that gap):

* its identity (``common.resolve_fresh_buyer_identity`` and
  ``resolve_recovery_buyer_identity``), resolving to the world's buyer signer;
* registry configuration and discovery (``common.resolve_indexer_urls``,
  ``resolve_indexer_urls_for_schema``, ``resolve_registry_authorities`` and
  ``resolve_registry_api_keys``; ``buy_cli.query_registry_for_matches_multi``),
  serving the listing the storefront published, with its storefront URL the
  served one;
* the registry read behind the publisher-trust refresh (``fetch_listing_dict``
  in ``core_buyer.orchestrator`` and ``core_buyer.orchestration``), serving
  the same listing;
* the payments service behind the buyer's approval (``payment_buyer`` in
  ``arkhai_payments`` and ``settlement_stages``), the world's payments engine
  through the approval's ``client_for_owner``.

The buyer's configuration is a real ``buyer.toml`` under a temporary
``XDG_CONFIG_HOME``, read by the real loader whenever a command runs, so a test
rewrites it between commands to stand for an operator changing it. Its run logs
and evidence live under the test's directory.

Every account, key and address here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path

from arkhai_vms_buyer import arkhai_payments, buy_cli, common, settlement_stages
from arkhai_vms_buyer.run_log import read_run
from core_buyer import orchestration, orchestrator
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.profile_service import PROFILE_STORE_ENV
from core_buyer.registry_config import RegistryAuthority
from market_arkhai_payments import ArkhaiPaymentsConfig, PaymentApproval
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_arkhai_payments.models import AccountId
from market_config.config_loader import load_user_config
from market_deal_lifecycle_buyer import WaitClock
from market_identity import TrustedIdentitySet

from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.publication_app import REGISTRY_SIGNER
from tests.recurring_world import BUYER_SIGNER, DISPUTE_ENTRY, MECHANISM, PAYMENTS_SERVICE

#: The buyer's payer account.
PAYER = "11111111-1111-4111-8111-111111111111"
#: A placeholder key, never a credential.
SSH_KEY = "ssh-ed25519 AAAAPLACEHOLDER"
#: The registry the buyer discovers through, on a reserved domain; nothing calls it.
REGISTRY_URL = "https://registry.invalid"
REGISTRY_AUTHORITY = "registry-a"
#: The payments service the buyer's configuration names. Nothing calls it: the
#: approval reaches the world's engine through its ``client_for_owner``.
PAYMENTS_URL = "http://127.0.0.1:9"
IDENTITY = ResolvedBuyerIdentity(
    profile_id=uuid.UUID("44444444-4444-4444-8444-444444444444"),
    principal=BUYER_SIGNER.identity,
    signer=BUYER_SIGNER,
    source="fresh",
)


class WallClockPayments(FakePaymentsClient):
    """Approves at the engine's clock, set to the wall clock, as the payments service does.

    The kit fake's own approval signs at a fixed instant, which lies past a
    mandate accepted now and expiring after its five-minute approval window.
    """

    def approve(self, mandate, *, agreement=None):
        self.calls.append(("approve", agreement is not None))
        self.observed_at = int(time.time())
        self.engine.fund(PAYER, "USD/6", 10**12)
        self.receipt = self.engine.approve(mandate, account=PAYER)
        return self.receipt


def write_buyer_config(
    tmp_path: Path, *, service_url: str = PAYMENTS_URL, attach_agreement: bool = False,
) -> Path:
    """Write the buyer's ``buyer.toml``: its payments mechanism, payer and dispute authority.

    Returns the configuration directory ``XDG_CONFIG_HOME`` names.
    """
    service = PAYMENTS_SERVICE.identity.model_dump(mode="json")
    dispute = DISPUTE_ENTRY.model_dump(mode="json")
    directory = tmp_path / "buyer-config" / "arkhai"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "buyer.toml").write_text(
        "[Settlement]\n"
        "schema_version = 1\n"
        f'priority = ["{MECHANISM}"]\n'
        "[Settlement.arkhai_payments]\n"
        "enabled = true\n"
        f'service_url = "{service_url}"\n'
        f'service_identity = {{scheme = "{service["scheme"]}", identifier = "{service["identifier"]}"}}\n'
        "fee_bps = 250\n"
        f"attach_agreement = {str(attach_agreement).lower()}\n"
        "development_auth = true\n"
        "[vms]\n"
        f'payer_account = "{PAYER}"\n'
        "[[Dispute]]\n"
        f'interface = "{dispute["interface"]}"\n'
        f'origin = "{dispute["origin"]}"\n'
        f'account = "{dispute["account"]}"\n'
        f'record_key = "{dispute["record_key"]}"\n'
        "params = {}\n"
        "[Dispute.advertisement]\n"
        f'mechanisms = ["{MECHANISM}"]\n'
        "minimum_dispute_window_seconds = 60\n",
        encoding="utf-8",
    )
    return directory.parent


def install_buyer(
    tmp_path, monkeypatch, listing: dict, payments: FakePaymentsClient,
    *, approval_type: type[PaymentApproval] = PaymentApproval,
) -> None:
    """Replace the buyer CLI's identity, registry and payments service, as the module says."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    # The buyer keeps its evidence beside its profile store; here, the test's.
    monkeypatch.setenv(PROFILE_STORE_ENV, str(tmp_path / "buyer" / "profiles.json"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(write_buyer_config(tmp_path)))
    monkeypatch.setattr(common, "resolve_fresh_buyer_identity", lambda: IDENTITY)
    monkeypatch.setattr(common, "resolve_recovery_buyer_identity", lambda _run_id: IDENTITY)
    registry = RegistryAuthority(
        authority=REGISTRY_AUTHORITY,
        principals=TrustedIdentitySet(identities=(REGISTRY_SIGNER.identity,)),
    )
    monkeypatch.setattr(common, "resolve_indexer_urls", lambda **_kw: [REGISTRY_URL])
    monkeypatch.setattr(common, "resolve_indexer_urls_for_schema", lambda *_a, **_kw: [REGISTRY_URL])
    monkeypatch.setattr(common, "resolve_registry_authorities", lambda urls: {url: registry for url in urls})
    monkeypatch.setattr(common, "resolve_registry_api_keys", lambda: {})
    monkeypatch.setattr(buy_cli, "query_registry_for_matches_multi", lambda *_a, **_kw: [dict(listing)])
    for module in (orchestrator, orchestration):
        monkeypatch.setattr(module, "fetch_listing_dict", lambda *_a, **_kw: dict(listing))

    def payment_buyer(policy) -> PaymentApproval:
        preference = getattr(policy, "option_preference", None)
        return approval_type(
            ArkhaiPaymentsConfig.model_validate(policy.config.mechanism_config("arkhai_payments")),
            AccountId.model_validate(load_user_config()["vms"]["payer_account"]).root,
            client_for_owner=payments, terms_policy=preference,
        )

    for module in (arkhai_payments, settlement_stages):
        monkeypatch.setattr(module, "payment_buyer", payment_buyer)


def registry_listing(world, listing_id: str, storefront_url: str) -> dict:
    """The listing as the registry serves it: the body the storefront published,
    offering only its on-demand option, with its publisher and source registry."""
    published = world.app.registries.to("publish", listing_id)[0][1]
    return {
        **published,
        "listing_id": listing_id,
        "storefront_url": storefront_url,
        "publisher_id": "publisher-1",
        "source_registry_url": REGISTRY_URL,
        "source_registry_authority": REGISTRY_AUTHORITY,
        "publisher_principals": TrustedIdentitySet(
            identities=(TEST_MARKETPLACE_SIGNER.identity,)
        ).model_dump(mode="json"),
        "settlement_options": [on_demand(published)],
    }


def on_demand(listing: dict) -> dict:
    return next(
        option for option in listing["settlement_options"]
        if "period" in option["settlement"]
        and "payee" not in option["lifecycle"]["early_termination"]["entitlements"]
    )


class FakeWaitClock:
    """The buy command's wait clock in fake time.

    Each sleep advances ``monotonic`` by its seconds and returns at once, after
    awaiting ``on_sleep``. The command awaits its sleeps on event loops of its
    own, in its own threads, so ``on_sleep`` reaches the test's loop through
    ``on_test_loop``.
    """

    def __init__(self, on_sleep=None):
        self.now = 1000.0
        self.slept: list[float] = []
        self.on_sleep = on_sleep

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds
        if self.on_sleep is not None:
            await self.on_sleep()

    def wait_clock(self) -> WaitClock:
        return WaitClock(monotonic=lambda: self.now, sleep=self.sleep)


async def on_test_loop(loop: asyncio.AbstractEventLoop, coroutine) -> None:
    """Run ``coroutine`` on the test's ``loop`` from another loop, and wait for it."""
    await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coroutine, loop))


def buy_arguments(*, timeout: int, interval: int, watchdog: bool = False) -> list[str]:
    """``market buy`` of the on-demand option for an hour, at the seller's ask."""
    arguments = [
        "buy", "--yes", "--ssh-public-key", SSH_KEY, "--duration-seconds", "3600",
        # The option's hourly 2.5, in base units: the seller's ask, which the
        # buyer prices per fifteen-minute period.
        "--initial-price", "2500000", "--max-price", "2500000",
        "--registry-urls", REGISTRY_URL,
        "--settlement-timeout", str(timeout), "--poll-interval", str(interval),
    ]
    if watchdog:
        arguments += ["--watchdog", "--watchdog-interval", "1", "--watchdog-threshold", "2"]
    return arguments


def events(run_id: str) -> list[dict]:
    return list(read_run(run_id, signer=BUYER_SIGNER))
