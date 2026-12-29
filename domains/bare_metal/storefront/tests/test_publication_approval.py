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

import asyncio
from functools import partial
import json
import sqlite3
from contextlib import nullcontext
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import injected_time
import pytest
from arkhai_bare_metal.fixtures.publication_view import DEFAULT_GPU_MODEL
from market_capacity_publication import (
    RESOURCE_POOL,
    ListingLocks,
    PublicationApprovalMode,
    SettlementChoices,
    SQLitePublicationApprovalStore,
)
from market_identity import create_signer

from arkhai_bare_metal_storefront.listing_controls import (
    close_listing_as_seller,
    resume_listing,
)
from arkhai_bare_metal_storefront.pool_overrides import compile_publication_clauses
from arkhai_bare_metal_storefront.publication_approval import (
    BareMetalPublicationApproval,
)
from arkhai_bare_metal_storefront.publication_composition import (
    publication_payload_builder,
)
from arkhai_bare_metal_storefront.publication_terms import (
    ConfiguredTerms,
    held_pool_view,
)
from test_publication_cycle import (
    CONFIGURED_CLAUSES,
    CONFIGURED_CLAUSES_RAW,
    CONTACT_CLAUSE,
    CONTACT_ELSEWHERE,
    NO_ORACLE,
    REGISTRY_URL,
    RecordingRegistries,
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
    forget_fields,
    db,  # noqa: F401 - the migrated storefront database fixture
    member,
    pool,
    unbacked_member,
    unbacked_pool,
    unprobed_chain,
    projections_over,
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
    # The cycle reads the same configured clauses the payload builder does.
    storefront.default_clauses = clauses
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


# -- what a seller's sources state, and what a cycle does with it -------------

#: A pool's own stated clauses, which the storefront configures none beneath.
HINT = [CONFIGURED_CLAUSES_RAW[0]]


def _hinted(pricing: Any = None) -> dict[str, Any]:
    tags = {} if pricing is None else {"pricing": pricing}
    return pool("pool-1", member("r1", "pool-1"), policy_tags=tags)


async def _published_from_hint(storefront: Storefront, hint: Any = None) -> str:
    """Publish a listing whose only clauses its pool's hint states."""
    _publishing(storefront, anvil_alkahest(SIGNER), ())
    storefront.sites["site-a"].serve(
        _hinted({"settlements": hint if hint is not None else HINT})
    )
    return await _approved_listing(storefront)


def _hook(storefront: Storefront, site_view: Any = None) -> BareMetalPublicationApproval:
    """The hook as the storefront would build it to judge one stored listing."""
    return BareMetalPublicationApproval(
        composition=lambda: storefront.composition,
        sqlite_client=storefront.db,
        republish=None,
        listing_state=lambda _listing_id: nullcontext(),
        site_view=site_view
        or (lambda site: storefront.projections.view(site, RESOURCE_POOL)),
        configured=ConfiguredTerms(default_clauses=storefront.default_clauses),
    )


async def _stored_choices(storefront: Storefront, listing_id: str) -> SettlementChoices:
    calls = storefront.sites["site-a"].calls
    listing = await storefront.db.load_listing(listing_id=listing_id)
    answer = await _hook(storefront).listing_choices(listing)
    assert storefront.sites["site-a"].calls == calls
    return answer


REMOVED_SOURCES = {
    "emptied": {"settlements": []},
    "deleted": None,
}

UNREADABLE_SOURCES = {
    "pricing": "not-a-mapping",
    "family": {"gpu": "not-a-mapping"},
    "model": {"gpu": {DEFAULT_GPU_MODEL: "not-a-mapping"}},
    "pool-clauses": {"settlements": "not-a-list"},
    "model-clauses": {"gpu": {DEFAULT_GPU_MODEL: {"settlements": "not-a-list"}}},
}


@pytest.mark.parametrize("unknown", [False, True], ids=["ready", "unknown-mechanism"])
@pytest.mark.parametrize("source", list(REMOVED_SOURCES))
async def test_a_removal_closes_without_approval(storefront, source, unknown):
    listing_id = await _published_from_hint(storefront)
    assert await _stored_choices(storefront, listing_id) is SettlementChoices.STATED
    if unknown:
        _publishing(
            storefront, anvil_alkahest(SIGNER, chain_probe=unprobed_chain()), ()
        )
    storefront.sites["site-a"].serve(_hinted(REMOVED_SOURCES[source]))

    report = await storefront.run()

    assert await _stored_choices(storefront, listing_id) is SettlementChoices.REMOVED
    assert closes(report) == {listing_id: "no_settlement_option"}
    assert _row(storefront, listing_id)["status"] == "closed"
    assert _epochs(storefront) == [(1, 1)]


@pytest.mark.parametrize("unknown", [False, True], ids=["ready", "unknown-mechanism"])
@pytest.mark.parametrize("source", list(REMOVED_SOURCES))
async def test_a_listing_closed_for_a_removal_returns_only_on_a_new_approval(
    storefront, source, unknown
):
    listing_id = await _published_from_hint(storefront)
    if unknown:
        _publishing(
            storefront, anvil_alkahest(SIGNER, chain_probe=unprobed_chain()), ()
        )
    storefront.sites["site-a"].serve(_hinted(REMOVED_SOURCES[source]))
    await storefront.run()
    if unknown:
        _publishing(storefront, anvil_alkahest(SIGNER), ())
    storefront.sites["site-a"].serve(_hinted({"settlements": HINT}))

    returned = await storefront.run()
    (entry,) = _awaiting(returned)
    assert _row(storefront, listing_id)["status"] == "closed"
    assert entry["epoch"] == 1

    await _approve(storefront, entry)
    await storefront.run()

    assert _row(storefront, listing_id)["status"] == "open"
    assert _epochs(storefront) == [(1, 0)]


@pytest.mark.parametrize("source", list(UNREADABLE_SOURCES))
async def test_a_source_nobody_can_read_closes_nothing(storefront, source):
    listing_id = await _published_from_hint(storefront)
    storefront.sites["site-a"].serve(_hinted(UNREADABLE_SOURCES[source]))

    report = await storefront.run()

    assert await _stored_choices(storefront, listing_id) is SettlementChoices.UNREADABLE
    assert [item["reason"] for item in actions(report, "hold")] == [
        "settlement_clauses_unreadable"
    ]
    assert closes(report) == {}
    assert _row(storefront, listing_id)["status"] == "open"
    assert _epochs(storefront) == []


async def test_an_override_nobody_can_read_closes_nothing(storefront):
    listing_id = await _published_from_hint(storefront)
    with sqlite3.connect(storefront.db.db_path) as conn:
        conn.execute(
            "INSERT INTO pool_overrides (site_id, pool_id, offering_mode, terms) "
            "VALUES ('site-a', 'pool-1', 'bare_metal', '{not json')"
        )

    report = await storefront.run()

    assert await _stored_choices(storefront, listing_id) is SettlementChoices.UNREADABLE
    assert [item["reason"] for item in actions(report, "hold")] == [
        "pool_override_unreadable"
    ]
    assert closes(report) == {}
    assert _row(storefront, listing_id)["status"] == "open"


async def test_a_stored_listing_whose_site_is_not_held_proves_nothing(storefront):
    listing_id = await _published_from_hint(storefront)
    restarted = Storefront(storefront.db, storefront.sites)
    _publishing(restarted, anvil_alkahest(SIGNER), ())

    listing = await storefront.db.load_listing(listing_id=listing_id)
    answer = await _hook(restarted).listing_choices(listing)
    report = await restarted.run(poll=False)

    assert answer is SettlementChoices.UNREADABLE
    assert [item["reason"] for item in actions(report, "hold")] == [
        "site_projection_unknown"
    ]
    assert closes(report) == {}
    assert _row(storefront, listing_id)["status"] == "open"


async def test_a_clause_that_cannot_be_compiled_leaves_the_listing(storefront):
    listing_id = await _published_from_hint(storefront)
    storefront.sites["site-a"].serve(
        _hinted({"settlements": [{"mechanism": "alkahest.v1"}]})
    )

    report = await storefront.run()

    assert [item["reason"] for item in actions(report, "refuse")] == [
        "payload_unbuildable"
    ]
    assert closes(report) == {}
    assert _row(storefront, listing_id)["status"] == "open"


async def test_clauses_naming_only_a_disabled_mechanism_hold_the_listing(storefront):
    listing_id = await _published_from_hint(storefront)
    storefront.sites["site-a"].serve(_hinted({"settlements": [CONTACT_CLAUSE]}))

    report = await storefront.run()

    assert [item["reason"] for item in actions(report, "hold")] == [
        "no_settlement_option"
    ]
    assert closes(report) == {}
    assert _row(storefront, listing_id)["status"] == "open"


async def test_a_partial_removal_waits_for_approval(storefront):
    _publishing(
        storefront, _alkahest_and_contact(SIGNER, contact=CONTACT_HERE), ()
    )
    storefront.sites["site-a"].serve(
        _hinted({"settlements": [*HINT, CONTACT_CLAUSE]})
    )
    listing_id = await _approved_listing(storefront)
    storefront.sites["site-a"].serve(_hinted({"settlements": HINT}))

    report = await storefront.run()

    assert len(_awaiting(report)) == 1
    assert _mechanisms(storefront, listing_id) == [
        "alkahest.v1", "contact-exchange.v1",
    ]


async def test_a_marked_open_listing_closes_at_the_next_cycle(storefront):
    listing_id = await _approved_listing(storefront)
    key = _approval_rows(storefront)[0][0]
    # A stop between the mark and the close leaves this, with nothing changed.
    await _store(storefront).raise_epoch(key, close=True)

    preview = await storefront.run(dry_run=True)
    assert closes(preview) == {listing_id: "no_settlement_option"}
    assert _row(storefront, listing_id)["status"] == "open"

    report = await storefront.run()

    assert closes(report) == {listing_id: "no_settlement_option"}
    assert _row(storefront, listing_id)["status"] == "closed"


# -- one listing's sends take turns --------------------------------------------


class _SignallingLocks(ListingLocks):
    """The storefront's locks, saying when a second send turn is asked for."""

    def __init__(self) -> None:
        super().__init__()
        self.turns = 0
        self.second_turn = asyncio.Event()

    def send_turn(self, listing_id: str):
        self.turns += 1
        if self.turns == 2:
            self.second_turn.set()
        return super().send_turn(listing_id)


class _HeldRegistries(RecordingRegistries):
    """Holds the next publication until the test releases it."""

    def __init__(self) -> None:
        super().__init__()
        self.hold = False
        self.holding = asyncio.Event()
        self.release = asyncio.Event()

    async def publish_listing_per_registry(self, *, payloads):
        if self.hold:
            self.hold = False
            self.holding.set()
            await asyncio.wait_for(self.release.wait(), timeout=10)
        return await super().publish_listing_per_registry(payloads=payloads)


async def _held_refresh(storefront: Storefront) -> tuple[str, Any, asyncio.Task]:
    """A listing whose approved rate change a cycle is publishing, held."""
    listing_id = await _approved_listing(storefront)
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))
    (entry,) = _awaiting(await storefront.run())
    await _approve(storefront, entry)
    storefront.locks = _SignallingLocks()
    registries = storefront.registries = _HeldRegistries()
    registries.hold = True
    cycle = asyncio.create_task(storefront.run())
    await asyncio.wait_for(registries.holding.wait(), timeout=10)
    runtime = replace(
        _settling_runtime(
            storefront.db, SIGNER, storefront.composition, _clauses("2"),
            sites=("site-a",),
        ),
        publication_approval_mode=PublicationApprovalMode.OPERATOR,
        listing_locks=storefront.locks,
        registry_configuration=SimpleNamespace(
            urls=(REGISTRY_URL,), client_factory=lambda _signer: registries
        ),
    )
    return listing_id, runtime, cycle


async def test_a_resume_waits_for_the_cycles_send_and_sends_the_stored_terms(
    storefront,
):
    listing_id, runtime, cycle = await _held_refresh(storefront)
    registries = storefront.registries

    resume = asyncio.create_task(resume_listing(runtime, listing_id))
    await asyncio.wait_for(storefront.locks.second_turn.wait(), timeout=10)
    assert registries.sent == []

    registries.release.set()
    await asyncio.wait_for(asyncio.gather(cycle, resume), timeout=10)

    sends = [body for operation, _, _, body in registries.sent if operation == "publish"]
    assert len(sends) == 2
    assert sends[1]["settlement_options"] == _row(storefront, listing_id)[
        "settlement_options"
    ]


async def test_a_resume_waiting_its_turn_sends_terms_stored_while_it_waited(storefront):
    listing_id, runtime, cycle = await _held_refresh(storefront)
    registries = storefront.registries
    resume = asyncio.create_task(resume_listing(runtime, listing_id))
    await asyncio.wait_for(storefront.locks.second_turn.wait(), timeout=10)
    (escrow,) = _row(storefront, listing_id)["accepted_escrows"]
    newer = {**escrow, "rates": [{**escrow["rates"][0], "value": "7"}]}
    await storefront.db.update_listing(listing_id=listing_id, accepted_escrows=[newer])

    registries.release.set()
    await asyncio.wait_for(asyncio.gather(cycle, resume), timeout=10)

    sends = [body for operation, _, _, body in registries.sent if operation == "publish"]
    held, *after = [body["accepted_escrows"] for body in sends]
    assert held != [newer]
    assert after and all(entries == [newer] for entries in after)


async def test_a_sellers_close_commits_while_a_send_is_held(storefront):
    listing_id, runtime, cycle = await _held_refresh(storefront)
    registries = storefront.registries

    close = asyncio.create_task(close_listing_as_seller(runtime, listing_id))
    await asyncio.wait_for(storefront.locks.second_turn.wait(), timeout=10)
    assert _row(storefront, listing_id)["status"] == "closed"
    assert registries.sent == []

    registries.release.set()
    await asyncio.wait_for(asyncio.gather(cycle, close), timeout=10)

    assert [operation for operation, _ in registries.operations()][-1] == "closed"


async def test_a_removal_closes_while_a_send_is_held(storefront):
    listing_id, _runtime, cycle = await _held_refresh(storefront)
    registries = storefront.registries
    # A removal reaches no send turn before it has closed locally, so a second
    # cycle over the emptied source is what commits it beside the held one.
    storefront.sites["site-a"].serve(
        _hinted({"settlements": []})
    )
    removal = asyncio.create_task(storefront.run())
    await asyncio.wait_for(storefront.locks.second_turn.wait(), timeout=10)
    assert _row(storefront, listing_id)["status"] == "closed"

    registries.release.set()
    await asyncio.wait_for(asyncio.gather(cycle, removal), timeout=10)

    assert [operation for operation, _ in registries.operations()][-1] == "closed"


async def test_a_paused_listing_is_refreshed_and_published_as_before(storefront):
    listing_id = await _approved_listing(storefront)
    await storefront.db.set_listing_paused(listing_id=listing_id, paused=True)
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))
    (entry,) = _awaiting(await storefront.run())
    await _approve(storefront, entry)

    report = await storefront.run()

    assert [item["listing_id"] for item in actions(report, "refresh")] == [listing_id]
    assert ("publish", listing_id) in storefront.registries.operations()


@pytest.mark.parametrize("delivery", ["cycle", "resume"])
@pytest.mark.parametrize("record", ["first-send-unanswered", "legacy"])
async def test_a_paused_listing_whose_registry_outcome_is_unknown_is_still_sent_to(
    storefront, record, delivery
):
    """A paused listing no registry is known to hold is published to again, so
    that a registry holding an earlier send cannot keep older terms."""
    if record == "first-send-unanswered":
        storefront.registries.failing = {("publish", REGISTRY_URL)}
    listing_id = await _approved_listing(storefront)
    await storefront.db.set_listing_paused(listing_id=listing_id, paused=True)
    if record == "legacy":
        with sqlite3.connect(storefront.db.db_path) as conn:
            conn.execute("UPDATE publications SET published_payload_json = NULL")
            conn.execute(
                "INSERT INTO publication_acceptances (listing_id, registry_url) "
                "VALUES (?, ?)",
                (listing_id, REGISTRY_URL),
            )
    storefront.registries.failing = {("publish", REGISTRY_URL)}
    _publishing(storefront, anvil_alkahest(SIGNER), _clauses("2"))
    (entry,) = _awaiting(await storefront.run())
    await _approve(storefront, entry)
    await storefront.run()
    storefront.registries.failing = set()

    if delivery == "cycle":
        await storefront.run()
    else:
        storefront.registries.sent.clear()
        registries = storefront.registries
        runtime = replace(
            _settling_runtime(
                storefront.db, SIGNER, storefront.composition, _clauses("2"),
                sites=("site-a",),
            ),
            publication_approval_mode=PublicationApprovalMode.OPERATOR,
            listing_locks=storefront.locks,
            registry_configuration=SimpleNamespace(
                urls=(REGISTRY_URL,), client_factory=lambda _signer: registries
            ),
        )
        await resume_listing(runtime, listing_id)

    sent = [body for operation, _, _, body in storefront.registries.sent
            if operation == "publish"]
    assert sent
    assert sent[-1]["settlement_options"] == _row(storefront, listing_id)[
        "settlement_options"
    ]
    assert sent[-1]["accepted_escrows"][0]["rates"] == _row(storefront, listing_id)[
        "accepted_escrows"
    ][0]["rates"]


async def test_an_approved_rate_change_adds_no_identity_field(storefront):
    storefront.sites["site-a"].serve(_priced(_rate("12.50")))
    storefront.registries.urls = [REGISTRY_URL, "https://second.example"]
    listing_id = await _approved_listing(storefront)
    forget_fields(storefront.db, listing_id, "host_id", "capacity_backing")
    storefront.sites["site-a"].serve(_priced(_rate("9.00")))
    (entry,) = _awaiting(await storefront.run())
    await _approve(storefront, entry)

    await storefront.run()

    stored = _row(storefront, listing_id)["listing_resource"]
    assert stored["asking_rate"]["amount"] == "9.00"
    assert "host_id" not in stored and stored["capacity_backing"] == "backed"
    bodies = {
        url: body
        for operation, url, _, body in storefront.registries.sent
        if operation == "publish"
    }
    assert set(bodies) == {REGISTRY_URL, "https://second.example"}
    for body in bodies.values():
        assert "host_id" not in body["listing_resource"]
        assert body["listing_resource"]["capacity_backing"] == "backed"


async def test_a_listing_of_a_site_no_longer_configured_proves_no_removal(storefront):
    """Nothing is held for it, so its sources state nothing of its clauses."""
    listing_id = await _approved_listing(storefront)
    elsewhere = projections_over({"site-b": Site()}, wakes=storefront.wakes)
    hook = _hook(storefront, partial(held_pool_view, elsewhere))
    listing = await storefront.db.load_listing(listing_id=listing_id)

    assert await hook.listing_choices(listing) is SettlementChoices.UNREADABLE
