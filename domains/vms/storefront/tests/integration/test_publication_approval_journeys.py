"""A VM seller's journeys through publication approval in ``operator`` mode.

Application integration: the VM storefront's routes, admission and publication
cycle over its database, as ``tests.publication_app`` composes them without the
application's lifespan, and ``market-storefront publish`` signing with an
operator's credential over loopback. A buyer reads and
negotiates with the typed storefront client. The site is the in-process double
of ``tests.publication_app``, as are the settlement mechanisms, except in the
payments journeys, which compose the real settlement composition over the
payments service's in-process engine (``tests.recurring_world``). A restart is
a second app over the same database.

A journey that opens ``_real_registries`` publishes to two real registry
applications (``tests.registry_app``) and reads back what the registry client
reads from each, every signature verified. The others record what each registry
is sent.

Every account, key and contact here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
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
from core_storefront import multi_registry_client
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
from tests.integration.test_publication_approval import _Watched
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
    REGISTRY_SIGNER,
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
from tests.registry_app import served_registries, signed_terms

pytestmark = pytest.mark.asyncio

runner = CliRunner()

_UNBACKED_PUBLISHABLE = {"alkahest.v1": False, "arkhai.payments.v1": True}
_APPROVAL_TABLES = ("publication_approvals", "publication_withdrawals")
#: The seed of the harness's administrator, ``ADMIN_SIGNER``; a development
#: value, never used on a public network.
_ADMIN_SEED = b"\x71" * 32
_CONTACTS = {SITE: {"email": "sales@seller.invalid"}}
_CONTACT_PUBLISHABLE = {**_UNBACKED_PUBLISHABLE, "contact-exchange.v1": False}
_WITH_CONTACTS = {"contacts": _CONTACTS, "mechanism_fulfillment": _CONTACT_PUBLISHABLE}
#: The reader buyers verify registry answers as; a development value, never
#: used on a public network.
_REGISTRY_READER = Ed25519Signer(b"\x74" * 32)
_AVAILABLE_UNTIL = "2035-01-01T00:00:00Z"
_BOUND = 10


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


@contextlib.contextmanager
def _real_registries(directory: Path):
    """Two registry applications over ``directory``'s databases, which the
    storefront publishes to through its real multi-registry client."""
    with served_registries(
        directory, REGISTRY_URLS, signer=REGISTRY_SIGNER, buyer=_REGISTRY_READER
    ) as registries, replaced_setting(
        "registry.urls", list(REGISTRY_URLS)
    ), replaced_setting(
        "registry.authorities", registries.authorities()
    ), patch.object(
        multi_registry_client, "MultiRegistryClient", registries.multi_registry_client()
    ), replaced_setting("pricing.default_available_until_utc", _AVAILABLE_UNTIL):
        yield registries


def _served(tmp_path: Path, **changes: Any):
    """A storefront publishing to two real registries."""
    return _storefront(
        tmp_path, registries=functools.partial(_real_registries, tmp_path), **changes
    )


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


async def _registry_terms(world: PublicationApp, url: str) -> dict[str, dict[str, Any]]:
    """What the seller signed for each open listing a buyer reads at ``url``,
    keyed by pool; the registry serves what was signed."""
    listings = await world.registries.listings(url)
    rows = {}
    for listing_id, listing in listings.items():
        terms = signed_terms(listing, TEST_MARKETPLACE_SIGNER.identity)
        # A status a later update signed is the status the registry serves.
        assert terms.pop("status", listing.status) == listing.status == "open"
        assert terms["listing_id"] == listing_id
        for field in (
            "listing_resource", "accepted_escrows", "demands", "settlement_options",
            "max_duration_seconds", "storefront_url",
        ):
            assert getattr(listing, field) == terms[field], field
        for field in ("available_until_utc", "pricing"):
            assert listing.extra.get(field) == terms.get(field), field
        rows[terms["listing_resource"]["pool_id"]] = terms
    assert len(rows) == len(listings)
    return rows


def _stored_terms(row: dict[str, Any]) -> dict[str, Any]:
    """What a storefront's listing signs when it is published. A flat-priced
    listing's rate structure is the storefront's alone, and none here."""
    assert row["rate_structure"] is None
    return {
        **{
            key: row[key]
            for key in (
                "listing_id", "accepted_escrows", "demands", "settlement_options",
                "max_duration_seconds", "storefront_url", "available_until_utc",
            )
        },
        "listing_resource": {
            key: value for key, value in row["listing_resource"].items() if value is not None
        },
    }


async def _published(world: PublicationApp) -> dict[str, dict[str, Any]]:
    """The open listings both registries serve, keyed by pool: the same at each,
    and the listings and terms the storefront holds open."""
    first, second = [await _registry_terms(world, url) for url in REGISTRY_URLS]
    assert first == second
    stored = await _buyers_view(world)
    assert {pool_id: _stored_terms(row) for pool_id, row in stored.items()} == first
    for terms in first.values():
        assert terms["available_until_utc"] == _AVAILABLE_UNTIL
    return first


def _written(world: PublicationApp) -> dict[str, list]:
    return {url: list(world.registries[url].writes) for url in REGISTRY_URLS}


_UNWRITTEN = {url: [] for url in REGISTRY_URLS}
_ONE_PUBLICATION = {url: [("POST", "/listings", 201)] for url in REGISTRY_URLS}


def _schemas(row: dict[str, Any]) -> list[str]:
    return sorted(o["settlement"]["schema"] for o in row["settlement_options"])


def _rate(row: dict[str, Any]) -> str:
    return row["accepted_escrows"][0]["rates"][0]["value"]


# -- preview, restart, approve, read back ------------------------------------


async def test_previewed_inventory_stays_private_across_a_restart_and_publishes_once(
    tmp_path, lifecycle_registry  # noqa: F811
):
    with _operator_mode():
        async with _served(tmp_path) as before:
            before.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(before)
            async with _operator(before.app, tmp_path) as operator:
                ((key, digest, epoch),) = await operator.preview()
                await operator.run()
            assert _written(before) == _UNWRITTEN
        async with _served(tmp_path) as looping:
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
            assert _written(looping) == _UNWRITTEN and await _published(looping) == {}
            await lifecycle.reset_for_tests()
        async with _served(tmp_path) as restarted:
            restarted.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(restarted)
            async with _operator(restarted.app, tmp_path) as operator:
                await operator.run()
                assert _written(restarted) == _UNWRITTEN
                assert await _published(restarted) == {}
                approved = await operator.approve(key, digest, epoch)
                assert approved.exit_code == 0, approved.output
                await operator.run()
            published = (await _published(restarted))["broker-a"]
            assert _written(restarted) == _ONE_PUBLICATION
            assert _query(restarted, "SELECT approved_by FROM publication_approvals") == [
                ("operator",)
            ]
            assert _query(restarted, "SELECT listing_id FROM storefront_listing_bindings") == [
                (published["listing_id"],)
            ]
        async with _served(tmp_path) as again:
            again.pools.append(pool("broker-a", backing="unbacked"))
            report = await _cycle(again)

            assert _of(report, "awaiting_approval") == [] and "publish" not in report["counts"]
            assert (await _published(again))["broker-a"] == published


async def test_terms_changed_after_the_preview_refuse_the_stale_approval(tmp_path):
    with _operator_mode():
        async with _served(tmp_path) as world:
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
            assert await _published(world) == {} and _written(world) == _UNWRITTEN
            assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]


async def test_an_approved_pool_stays_current_while_another_awaits_approval(tmp_path):
    with _operator_mode():
        async with _served(tmp_path) as world:
            world.pools.append(pool("broker-b", backing="unbacked"))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                listing_id = (await _published(world))["broker-b"]["listing_id"]
                world.pools.append(pool("broker-a", backing="unbacked"))

                world.pools[0] = pool("broker-b", backing="unbacked", enabled=False)
                await _poll(world)
                await operator.run()
                assert await _published(world) == {}
                world.pools[0] = pool("broker-b", backing="unbacked")
                await _poll(world)
                await operator.run()

                view = await _published(world)
                assert list(view) == ["broker-b"] and view["broker-b"]["listing_id"] == listing_id
                assert len(await operator.preview()) == 1
                for url in REGISTRY_URLS:
                    assert list(await world.registries.listings(url)) == [listing_id]


# -- repeated approvals, lost responses, interruptions -----------------------


async def test_repeated_approvals_and_a_lost_registry_response_publish_one_listing(tmp_path):
    """A registry applies a publication and its answer is lost: the storefront
    records it unpublished there, and the next run sends it that registry alone."""
    with _operator_mode():
        async with _served(tmp_path) as world:
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            registry_a, registry_b = (world.registries[url] for url in REGISTRY_URLS)
            registry_b.lose_answers = True
            async with _operator(world.app, tmp_path) as operator:
                ((key, digest, epoch),) = await operator.approve_all()
                assert (await operator.approve(key, digest, epoch)).exit_code == 0
                await operator.run()
                published = (await _published(world))["broker-a"]
                # The registry that lost its answers holds the listing it was
                # sent, however many sends the run made it.
                assert registry_a.writes == _ONE_PUBLICATION[registry_a.url]
                assert set(registry_b.writes) == set(_ONE_PUBLICATION[registry_b.url])
                registry_b.lose_answers = False
                registry_a.writes.clear()
                registry_b.writes.clear()

                assert (await operator.approve(key, digest, epoch)).exit_code == 0
                await operator.run()

            assert registry_a.writes == []
            assert ("POST", "/listings") in {(method, path) for method, path, _ in registry_b.writes}
            assert (await _published(world)) == {"broker-a": published}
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
    def offer(world):
        world.set_settlement_clauses([settlement_clause(), contact_clause()])
        world.pools.append(pool("broker-a", backing="unbacked"))

    with _operator_mode():
        async with _served(tmp_path, **_WITH_CONTACTS) as world:
            offer(world)
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                listing_id = (await _published(world))["broker-a"]["listing_id"]
                both = _schemas((await _published(world))["broker-a"])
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
            assert _schemas((await _published(world))["broker-a"]) == both
        async with _served(tmp_path, **_WITH_CONTACTS) as restarted:
            offer(restarted)
            restarted.composition.alkahest_blocker = ruled_out
            await _cycle(restarted)
            assert _schemas((await _published(restarted))["broker-a"]) == ["contact-exchange.v1"]

            restarted.composition.alkahest_blocker = None
            report = await _cycle(restarted)

            assert len(_of(report, "awaiting_approval")) == 1
            view = await _published(restarted)
            assert _schemas(view["broker-a"]) == ["contact-exchange.v1"]
            assert view["broker-a"]["listing_id"] == listing_id
            assert _query(
                restarted, "SELECT listing_id FROM storefront_listing_bindings"
            ) == [(listing_id,)]


async def test_automatic_mode_publishes_the_same_inventory_with_no_command(
    tmp_path, lifecycle_registry  # noqa: F811
):
    async with _served(tmp_path) as world:
        world.pools.append(pool("broker-a", backing="unbacked"))
        await _poll(world)
        holds = [
            world.registries[url].hold_next_write(after_applying=True) for url in REGISTRY_URLS
        ]

        _start_lifecycle_loops()
        await asyncio.wait_for(asyncio.gather(*(hold.arrived.wait() for hold in holds)), _BOUND)

        assert list(await _published(world)) == ["broker-a"]
        assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]
        for hold in holds:
            hold.release.set()


# -- a stop mid-send, a registry down, a close and a withdrawal racing --------


async def _stop_while_sending(world: PublicationApp, holds: list) -> None:
    """Run a publication cycle until its sends reach ``holds``, then cancel it,
    as a process stopping there would."""
    cycling = asyncio.create_task(_cycle(world))
    await asyncio.wait_for(asyncio.gather(*(hold.arrived.wait() for hold in holds)), _BOUND)
    cycling.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cycling


@pytest.mark.parametrize("applied_at_first", [False, True], ids=["unsent", "one_accepted"])
async def test_a_stop_around_a_new_listings_first_send_is_repaired_with_no_approval(
    tmp_path, applied_at_first
):
    with _operator_mode():
        async with _served(tmp_path) as world:
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
            registry_a, registry_b = (world.registries[url] for url in REGISTRY_URLS)
            await _stop_while_sending(world, [
                registry_a.hold_next_write(after_applying=applied_at_first),
                registry_b.hold_next_write(),
            ])
            ((listing_id,),) = _query(world, "SELECT listing_id FROM storefront_listing_bindings")
            assert list(await world.registries.listings(registry_a.url)) == (
                [listing_id] if applied_at_first else []
            )
            assert await world.registries.listings(registry_b.url) == {}
        async with _served(tmp_path) as restarted:
            restarted.pools.append(pool("broker-a", backing="unbacked"))
            report = await _cycle(restarted)

            assert _of(report, "awaiting_approval") == []
            assert (await _published(restarted))["broker-a"]["listing_id"] == listing_id
            assert _query(restarted, "SELECT COUNT(*) FROM publication_approvals") == [(1,)]
            assert _query(restarted, "SELECT COUNT(*) FROM storefront_listing_bindings") == [(1,)]


async def test_a_stop_after_the_narrowed_write_is_repaired_with_no_approval(tmp_path):
    ruled_out = ReadinessBlocker(
        code="alkahest.oracle_policy_invalid",
        message="Settlement.alkahest.oracle_gated requires a trusted oracle",
        kind="configuration",
    )

    def offer(world):
        world.set_settlement_clauses([settlement_clause(), contact_clause()])
        world.pools.append(pool("broker-a", backing="unbacked"))

    with _operator_mode():
        async with _served(tmp_path, **_WITH_CONTACTS) as world:
            offer(world)
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
            listing_id = (await _published(world))["broker-a"]["listing_id"]
            world.composition.alkahest_blocker = ruled_out
            await _stop_while_sending(
                world, [world.registries[url].hold_next_write() for url in REGISTRY_URLS]
            )
            stored = (await _buyers_view(world))["broker-a"]
            assert _schemas(stored) == ["contact-exchange.v1"]
            for url in REGISTRY_URLS:
                behind = (await _registry_terms(world, url))["broker-a"]
                assert _schemas(behind) == ["alkahest.v1", "contact-exchange.v1"]
        async with _served(tmp_path, **_WITH_CONTACTS) as restarted:
            offer(restarted)
            restarted.composition.alkahest_blocker = ruled_out
            await _cycle(restarted)

            repaired = (await _published(restarted))["broker-a"]
            assert _schemas(repaired) == ["contact-exchange.v1"]
            assert repaired["listing_id"] == listing_id
            assert _query(restarted, "SELECT COUNT(*) FROM publication_approvals") == [(1,)]


async def test_a_registry_down_through_a_change_is_repaired_alone(tmp_path):
    with _operator_mode():
        async with _served(tmp_path) as world:
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            registry_a, registry_b = (world.registries[url] for url in REGISTRY_URLS)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                first = (await _published(world))["broker-a"]
                registry_b.down = True
                world.set_settlement_clauses([settlement_clause(rate="250")])
                await operator.approve_all()
                await operator.run()

                changed = (await _registry_terms(world, registry_a.url))["broker-a"]
                assert _rate(changed) == "250"
                assert (await _registry_terms(world, registry_b.url))["broker-a"] == first

                registry_b.down = False
                registry_a.writes.clear()
                await operator.run()

            assert registry_a.writes == []
            assert (await _published(world)) == {"broker-a": changed}
            assert changed["listing_id"] == first["listing_id"]
            # The first terms' approval and the change's: the repair took none.
            assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(2,)]


async def test_a_close_racing_a_publication_leaves_neither_registry_open(tmp_path):
    with _operator_mode():
        async with _served(tmp_path) as world:
            container.resolved_listing_locks = locks = _Watched()
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                listing_id = (await _published(world))["broker-a"]["listing_id"]
                world.set_settlement_clauses([settlement_clause(rate="250")])
                await operator.approve_all()
            holds = [world.registries[url].hold_next_write() for url in REGISTRY_URLS]
            cycling = asyncio.create_task(_cycle(world))
            await asyncio.wait_for(
                asyncio.gather(*(hold.arrived.wait() for hold in holds)), _BOUND
            )
            locks.turn_asked = asyncio.Event()
            closing = asyncio.create_task(world.seller.close_listing(listing_id))
            await asyncio.wait_for(locks.turn_asked.wait(), _BOUND)
            # The close waits while the publication still holds the turn.
            assert not locks.turn_granted.is_set()
            for hold in holds:
                hold.release.set()
            await asyncio.wait_for(asyncio.gather(cycling, closing), _BOUND)

            assert await _published(world) == {}
            for url in REGISTRY_URLS:
                assert list(await world.registries.listings(url, status="closed")) == [listing_id]
            await _cycle(world)
            assert await _published(world) == {}


async def test_an_approval_previewed_before_a_withdrawal_is_refused_after_it(tmp_path):
    ruled_out = ReadinessBlocker(
        code="alkahest.oracle_policy_invalid",
        message="Settlement.alkahest.oracle_gated requires a trusted oracle",
        kind="configuration",
    )
    with _operator_mode():
        async with _served(tmp_path, **_WITH_CONTACTS) as world:
            world.set_settlement_clauses([settlement_clause(), contact_clause()])
            world.pools.append(pool("broker-a", backing="unbacked"))
            await _poll(world)
            async with _operator(world.app, tmp_path) as operator:
                await operator.approve_all()
                await operator.run()
                world.set_settlement_clauses([settlement_clause(rate="250"), contact_clause()])
                ((key, digest, epoch),) = await operator.preview()

                world.composition.alkahest_blocker = ruled_out
                await operator.run()
                during = await operator.approve(key, digest, epoch)
                world.composition.alkahest_blocker = None
                after = await operator.approve(key, digest, epoch)
                await operator.run()

            # While the option is ruled out the previewed terms differ from
            # the candidate's; once it returns they match, and the withdrawal
            # between refuses them.
            assert during.exit_code == after.exit_code == 1
            assert "Refused: terms_digest_stale" in during.output
            assert "offers were withdrawn since these terms were previewed" in after.output
            assert _schemas((await _published(world))["broker-a"]) == ["contact-exchange.v1"]
            assert _query(world, "SELECT COUNT(*) FROM publication_approvals") == [(1,)]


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


# -- an accepted deal through its option's withdrawal ------------------------

_HOUR_AT_2_5 = 2_500_000
"""One hour at 2.5 an hour, in the settlement asset's base units."""


async def _select(app: PublicationApp, listing_id: str, option: dict[str, Any], amount: int) -> dict:
    """A buyer's opening under one settlement option."""
    return await app.buyer.negotiate_new(
        listing_id=listing_id,
        initial_amount=amount,
        provision_terms=make_vm_provision_terms(
            duration_seconds=3600, ssh_public_key="ssh-ed25519 test",
        ).model_dump(mode="json"),
        settlement_selection={
            "option_id": option["option_id"], "expiration_unix": 2_147_483_647,
            "settlement": {"schema": MECHANISM, "payer_account": PAYER},
        },
        selection_only=True,
    )


async def _refused(opening) -> str:
    """Why an opening is refused, as the buyer's client reports it."""
    try:
        reply = await opening
    except StorefrontClientError as refused:
        return str(refused)
    assert reply["action"] != "accept", reply
    return reply["reason"]


def _once(row: dict[str, Any]) -> dict[str, Any]:
    return next(
        option for option in row["settlement_options"]
        if option["settlement"]["schema"] == MECHANISM and "period" not in option["settlement"]
    )


async def test_a_deal_is_delivered_serviced_and_ended_through_its_options_withdrawal(tmp_path):
    """One site serves the projection and places the deal. A buyer accepts the
    on-demand option, the configuration rules it out, and the seller then
    removes every clause. The option is refused to a new buyer whatever the
    site has free, the other is negotiated, a returned mechanism is not
    re-admitted unapproved, and the accepted rental runs on its own terms."""
    registries = functools.partial(_real_registries, tmp_path)
    with _operator_mode():
        async with recurring_world(tmp_path, registries=registries) as world:
            app = world.app
            site = app.site
            # Two GPUs: the deal takes one, so the pool keeps offering.
            site.add_resource(
                "bounded-res", 2,
                attributes={"pool_id": "bounded", "region": "us-east", "gpu_model": "H100"},
            )
            async with settlement(world, site=site) as settled:
                await _poll(app)
                async with _operator(app.app, tmp_path) as operator:
                    await operator.approve_all()
                    await operator.run()
                    listing = (await _buyers_view(app))["bounded"]
                    listing_id, on_demand = listing["listing_id"], _on_demand(listing)

                    reply = await _select(app, listing_id, on_demand, 625_000)
                    assert reply["action"] == "accept", reply
                    negotiation_id = reply["agreement"]["negotiation_id"]

                    async def agreed() -> PaymentSettlementData:
                        thread = await app.db.load_negotiation_thread_row(
                            negotiation_id=negotiation_id
                        )
                        raw = thread["settlement_data"]
                        return PaymentSettlementData.parse(
                            json.loads(raw) if isinstance(raw, str) else raw
                        )

                    terms = await agreed()
                    approve(settled, terms)
                    await app.buyer.settle_agreement(negotiation_id)
                    await settled.delivered(negotiation_id)
                    (reservation,) = site.reservations
                    assert site.reservations[reservation]["state"] == "leased"
                    assert site.available_dimensions("bounded-res") == {"gpu_count": 1}

                    # The configuration rules the deal's option out.
                    world.declare(frozenset({"charged"}))
                    await _poll(app)
                    await operator.run()
                    await app.client.admin_run_lifecycle_cycle("deal-servicing")
                    narrowed = (await _published(app))["bounded"]
                    assert narrowed["listing_id"] == listing_id
                    offered = {o["option_id"] for o in narrowed["settlement_options"]}
                    assert on_demand["option_id"] not in offered
                    once = _once(narrowed)

                    withdrawn = await _refused(_select(app, listing_id, on_demand, 625_000))
                    # Refused as an option the listing does not offer.
                    assert "selection does not exact-match a listing option" in withdrawn
                    other = await _select(app, listing_id, once, _HOUR_AT_2_5)
                    assert other["action"] == "accept", other

                    # The same refusal with nothing free at the site.
                    site.reservations["elsewhere"] = {
                        "capacity_reservation_id": "elsewhere", "resource_id": "bounded-res",
                        "units": 1, "state": "leased", "deal_ref": {},
                    }
                    assert site.available_dimensions("bounded-res") == {"gpu_count": 0}
                    await _poll(app)
                    assert await _refused(
                        _select(app, listing_id, on_demand, 625_000)
                    ) == withdrawn
                    site.return_capacity("elsewhere")
                    await _poll(app)
                    again = await _select(app, listing_id, once, _HOUR_AT_2_5)
                    assert again["action"] == "accept", again

                    # The mechanism returns; its option waits for an approval.
                    world.declare(frozenset({"charged", "returned"}))
                    await operator.run()
                    assert (await _published(app))["bounded"] == narrowed
                    assert len(await operator.preview()) == 1
                    assert await _refused(
                        _select(app, listing_id, on_demand, 625_000)
                    ) == withdrawn

                    # The seller removes every clause.
                    app.set_settlement_clauses([])
                    await operator.run()
                    assert await _published(app) == {}
                    for url in REGISTRY_URLS:
                        closed = await world.app.registries.listings(url, status="closed")
                        assert list(closed) == [listing_id]

                    # The rental: still agreed, leased and serviced, and ended
                    # by its buyer at the payment authority.
                    assert await agreed() == terms
                    assert site.reservations[reservation]["state"] == "leased"
                    await app.client.admin_run_lifecycle_cycle("deal-servicing")
                    read = await settled.buyer_lifecycle.read(negotiation_id)
                    assert read.delivery.recorded_end is None
                    settled.payments.observed_at = int(time.time())
                    settled.payments.engine.submit(terms.transaction_id, {
                        "account": PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
                    })
                    await app.client.admin_run_lifecycle_cycle("deal-servicing")
                    read = await settled.buyer_lifecycle.read(negotiation_id)
                    assert read.delivery.recorded_end.cause == "payer"
                    assert {ended for ended, _ in settled.provisioning.terminations} == {reservation}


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

    async with _served(
        tmp_path, migrate_database=lambda target: _migrate(before_approval, target)
    ) as earlier:
        earlier.pools.extend(pool(name, backing="unbacked") for name in inventory)
        assert (await _cycle(earlier))["counts"] == {"publish": 2}
        captured = await _published(earlier)
    assert set(_APPROVAL_TABLES).isdisjoint(_tables(path))

    migrate_storefront_database(path)

    with _operator_mode():
        async with _served(tmp_path) as upgraded:
            upgraded.pools.extend(pool(name, backing="unbacked") for name in inventory)
            report = await _cycle(upgraded)

            assert _of(report, "awaiting_approval") == [] and report["counts"] == {}
            assert _written(upgraded) == _UNWRITTEN
            assert await _published(upgraded) == captured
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
            assert set(await _published(upgraded)) == set(inventory)
