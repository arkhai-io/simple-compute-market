"""Bare-metal publication under ``[capacity].publication_approval = "operator"``.

Library integration over the publication cycle tests' world: a real storefront
database and held projection state, real Alkahest and contact-exchange
compositions and the production payload builder, with the site authority and the
registry doubled. An approval is recorded through the approval store at the
digest an ``awaiting_approval`` entry reports, as the approve route records it.

Every principal and seller contact here is a development value that must never
be used on a public network.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta
from typing import Any

import injected_time
import pytest
from market_capacity_publication import (
    PublicationApprovalMode,
    SQLitePublicationApprovalStore,
)
from market_identity import create_signer

from arkhai_bare_metal_storefront.pool_overrides import compile_publication_clauses
from arkhai_bare_metal_storefront.publication_composition import (
    publication_payload_builder,
)
from test_publication_cycle import (
    CONFIGURED_CLAUSES,
    CONFIGURED_CLAUSES_RAW,
    CONTACT_CLAUSE,
    CONTACT_ELSEWHERE,
    NO_ORACLE,
    Site,
    Storefront,
    Terms,
    _alkahest_and_contact,
    _override,
    _priced,
    _rate,
    _settling_runtime,
    actions,
    alkahest_publication,
    anvil_alkahest,
    closes,
    db,  # noqa: F401 - the migrated storefront database fixture
    member,
    pool,
    unbacked_member,
    unbacked_pool,
    unprobed_chain,
)

pytestmark = pytest.mark.asyncio

SIGNER = create_signer("ed25519", b"\x21" * 32)

#: Contact exchange configured for ``site-a``, so its listings carry an option.
CONTACT_HERE = {
    **CONTACT_ELSEWHERE,
    "origins": {"site-a": {"contact_payload": {"email": "sales@seller.invalid"}}},
}


def _clauses(rate: str = "1"):
    return compile_publication_clauses([{**CONFIGURED_CLAUSES_RAW[0], "rate": rate}])


def _both_clauses(rate: str = "1"):
    return compile_publication_clauses(
        [{**CONFIGURED_CLAUSES_RAW[0], "rate": rate}, CONTACT_CLAUSE]
    )


@pytest.fixture
def alkahest_cache(tmp_path, monkeypatch):
    """The anvil deal token cached where the Alkahest option builder reads it."""
    alkahest_publication(tmp_path, monkeypatch, SIGNER)


@pytest.fixture
def storefront(db, alkahest_cache) -> Storefront:  # noqa: F811
    storefront = Storefront(db, {"site-a": Site(pool("pool-1", member("r1", "pool-1")))})
    storefront.approval_mode = PublicationApprovalMode.OPERATOR
    _publishing(storefront, anvil_alkahest(SIGNER), CONFIGURED_CLAUSES)
    return storefront


def _publishing(storefront: Storefront, composition: Any, clauses: Any) -> None:
    """Configure the storefront's settlement composition and publication
    clauses, as a restart with them would."""
    storefront.composition = composition
    storefront.terms = publication_payload_builder(
        _settling_runtime(
            storefront.db, SIGNER, composition, clauses, sites=("site-a", "site-b")
        )
    )


def _both(storefront: Storefront, *, rate: str = "1", contact: Any = CONTACT_HERE,
          chain_probe: Any = None) -> None:
    _publishing(
        storefront,
        _alkahest_and_contact(SIGNER, contact=contact, chain_probe=chain_probe),
        _both_clauses(rate),
    )


def _store(storefront: Storefront) -> SQLitePublicationApprovalStore:
    return SQLitePublicationApprovalStore(storefront.db.db_path)


def _awaiting(report: dict[str, Any]) -> list[dict[str, Any]]:
    return actions(report, "awaiting_approval")


async def _approve(storefront: Storefront, entry: dict[str, Any]) -> None:
    await _store(storefront).record_approval(
        entry["derivation_key"],
        entry.get("pending_digest") or entry["terms_digest"],
        epoch=entry["epoch"],
        approved_by="operator",
    )


async def _approved_listing(storefront: Storefront) -> str:
    """Publish the one candidate through its approval; return the listing ID."""
    (entry,) = _awaiting(await storefront.run())
    await _approve(storefront, entry)
    report = await storefront.run()
    (published,) = actions(report, "publish")
    return published["listing_id"]


def _row(storefront: Storefront, listing_id: str) -> dict[str, Any]:
    with sqlite3.connect(storefront.db.db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT status, listing_resource, settlement_options, accepted_escrows "
            "FROM listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
    return {
        "status": row["status"],
        "listing_resource": json.loads(row["listing_resource"]),
        "settlement_options": json.loads(row["settlement_options"]),
        "accepted_escrows": json.loads(row["accepted_escrows"]),
    }


def _mechanisms(storefront: Storefront, listing_id: str) -> list[str]:
    return sorted(
        option["settlement"]["schema"]
        for option in _row(storefront, listing_id)["settlement_options"]
    )


def _approval_rows(storefront: Storefront) -> list[tuple]:
    with sqlite3.connect(storefront.db.db_path) as conn:
        return conn.execute(
            "SELECT derivation_key, terms_digest, epoch FROM publication_approvals"
        ).fetchall()


def _epochs(storefront: Storefront) -> list[tuple]:
    with sqlite3.connect(storefront.db.db_path) as conn:
        return conn.execute(
            "SELECT epoch, closed FROM publication_withdrawals"
        ).fetchall()


# -- new candidates ----------------------------------------------------------


async def test_a_new_candidate_awaits_approval_and_publishes_once_on_it(storefront):
    first = await storefront.run()
    (entry,) = _awaiting(first)

    assert storefront.listings() == {}
    assert storefront.registries.operations() == []
    assert (entry["site_id"], entry["pool_id"], entry["physical_resource_id"]) == (
        "site-a", "pool-1", "r1",
    )
    assert entry["terms"]["terms_document"] == 1
    assert first["counts"].get("publish") is None
    assert storefront.derivation.latest()["site-a"]["awaiting_approval"]

    await _approve(storefront, entry)
    await _approve(storefront, entry)
    published = await storefront.run()
    repeated = await storefront.run()

    assert [item["reason"] if "reason" in item else None
            for item in actions(published, "awaiting_approval")] == []
    assert published["counts"] == {"publish": 1}
    assert repeated["counts"] == {}
    assert len(storefront.listings()) == 1
    assert len(_approval_rows(storefront)) == 1


async def test_a_restart_before_approval_publishes_nothing(storefront):
    await storefront.run()

    restarted = Storefront(storefront.db, storefront.sites)
    restarted.approval_mode = PublicationApprovalMode.OPERATOR
    _publishing(restarted, anvil_alkahest(SIGNER), CONFIGURED_CLAUSES)
    report = await restarted.run()

    assert restarted.listings() == {}
    assert restarted.registries.operations() == []
    assert len(_awaiting(report)) == 1


async def test_an_approval_of_terms_that_then_changed_publishes_nothing(storefront):
    (previewed,) = _awaiting(await storefront.run(dry_run=True))
    await _approve(storefront, previewed)
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))

    report = await storefront.run()

    (current,) = _awaiting(report)
    assert current["terms_digest"] != previewed["terms_digest"]
    assert storefront.listings() == {}
    assert storefront.registries.operations() == []


async def test_repeated_previews_report_the_same_entries_and_change_nothing(storefront):
    """A preview reports each candidate awaiting approval and each listing's
    pending change, and records no listing, approval, or epoch."""
    first = _awaiting(await storefront.run(dry_run=True))
    assert len(first) == 1
    assert _awaiting(await storefront.run(dry_run=True)) == first
    assert storefront.listings() == {}
    assert _approval_rows(storefront) == [] and _epochs(storefront) == []

    listing_id = await _approved_listing(storefront)
    before = _row(storefront, listing_id)
    rows = _approval_rows(storefront)
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))

    pending = _awaiting(await storefront.run(dry_run=True))

    assert _awaiting(await storefront.run(dry_run=True)) == pending
    assert [item["listing_id"] for item in pending] == [listing_id]
    assert storefront.registries.operations() == []
    assert _row(storefront, listing_id) == before
    assert _approval_rows(storefront) == rows and _epochs(storefront) == []


async def test_a_candidate_with_an_unknown_admissible_mechanism_is_held(storefront):
    """One ready and one unknown mechanism: held, never offered for approval."""
    _both(storefront, chain_probe=unprobed_chain())

    report = await storefront.run()

    assert _awaiting(report) == []
    (hold,) = actions(report, "hold")
    assert hold["reason"] == "settlement_mechanism_unknown"
    assert hold["mechanisms"] == ["alkahest.v1"]
    assert storefront.listings() == {}


async def test_an_unbuildable_candidate_is_held_and_consumes_no_approval(storefront):
    (entry,) = _awaiting(await storefront.run())
    await _approve(storefront, entry)

    async def broken(_candidate):
        raise ValueError("payload cannot be built")

    storefront.terms = broken
    report = await storefront.run()

    (refusal,) = actions(report, "refuse")
    assert refusal["reason"] == "payload_unbuildable"
    assert storefront.listings() == {}
    assert len(_approval_rows(storefront)) == 1


# -- changes to a published listing ------------------------------------------


async def test_a_changed_rate_keeps_the_approved_terms_until_approved(storefront):
    listing_id = await _approved_listing(storefront)
    before = _row(storefront, listing_id)
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))

    report = await storefront.run()

    (entry,) = _awaiting(report)
    assert entry["listing_id"] == listing_id
    assert entry["approved_digest"] != entry["pending_digest"]
    assert "settlement_options" in entry["fields"]
    assert _row(storefront, listing_id) == before
    assert storefront.registries.operations() == []

    await _approve(storefront, entry)
    applied = await storefront.run()

    assert [item["listing_id"] for item in actions(applied, "refresh")] == [listing_id]
    assert _row(storefront, listing_id)["settlement_options"] != before["settlement_options"]


async def test_a_changed_and_a_removed_declared_rate_each_await_approval(storefront):
    site = storefront.sites["site-a"]
    site.serve(_priced(_rate("12.50")))
    listing_id = await _approved_listing(storefront)

    for declared in (_priced(_rate("13.00")), _priced()):
        site.serve(declared)
        report = await storefront.run()

        (entry,) = _awaiting(report)
        assert entry["fields"] == ["asking_rate"]
        rate = _row(storefront, listing_id)["listing_resource"]["asking_rate"]["amount"]
        assert storefront.registries.operations() == []
        await _approve(storefront, entry)
        applied = await storefront.run()
        assert actions(applied, "refresh")
        assert (
            _row(storefront, listing_id)["listing_resource"]
            .get("asking_rate", {})
            .get("amount")
        ) != rate


async def test_a_corrected_declaration_closes_without_approval_and_awaits_its_successor(
    storefront,
):
    listing_id = await _approved_listing(storefront)
    storefront.sites["site-a"].serve(pool("pool-1", member(
        "r1", "pool-1", attributes={"gpu_model": "H100"},
    )))

    report = await storefront.run()

    assert closes(report) == {listing_id: "source_gone"}
    (entry,) = _awaiting(report)
    assert "listing_id" not in entry
    assert len(storefront.listings()) == 1


async def test_a_withdrawn_source_closes_without_approval(storefront):
    listing_id = await _approved_listing(storefront)
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))
    storefront.sites["site-a"].serve(pool("pool-1", member("r1", "pool-1", enabled=False)))

    report = await storefront.run()

    assert closes(report) == {listing_id: "source_gone"}
    assert _row(storefront, listing_id)["status"] == "closed"


async def test_a_pool_recreated_unbacked_closes_without_approval(storefront):
    listing_id = await _approved_listing(storefront)
    storefront.sites["site-a"].serve(
        unbacked_pool(unbacked_member("r1", pool_id="pool-1"), pool_id="pool-1")
    )

    report = await storefront.run()

    assert _row(storefront, listing_id)["status"] == "closed"
    assert _awaiting(report) == [] and storefront.registries.operations() == [
        ("closed", listing_id)
    ]


async def test_a_backed_listing_reopens_at_unchanged_terms_without_approval(storefront):
    listing_id = await _approved_listing(storefront)
    site = storefront.sites["site-a"]
    site.serve(pool("pool-1", member("r1", "pool-1", available=False)))
    await storefront.run()
    assert _row(storefront, listing_id)["status"] == "closed"

    site.serve(pool("pool-1", member("r1", "pool-1")))
    report = await storefront.run()

    assert [item["listing_id"] for item in actions(report, "reopen")] == [listing_id]
    assert _awaiting(report) == []
    assert _row(storefront, listing_id)["status"] == "open"


async def test_a_listing_reconciliation_closed_reopens_at_its_approved_terms(storefront):
    listing_id = await _approved_listing(storefront)
    approved = _row(storefront, listing_id)["settlement_options"]
    site = storefront.sites["site-a"]
    site.serve(pool("pool-1", member("r1", "pool-1", available=False)))
    await storefront.run()
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))

    site.serve(pool("pool-1", member("r1", "pool-1")))
    report = await storefront.run()

    assert _row(storefront, listing_id)["status"] == "open"
    assert _row(storefront, listing_id)["settlement_options"] == approved
    assert [item["listing_id"] for item in _awaiting(report)] == [listing_id]


async def test_the_successor_of_a_corrected_declaration_publishes_on_approval(storefront):
    listing_id = await _approved_listing(storefront)
    storefront.sites["site-a"].serve(pool("pool-1", member(
        "r1", "pool-1", attributes={"gpu_model": "H100"},
    )))
    (entry,) = _awaiting(await storefront.run())

    await _approve(storefront, entry)
    report = await storefront.run()

    (published,) = actions(report, "publish")
    assert published["listing_id"] != listing_id


async def test_supply_moving_to_backed_closes_and_awaits_the_backed_candidate(storefront):
    _publishing(storefront, _alkahest_and_contact(SIGNER, contact=CONTACT_HERE),
                _both_clauses())
    storefront.sites["site-a"].serve(
        unbacked_pool(unbacked_member("r1", pool_id="pool-1"), pool_id="pool-1")
    )
    listing_id = await _approved_listing(storefront)

    storefront.sites["site-a"].serve(pool("pool-2", member("r1", "pool-2")))
    report = await storefront.run()

    assert closes(report) == {listing_id: "source_gone"}
    (entry,) = _awaiting(report)
    assert "listing_id" not in entry and entry["pool_id"] == "pool-2"
    assert len(storefront.listings()) == 1

    await _approve(storefront, entry)
    published = await storefront.run()

    assert published["counts"] == {"publish": 1}


async def test_an_override_change_awaits_approval(storefront):
    listing_id = await _approved_listing(storefront)

    await _override(storefront.db, asking_rates=[_rate("9.00")])
    report = await storefront.run()

    (entry,) = _awaiting(report)
    assert (entry["listing_id"], entry["fields"]) == (listing_id, ["asking_rate"])
    assert storefront.registries.operations() == []


async def test_another_pools_approved_listing_is_maintained_while_a_candidate_waits(
    storefront,
):
    site = storefront.sites["site-a"]
    listing_id = await _approved_listing(storefront)
    second = pool("pool-2", member("r2", "pool-2"))
    site.serve(pool("pool-1", member("r1", "pool-1")), second)
    (waiting,) = _awaiting(await storefront.run())

    site.serve(pool("pool-1", member("r1", "pool-1", available=False)), second)
    closing = await storefront.run()
    site.serve(pool("pool-1", member("r1", "pool-1")), second)
    reopening = await storefront.run()

    assert waiting["pool_id"] == "pool-2"
    assert closes(closing) == {listing_id: "unavailable"}
    assert [item["listing_id"] for item in actions(reopening, "reopen")] == [listing_id]
    assert len(_awaiting(reopening)) == 1


async def test_a_listing_whose_site_is_not_held_is_held_without_approval(storefront):
    listing_id = await _approved_listing(storefront)
    restarted = Storefront(storefront.db, storefront.sites)
    restarted.approval_mode = PublicationApprovalMode.OPERATOR
    _publishing(restarted, anvil_alkahest(SIGNER), _clauses("2"))
    restarted.sites["site-a"].fail()

    report = await restarted.run()

    assert _row(restarted, listing_id)["status"] == "open"
    assert _awaiting(report) == [] and restarted.registries.operations() == []
    assert len(_approval_rows(restarted)) == 1


async def test_a_seller_removing_an_option_still_admitted_awaits_approval(storefront):
    _both(storefront)
    listing_id = await _approved_listing(storefront)
    before = _row(storefront, listing_id)

    _publishing(
        storefront, _alkahest_and_contact(SIGNER, contact=CONTACT_HERE), _clauses()
    )
    report = await storefront.run()

    (entry,) = _awaiting(report)
    assert entry["listing_id"] == listing_id
    assert _row(storefront, listing_id) == before
    assert _epochs(storefront) == []


async def test_a_change_waits_out_an_unknown_mechanism_and_then_names_both_options(
    storefront,
):
    _both(storefront)
    listing_id = await _approved_listing(storefront)
    _both(storefront, rate="2", chain_probe=unprobed_chain())
    assert _awaiting(await storefront.run()) == []

    _both(storefront, rate="2")
    report = await storefront.run()

    (entry,) = _awaiting(report)
    assert entry["listing_id"] == listing_id
    assert sorted(
        option["settlement"]["schema"] for option in entry["terms"]["settlement_options"]
    ) == ["alkahest.v1", "contact-exchange.v1"]


# -- ruled-out options and held mechanisms -----------------------------------


async def test_a_ruled_out_option_is_withdrawn_while_a_rate_change_waits(storefront):
    _both(storefront)
    listing_id = await _approved_listing(storefront)
    both = _mechanisms(storefront, listing_id)
    assert both == ["alkahest.v1", "contact-exchange.v1"]
    approved_options = _row(storefront, listing_id)["settlement_options"]

    _both(storefront, rate="2", contact=CONTACT_ELSEWHERE)
    report = await storefront.run()

    assert _mechanisms(storefront, listing_id) == ["alkahest.v1"]
    assert _row(storefront, listing_id)["settlement_options"] == [
        option for option in approved_options
        if option["settlement"]["schema"] == "alkahest.v1"
    ]
    (entry,) = _awaiting(report)
    assert entry["listing_id"] == listing_id
    assert _epochs(storefront) == [(1, 0)]
    (refreshed,) = actions(report, "refresh")
    assert refreshed["reason"] == "settlement_option_withdrawn"

    # The contact returns with the original rate: the digest approved before
    # the withdrawal authorizes nothing, so the option awaits approval again.
    _both(storefront)
    returned = await storefront.run()

    (again,) = _awaiting(returned)
    assert _mechanisms(storefront, listing_id) == ["alkahest.v1"]
    await _approve(storefront, again)
    await storefront.run()
    assert _mechanisms(storefront, listing_id) == both


async def test_a_listing_closed_for_no_option_reopens_only_on_a_fresh_approval(storefront):
    listing_id = await _approved_listing(storefront)

    _publishing(storefront, anvil_alkahest(SIGNER, section=NO_ORACLE), CONFIGURED_CLAUSES)
    closed = await storefront.run()

    assert closes(closed) == {listing_id: "no_settlement_option"}
    assert _epochs(storefront) == [(1, 1)]

    _publishing(storefront, anvil_alkahest(SIGNER), CONFIGURED_CLAUSES)
    ready = await storefront.run()

    assert _row(storefront, listing_id)["status"] == "closed"
    (entry,) = _awaiting(ready)
    assert entry["listing_id"] == listing_id

    await _approve(storefront, entry)
    reopened = await storefront.run()

    assert [item["listing_id"] for item in actions(reopened, "reopen")] == [listing_id]
    assert _row(storefront, listing_id)["status"] == "open"
    assert _epochs(storefront) == [(1, 0)]


async def test_an_unknown_mechanism_holds_a_pending_change_with_no_awaiting_entry(storefront):
    _both(storefront)
    listing_id = await _approved_listing(storefront)
    before = _row(storefront, listing_id)

    _both(storefront, rate="2", chain_probe=unprobed_chain())
    report = await storefront.run()

    assert _awaiting(report) == []
    (hold,) = actions(report, "hold")
    assert hold["reason"] == "settlement_mechanism_unknown"
    assert _row(storefront, listing_id) == before
    assert storefront.registries.operations() == []
    assert _epochs(storefront) == []


async def test_an_unknown_mechanism_keeps_its_option_while_another_is_ruled_out(storefront):
    _both(storefront)
    listing_id = await _approved_listing(storefront)

    _both(storefront, contact=CONTACT_ELSEWHERE, chain_probe=unprobed_chain())
    report = await storefront.run()

    assert _mechanisms(storefront, listing_id) == ["alkahest.v1"]
    assert _row(storefront, listing_id)["accepted_escrows"]
    assert _awaiting(report) == []


# -- automatic mode and retention --------------------------------------------


async def test_automatic_mode_publishes_and_records_nothing(storefront):
    storefront.approval_mode = PublicationApprovalMode.AUTOMATIC

    report = await storefront.run()

    assert report["counts"] == {"publish": 1}
    assert _awaiting(report) == []
    assert _approval_rows(storefront) == [] and _epochs(storefront) == []


@pytest.mark.parametrize(
    "approval_age, withdrawal_age, kept",
    [(30, 20, False), (30, 1, True), (1, 20, False)],
    ids=["old-withdrawal", "recent-withdrawal", "recent-approval-old-withdrawal"],
)
async def test_the_cycle_prunes_by_the_latest_withdrawals_age(
    storefront, approval_age, withdrawal_age, kept
):
    def at(days_ago: int) -> SQLitePublicationApprovalStore:
        instant = injected_time.now_datetime() - timedelta(days=days_ago)
        return SQLitePublicationApprovalStore(storefront.db.db_path, clock=lambda: instant)

    key = "storefront-derivation.v1:pruned"
    await at(approval_age).record_approval(key, "sha256:" + "1" * 64, epoch=0, approved_by="operator")
    await at(withdrawal_age).raise_epoch(key)
    await at(0).record_approval(key, "sha256:" + "2" * 64, epoch=1, approved_by="operator")
    storefront.approval_retention_seconds = 10 * 86400
    storefront.terms = Terms()

    await storefront.run()

    assert [epoch for _, _, epoch in _approval_rows(storefront)] == ([0, 1] if kept else [1])
    assert _epochs(storefront) == [(1, 0)]
