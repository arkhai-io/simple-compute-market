"""Publication approval in `operator` mode, through the VM storefront's cycle.

Each case runs the cycle the timer runs, through the typed client against
``tests.publication_app``, with ``[capacity].publication_approval`` set to
``operator``. Nothing here approves through a route: an approval is recorded in
the storefront's own approval record, through ``SQLitePublicationApprovalStore``,
at the digest a cycle's ``awaiting_approval`` entry reports. Settlement
mechanisms are the harness's doubles, whose readiness a test sets, so a
mechanism is made ruled out or unknown the way the existing cycle tests make it.

Every seller contact here is an address on the reserved ``.invalid`` domain, a
development value that must never be used on a public network.
"""

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

import pytest
from market_capacity_publication import (
    ListingLocks,
    PublicationCycleReport,
    BoundListing,
    PublicationApprovalMode,
    PublicationGate,
    SettlementChoices,
    SQLitePublicationApprovalStore,
)
from market_config.config_loader import ChainConfig
from market_settlement_runtime import ReadinessBlocker
from market_storefront.utils import config as storefront_config

import market_storefront.container as container
from market_storefront.failure_actions import (
    FulfillmentFailureContext,
    apply_fulfillment_failure_policy,
)
from market_storefront.services.capacity_client import capacity_binding_for_listing
from market_storefront.services.publication_service import (
    _make_registry_client,
    build_publication_runtime,
)
from tests._settings_overrides import replaced_setting
from tests.fixtures.publication_cycle import validate_cycle_report
from tests.publication_app import (
    REGISTRY_URLS,
    SITE,
    SITE_CONTACTS,
    contact_clause,
    pool,
    publication_app,
    settlement_clause,
)

pytestmark = pytest.mark.asyncio

_UNBACKED_PUBLISHABLE = {"alkahest.v1": False, "arkhai.payments.v1": True}
_RULED_OUT = ReadinessBlocker(
    code="alkahest.oracle_policy_invalid",
    message="Settlement.alkahest.oracle_gated requires a trusted oracle",
    kind="configuration",
)
_UNREACHED = ReadinessBlocker(
    code="alkahest.chain_unreachable",
    message="chain anvil has not been probed",
    kind="reachability",
)
_OPERATOR = "an-operator"


@pytest.fixture
async def world(tmp_path):
    with replaced_setting("capacity.publication_approval", "operator"):
        async with publication_app(
            tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
        ) as app:
            yield app


async def _cycle(world, *, dry_run: bool = False) -> dict:
    await world.client.admin_run_lifecycle_cycle("site-projections")
    if dry_run:
        report = await world.client.admin_dry_run_lifecycle_cycle("publication")
    else:
        report = await world.client.admin_run_lifecycle_cycle("publication")
    validate_cycle_report(report)
    return report


def _of(report: dict, action: str) -> list[dict]:
    return [item for item in report["actions"] if item["action"] == action]


async def _listings(world, *, status: str = "open") -> dict[str, Any]:
    page = await world.client.list_listings(status=status, limit=200)
    return {row["listing_id"]: row for row in map(_row, page.listings)}


def _row(listing) -> dict[str, Any]:
    row = {**listing.extra, **asdict(listing)}
    row.pop("extra", None)
    return row


def _store(world) -> SQLitePublicationApprovalStore:
    return SQLitePublicationApprovalStore(world.db.db_path)


async def _approve(world, entry: dict) -> None:
    """Record an approval of the digest a reported candidate or change names."""
    digest = entry.get("pending_digest") or entry["terms_digest"]
    await _store(world).record_approval(
        entry["derivation_key"], digest, epoch=entry["epoch"], approved_by=_OPERATOR
    )


def _escrow_rate(row: dict[str, Any]) -> str:
    return row["accepted_escrows"][0]["rates"][0]["value"]


def _rows(world, query: str) -> list[tuple]:
    with sqlite3.connect(world.db.db_path) as conn:
        return conn.execute(query).fetchall()


async def _approved_listing(world, *, pool_id: str = "broker-a") -> tuple[str, str]:
    """Publish one pool's candidate through its approval; the listing's ID and
    its derivation key."""
    world.pools.append(pool(pool_id, backing="unbacked"))
    (awaiting,) = _of(await _cycle(world), "awaiting_approval")
    await _approve(world, awaiting)
    assert (await _cycle(world))["counts"] == {"publish": 1}
    (listing_id,) = [
        key for key, row in (await _listings(world)).items()
        if row["listing_resource"]["pool_id"] == pool_id
    ]
    return listing_id, awaiting["derivation_key"]


async def test_a_new_candidate_awaits_approval_and_publishes_once_on_it(world):
    world.pools.append(pool("broker-a", backing="unbacked"))

    first = await _cycle(world)
    second = await _cycle(world)

    (awaiting,) = _of(first, "awaiting_approval")
    assert _of(second, "awaiting_approval")[0]["terms_digest"] == awaiting["terms_digest"]
    assert awaiting["terms_digest"].startswith("sha256:")
    assert awaiting["terms"]["terms_document"] == 1
    assert "publish" not in first["counts"] and "publish" not in second["counts"]
    assert await _listings(world) == {}
    assert world.registries.sent == []

    await _approve(world, awaiting)
    await _approve(world, awaiting)  # repeating it changes nothing
    published = await _cycle(world)
    again = await _cycle(world)

    assert published["counts"] == {"publish": 1}
    assert len(await _listings(world)) == 1
    assert "publish" not in again["counts"] and _of(again, "awaiting_approval") == []
    assert len({listing for op, _, listing, _ in world.registries.sent if op == "publish"}) == 1
    assert _rows(world, "SELECT COUNT(*) FROM publication_approvals") == [(1,)]


async def test_a_preview_reports_the_candidate_and_records_nothing(world):
    world.pools.append(pool("broker-a", backing="unbacked"))

    preview = await _cycle(world, dry_run=True)

    (awaiting,) = _of(preview, "awaiting_approval")
    assert awaiting["derivation_key"] and awaiting["terms"]
    assert await _listings(world) == {}
    assert _rows(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]
    assert _rows(world, "SELECT COUNT(*) FROM publication_withdrawals") == [(0,)]
    assert world.registries.sent == []


async def test_repeated_previews_report_the_same_entries_and_change_nothing(world):
    """A new candidate and a published listing's pending change, previewed
    twice over: the reports agree, and the approval record, its epochs, the
    listing and the registries are as they were."""
    listing_id, _ = await _approved_listing(world)
    world.pools.append(pool("broker-b", backing="unbacked"))
    world.set_settlement_clauses([settlement_clause(rate="250")])
    await world.client.admin_run_lifecycle_cycle("site-projections")
    approvals = _rows(world, "SELECT * FROM publication_approvals")
    listings = await _listings(world)
    sent = len(world.registries.sent)

    first = await world.client.admin_dry_run_lifecycle_cycle("publication")
    second = await world.client.admin_dry_run_lifecycle_cycle("publication")

    validate_cycle_report(first)
    assert first == second
    entries = {item["pool_id"]: item for item in _of(first, "awaiting_approval")}
    assert entries["broker-a"]["listing_id"] == listing_id
    assert entries["broker-a"]["approved_digest"] != entries["broker-a"]["pending_digest"]
    assert entries["broker-a"]["fields"]
    new = entries["broker-b"]
    assert (new["site_id"], new["terms"]["pool_id"]) == (SITE, "broker-b")
    assert new["derivation_key"] and new["terms_digest"] and new["shape_digest"]
    assert _rows(world, "SELECT * FROM publication_approvals") == approvals
    assert _rows(world, "SELECT COUNT(*) FROM publication_withdrawals") == [(0,)]
    assert await _listings(world) == listings
    assert len(world.registries.sent) == sent


async def test_an_approval_survives_a_restart_and_a_restart_before_it_publishes_nothing(
    tmp_path,
):
    with replaced_setting("capacity.publication_approval", "operator"):
        async with publication_app(tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE) as first:
            first.pools.append(pool("broker-a", backing="unbacked"))
            (awaiting,) = _of(await _cycle(first), "awaiting_approval")
        async with publication_app(tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE) as second:
            second.pools.append(pool("broker-a", backing="unbacked"))
            restarted = await _cycle(second)
            assert await _listings(second) == {}
            assert "publish" not in restarted["counts"]
            await _approve(second, awaiting)
        async with publication_app(tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE) as third:
            third.pools.append(pool("broker-a", backing="unbacked"))
            assert (await _cycle(third))["counts"] == {"publish": 1}


async def test_an_approval_of_terms_that_changed_publishes_nothing(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    (awaiting,) = _of(await _cycle(world), "awaiting_approval")

    world.set_settlement_clauses([settlement_clause(rate="250")])
    await _approve(world, awaiting)
    raced = await _cycle(world)

    (current,) = _of(raced, "awaiting_approval")
    assert current["terms_digest"] != awaiting["terms_digest"]
    assert "publish" not in raced["counts"] and await _listings(world) == {}


async def test_a_changed_price_keeps_the_approved_price_until_its_digest_is_approved(world):
    listing_id, _ = await _approved_listing(world)
    approved_rate = _escrow_rate((await _listings(world))[listing_id])

    world.set_settlement_clauses([settlement_clause(rate="250")])
    waiting = await _cycle(world)

    (awaiting,) = _of(waiting, "awaiting_approval")
    assert awaiting["listing_id"] == listing_id
    assert awaiting["approved_digest"] != awaiting["pending_digest"]
    assert awaiting["fields"]
    assert _escrow_rate((await _listings(world))[listing_id]) == approved_rate
    assert "refresh" not in waiting["counts"]

    await _approve(world, awaiting)
    refreshed = await _cycle(world)

    assert refreshed["counts"] == {"refresh": 1}
    row = (await _listings(world))[listing_id]
    assert _escrow_rate(row) == "250"
    assert set(await _listings(world)) == {listing_id}


async def test_a_listing_closes_without_approval_while_its_change_awaits_one(world):
    listing_id, _ = await _approved_listing(world)
    world.set_settlement_clauses([settlement_clause(rate="250")])
    assert _of(await _cycle(world), "awaiting_approval")

    world.pools[0] = pool("broker-a", backing="unbacked", enabled=False)
    closed = await _cycle(world)

    assert [item["listing_id"] for item in _of(closed, "close")] == [listing_id]
    assert (await _listings(world, status="closed"))[listing_id]["closed_by"] == "reconciliation"


async def test_a_listing_without_disclosed_backing_is_refreshed_without_approval(world):
    listing_id, _ = await _approved_listing(world)
    with sqlite3.connect(world.db.db_path) as conn:
        conn.execute(
            "UPDATE listings SET listing_resource = json_remove(listing_resource, "
            "'$.capacity_backing') WHERE listing_id = ?",
            (listing_id,),
        )

    report = await _cycle(world)

    assert report["counts"] == {"refresh": 1}
    assert _of(report, "awaiting_approval") == []


async def test_a_listing_reopens_at_unchanged_terms_without_approval(world):
    listing_id, _ = await _approved_listing(world)
    world.pools[0] = pool("broker-a", backing="unbacked", enabled=False)
    await _cycle(world)

    world.pools[0] = pool("broker-a", backing="unbacked")
    reopened = await _cycle(world)

    assert [item["listing_id"] for item in _of(reopened, "reopen")] == [listing_id]
    assert _of(reopened, "awaiting_approval") == []
    assert set(await _listings(world)) == {listing_id}


async def test_a_listing_closed_while_its_terms_changed_reopens_at_its_approved_terms(world):
    listing_id, _ = await _approved_listing(world)
    approved_rate = _escrow_rate((await _listings(world))[listing_id])
    world.pools[0] = pool("broker-a", backing="unbacked", enabled=False)
    await _cycle(world)

    world.set_settlement_clauses([settlement_clause(rate="250")])
    world.pools[0] = pool("broker-a", backing="unbacked")
    reopened = await _cycle(world)

    assert [item["listing_id"] for item in _of(reopened, "reopen")] == [listing_id]
    assert [item["listing_id"] for item in _of(reopened, "awaiting_approval")] == [listing_id]
    assert _escrow_rate((await _listings(world))[listing_id]) == approved_rate


async def test_another_pools_approved_listing_is_maintained_while_a_candidate_awaits(world):
    listing_id, _ = await _approved_listing(world, pool_id="broker-a")
    world.set_settlement_clauses([settlement_clause(rate="250")])
    (change,) = _of(await _cycle(world), "awaiting_approval")
    await _approve(world, change)
    world.pools.append(pool("broker-b", backing="unbacked"))

    report = await _cycle(world)

    assert [item["listing_id"] for item in _of(report, "refresh")] == [listing_id]
    (candidate,) = [
        item for item in _of(report, "awaiting_approval") if "listing_id" not in item
    ]
    assert candidate["pool_id"] == "broker-b"
    assert len(await _listings(world)) == 1


async def test_a_ruled_out_option_closes_its_listing_and_it_reopens_only_on_a_fresh_approval(world):
    listing_id, key = await _approved_listing(world)
    approved = _of(await _cycle(world, dry_run=True), "awaiting_approval")
    assert approved == []

    world.composition.alkahest_blocker = _RULED_OUT
    withdrawn = await _cycle(world)
    world.composition.alkahest_blocker = None
    returned = await _cycle(world)

    assert [item["listing_id"] for item in _of(withdrawn, "close")] == [listing_id]
    assert (await _store(world).withdrawal(key)).epoch == 1
    assert (await _store(world).withdrawal(key)).closed
    assert await _listings(world) == {}
    (awaiting,) = _of(returned, "awaiting_approval")
    assert awaiting["listing_id"] == listing_id
    assert "reopen" not in returned["counts"]

    # The digest approved before the withdrawal does not authorize its return.
    await _approve(world, awaiting)
    restored = await _cycle(world)

    assert [item["listing_id"] for item in _of(restored, "reopen")] == [listing_id]
    assert not (await _store(world).withdrawal(key)).closed
    assert _rows(world, "SELECT epoch FROM publication_approvals ORDER BY epoch") == [(0,), (1,)]


async def test_an_unknown_mechanism_holds_a_pending_change_and_reports_no_awaiting_entry(world):
    listing_id, _ = await _approved_listing(world)
    world.set_settlement_clauses([settlement_clause(rate="250")])
    world.composition.alkahest_blocker = _UNREACHED

    held = await _cycle(world)

    assert _of(held, "awaiting_approval") == []
    holds = (await world.client.get_system_status()).publication_derivation[SITE]["holds"]
    assert [hold["reason"] for hold in holds] == ["settlement_mechanism_unknown"]
    assert set(await _listings(world)) == {listing_id}

    world.composition.alkahest_blocker = None
    assert [i["listing_id"] for i in _of(await _cycle(world), "awaiting_approval")] == [listing_id]


async def test_a_new_candidate_with_an_unknown_mechanism_is_held_not_offered(world):
    world.composition.alkahest_blocker = _UNREACHED
    world.pools.append(pool("broker-a", backing="unbacked"))

    report = await _cycle(world)

    assert _of(report, "awaiting_approval") == [] and await _listings(world) == {}
    derivation = (await world.client.get_system_status()).publication_derivation[SITE]
    assert [item["reason"] for item in derivation["refusals"]] == ["settlement_mechanism_unknown"]


async def test_an_unbuildable_candidate_is_held_and_no_approval_is_consumed(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    with replaced_setting("pricing.settlements", []):
        report = await _cycle(world)

    assert _of(report, "awaiting_approval") == [] and await _listings(world) == {}
    assert _rows(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]
    derivation = (await world.client.get_system_status()).publication_derivation[SITE]
    assert [item["reason"] for item in derivation["refusals"]] == ["no_settlement_option"]


async def test_automatic_mode_publishes_without_an_approval_and_records_none(tmp_path):
    async with publication_app(tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE) as world:
        world.pools.append(pool("broker-a", backing="unbacked"))

        report = await _cycle(world)

        assert report["counts"] == {"publish": 1}
        assert _of(report, "awaiting_approval") == []
        assert _rows(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]
        assert _rows(world, "SELECT COUNT(*) FROM publication_withdrawals") == [(0,)]


def _seed(world, key: str, digest: str, epoch: int, approved_at: str) -> None:
    with sqlite3.connect(world.db.db_path) as conn:
        conn.execute(
            "INSERT INTO publication_approvals VALUES (?, ?, ?, ?, ?)",
            (key, digest, epoch, _OPERATOR, approved_at),
        )


def _withdrawn(world, key: str, epoch: int, at: str) -> None:
    with sqlite3.connect(world.db.db_path) as conn:
        conn.execute(
            "INSERT INTO publication_withdrawals VALUES (?, ?, 0, ?)", (key, epoch, at)
        )


async def test_an_earlier_epochs_approval_is_pruned_once_its_withdrawal_is_past_the_limit(world):
    digest = "sha256:" + "a" * 64
    _seed(world, "k", digest, 0, "2020-01-01T00:00:00.000Z")
    _seed(world, "k", digest, 1, "2020-01-01T00:00:00.000Z")
    _withdrawn(world, "k", 1, "2020-06-01T00:00:00.000Z")

    with replaced_setting("capacity.publication_approval_retention_seconds", 3600):
        await _cycle(world)

    assert _rows(world, "SELECT epoch FROM publication_approvals") == [(1,)]
    assert _rows(world, "SELECT epoch FROM publication_withdrawals") == [(1,)]


async def test_an_old_approval_behind_a_recent_withdrawal_is_kept(world):
    recent = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    digest = "sha256:" + "b" * 64
    _seed(world, "k", digest, 0, "2020-01-01T00:00:00.000Z")
    _withdrawn(world, "k", 1, recent)

    with replaced_setting("capacity.publication_approval_retention_seconds", 3600):
        await _cycle(world)

    assert _rows(world, "SELECT epoch FROM publication_approvals") == [(0,)]


async def test_nothing_is_pruned_without_a_retention_limit(world):
    digest = "sha256:" + "c" * 64
    _seed(world, "k", digest, 0, "2020-01-01T00:00:00.000Z")
    _withdrawn(world, "k", 1, "2020-06-01T00:00:00.000Z")

    await _cycle(world)

    assert _rows(world, "SELECT epoch FROM publication_approvals") == [(0,)]


# -- a paused listing no registry holds, and carried successors ---------------


@pytest.fixture(params=["automatic", "operator"])
async def either_world(request, tmp_path):
    with replaced_setting("capacity.publication_approval", request.param):
        async with publication_app(
            tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
        ) as app:
            app.mode = request.param
            yield app


async def _publish_one(world) -> str:
    """One pool's listing, published in either mode (through its approval in
    `operator` mode)."""
    world.pools.append(pool("broker-a", backing="unbacked"))
    report = await _cycle(world)
    if world.mode == "operator":
        (awaiting,) = _of(report, "awaiting_approval")
        await _approve(world, awaiting)
        report = await _cycle(world)
    assert report["counts"] == {"publish": 1}
    (listing_id,) = await _listings(world)
    return listing_id


def _withheld(world, listing_id: str) -> None:
    """A listing no registry holds that its seller withheld: stored paused with
    no publication row, as a listing created paused is."""
    with sqlite3.connect(world.db.db_path) as conn:
        conn.execute("UPDATE listings SET paused = 1 WHERE listing_id = ?", (listing_id,))
        conn.execute("DELETE FROM publications WHERE listing_id = ?", (listing_id,))
    world.registries.sent.clear()


async def _approving_and_cycling(world) -> dict:
    """One cycle, approving a pending change first in `operator` mode."""
    report = await _cycle(world)
    if world.mode == "operator":
        for entry in _of(report, "awaiting_approval"):
            await _approve(world, entry)
        report = await _cycle(world)
    return report


async def test_a_listing_created_paused_is_refreshed_before_its_resume(either_world):
    world = either_world
    world.pools.append(pool("broker-a", backing="unbacked"))
    await world.client.admin_run_lifecycle_cycle("site-projections")
    created = await world.seller.create_listing(
        listing_resource={
            "pool_id": "broker-a", "gpu_model": "H100", "gpu_count": 1,
            "region": "us-east", "offering_mode": "vm", "sla": 99.0,
        },
        capacity_source={
            "site_id": SITE,
            "pool_id": "broker-a",
            "listing_shape": {"gpu": {"count": 1, "model": "H100"}},
        },
        settlements=[settlement_clause()],
        paused=True,
    )
    listing_id = created.listing_id
    assert world.registries.sent == []

    world.set_settlement_clauses([settlement_clause(rate="250")])
    refreshed = await _approving_and_cycling(world)

    assert [item["listing_id"] for item in _of(refreshed, "refresh")] == [listing_id]
    assert _of(refreshed, "fail") == []
    row = (await _listings(world))[listing_id]
    assert _escrow_rate(row) == "250"
    assert world.registries.sent == []

    resumed = await world.client.resume_listing(listing_id)

    assert resumed.paused is False
    published = world.registries.to("publish", listing_id)
    assert published and all(
        body["accepted_escrows"][0]["rates"][0]["value"] == "250" for _, body in published
    )


async def test_a_carried_paused_successor_publishes_only_on_its_sellers_resume(either_world):
    world = either_world
    listing_id = await _publish_one(world)
    _withheld(world, listing_id)
    carried_rate = _escrow_rate((await _listings(world))[listing_id])

    for _ in range(2):
        report = await _cycle(world)
        assert "publish" not in report["counts"] and "refresh" not in report["counts"]
    assert world.registries.sent == []

    await world.client.resume_listing(listing_id)

    published = world.registries.to("publish", listing_id)
    assert published and all(
        body["accepted_escrows"][0]["rates"][0]["value"] == carried_rate
        for _, body in published
    )


async def test_a_carried_successor_whose_terms_changed_publishes_carried_terms_and_awaits(
    tmp_path,
):
    with replaced_setting("capacity.publication_approval", "operator"):
        async with publication_app(
            tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
        ) as world:
            world.mode = "operator"
            listing_id = await _publish_one(world)
            carried_rate = _escrow_rate((await _listings(world))[listing_id])
            _withheld(world, listing_id)

            world.set_settlement_clauses([settlement_clause(rate="250")])
            report = await _cycle(world)
            assert [i["listing_id"] for i in _of(report, "awaiting_approval")] == [listing_id]
            assert world.registries.sent == []

            await world.client.resume_listing(listing_id)

            published = world.registries.to("publish", listing_id)
            assert published and all(
                body["accepted_escrows"][0]["rates"][0]["value"] == carried_rate
                for _, body in published
            )
            after = await _cycle(world)
            assert [i["listing_id"] for i in _of(after, "awaiting_approval")] == [listing_id]


async def test_a_seller_reopens_a_listing_at_its_stored_terms_and_a_carried_seller_closed_successor_waits_for_it(world):
    """A seller-closed listing, which a carry-over binds as a closed successor,
    is left alone by every cycle; its seller's reopen publishes its stored,
    approved terms though its source's terms have since changed, and the
    change is then reported awaiting approval."""
    listing_id, _ = await _approved_listing(world)
    await world.seller.close_listing(listing_id)
    world.registries.sent.clear()
    carried_rate = _escrow_rate((await _listings(world, status="closed"))[listing_id])

    world.set_settlement_clauses([settlement_clause(rate="250")])
    for _ in range(2):
        report = await _cycle(world)
        assert "reopen" not in report["counts"] and "publish" not in report["counts"]
    assert await _listings(world) == {}

    await world.client.resume_listing(listing_id)

    reopened = (await _listings(world))[listing_id]
    assert _escrow_rate(reopened) == carried_rate
    published = world.registries.to("publish", listing_id)
    assert published and all(
        body["accepted_escrows"][0]["rates"][0]["value"] == carried_rate
        for _, body in published
    )
    after = await _cycle(world)
    assert [i["listing_id"] for i in _of(after, "awaiting_approval")] == [listing_id]
    assert _escrow_rate((await _listings(world))[listing_id]) == carried_rate


async def test_a_sellers_create_publishes_at_once_in_operator_mode(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    await world.client.admin_run_lifecycle_cycle("site-projections")
    pooled = {"pool_id": "broker-a", "gpu_model": "H100", "gpu_count": 1,
              "region": "us-east", "offering_mode": "vm", "sla": 99.0}

    created = await world.seller.create_listing(
        listing_resource=pooled,
        capacity_source={
            "site_id": SITE,
            "pool_id": "broker-a",
            "listing_shape": {"gpu": {"count": 1, "model": "H100"}},
        },
        settlements=[settlement_clause(rate="90")],
    )

    row = (await _listings(world))[created.listing_id]
    assert _escrow_rate(row) == "90"
    assert world.registries.to("publish", created.listing_id)
    assert _rows(world, "SELECT COUNT(*) FROM publication_approvals") == [(0,)]


async def test_a_pool_recreated_without_backing_closes_its_listing_without_approval(tmp_path):
    """The recreated source admits none of the listing's options, so its payload
    is refused; the backing change closes the listing rather than holding it for
    the gate."""
    with replaced_setting("capacity.publication_approval", "operator"):
        async with publication_app(
            tmp_path,
            mechanism_fulfillment={"alkahest.v1": True, "arkhai.payments.v1": True},
        ) as world:
            world.pools.append(pool("broker-a", backing="backed"))
            (awaiting,) = _of(await _cycle(world), "awaiting_approval")
            await _approve(world, awaiting)
            assert (await _cycle(world))["counts"] == {"publish": 1}
            (listing_id,) = await _listings(world)

            world.pools[:] = [pool("broker-a", backing="unbacked")]
            report = await _cycle(world)

            assert [item["listing_id"] for item in _of(report, "close")] == [listing_id]
            assert await _listings(world) == {}
            assert _rows(world, "SELECT COUNT(*) FROM publication_withdrawals") == [(0,)]


# -- one listing's sends and local writes -------------------------------------

_BOUND = 10


class _Watched(ListingLocks):
    """Signals the next time a state lock or a send turn is asked for, once a
    test is watching for it."""

    def __init__(self) -> None:
        super().__init__()
        self.state_asked: asyncio.Event | None = None
        self.turn_asked: asyncio.Event | None = None
        self.turn_granted = asyncio.Event()

    def state(self, listing_id: str):
        if self.state_asked is not None:
            self.state_asked.set()
        return super().state(listing_id)

    def send_turn(self, listing_id: str):
        turn = super().send_turn(listing_id)
        if self.turn_asked is None:
            return turn
        self.turn_asked.set()
        return self._granting(turn)

    @contextlib.asynccontextmanager
    async def _granting(self, turn):
        async with turn:
            self.turn_granted.set()
            yield


def _hold_first_publish(world):
    """Hold the next publication a registry is sent until released; returns
    the events and the largest number of publications in flight at once."""
    held, release, flight = asyncio.Event(), asyncio.Event(), {"now": 0, "most": 0}
    send = world.registries.publish_listing_per_registry

    async def publish(*, payloads):
        flight["now"] += 1
        flight["most"] = max(flight["most"], flight["now"])
        try:
            if not held.is_set():
                held.set()
                await asyncio.wait_for(release.wait(), _BOUND)
            return await send(payloads=payloads)
        finally:
            flight["now"] -= 1

    world.registries.publish_listing_per_registry = publish
    return held, release, flight


async def _pending_change_approved(world, rate: str) -> None:
    world.set_settlement_clauses([settlement_clause(rate=rate)])
    (awaiting,) = _of(await _cycle(world), "awaiting_approval")
    await _approve(world, awaiting)


async def test_a_sellers_resume_waits_its_turn_and_sends_the_stored_terms(world):
    container.resolved_listing_locks = locks = _Watched()
    listing_id, _ = await _approved_listing(world)
    await _pending_change_approved(world, "250")
    world.registries.sent.clear()
    held, release, flight = _hold_first_publish(world)

    cycling = asyncio.create_task(_cycle(world))
    await asyncio.wait_for(held.wait(), _BOUND)
    locks.turn_asked = asyncio.Event()
    resuming = asyncio.create_task(world.client.resume_listing(listing_id))
    await asyncio.wait_for(locks.turn_asked.wait(), _BOUND)
    # Stored while the first send is held: the waiting send carries it.
    row = (await _listings(world))[listing_id]
    escrow = {**row["accepted_escrows"][0]}
    escrow["rates"] = [{**escrow["rates"][0], "value": "275"}]
    await world.db.update_listing(listing_id=listing_id, accepted_escrows=[escrow])
    release.set()
    await asyncio.wait_for(asyncio.gather(cycling, resuming), _BOUND)

    assert flight["most"] == 1
    sent = [
        body["accepted_escrows"][0]["rates"][0]["value"]
        for _, body in world.registries.to("publish", listing_id)
    ]
    assert sent[:2] == ["250", "250"] and sent[-2:] == ["275", "275"]


@pytest.mark.parametrize("closer", ["seller", "removal"])
async def test_a_close_and_a_removal_commit_while_a_send_is_held(world, closer):
    container.resolved_listing_locks = locks = _Watched()
    listing_id, key = await _approved_listing(world)
    await _pending_change_approved(world, "250")
    held, release, _ = _hold_first_publish(world)
    cycling = asyncio.create_task(_cycle(world))
    await asyncio.wait_for(held.wait(), _BOUND)

    gate = PublicationGate(
        mode=PublicationApprovalMode.OPERATOR,
        store=_store(world),
        report=PublicationCycleReport(),
        locks=locks,
    )
    if closer == "removal":
        await asyncio.wait_for(
            gate.closing(key, listing_id=listing_id, choices=SettlementChoices.REMOVED),
            _BOUND,
        )
        assert (await _store(world).withdrawal(key)).closed
        close = build_publication_runtime(
            world.db, registry_client_factory=_make_registry_client
        ).close(
            BoundListing(
                listing_id, await capacity_binding_for_listing(world.db, listing_id)
            ),
            closed_by="reconciliation",
        )
    else:
        close = world.seller.close_listing(listing_id)
    locks.turn_asked = asyncio.Event()
    closing = asyncio.create_task(close)
    await asyncio.wait_for(locks.turn_asked.wait(), _BOUND)

    assert listing_id in await _listings(world, status="closed")
    assert not cycling.done()
    release.set()
    await asyncio.wait_for(asyncio.gather(cycling, closing), _BOUND)
    assert world.registries.sent[-1][3]["status"] == "closed"


async def test_automatic_mode_takes_neither_lock(tmp_path):
    async with publication_app(tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE) as world:
        # Nothing may ask for them.
        container.resolved_listing_locks = None
        world.pools.append(pool("broker-a", backing="unbacked"))
        assert (await _cycle(world))["counts"] == {"publish": 1}
        (listing_id,) = await _listings(world)
        await world.seller.close_listing(listing_id)
        await world.client.resume_listing(listing_id)
        assert listing_id in await _listings(world)
        # As released: a publish, the close, then the reopen's publish and status.
        assert [
            (operation, body.get("status") if operation == "update" else None)
            for operation, url, _, body in world.registries.sent
            if url == REGISTRY_URLS[0]
        ] == [
            ("publish", None), ("update", "closed"),
            ("publish", None), ("update", "open"),
        ]


# -- withheld by evidence of acceptance ---------------------------------------


async def _gone_and_back(world) -> tuple[dict, dict]:
    """Withdraw the source and restore it, a cycle after each."""
    pools = list(world.pools)
    world.pools.clear()
    gone = await _cycle(world)
    assert await _listings(world) == {}
    world.pools.extend(pools)
    return gone, await _cycle(world)


def _published_to(world, listing_id: str) -> set[str]:
    return {url for url, _ in world.registries.to("publish", listing_id)}


def _closed_at(world, listing_id: str) -> set[str]:
    return {
        url
        for op, url, sent_id, body in world.registries.sent
        if op == "update" and sent_id == listing_id and body.get("status") == "closed"
    }


def _opened_at(world, listing_id: str) -> set[str]:
    return {
        url
        for op, url, sent_id, body in world.registries.sent
        if op == "update" and sent_id == listing_id and body.get("status") == "open"
    }


async def test_a_paused_listing_a_registry_accepted_follows_its_source(either_world):
    world = either_world
    listing_id = await _publish_one(world)
    await world.client.pause_listing(listing_id)
    world.registries.sent.clear()

    _, back = await _gone_and_back(world)

    assert [item["listing_id"] for item in _of(back, "reopen")] == [listing_id]
    assert _closed_at(world, listing_id) == set(REGISTRY_URLS)
    assert _published_to(world, listing_id) == set(REGISTRY_URLS)
    assert (await _listings(world))[listing_id]["paused"]

    world.registries.sent.clear()
    await world.client.resume_listing(listing_id)

    assert _published_to(world, listing_id) == set(REGISTRY_URLS)


@pytest.mark.parametrize("held", ["never-sent", "unknown-outcome", "legacy-failed"])
async def test_a_withheld_listing_is_maintained_locally_until_its_seller_resumes(
    either_world, held
):
    """Created paused, or carried over paused, it is stored alike, with no
    record (``never-sent``); a first send with no answer, or an older record
    left failed, shows no acceptance."""
    world = either_world
    listing_id = await _publish_one(world)
    _withheld(world, listing_id)
    if held == "unknown-outcome":
        world.registries.failing = {("publish", url) for url in REGISTRY_URLS}
        await world.client.resume_listing(listing_id)
        await world.client.pause_listing(listing_id)
        world.registries.failing = set()
        world.registries.sent.clear()
    if held == "legacy-failed":
        for url in REGISTRY_URLS:
            await world.db.upsert_publication(
                listing_id=listing_id,
                registry_url=url,
                payload={"listing_id": listing_id},
                status="failed",
                registry_assigned_id=None,
                last_error="no answer",
            )

    gone, back = await _gone_and_back(world)

    assert [item["listing_id"] for item in _of(gone, "close")] == [listing_id]
    assert [item["listing_id"] for item in _of(back, "reopen")] == [listing_id]
    assert listing_id in await _listings(world)
    assert _closed_at(world, listing_id) == set(REGISTRY_URLS)
    await _cycle(world)
    assert _published_to(world, listing_id) == set()

    await world.client.resume_listing(listing_id)

    assert _published_to(world, listing_id) == set(REGISTRY_URLS)
    # The registries took its close, so each is told it is open again.
    assert _opened_at(world, listing_id) == set(REGISTRY_URLS)


@pytest.mark.parametrize("mode", ["automatic", "operator"])
async def test_a_withheld_listing_is_narrowed_with_nothing_sent(tmp_path, mode):
    with replaced_setting("capacity.publication_approval", mode):
        async with publication_app(
            tmp_path,
            mechanism_fulfillment={"alkahest.v1": False, "contact-exchange.v1": False},
            contacts={SITE: SITE_CONTACTS[SITE]},
        ) as world:
            world.mode = mode
            world.set_settlement_clauses([settlement_clause(), contact_clause()])
            listing_id = await _publish_one(world)
            _withheld(world, listing_id)
            assert len((await _listings(world))[listing_id]["settlement_options"]) == 2

            world.composition.alkahest_blocker = _RULED_OUT
            await _cycle(world)

            row = (await _listings(world))[listing_id]
            assert len(row["settlement_options"]) == 1
            assert row["accepted_escrows"] == []
            assert world.registries.sent == []


async def test_a_legacy_acceptance_outlives_a_resend_with_no_answer(either_world):
    world = either_world
    listing_id = await _publish_one(world)
    await world.client.pause_listing(listing_id)
    with sqlite3.connect(world.db.db_path) as conn:
        conn.execute("UPDATE publications SET published_payload_json = NULL")
        conn.executemany(
            "INSERT INTO publication_acceptances (listing_id, registry_url) "
            "VALUES (?, ?)",
            [(listing_id, url) for url in REGISTRY_URLS],
        )
    world.registries.failing = {("publish", url) for url in REGISTRY_URLS}
    world.set_settlement_clauses([settlement_clause(rate="250")])
    await _approving_and_cycling(world)
    world.registries.sent.clear()

    await _cycle(world)

    assert _published_to(world, listing_id) == set(REGISTRY_URLS)


# -- readiness is judged over the listing's own chains ------------------------


async def test_a_chain_no_option_settles_on_holds_and_withdraws_nothing(world):
    listing_id, key = await _approved_listing(world)
    storefront_config.CHAINS["unused"] = ChainConfig(
        name="unused", rpc_url="http://unused.test", chain_id=1
    )
    world.composition.chain_blockers = {"unused": _RULED_OUT}
    world.set_settlement_clauses([settlement_clause(rate="250")])

    report = await _cycle(world)

    assert [item["listing_id"] for item in _of(report, "awaiting_approval")] == [listing_id]
    assert _of(report, "hold") == []
    assert _rows(world, "SELECT COUNT(*) FROM publication_withdrawals") == [(0,)]

    world.composition.chain_blockers = {"anvil": _UNREACHED}
    held = await _cycle(world)

    assert _of(held, "awaiting_approval") == []
    assert [item["reason"] for item in _of(held, "hold")] == ["settlement_mechanism_unknown"]


# -- a seller who removes every settlement choice -----------------------------

_REMOVALS = {"emptied": {"settlements": []}, "deleted": {}}


def _hinted(pricing) -> dict:
    return pool("broker-a", backing="unbacked", pricing=pricing)


async def _published_from_hint(world) -> tuple[str, str]:
    """A listing priced by its pool's hint alone."""
    world.set_settlement_clauses([])
    world.pools.append(_hinted({"settlements": [settlement_clause()]}))
    (awaiting,) = _of(await _cycle(world), "awaiting_approval")
    await _approve(world, awaiting)
    assert (await _cycle(world))["counts"] == {"publish": 1}
    (listing_id,) = await _listings(world)
    return listing_id, awaiting["derivation_key"]


@pytest.mark.parametrize("blocker", [None, _UNREACHED], ids=["ready", "unknown"])
@pytest.mark.parametrize("removal", sorted(_REMOVALS))
async def test_removing_every_choice_closes_until_a_fresh_approval(world, removal, blocker):
    listing_id, key = await _published_from_hint(world)
    world.composition.alkahest_blocker = blocker
    world.pools[:] = [_hinted(_REMOVALS[removal])]

    report = await _cycle(world)

    assert await _listings(world) == {}
    assert [item["reason"] for item in _of(report, "refuse")] == ["no_settlement_option"]
    assert (await _store(world).withdrawal(key)).closed

    world.composition.alkahest_blocker = None
    world.pools[:] = [_hinted({"settlements": [settlement_clause()]})]
    returned = await _cycle(world)

    # The digest approved before the removal does not reopen it.
    (awaiting,) = _of(returned, "awaiting_approval")
    assert await _listings(world) == {}
    await _approve(world, awaiting)
    await _cycle(world)
    assert list(await _listings(world)) == [listing_id]


async def test_a_withheld_listing_returns_from_a_removal_with_its_mark_cleared(world):
    listing_id, key = await _published_from_hint(world)
    _withheld(world, listing_id)
    world.pools[:] = [_hinted(_REMOVALS["emptied"])]
    await _cycle(world)
    assert (await _store(world).withdrawal(key)).closed

    world.pools[:] = [_hinted({"settlements": [settlement_clause()]})]
    (awaiting,) = _of(await _cycle(world), "awaiting_approval")
    await _approve(world, awaiting)
    await _cycle(world)

    assert list(await _listings(world)) == [listing_id]
    assert not (await _store(world).withdrawal(key)).closed
    assert world.registries.to("publish", listing_id) == []


@pytest.mark.parametrize(
    "pricing, reason",
    [
        ({"gpu": "H100"}, "settlement_clauses_unreadable"),
        ({"settlements": "all"}, "settlement_clauses_unreadable"),
        ({"gpu": {"H100": "rates"}}, "settlement_clauses_unreadable"),
        ("rates", "settlement_clauses_unreadable"),
        ({"settlements": [{"mechanism": "alkahest.v1"}]}, "payload_unbuildable"),
    ],
    ids=[
        "wrong-shaped-container", "wrong-shaped-list", "wrong-shaped-model",
        "wrong-shaped-pricing", "uncompilable",
    ],
)
async def test_what_cannot_be_read_closes_nothing(world, pricing, reason):
    listing_id, _ = await _published_from_hint(world)
    world.pools[:] = [_hinted(pricing)]

    report = await _cycle(world)

    assert list(await _listings(world)) == [listing_id]
    reasons = [item["reason"] for item in report["actions"] if "reason" in item]
    assert reason in reasons
    assert _rows(world, "SELECT COUNT(*) FROM publication_withdrawals") == [(0,)]


async def test_a_clause_naming_a_disabled_mechanism_is_no_removal(world):
    listing_id, _ = await _published_from_hint(world)
    # This storefront composes no contact exchange.
    world.pools[:] = [_hinted({"settlements": [contact_clause()]})]

    report = await _cycle(world)

    # The stored option is still admitted, so the listing is held.
    assert [item["reason"] for item in report["actions"] if "reason" in item] == ["no_settlement_option"]
    assert list(await _listings(world)) == [listing_id]
    assert _rows(world, "SELECT closed FROM publication_withdrawals WHERE closed = 1") == []


async def test_a_partial_removal_awaits_approval(world):
    world.set_settlement_clauses([])
    both = [settlement_clause(), settlement_clause(rate="200")]
    world.pools.append(_hinted({"settlements": both}))
    (awaiting,) = _of(await _cycle(world), "awaiting_approval")
    await _approve(world, awaiting)
    await _cycle(world)
    (listing_id,) = await _listings(world)
    world.pools[:] = [_hinted({"settlements": both[:1]})]

    report = await _cycle(world)

    assert [item["listing_id"] for item in _of(report, "awaiting_approval")] == [listing_id]
    assert len((await _listings(world))[listing_id]["accepted_escrows"]) == 2


async def test_an_interrupted_close_completes_while_its_pool_is_held(world):
    listing_id, key = await _approved_listing(world)
    await _store(world).raise_epoch(key, close=True)
    world.pools[:] = [pool("broker-a", backing="unbacked", listing_shapes="unreadable")]

    report = await _cycle(world)

    assert [item["listing_id"] for item in _of(report, "close")] == [listing_id]
    assert await _listings(world) == {}


async def test_an_interrupted_close_that_fails_is_reported(world):
    listing_id, key = await _approved_listing(world)
    await _store(world).raise_epoch(key, close=True)
    write = world.db.update_listing

    async def failing(**fields):
        if fields.get("status") == "closed":
            raise sqlite3.OperationalError("database is locked")
        return await write(**fields)

    world.db.update_listing = failing

    report = await _cycle(world)

    assert [(i["listing_id"], i["reason"]) for i in _of(report, "fail")] == [
        (listing_id, "local_close_failed")
    ]


# -- reopens outside the cycle ------------------------------------------------


@pytest.fixture(params=["automatic", "operator"])
async def backed_world(request, tmp_path):
    with replaced_setting("capacity.publication_approval", request.param):
        async with publication_app(tmp_path) as app:
            app.mode = request.param
            container.resolved_listing_locks = _Watched()
            yield app


@pytest.fixture
async def operator_backed_world(tmp_path):
    with replaced_setting("capacity.publication_approval", "operator"):
        async with publication_app(tmp_path) as app:
            app.mode = "operator"
            container.resolved_listing_locks = _Watched()
            yield app


async def _taken(world) -> tuple[str, str, str]:
    """A published backed listing whose capacity is reserved, so reconciliation
    holds it closed: its ID, key and reservation."""
    world.pools.append(pool("broker-a", backing="backed"))
    world.site.add_resource("broker-a-res", 1, attributes={"region": "us-east", "gpu_model": "H100"})
    report = await _cycle(world)
    if world.mode == "operator":
        (awaiting,) = _of(report, "awaiting_approval")
        await _approve(world, awaiting)
        await _cycle(world)
    (listing_id,) = await _listings(world)
    key = (await world.db.load_listing_binding(listing_id=listing_id)).derivation_key
    reserved = await world.client.admin_reserve_capacity(
        required_attributes={}, listing_id=listing_id
    )
    assert await _listings(world) == {}
    world.registries.sent.clear()
    return listing_id, key, reserved.capacity_reservation_id


async def _by_capacity_event(world, listing_id: str, reservation: str) -> list[str]:
    binding = await capacity_binding_for_listing(world.db, listing_id)
    await container.resolved_capacity_runtime.release(
        binding, capacity_reservation_id=reservation
    )
    await world.client.admin_run_lifecycle_cycle("capacity-events")
    return list(await _listings(world))


async def _by_released_route(world, listing_id: str, reservation: str) -> list[str]:
    released = await world.service.notify_capacity_released(reservation, site_id=SITE)
    return released["reopened_listing_ids"]


async def _by_failure_release(world, listing_id: str, reservation: str) -> list[str]:
    result = await apply_fulfillment_failure_policy(
        world.db,
        FulfillmentFailureContext(
            listing_id=listing_id,
            capacity_reservation_id=reservation,
            reason="provisioning_error",
            source="test",
        ),
        capacity=container.resolved_capacity_runtime,
        site_projections=world.site_projections,
    )
    return result.reopened_listing_ids


_PATHS = {
    "capacity-event": _by_capacity_event,
    "released-route": _by_released_route,
    "failure-release": _by_failure_release,
}


@pytest.fixture
def failure_releases():
    with replaced_setting("fulfillment.failure_policy.actions", ["release_capacity"]):
        yield


@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_capacity_coming_back_reopens_at_unchanged_terms(
    backed_world, failure_releases, path
):
    listing_id, _, reservation = await _taken(backed_world)
    closed = (await _listings(backed_world, status="closed"))[listing_id]

    assert await _PATHS[path](backed_world, listing_id, reservation) == [listing_id]

    reopened = (await _listings(backed_world))[listing_id]
    assert reopened["accepted_escrows"] == closed["accepted_escrows"]
    # The capacity event publishes at once; the other two leave it to convergence.
    if path == "capacity-event":
        assert _published_to(backed_world, listing_id) == set(REGISTRY_URLS)


@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_a_marked_key_is_left_closed_outside_the_cycle(
    operator_backed_world, failure_releases, path
):
    listing_id, key, reservation = await _taken(operator_backed_world)
    await _store(operator_backed_world).raise_epoch(key, close=True)

    assert await _PATHS[path](operator_backed_world, listing_id, reservation) == []
    assert await _listings(operator_backed_world) == {}
    assert operator_backed_world.registries.to("publish", listing_id) == []


@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_a_withdrawal_waits_for_a_reopen_already_writing(
    operator_backed_world, failure_releases, path
):
    world = operator_backed_world
    listing_id, key, reservation = await _taken(world)
    locks = container.resolved_listing_locks
    writing, release, epochs = asyncio.Event(), asyncio.Event(), []
    write = world.db.update_listing

    async def held_write(**fields):
        if fields.get("status") == "open":
            writing.set()
            await asyncio.wait_for(release.wait(), _BOUND)
            epochs.append((await _store(world).withdrawal(key)).epoch)
        return await write(**fields)

    world.db.update_listing = held_write
    reopening = asyncio.create_task(_PATHS[path](world, listing_id, reservation))
    await asyncio.wait_for(writing.wait(), _BOUND)
    locks.state_asked = asyncio.Event()
    gate = PublicationGate(
        mode=PublicationApprovalMode.OPERATOR,
        store=_store(world),
        report=PublicationCycleReport(),
        locks=locks,
    )
    withdrawing = asyncio.create_task(
        gate.closing(key, listing_id=listing_id, choices=SettlementChoices.REMOVED)
    )
    await asyncio.wait_for(locks.state_asked.wait(), _BOUND)
    release.set()
    await asyncio.wait_for(asyncio.gather(reopening, withdrawing), _BOUND)

    assert epochs == [0]
    assert (await _store(world).withdrawal(key)).closed


@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_a_reopen_waits_for_a_withdrawal_already_writing(
    operator_backed_world, failure_releases, path
):
    world = operator_backed_world
    listing_id, key, reservation = await _taken(world)
    locks = container.resolved_listing_locks

    # The withdrawal holds the state lock across its mark, as the gate's does.
    async with locks.state(listing_id):
        locks.state_asked = asyncio.Event()
        reopening = asyncio.create_task(_PATHS[path](world, listing_id, reservation))
        await asyncio.wait_for(locks.state_asked.wait(), _BOUND)
        await _store(world).raise_epoch(key, close=True)

    assert await asyncio.wait_for(reopening, _BOUND) == []
    assert await _listings(world) == {}


async def test_an_override_nobody_can_read_closes_nothing(world):
    listing_id, _ = await _published_from_hint(world)
    with sqlite3.connect(world.db.db_path) as conn:
        conn.execute(
            "INSERT INTO pool_overrides (site_id, pool_id, offering_mode, settlements) "
            "VALUES (?, 'broker-a', 'vm', 'not json')",
            (SITE,),
        )
    world.pools[:] = [_hinted({})]

    report = await _cycle(world)

    assert list(await _listings(world)) == [listing_id]
    assert _of(report, "refuse") == []
    assert [item["reason"] for item in _of(report, "hold")] == [
        "listing_shapes_unreadable"
    ]
    assert _rows(world, "SELECT COUNT(*) FROM publication_withdrawals") == [(0,)]


async def test_a_projection_not_held_closes_nothing(tmp_path):
    with replaced_setting("capacity.publication_approval", "operator"):
        async with publication_app(
            tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
        ) as first:
            listing_id, _ = await _published_from_hint(first)
        async with publication_app(
            tmp_path,
            mechanism_fulfillment=_UNBACKED_PUBLISHABLE,
            unreachable_sites=(SITE,),
        ) as restarted:
            restarted.set_settlement_clauses([])

            report = await _cycle(restarted)

            assert [item["reason"] for item in _of(report, "hold")] == [
                "site_projection_unknown"
            ]
            assert list(await _listings(restarted)) == [listing_id]
            assert _rows(
                restarted, "SELECT COUNT(*) FROM publication_withdrawals"
            ) == [(0,)]


@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_a_withheld_listing_reopens_outside_the_cycle_with_nothing_sent(
    backed_world, failure_releases, path
):
    listing_id, _, reservation = await _taken(backed_world)
    _withheld(backed_world, listing_id)

    assert await _PATHS[path](backed_world, listing_id, reservation) == [listing_id]
    assert list(await _listings(backed_world)) == [listing_id]
    assert backed_world.registries.to("publish", listing_id) == []
