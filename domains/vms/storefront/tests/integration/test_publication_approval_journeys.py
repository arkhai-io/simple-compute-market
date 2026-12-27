"""A VM seller's journeys through publication approval in ``operator`` mode.

Application integration: the VM storefront's routes, admission and publication
cycle over its database, as ``tests.publication_app`` composes them without the
application's lifespan, and ``market-storefront publish`` signing with an
operator's credential over loopback. A buyer reads and
negotiates with the typed storefront client. The site and the registries are
the in-process doubles of ``tests.publication_app``, as are the settlement
mechanisms, except in the payments journeys, which compose the real settlement
composition over the payments service's in-process engine
(``tests.recurring_world``). A restart is a second app over the same
database.

Every account, key and contact here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import re
import shlex
import sqlite3
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from arkhai_vms import make_vm_provision_terms
from market_arkhai_payments import PaymentSettlementData
from market_capacity_publication import SQLitePublicationApprovalStore, terms_digest
from market_capacity_publication.approval_client import PublicationApprovalClient
from market_capacity_publication.migrations import PUBLICATION_APPROVALS
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_identity import Ed25519Signer
from market_schema_migrations import SqliteMigrationConnection, migrate
from market_settlement_runtime import ReadinessBlocker
from storefront_client import StorefrontClientError
from typer.testing import CliRunner

import market_storefront.container as container
from market_storefront import lifecycle
from market_storefront.cli import app as cli
from market_storefront.startup import _start_lifecycle_loops
from market_storefront.utils.migrations import CHAIN, migrate_storefront_database
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.floor_database import create_floor_database
from tests.fixtures.publication_cycle import validate_cycle_report
from tests.integration.test_publication_approval_routes import (
    _RecordingDerivationLog,
    lifecycle_registry,  # noqa: F401 - a fixture
)
from tests.integration.test_rate_delivery import PAYER, approve
from tests.integration.test_registry_dispute_authorities import (
    _descriptor,
    _storefront as _recommending_storefront,
)
from tests.loopback import served
from tests.publication_app import (
    ADMIN_SIGNER,
    REGISTRY_URLS,
    SITE,
    PublicationApp,
    contact_clause,
    pool,
    publication_app,
    settlement_clause,
)
from tests.recurring_world import (
    DISPUTE_ENTRY,
    MECHANISM,
    PERIOD,
    clauses,
    payment_clause,
    recurring_world,
    settlement,
)

pytestmark = pytest.mark.asyncio

runner = CliRunner()

_UNBACKED_PUBLISHABLE = {"alkahest.v1": False, "arkhai.payments.v1": True}
_APPROVAL_TABLES = ("publication_approvals", "publication_withdrawals")
#: The seed of the harness's administrator, ``ADMIN_SIGNER``; a development
#: value, never used on a public network.
_ADMIN_SEED = b"\x71" * 32
_CONTACTS = {SITE: {"email": "sales@seller.invalid"}}
_CONTACT_PUBLISHABLE = {**_UNBACKED_PUBLISHABLE, "contact-exchange.v1": False}


@contextlib.contextmanager
def _operator_mode():
    with replaced_setting("capacity.publication_approval", "operator"):
        yield


@contextlib.asynccontextmanager
async def _storefront(tmp_path: Path, **changes: Any) -> AsyncIterator[PublicationApp]:
    """One storefront process over ``tmp_path``'s database, with a buyer client."""
    changes.setdefault("mechanism_fulfillment", _UNBACKED_PUBLISHABLE)
    async with publication_app(tmp_path, negotiation=True, **changes) as world:
        yield world


class _Operator:
    """``market-storefront publish`` against one served storefront."""

    def __init__(self, url: str) -> None:
        self.url = url

    async def publish(self, *args: str):
        # The command blocks on HTTP, and the app serves on this event loop.
        return await asyncio.to_thread(
            runner.invoke, cli, ["publish", "--storefront-url", self.url, *args]
        )

    async def preview(self) -> list[tuple[str, str, str]]:
        """``(derivation_key, digest, epoch)`` for each approval the preview asks
        for, read from the command it prints."""
        result = await self.publish("--dry-run")
        assert result.exit_code == 0, result.output
        return re.findall(
            r"publish approve (\S+) --terms (sha256:[0-9a-f]{64}) --epoch (\d+)",
            result.output,
        )

    async def approve(self, derivation_key: str, digest: str, epoch: str):
        return await self.publish(
            "approve", derivation_key, "--terms", digest, "--epoch", epoch
        )

    async def approve_all(self) -> list[tuple[str, str]]:
        previewed = await self.preview()
        for key, digest, epoch in previewed:
            result = await self.approve(key, digest, epoch)
            assert result.exit_code == 0, result.output
        return previewed

    async def run(self) -> None:
        result = await self.publish()
        assert result.exit_code == 0, result.output


@contextlib.asynccontextmanager
async def _operator(app: Any, directory: Path) -> AsyncIterator[_Operator]:
    """The command configured with an operator's credential, the storefront's
    principal pinned as the audience and publisher."""
    keys = directory / "operator"
    keys.mkdir(mode=0o700, exist_ok=True)
    assert Ed25519Signer(_ADMIN_SEED).identity == ADMIN_SIGNER.identity
    key = Path(credential_file(keys, _ADMIN_SEED))
    key.chmod(0o600)
    async with served(app) as url:
        with replaced_setting(
            "identity.principal", TEST_MARKETPLACE_SIGNER.identity.model_dump(mode="json")
        ), replaced_setting(
            "administrator",
            {"scheme": "ed25519",
             "credential": {"provider": "secret_file.v1", "locator": str(key)}},
        ):
            yield _Operator(url)


async def _poll(world: PublicationApp) -> None:
    await world.client.admin_run_lifecycle_cycle("site-projections")


async def _cycle(world: PublicationApp) -> dict:
    await _poll(world)
    report = await world.client.admin_run_lifecycle_cycle("publication")
    validate_cycle_report(report)
    return report


def _of(report: dict, action: str) -> list[dict]:
    return [item for item in report["actions"] if item["action"] == action]


async def _buyers_view(world: PublicationApp) -> dict[str, dict[str, Any]]:
    """The open listings as the buyer's client reads them, keyed by pool."""
    page = await world.buyer.list_listings(status="open", limit=200)
    rows = {}
    for listing in page.listings:
        row = {**listing.extra, **dataclasses.asdict(listing)}
        row.pop("extra", None)
        rows[row["listing_resource"]["pool_id"]] = row
    return rows


def _terms(row: dict[str, Any]) -> dict[str, Any]:
    """A listing's identity and signed terms."""
    return {
        key: row.get(key)
        for key in (
            "listing_id", "listing_resource", "accepted_escrows", "demands",
            "settlement_options", "max_duration_seconds",
        )
    }


def _query(world: PublicationApp, statement: str) -> list[tuple]:
    with sqlite3.connect(world.db.db_path) as conn:
        return conn.execute(statement).fetchall()


def _rate(row: dict[str, Any]) -> str:
    return row["accepted_escrows"][0]["rates"][0]["value"]


# -- preview, restart, approve, read back ------------------------------------


async def test_previewed_inventory_stays_private_across_a_restart_and_publishes_once(
    tmp_path, lifecycle_registry  # noqa: F811
):
    with _operator_mode():
        async with _storefront(tmp_path) as before:
            before.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(before)
            async with _operator(before.app, tmp_path) as operator:
                ((key, digest, epoch),) = await operator.preview()
                await operator.run()
            assert before.registries.sent == []
        async with _storefront(tmp_path) as looping:
            looping.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(looping)
            log = _RecordingDerivationLog()
            container.resolved_site_derivation_log = log
            _start_lifecycle_loops()
            await asyncio.wait_for(log.recorded.wait(), timeout=5)
            status = await looping.client.get_system_status()
            (awaiting,) = status.publication_derivation[SITE]["awaiting_approval"]
            assert (
                (awaiting["derivation_key"], awaiting["terms_digest"], str(awaiting["epoch"]))
                == (key, digest, epoch)
            )
            assert looping.registries.sent == [] and await _buyers_view(looping) == {}
            await lifecycle.reset_for_tests()
        async with _storefront(tmp_path) as restarted:
            restarted.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(restarted)
            async with _operator(restarted.app, tmp_path) as operator:
                await operator.run()
                assert restarted.registries.sent == []
                assert await _buyers_view(restarted) == {}
                approved = await operator.approve(key, digest, epoch)
                assert approved.exit_code == 0, approved.output
                await operator.run()
            published = _terms((await _buyers_view(restarted))["broker-a"])
            assert sorted(
                (url, listing) for op, url, listing, _ in restarted.registries.sent
                if op == "publish"
            ) == [(url, published["listing_id"]) for url in sorted(REGISTRY_URLS)]
            assert _query(restarted, "SELECT approved_by FROM publication_approvals") == [
                ("operator",)
            ]
            assert _query(restarted, "SELECT COUNT(*) FROM storefront_listing_bindings") == [(1,)]
        async with _storefront(tmp_path) as again:
            again.pools.append(pool("broker-a", backing="unbacked"))
            report = await _cycle(again)

            assert _of(report, "awaiting_approval") == [] and "publish" not in report["counts"]
            assert _terms((await _buyers_view(again))["broker-a"]) == published


async def test_terms_changed_after_the_preview_refuse_the_stale_approval(tmp_path):
    with _operator_mode():
        async with _storefront(tmp_path) as world:
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                ((key, digest, epoch),) = await operator.preview()
                world.set_settlement_clauses([settlement_clause(rate="250")])

                refused = await operator.approve(key, digest, epoch)
                await operator.run()
                ((_, current, _),) = await operator.preview()

            assert refused.exit_code == 1, refused.output
            assert "Refused: terms_digest_stale" in refused.output
            assert current != digest
            assert f"current terms digest: {current}" in refused.output
            assert await _buyers_view(world) == {} and world.registries.sent == []
            assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]


async def test_an_approved_pool_stays_current_while_another_awaits_approval(tmp_path):
    with _operator_mode():
        async with _storefront(tmp_path) as world:
            world.pools.append(pool("broker-b", backing="unbacked"))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                listing_id = (await _buyers_view(world))["broker-b"]["listing_id"]
                world.pools.append(pool("broker-a", backing="unbacked"))

                world.pools[0] = pool("broker-b", backing="unbacked", enabled=False)
                await _poll(world)
                await operator.run()
                assert await _buyers_view(world) == {}
                world.pools[0] = pool("broker-b", backing="unbacked")
                await _poll(world)
                await operator.run()

                view = await _buyers_view(world)
                assert list(view) == ["broker-b"] and view["broker-b"]["listing_id"] == listing_id
                assert len(await operator.preview()) == 1
                assert {listing for op, _, listing, _ in world.registries.sent
                        if op == "publish"} == {listing_id}


# -- repeated approvals, lost responses, interruptions -----------------------


async def test_repeated_approvals_and_a_lost_registry_response_publish_one_listing(tmp_path):
    with _operator_mode():
        async with _storefront(tmp_path) as world:
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            registry_b = REGISTRY_URLS[1]
            world.registries.failing = {("publish", registry_b)}
            async with _operator(world.app, tmp_path) as operator:
                ((key, digest, epoch),) = await operator.approve_all()
                assert (await operator.approve(key, digest, epoch)).exit_code == 0
                # The double takes the publication and reports no success, which is how a
                # lost response reads to the storefront.
                await operator.run()
                listing_id = (await _buyers_view(world))["broker-a"]["listing_id"]
                world.registries.failing.clear()
                world.registries.sent.clear()

                assert (await operator.approve(key, digest, epoch)).exit_code == 0
                await operator.run()

            assert [(op, url) for op, url, _, _ in world.registries.sent
                    if op == "publish"] == [("publish", registry_b)]
            assert (await _buyers_view(world))["broker-a"]["listing_id"] == listing_id
            assert _query(world, "SELECT COUNT(*) FROM storefront_listing_bindings") == [(1,)]
            assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(1,)]


async def test_a_withdrawal_interrupted_before_its_write_has_raised_the_epoch_and_restores_nothing(
    tmp_path,
):
    """The epoch is raised before the narrowed listing is written: a process
    that stops between the two leaves the epoch raised and the listing
    unwritten. The next cycle withdraws the option again, and it does not
    return on the approval given before the withdrawal."""

    ruled_out = ReadinessBlocker(
        code="alkahest.oracle_policy_invalid",
        message="Settlement.alkahest.oracle_gated requires a trusted oracle",
        kind="configuration",
    )
    options = {"contacts": _CONTACTS, "mechanism_fulfillment": _CONTACT_PUBLISHABLE}

    def schemas(row):
        return sorted(o["settlement"]["schema"] for o in row["settlement_options"])

    def offer(world):
        world.set_settlement_clauses([settlement_clause(), contact_clause()])
        world.pools.append(pool("broker-a", backing="unbacked"))

    with _operator_mode():
        async with _storefront(tmp_path, **options) as world:
            offer(world)
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                listing_id = (await _buyers_view(world))["broker-a"]["listing_id"]
                both = schemas((await _buyers_view(world))["broker-a"])
                assert both == ["alkahest.v1", "contact-exchange.v1"]

                write = world.db.update_listing

                async def interrupted(**kwargs):
                    if "settlement_options" in kwargs:
                        raise RuntimeError("the process stops before the narrowed write")
                    return await write(**kwargs)

                world.composition.alkahest_blocker = ruled_out
                with patch.object(world.db, "update_listing", interrupted):
                    await operator.publish()

            assert _query(world, "SELECT epoch FROM publication_withdrawals") == [(1,)]
            assert schemas((await _buyers_view(world))["broker-a"]) == both
        async with _storefront(tmp_path, **options) as restarted:
            offer(restarted)
            restarted.composition.alkahest_blocker = ruled_out
            await _cycle(restarted)
            assert schemas((await _buyers_view(restarted))["broker-a"]) == ["contact-exchange.v1"]

            restarted.composition.alkahest_blocker = None
            report = await _cycle(restarted)

            assert len(_of(report, "awaiting_approval")) == 1
            view = await _buyers_view(restarted)
            assert schemas(view["broker-a"]) == ["contact-exchange.v1"]
            assert view["broker-a"]["listing_id"] == listing_id
            assert _query(
                restarted, "SELECT listing_id FROM storefront_listing_bindings"
            ) == [(listing_id,)]


async def test_automatic_mode_publishes_the_same_inventory_with_no_command(
    tmp_path, lifecycle_registry  # noqa: F811
):
    async with _storefront(tmp_path) as world:
        world.pools.append(pool("broker-a", backing="unbacked"))
        await _poll(world)

        _start_lifecycle_loops()
        await asyncio.wait_for(world.registries.published.wait(), timeout=5)

        assert list(await _buyers_view(world)) == ["broker-a"]
        assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]


# -- an existing deal while a change waits -----------------------------------


def _on_demand(row: dict[str, Any]) -> dict[str, Any]:
    return next(
        option for option in row["settlement_options"]
        if "period" in option["settlement"]
        and "payee" not in option["lifecycle"]["early_termination"]["entitlements"]
    )


def _raised_on_demand_rate() -> list[dict[str, Any]]:
    """The world's clauses with the on-demand preset's hourly rate doubled."""
    changed = clauses()
    changed[2] = payment_clause(
        "5", recurring={"period": PERIOD, "reserve_ahead_seconds": 1800}
    )
    return changed


async def test_a_deal_is_accepted_at_the_approved_price_and_serviced_while_a_change_waits(
    tmp_path,
):
    """A buyer accepts the approved on-demand price while a higher one waits,
    the deal is delivered and serviced, and another pool's withdrawn source
    closes without approval."""
    pools = {"bounded": 1200, "second": 1200}
    with _operator_mode():
        async with recurring_world(tmp_path, projected=pools) as world, \
                settlement(world) as settled:
            app = world.app
            await _poll(app)
            async with _operator(app.app, tmp_path) as operator:
                assert len(await operator.approve_all()) == 2
                await operator.run()
                view = await _buyers_view(app)
                assert set(view) == set(pools)
                listing = view["bounded"]
                option = _on_demand(listing)

                app.set_settlement_clauses(_raised_on_demand_rate())
                await operator.run()
                assert len(await operator.preview()) == 2
                assert _terms((await _buyers_view(app))["bounded"]) == _terms(listing)

                reply = await app.buyer.negotiate_new(
                    listing_id=listing["listing_id"],
                    # One period at the approved 2.5 an hour, in base units.
                    initial_amount=625_000,
                    provision_terms=make_vm_provision_terms(
                        duration_seconds=3600, ssh_public_key="ssh-ed25519 test",
                    ).model_dump(mode="json"),
                    settlement_selection={
                        "option_id": option["option_id"], "expiration_unix": 2_147_483_647,
                        "settlement": {"schema": MECHANISM, "payer_account": PAYER},
                    },
                    selection_only=True,
                )
                assert reply["action"] == "accept", reply
                negotiation_id = reply["agreement"]["negotiation_id"]
                thread = await app.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
                raw = thread["settlement_data"]
                data = PaymentSettlementData.parse(
                    json.loads(raw) if isinstance(raw, str) else raw
                )
                approve(settled, data)
                await app.buyer.settle_agreement(negotiation_id)
                await settled.delivered(negotiation_id)

                app.pools[1]["pool_metadata"]["enabled"] = False
                await _poll(app)
                await operator.run()
                # The buyer stops at the payment authority. The storefront records
                # that end only when a servicing pass reads it.
                settled.payments.observed_at = int(time.time())
                settled.payments.engine.submit(data.transaction_id, {
                    "account": PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
                })
                unserviced = await settled.buyer_lifecycle.read(negotiation_id)
                assert unserviced.delivery.recorded_end is None
                await app.client.admin_run_lifecycle_cycle("deal-servicing")
                read = await settled.buyer_lifecycle.read(negotiation_id)

                assert read.delivery.recorded_end.cause == "payer"
                assert list(await _buyers_view(app)) == ["bounded"]
                assert len(await operator.preview()) == 1
            with transaction(app.db.db_path) as conn:
                assert EndSession(conn).read(negotiation_id).available_at is not None


# -- terms that cannot be read or serviced, while a change waits -------------


async def test_a_withdrawn_rate_treatment_is_withdrawn_while_a_rate_change_waits(tmp_path):
    def rated(row):
        return [o for o in row["settlement_options"] if "period" in o["settlement"]]

    with _operator_mode():
        async with recurring_world(tmp_path) as world:
            app = world.app
            await _poll(app)
            async with _operator(app.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                approved = (await _buyers_view(app))["bounded"]
                assert rated(approved)

                changed = clauses()
                changed[1] = payment_clause("3")
                app.set_settlement_clauses(changed)
                await operator.run()
                world.declare(frozenset({"charged"}))
                await operator.run()

                kept = (await _buyers_view(app))["bounded"]
                assert rated(kept) == []
                assert kept["settlement_options"] == [
                    option for option in approved["settlement_options"]
                    if "period" not in option["settlement"]
                ]
                assert len(await operator.preview()) == 1


async def test_an_unreadable_member_holds_a_listing_and_its_pending_change(tmp_path):
    tags = {"listing_cardinality_mode": "specific_resource"}
    with _operator_mode():
        async with _storefront(tmp_path) as world:
            world.pools.append(pool("broker-a", backing="unbacked", **tags))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                approved = (await _buyers_view(world))["broker-a"]
                world.set_settlement_clauses([settlement_clause(rate="250")])
                ((key, digest, epoch),) = await operator.preview()

                world.pools[:] = [pool(
                    "broker-a", backing="unbacked",
                    capacity={"gpu_count": "unreadable"}, **tags,
                )]
                await _poll(world)
                await operator.run()

                assert _terms((await _buyers_view(world))["broker-a"]) == _terms(approved)
                assert await operator.preview() == []
                refused = await operator.approve(key, digest, epoch)
                assert refused.exit_code == 1, refused.output
                assert "Refused: candidate_unavailable, retryable" in refused.output

                world.pools[:] = [pool("broker-a", backing="unbacked", **tags)]
                await _poll(world)

                assert await operator.preview() == [(key, digest, epoch)]
                assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(1,)]


async def _listing_options(world: PublicationApp) -> list[dict]:
    page = await world.client.list_listings(status="open", limit=200)
    (listing,) = page.listings
    return listing.extra["settlement_options"]


@contextlib.asynccontextmanager
async def _held_for_unread_registries(tmp_path: Path):
    """A listing approved through the real settlement composition, relying on
    its registries' recommendations alone, then a changed rate and a restart
    while neither descriptor can be read, and one publication cycle.

    Yields the restarted storefront, the command against it, the approval given
    before the restart, the options approved then, and ``answer``, which lets
    both registries be read.
    """

    def answer(world):
        for url in REGISTRY_URLS:
            world.registries.descriptors[url] = _descriptor(url)

    with _operator_mode():
        async with _recommending_storefront(tmp_path) as world:
            answer(world)
            await _cycle(world)
            async with _operator(world.app, tmp_path) as operator:
                ((key, digest, epoch),) = await operator.approve_all()
                await operator.run()
            approved = await _listing_options(world)
        async with _recommending_storefront(tmp_path) as world:
            world.set_settlement_clauses([payment_clause("3")])
            async with _operator(world.app, tmp_path) as operator:
                await _poll(world)
                await operator.run()
                yield world, operator, (key, digest, epoch), approved, lambda: answer(world)


async def test_an_unread_registry_holds_a_pending_change_until_it_answers(tmp_path):
    async with _held_for_unread_registries(tmp_path) as held:
        world, operator, (key, digest, epoch), approved, answer = held
        report = await world.client.admin_dry_run_lifecycle_cycle("publication")

        assert [item["reason"] for item in _of(report, "hold")] == [
            "dispute_authorities_unread"
        ]
        assert await operator.preview() == []
        refused = await operator.approve(key, digest, epoch)
        assert "Refused: candidate_unavailable, retryable" in refused.output
        assert await _listing_options(world) == approved

        answer()
        await operator.run()
        report = await world.client.admin_dry_run_lifecycle_cycle("publication")

        (awaiting,) = _of(report, "awaiting_approval")
        assert awaiting["pending_digest"] != awaiting["approved_digest"] == digest
        assert [
            option["lifecycle"]["adjudication"]["dispute"]["account"]
            for option in awaiting["terms"]["settlement_options"]
        ] == [DISPUTE_ENTRY.account]
        assert await _listing_options(world) == approved


async def test_the_approval_routes_name_the_unread_registry_that_holds_a_listing(tmp_path):
    async with _held_for_unread_registries(tmp_path) as held:
        world, _operator_command, (key, digest, epoch), _approved, _answer = held
        approvals = PublicationApprovalClient(world.client)
        listed = await approvals.list_publication_approvals()
        with pytest.raises(StorefrontClientError) as refused:
            await approvals.approve_publication(key, digest, epoch=int(epoch))

        assert [item["reason"] for item in listed.sites[0].held] == [
            "dispute_authorities_unread"
        ]
        detail = refused.value.body["detail"]
        assert (refused.value.status_code, detail["code"], detail["reason"]) == (
            503, "candidate_unavailable", "dispute_authorities_unread"
        )


async def test_the_printed_command_run_as_printed_records_the_approval(tmp_path):
    with _operator_mode():
        async with publication_app(
            tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
        ) as world:
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                preview = await operator.publish("--dry-run")
                (printed,) = [
                    line.split("approve: ", 1)[1]
                    for line in preview.output.splitlines()
                    if line.strip().startswith("approve: ")
                ]
                program, *arguments = shlex.split(printed)
                result = await asyncio.to_thread(runner.invoke, cli, arguments)

            assert program == "market-storefront" and "--epoch" in arguments
            assert result.exit_code == 0, result.output
            assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(1,)]


# -- the upgrade --------------------------------------------------------------


def _migrate(chain: Any, path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        migrate(chain, SqliteMigrationConnection(connection))
    finally:
        connection.close()


def _tables(path: Path) -> set[str]:
    with sqlite3.connect(path) as conn:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


async def test_an_upgraded_storefront_keeps_its_listings_and_an_old_document_approves_nothing(
    tmp_path,
):
    """A database at the floor, brought to the head before the approval tables
    and holding listings published there in automatic mode, is migrated and
    started in operator mode."""
    path = tmp_path / "storefront.db"
    cut = [migration.id for migration in CHAIN.migrations].index(PUBLICATION_APPROVALS.id)
    before_approval = dataclasses.replace(CHAIN, migrations=CHAIN.migrations[:cut])
    create_floor_database(path)
    _migrate(before_approval, path)
    inventory = ("broker-a", "broker-b")

    async with _storefront(
        tmp_path, migrate_database=lambda target: _migrate(before_approval, target)
    ) as earlier:
        earlier.pools.extend(pool(name, backing="unbacked") for name in inventory)
        assert (await _cycle(earlier))["counts"] == {"publish": 2}
        captured = {
            name: _terms(row) for name, row in (await _buyers_view(earlier)).items()
        }
    assert set(_APPROVAL_TABLES).isdisjoint(_tables(path))

    migrate_storefront_database(path)

    with _operator_mode():
        async with _storefront(tmp_path) as upgraded:
            upgraded.pools.extend(pool(name, backing="unbacked") for name in inventory)
            report = await _cycle(upgraded)

            assert _of(report, "awaiting_approval") == [] and report["counts"] == {}
            assert upgraded.registries.sent == []
            assert {
                name: _terms(row) for name, row in (await _buyers_view(upgraded)).items()
            } == captured
            assert _query(upgraded, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]

            upgraded.pools.append(pool("broker-c", backing="unbacked"))
            (waiting,) = _of(await _cycle(upgraded), "awaiting_approval")
            assert terms_digest(waiting["terms"]) == waiting["terms_digest"]
            earlier_document = terms_digest({**waiting["terms"], "terms_document": 0})
            await SQLitePublicationApprovalStore(upgraded.db.db_path).record_approval(
                waiting["derivation_key"], earlier_document,
                epoch=waiting["epoch"], approved_by="operator",
            )
            assert _query(upgraded, "SELECT terms_digest FROM publication_approvals") == [
                (earlier_document,)
            ]
            report = await _cycle(upgraded)

            (current,) = _of(report, "awaiting_approval")
            assert current["terms_digest"] == waiting["terms_digest"] != earlier_document
            assert "publish" not in report["counts"]
            assert set(await _buyers_view(upgraded)) == set(inventory)
