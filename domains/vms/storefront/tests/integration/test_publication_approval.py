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

import sqlite3
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

import pytest
from market_capacity_publication import SQLitePublicationApprovalStore
from market_settlement_runtime import ReadinessBlocker

from tests._settings_overrides import replaced_setting
from tests.fixtures.publication_cycle import validate_cycle_report
from tests.publication_app import SITE, pool, publication_app, settlement_clause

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
    listing_id = await _publish_one(world)
    _withheld(world, listing_id)

    world.set_settlement_clauses([settlement_clause(rate="250")])
    refreshed = await _approving_and_cycling(world)

    assert [item["listing_id"] for item in _of(refreshed, "refresh")] == [listing_id]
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
