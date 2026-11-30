"""Introduction custody on the bare-metal storefront, composed from its configuration files.

Application integration: the server's app over the runtime its composition
root builds from the storefront's configuration files, as ``serve`` does, with
custody opened from ``[introduction_custody] keyset`` in the Secret overlay
while a contact-exchange section is configured. A storefront refuses to start
with no keyset, with a malformed one, and with one lacking a key a stored
contact names; one configuring no contact exchange needs none. A started
storefront has run custody's startup sweep before it serves, so an
introduction that fell due while it was down reads deleted from the first
request; and it registers the retention sweep and the re-encryption worker with
its loop controller, which an operator holds, previews and steps through the
administrator lifecycle routes.

The external boundaries are replaced where the composition root takes them:
the site authority answers through its production client over an in-memory
transport, and the chains refuse. A started storefront's timers start held, as
a scenario holds a deployed storefront's, so every cycle here is a step. Each
restart is a new app over the same configuration directory and database.
Every principal, key and address is a development fixture, never used on a
public network.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import traceback
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from market_alkahest.dev_chain import anvil_address_book_path
from market_contact_exchange import MECHANISM as CONTACT_MECHANISM
from market_contact_exchange import (
    IntroductionPayloadsDeleted,
    IntroductionReveal,
    SyncIntroductionBuyerClient,
)
from market_contact_exchange_storefront import (
    KeysetConfigurationError,
    MissingKeysError,
)
from market_core.schemas import derive_settlement_option_id
from market_identity import Eip191Signer, TrustedIdentitySet
from market_settlement_runtime import derive_obligation_ref
from storefront_client import StorefrontClient, SyncStorefrontClient

from arkhai_bare_metal.fixtures.listing import LISTING_HARDWARE
from arkhai_bare_metal_storefront.config import IDENTITY_CREDENTIAL_ENV
from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from arkhai_bare_metal_storefront.runtime import build_runtime_from_configuration
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from arkhai_bare_metal_storefront.sqlite_client import SQLiteClient
from custody_keysets import HARNESS_KEYSET, Rotation, keyset_text
from held_loops import held_loop_controller
from loopback import serving
from settlement_compositions import ALKAHEST_SECTION
from signed_sites import SignedSite, SignedSites
from storefront_configuration import (
    ADMIN,
    CONTACT_SECTION,
    SELLER,
    SELLER_CREDENTIAL,
    SITE,
    SITE_ID,
    publishable_configuration,
    write_configuration,
)

pytestmark = pytest.mark.asyncio

BUYER = Eip191Signer(bytes.fromhex("22" * 32))
_BUYER_CONTACT = {"email": "buyer@example.invalid"}
_WINDOW_SECONDS = 30 * 86_400
_SETTING = "[introduction_custody] keyset"
_RETENTION_LOGGER = "market_contact_exchange_storefront.custody_loops"
#: Text that is not a keyset; a refusal must never repeat it.
_MALFORMED = '{"primaryKeyId": 7, "key": "not-key-material-0f3c"}'
# Anvil's first published development account: a key and the address it signs
# as. Never use it on a public network.
_WALLET_ADDRESS = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
_WALLET_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
_LISTING_ID = "intro-listing"
_PUBLISHERS = TrustedIdentitySet(identities=(SELLER.identity,))


def _document(tmp_path: Path) -> dict[str, Any]:
    """The publishable configuration, contact exchange retaining for 30 days."""
    document = publishable_configuration(tmp_path / "storefront.db")
    document["Settlement"]["contact"] = {**CONTACT_SECTION, "retention_seconds": _WINDOW_SECONDS}
    return document


def _alkahest_document(tmp_path: Path) -> dict[str, Any]:
    """A configuration settling by Alkahest alone: no contact-exchange section."""
    document = publishable_configuration(tmp_path / "storefront.db")
    document["Settlement"] = {
        "schema_version": 1,
        "priority": ["alkahest.v1"],
        "alkahest": {
            **ALKAHEST_SECTION,
            "address_books": {"anvil": str(anvil_address_book_path())},
        },
    }
    document["Wallet"] = {"address": _WALLET_ADDRESS}
    document["Chains"] = {"anvil": {"rpc_url": "http://anvil.test:8545", "chain_id": 31337}}
    return document


def _refuse(*_args: Any) -> Any:
    raise ConnectionRefusedError("connection refused")


def _configure(
    monkeypatch,
    tmp_path: Path,
    *,
    keyset: str | None,
    document: dict[str, Any] | None = None,
    secrets: str | None = None,
) -> None:
    """Write the configuration files, migrate the database they name, and
    supply the credential, as an operator does before ``serve``."""
    document = _document(tmp_path) if document is None else document
    write_configuration(monkeypatch, tmp_path, document, secrets=secrets, custody_keyset=keyset)
    migrate_storefront_database(document["db_path"])
    monkeypatch.setenv(IDENTITY_CREDENTIAL_ENV, SELLER_CREDENTIAL)


def _app(
    monkeypatch,
    tmp_path: Path,
    *,
    keyset: str | None = HARNESS_KEYSET,
    document: dict[str, Any] | None = None,
    secrets: str | None = None,
) -> Any:
    """The server's app over the runtime composed from the configuration files,
    only the site's transport and the chains replaced, its timers held."""
    _configure(monkeypatch, tmp_path, keyset=keyset, document=document, secrets=secrets)
    sites = SignedSites({"site-a.test": SignedSite(SITE)})
    domain = get_market_domain_contract()

    def runtime_factory():
        return replace(
            build_runtime_from_configuration(
                domain=domain,
                site_clients=sites.factories(),
                build_chain_client=lambda _policy: _refuse,
                chain_json_rpc=_refuse,
            ),
            loop_controller_factory=held_loop_controller,
        )

    return build_bare_metal_storefront_app(
        registry=build_bare_metal_storefront_registry(domain=domain),
        runtime_factory=runtime_factory,
    )


async def _refusal(monkeypatch, tmp_path: Path, *, keyset: str | None) -> BaseException:
    """What the server's own app raises starting from the configuration files:
    the app the ``serve`` command runs, composing its runtime itself."""
    _configure(monkeypatch, tmp_path, keyset=keyset)
    domain = get_market_domain_contract()
    app = build_bare_metal_storefront_app(
        registry=build_bare_metal_storefront_registry(domain=domain)
    )
    with pytest.raises(BaseException) as refused:
        async with app.router.lifespan_context(app):
            pass
    return refused.value


def _reported(error: BaseException) -> str:
    """The refusal as a process reports it: its message and traceback."""
    return "".join(traceback.format_exception(error))


def _contact_option() -> dict[str, Any]:
    """The listing's one introduction option under the configured profile."""
    profile = CONTACT_SECTION["profiles"]["default"]
    settlement = {
        "schema": CONTACT_MECHANISM,
        "profile": "default",
        "channel": profile["channel"],
        "terms": profile["terms"],
        "claimant_principal": SELLER.identity.model_dump(mode="json"),
    }
    return {
        "option_id": derive_settlement_option_id(settlement=settlement),
        "settlement": settlement,
    }


async def _insert_contact_listing(db_path: Path) -> dict[str, Any]:
    """An open listing offered by introduction, from the site's one resource.

    Service-internal precondition state: publication would write the same row
    after a registry accepted it, and no registry is served here.
    """
    option = _contact_option()
    await SQLiteClient(str(db_path), domain=get_market_domain_contract()).upsert_bare_metal_listing(
        listing_id=_LISTING_ID,
        status="open",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
        seller_principal=SELLER.identity,
        storefront_url="http://seller:8000",
        site_id=SITE_ID,
        pool_id="pool-a",
        physical_resource_id="resource-1",
        listing={
            "capacity_backing": "backed",
            **LISTING_HARDWARE,
            "kind": "bare_metal.v2",
            "host_id": "machine-1",
            "physical_host_id": "physical-host-1",
            "access_methods": ["ssh"],
        },
        accepted_escrows=[],
        settlement_options=[option],
    )
    return option


def _introductions(base_url: str) -> SyncIntroductionBuyerClient:
    """The buyer's introduction client, over the sync storefront client the
    buyer's commands sign with, pointed at ``base_url``."""
    return SyncIntroductionBuyerClient(
        SyncStorefrontClient(
            base_url, signer=BUYER, caller_role="buyer", expected_publishers=_PUBLISHERS
        )
    )


async def _accept_and_reveal(
    base_url: str, option: dict[str, Any]
) -> tuple[str, IntroductionReveal]:
    """Negotiate the introduction option to acceptance and reveal, through the
    buyer's typed clients; the obligation reference and the reveal."""
    async with StorefrontClient(
        base_url, signer=BUYER, caller_role="buyer", expected_publishers=_PUBLISHERS
    ) as buyer:
        accepted = await buyer.negotiate_new(
            listing_id=_LISTING_ID,
            initial_amount=None,
            provision_terms={
                "kind": "bare_metal.v2",
                "version": 1,
                "payload": {"duration_seconds": 3600, "access_method": "none"},
            },
            proposal_fields={},
            settlement_selection={
                "option_id": option["option_id"],
                "settlement": {"schema": CONTACT_MECHANISM},
                "expiration_unix": 1_900_000_000,
            },
            selection_only=True,
            buyer_agent_url="https://buyer.invalid",
        )
    assert accepted["action"] == "accept", accepted
    negotiation_id = accepted["negotiation_id"]
    obligation_ref = derive_obligation_ref(
        negotiation_id, 0, accepted["settlement_plan"]["obligations"][0]
    )
    revealed = _introductions(base_url).start_introduction(
        obligation_ref, negotiation_id=negotiation_id, contact_payload=_BUYER_CONTACT
    )
    return obligation_ref, revealed


async def _revealed(monkeypatch, tmp_path: Path, *, keyset: str = HARNESS_KEYSET) -> str:
    """One introduction revealed on a storefront started under ``keyset``,
    which then stops; its obligation reference."""
    app = _app(monkeypatch, tmp_path, keyset=keyset)
    option = await _insert_contact_listing(tmp_path / "storefront.db")
    with serving(app) as base_url:
        obligation_ref, revealed = await _accept_and_reveal(base_url, option)
    assert revealed.counterparty_contact == CONTACT_SECTION["contact_payload"]
    return obligation_ref


def _admin(base_url: str) -> StorefrontClient:
    """The administrator's storefront client, pointed at ``base_url``."""
    return StorefrontClient(
        base_url, signer=ADMIN, caller_role="admin", expected_publishers=_PUBLISHERS
    )


def _backdate_reveal(db_path: Path, obligation_ref: str, *, days: int) -> None:
    """Make one revealed introduction ``days`` old.

    Service-internal precondition state no API can express: the reveal time is
    the storefront's clock when custody stores it, and custody's triggers refuse
    any change to it. The fixture steps around them the way a database owner
    repairing data would, and restores them before the storefront reads again.
    """
    conn = sqlite3.connect(db_path)
    try:
        triggers = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' "
            "AND tbl_name='custody_introductions'"
        ).fetchall()
        for name, _ in triggers:
            conn.execute(f"DROP TRIGGER {name}")
        conn.execute(
            "UPDATE custody_introductions SET revealed_at=? WHERE introduction_id=?",
            (
                (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                obligation_ref,
            ),
        )
        for _, sql in triggers:
            conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


def _holdings(answer: dict[str, Any]) -> dict[int, int]:
    return {key["key_id"]: key["introduction_contacts"] for key in answer["keys"]}


# -- startup refusals ---------------------------------------------------------


async def test_a_storefront_configuring_contact_exchange_refuses_to_start_without_a_keyset(
    monkeypatch, tmp_path
):
    """Spec scenario "A storefront starts without a keyset"."""
    refused = await _refusal(monkeypatch, tmp_path, keyset=None)

    assert isinstance(refused, KeysetConfigurationError), _reported(refused)
    assert _SETTING in str(refused)


async def test_a_malformed_keyset_refuses_the_start_naming_the_setting_and_not_its_text(
    monkeypatch, tmp_path
):
    refused = await _refusal(monkeypatch, tmp_path, keyset=_MALFORMED)

    assert isinstance(refused, KeysetConfigurationError), _reported(refused)
    assert _SETTING in str(refused)
    assert "not-key-material-0f3c" not in _reported(refused)


async def test_a_keyset_lacking_a_stored_contacts_key_refuses_the_start_naming_the_key(
    monkeypatch, tmp_path
):
    """Spec scenario "A host starts with a key missing": the contacts were
    stored under one keyset, and the storefront starts again over the same
    database with an unrelated one."""
    rotation = Rotation()
    await _revealed(monkeypatch, tmp_path, keyset=rotation.before)

    unrelated = keyset_text()
    refused = await _refusal(monkeypatch, tmp_path, keyset=unrelated)

    assert isinstance(refused, MissingKeysError), _reported(refused)
    assert refused.key_ids == frozenset({rotation.old_key})
    assert str(rotation.old_key) in str(refused)
    assert unrelated not in _reported(refused)


async def test_a_storefront_configuring_no_contact_exchange_starts_without_a_keyset(
    monkeypatch, tmp_path
):
    app = _app(
        monkeypatch,
        tmp_path,
        keyset=None,
        document=_alkahest_document(tmp_path),
        secrets=f'[Wallet]\nprivate_key = "{_WALLET_KEY}"\n',
    )
    async with app.router.lifespan_context(app):
        custody = app.state.storefront_container.introduction_custody
        async with StorefrontClient(
            "http://seller",
            signer=ADMIN,
            caller_role="admin",
            expected_publishers=_PUBLISHERS,
            transport=httpx.ASGITransport(app=app),
        ) as admin:
            health = await admin.get_health()
            loops = (await admin.admin_pause_lifecycle_loops())["loops"]
            status = await admin.get_system_status()

    assert custody is None
    assert status.extra["introduction_custody"] is None
    assert "introduction_retention" not in health.disclosures
    assert "alkahest_chain_probe" in loops
    assert "introduction_retention" not in loops
    assert "introduction_rekey" not in loops


# -- the startup sweep --------------------------------------------------------


async def test_startup_deletes_an_overdue_introduction_before_serving_it(
    monkeypatch, tmp_path, caplog
):
    """Spec scenarios "A host restarts after downtime" and "The window is
    shortened after a reveal": an introduction a day past the window when the
    storefront starts is deleted by the startup sweep, so the first read after
    startup answers the deleted outcome; the sweep's timer is held and was
    never stepped."""
    obligation_ref = await _revealed(monkeypatch, tmp_path)
    _backdate_reveal(tmp_path / "storefront.db", obligation_ref, days=31)

    caplog.set_level(logging.INFO, logger=_RETENTION_LOGGER)
    with serving(_app(monkeypatch, tmp_path)) as base_url:
        with pytest.raises(IntroductionPayloadsDeleted):
            _introductions(base_url).read_introduction(obligation_ref)

    (drained,) = [
        record.getMessage()
        for record in caplog.records
        if record.name == _RETENTION_LOGGER and "drained" in record.getMessage()
    ]
    assert "deleted payloads of 1 introduction(s)" in drained
    overdue = int(re.search(r"oldest_overdue_seconds=(\d+)", drained).group(1))
    # A day past the window, measured when the storefront started.
    assert 86_400 <= overdue < 86_400 + 3_600


async def test_startup_with_nothing_overdue_deletes_nothing(monkeypatch, tmp_path, caplog):
    obligation_ref = await _revealed(monkeypatch, tmp_path)

    caplog.set_level(logging.INFO, logger=_RETENTION_LOGGER)
    with serving(_app(monkeypatch, tmp_path)) as base_url:
        read = _introductions(base_url).read_introduction(obligation_ref)

    assert read.counterparty_contact == CONTACT_SECTION["contact_payload"]
    assert any(
        "deleted payloads of 0 introduction(s); oldest_overdue_seconds=None" in record.getMessage()
        for record in caplog.records
        if record.name == _RETENTION_LOGGER
    )


# -- the loops through the administrator routes --------------------------------


async def test_a_held_retention_sweep_previews_then_steps_through_the_lifecycle_routes(
    monkeypatch, tmp_path
):
    """Spec scenario "An operator previews and steps the sweep", on the loop the
    started storefront registered: held, its preview names the introduction now
    past the window and deletes nothing, and one step deletes it."""
    obligation_ref = await _revealed(monkeypatch, tmp_path)

    with serving(_app(monkeypatch, tmp_path)) as base_url:
        async with _admin(base_url) as admin:
            held = await admin.admin_pause_lifecycle_loops()
            # Past the window only once the storefront is serving, so the
            # startup sweep had nothing to delete and the step is what deletes it.
            _backdate_reveal(tmp_path / "storefront.db", obligation_ref, days=31)
            overdue = await admin.get_system_status()
            preview = await admin.admin_dry_run_lifecycle_cycle("introduction-retention")
            before = _introductions(base_url).read_introduction(obligation_ref)
            stepped = await admin.admin_run_lifecycle_cycle("introduction-retention")
            with pytest.raises(IntroductionPayloadsDeleted):
                _introductions(base_url).read_introduction(obligation_ref)
            again = await admin.admin_dry_run_lifecycle_cycle("introduction-retention")
            status = await admin.get_system_status()

    assert held["loops"]["introduction_retention"] == "paused"
    assert preview["eligible"] == [obligation_ref]
    # The sweep's status: how far past the window the oldest introduction is.
    assert preview["oldest_overdue_seconds"] > 0
    assert before.counterparty_contact == CONTACT_SECTION["contact_payload"]
    assert {key: stepped[key] for key in ("loop", "deleted", "oldest_overdue_seconds")} == {
        "loop": "introduction_retention",
        "deleted": 1,
        "oldest_overdue_seconds": None,
    }
    assert again["eligible"] == []
    outcome = status.lifecycle["introduction_retention"]["last_outcome"]
    assert (outcome["trigger"], outcome["completed"]) == ("step", True), outcome
    # Spec scenario "An operator reads overdue contacts": system status reads
    # the overdue age live, before any cycle has run, and none once deleted.
    assert overdue.extra["introduction_custody"]["retention"]["oldest_overdue_seconds"] > 0
    assert status.extra["introduction_custody"]["retention"]["oldest_overdue_seconds"] is None


async def test_a_rotation_is_stepped_until_the_old_key_holds_nothing(monkeypatch, tmp_path):
    """Spec scenario "An operator rotates a storefront's key": contacts stored
    under the old primary, the storefront restarted with a new key made
    primary, and the held re-encryption loop previewed and stepped through the
    lifecycle routes until the old key holds no contact; the introduction reads
    as before throughout."""
    rotation = Rotation()
    obligation_ref = await _revealed(monkeypatch, tmp_path, keyset=rotation.before)

    with serving(_app(monkeypatch, tmp_path, keyset=rotation.after)) as base_url:
        async with _admin(base_url) as admin:
            held = await admin.admin_pause_lifecycle_loops()
            rotated = await admin.get_system_status()
            preview = await admin.admin_dry_run_lifecycle_cycle("introduction-rekey")
            stepped = await admin.admin_run_lifecycle_cycle("introduction-rekey")
            settled = await admin.admin_dry_run_lifecycle_cycle("introduction-rekey")
            reencrypted = await admin.get_system_status()
            read = _introductions(base_url).read_introduction(obligation_ref)

    assert held["loops"]["introduction_rekey"] == "paused"
    # Both parties' contacts are under the old key before the step.
    assert preview["introductions"] == [obligation_ref]
    assert preview["primary_key_id"] == rotation.new_key
    assert _holdings(preview) == {rotation.old_key: 2}
    # One step re-encrypts the introduction under the new primary.
    assert stepped["loop"] == "introduction_rekey"
    assert (stepped["reencrypted"], stepped["held_reencrypted"]) == (1, 0)
    assert _holdings(stepped).get(rotation.old_key, 0) == 0
    assert _holdings(stepped)[rotation.new_key] == 2
    assert settled["introductions"] == []
    assert read.counterparty_contact == CONTACT_SECTION["contact_payload"]
    # System status reports each key's holdings live, before and after the step.
    for status, holdings in ((rotated, {rotation.old_key: 2}), (reencrypted, {rotation.new_key: 2})):
        custody = status.extra["introduction_custody"]["rekey"]
        assert custody["primary_key_id"] == rotation.new_key
        assert _holdings(custody) == holdings
