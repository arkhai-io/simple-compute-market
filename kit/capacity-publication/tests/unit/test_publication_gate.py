"""The terms digest and the publication gate's decisions.

Unit level: the gate runs over an in-memory approval store and terms built as a
domain's hook would build them; nothing touches a database or a storefront.
"""

from __future__ import annotations

import hashlib
import json
from functools import partial

import operator_doubles as operator
import pytest
from approval_doubles import MemoryStore

from market_capacity_publication import (
    AWAITING_APPROVAL,
    DISPUTE_AUTHORITIES_UNREAD,
    SETTLEMENT_MECHANISM_UNKNOWN,
    ApprovedTerms,
    CandidateTerms,
    GateAction,
    ListingLocks,
    PublicationApprovalMode,
    PublicationCycleReport,
    PublicationGate,
    SettlementChoices,
    TermsDocument,
    WithdrawalState,
    is_terms_digest,
    terms_digest,
)

OPERATOR = PublicationApprovalMode.OPERATOR
AUTOMATIC = PublicationApprovalMode.AUTOMATIC
KEY = "derivation-key-1"
SOURCE = {"site_id": "site-a", "pool_id": "gpu"}


# -- the terms digest -----------------------------------------------------------


def test_a_document_carries_its_version_and_digests_its_canonical_json() -> None:
    terms = TermsDocument.of({"asking_rate": "2.10", "pool_id": "gpu"})

    assert terms.document == {"asking_rate": "2.10", "pool_id": "gpu", "terms_document": 1}
    canonical = json.dumps(terms.document, sort_keys=True, separators=(",", ":")).encode()
    assert terms.digest == "sha256:" + hashlib.sha256(canonical).hexdigest()


def test_key_order_and_number_encoding_leave_a_digest_unchanged() -> None:
    first = TermsDocument.of({"a": 1, "b": {"y": 2.0, "x": [1, 2]}})
    second = TermsDocument.of({"b": {"x": [1.0, 2], "y": 2}, "a": 1.0})

    assert first.digest == second.digest


def test_a_changed_term_changes_the_digest() -> None:
    assert (
        TermsDocument.of({"asking_rate": "2.10"}).digest
        != TermsDocument.of({"asking_rate": "2.40"}).digest
    )


def test_a_domain_may_not_name_the_version_member() -> None:
    with pytest.raises(ValueError):
        TermsDocument.of({"terms_document": 2})


@pytest.mark.parametrize(
    "value",
    [
        "sha256:" + "A" * 64,
        "sha256:" + "a" * 63,
        "sha256:" + "a" * 65,
        "sha512:" + "a" * 64,
        "a" * 64,
        " sha256:" + "a" * 64,
        None,
        7,
    ],
)
def test_a_digest_of_any_other_form_fails_the_check(value: object) -> None:
    assert not is_terms_digest(value)


def test_a_document_digest_passes_the_check() -> None:
    assert is_terms_digest(terms_digest({"terms_document": 1}))


# -- the gate -------------------------------------------------------------------


def _terms(rate: str = "2.10", options: tuple[str, ...] = ("escrow", "payments")) -> TermsDocument:
    return TermsDocument.of({"pool_id": "gpu", "asking_rate": rate, "settlement_options": list(options)})


def _approved(
    stored: TermsDocument, *, keep: tuple[str, ...] | None = None, hold: str | None = None
) -> ApprovedTerms:
    """A listing's approved terms as a hook classifies them: ``keep`` are the
    options it keeps, every other one ruled out."""
    options = list(stored.document["settlement_options"])
    kept = options if keep is None else [option for option in options if option in keep]
    narrowed = stored if kept == options else TermsDocument.of({
        **{name: value for name, value in stored.document.items() if name != "terms_document"},
        "settlement_options": kept,
    })
    return ApprovedTerms(
        approved=stored,
        narrowed=narrowed,
        remaining_options=len(kept),
        ruled_out=tuple(option for option in options if option not in kept),
        hold=hold,
        detail={"mechanisms": ["payments"]} if hold else {},
    )


async def _gate(store: MemoryStore, *, mode=OPERATOR, dry_run: bool = False):
    """A gate that has read the epochs, as a cycle does before it derives."""
    report = PublicationCycleReport(dry_run=dry_run)
    gate = PublicationGate(mode=mode, store=store, report=report)
    await gate.read_epochs()
    return gate, report


async def _listing(gate, approved, fresh, *, is_open: bool = True):
    return await gate.listing(
        KEY, listing_id="lst_1", is_open=is_open, approved=approved, fresh=fresh, source=SOURCE
    )


async def test_operator_mode_needs_a_store() -> None:
    with pytest.raises(ValueError):
        PublicationGate(mode=OPERATOR, store=None, report=PublicationCycleReport())


async def test_a_new_candidate_awaits_approval_with_its_terms_and_digest() -> None:
    store = MemoryStore()
    gate, report = await _gate(store)
    fresh = CandidateTerms(_terms())

    decision = await gate.candidate(KEY, fresh, source=SOURCE)

    assert decision.action is GateAction.HOLD and decision.awaiting
    (entry,) = report.of(AWAITING_APPROVAL)
    assert entry["derivation_key"] == KEY
    assert entry["terms_digest"] == fresh.terms.digest
    assert entry["terms"] == dict(fresh.terms.document)
    assert entry["site_id"] == "site-a" and entry["pool_id"] == "gpu"


async def test_a_new_candidate_publishes_once_its_digest_is_approved() -> None:
    store = MemoryStore()
    fresh = CandidateTerms(_terms())
    store.approve(KEY, fresh.terms)
    gate, report = await _gate(store)

    decision = await gate.candidate(KEY, fresh, source=SOURCE)

    assert decision.action is GateAction.APPLY
    assert report.actions == []


async def test_an_approval_of_other_terms_publishes_nothing() -> None:
    store = MemoryStore()
    store.approve(KEY, _terms("2.10"))
    gate, report = await _gate(store)

    decision = await gate.candidate(KEY, CandidateTerms(_terms("2.40")), source=SOURCE)

    assert decision.action is GateAction.HOLD
    assert report.of(AWAITING_APPROVAL)[0]["terms_digest"] == _terms("2.40").digest


async def test_a_new_candidate_with_an_unknown_mechanism_is_held_not_offered() -> None:
    store = MemoryStore()
    fresh = CandidateTerms(
        _terms(), hold=SETTLEMENT_MECHANISM_UNKNOWN, detail={"mechanisms": ["payments"]}
    )
    store.approve(KEY, fresh.terms)
    gate, report = await _gate(store)

    decision = await gate.candidate(KEY, fresh, source=SOURCE)

    assert decision.action is GateAction.HOLD
    assert decision.reason == SETTLEMENT_MECHANISM_UNKNOWN
    assert report.of(AWAITING_APPROVAL) == []
    (hold,) = report.of("hold")
    assert hold["reason"] == SETTLEMENT_MECHANISM_UNKNOWN
    assert hold["mechanisms"] == ["payments"]
    assert hold["derivation_key"] == KEY


async def test_unchanged_terms_apply_without_approval() -> None:
    """A reopen at unchanged terms, a refresh disclosing only the backing, and a
    principal rotation each leave the digest as stored."""
    gate, report = await _gate(MemoryStore())
    stored = _terms()

    for is_open in (True, False):
        decision = await _listing(gate, _approved(stored), CandidateTerms(stored), is_open=is_open)
        assert decision.action is GateAction.APPLY
    assert report.actions == []


async def test_a_changed_term_keeps_the_approved_terms_and_awaits_approval() -> None:
    store = MemoryStore()
    gate, report = await _gate(store)
    stored, fresh = _terms("2.10"), _terms("2.40")

    open_decision = await _listing(gate, _approved(stored), CandidateTerms(fresh))
    closed_decision = await _listing(gate, _approved(stored), CandidateTerms(fresh), is_open=False)

    assert open_decision.action is GateAction.KEEP and open_decision.awaiting
    assert closed_decision.action is GateAction.KEEP
    entry = report.of(AWAITING_APPROVAL)[0]
    assert entry["listing_id"] == "lst_1"
    assert entry["approved_digest"] == stored.digest
    assert entry["pending_digest"] == fresh.digest
    assert entry["fields"] == ["asking_rate"]
    assert entry["terms"]["asking_rate"] == "2.40"
    assert store.raises == []


async def test_a_changed_term_applies_once_its_digest_is_approved() -> None:
    store = MemoryStore()
    fresh = _terms("2.40")
    store.approve(KEY, fresh)
    gate, report = await _gate(store)

    decision = await _listing(gate, _approved(_terms("2.10")), CandidateTerms(fresh))

    assert decision.action is GateAction.APPLY
    assert report.actions == []


async def test_a_ruled_out_option_is_withdrawn_while_a_rate_change_waits() -> None:
    store = MemoryStore()
    gate, report = await _gate(store)
    stored = _terms("2.10")
    approved = _approved(stored, keep=("escrow",))
    fresh = _terms("2.40", ("escrow",))

    decision = await _listing(gate, approved, CandidateTerms(fresh))

    assert decision.action is GateAction.NARROW
    assert decision.terms is approved
    assert store.raises == [(KEY, False)]
    (entry,) = report.of(AWAITING_APPROVAL)
    assert entry["approved_digest"] == approved.narrowed.digest
    assert entry["pending_digest"] == fresh.digest
    assert entry["fields"] == ["asking_rate"]


async def test_a_withdrawal_already_matching_the_fresh_terms_reports_nothing_waiting() -> None:
    store = MemoryStore()
    gate, report = await _gate(store)
    approved = _approved(_terms(), keep=("escrow",))

    decision = await _listing(gate, approved, CandidateTerms(approved.narrowed))

    assert decision.action is GateAction.NARROW
    assert report.of(AWAITING_APPROVAL) == []


async def test_a_withdrawal_applies_fresh_terms_an_approval_of_the_current_epoch_names() -> None:
    store = MemoryStore()
    fresh = _terms("2.40", ("escrow",))
    store.approve(KEY, fresh)
    gate, _ = await _gate(store)

    decision = await _listing(gate, _approved(_terms(), keep=("escrow",)), CandidateTerms(fresh))

    assert decision.action is GateAction.APPLY
    assert store.raises == [(KEY, False)]


async def test_a_listing_with_no_option_left_closes_with_its_key_marked() -> None:
    store = MemoryStore()
    gate, _ = await _gate(store)

    decision = await _listing(gate, _approved(_terms(), keep=()), None)

    assert decision.action is GateAction.CLOSE
    assert store.raises == [(KEY, True)]
    assert store.states[KEY].closed


async def test_a_ruled_out_option_beside_an_unknown_one_is_withdrawn_and_the_change_held() -> None:
    store = MemoryStore()
    gate, report = await _gate(store)
    approved = _approved(
        _terms(options=("escrow", "payments", "rated")), keep=("escrow", "payments"),
        hold=SETTLEMENT_MECHANISM_UNKNOWN,
    )

    decision = await _listing(gate, approved, CandidateTerms(_terms("2.40", ("escrow",))))

    assert decision.action is GateAction.NARROW
    assert decision.reason == SETTLEMENT_MECHANISM_UNKNOWN
    assert approved.narrowed.document["settlement_options"] == ["escrow", "payments"]
    assert report.of(AWAITING_APPROVAL) == []
    assert report.of("hold")[0]["reason"] == SETTLEMENT_MECHANISM_UNKNOWN
    assert store.raises == [(KEY, False)]


@pytest.mark.parametrize("reason", [SETTLEMENT_MECHANISM_UNKNOWN, DISPUTE_AUTHORITIES_UNREAD])
async def test_a_held_change_reports_no_awaiting_entry_and_withdraws_nothing(reason: str) -> None:
    store = MemoryStore()
    fresh = _terms("2.40", ("escrow",))
    store.approve(KEY, fresh)
    gate, report = await _gate(store)

    decision = await _listing(gate, _approved(_terms(), hold=reason), CandidateTerms(fresh))

    assert decision.action is GateAction.HOLD
    assert decision.reason == reason
    assert report.of(AWAITING_APPROVAL) == []
    (hold,) = report.of("hold")
    assert hold["reason"] == reason and hold["listing_id"] == "lst_1"
    assert store.raises == []


async def test_a_fresh_derivation_held_for_an_unread_registry_holds_the_listing() -> None:
    gate, report = await _gate(MemoryStore())

    decision = await _listing(
        gate, _approved(_terms()),
        CandidateTerms(_terms("2.40"), hold=DISPUTE_AUTHORITIES_UNREAD, detail={"registries": ["r"]}),
    )

    assert decision.action is GateAction.HOLD
    assert report.of("hold")[0]["registries"] == ["r"]


async def test_a_returning_option_needs_a_fresh_approval_at_a_digest_approved_before() -> None:
    store = MemoryStore()
    stored = _terms()
    store.approve(KEY, stored)
    gate, _ = await _gate(store)
    approved = _approved(stored, keep=("escrow",))
    await _listing(gate, approved, CandidateTerms(approved.narrowed))

    # The option's mechanism is ready again: the candidate derives the digest
    # approved before the withdrawal, over the narrowed listing.
    returning = await _listing(gate, _approved(approved.narrowed), CandidateTerms(stored))
    assert returning.action is GateAction.KEEP and returning.awaiting

    store.approve(KEY, stored)
    approved_again = await _listing(gate, _approved(approved.narrowed), CandidateTerms(stored))
    assert approved_again.action is GateAction.APPLY


async def test_a_key_closed_for_no_option_reopens_only_on_a_current_epoch_approval() -> None:
    store = MemoryStore()
    stored = _terms()
    store.approve(KEY, stored)
    gate, report = await _gate(store)
    await _listing(gate, _approved(stored, keep=()), None)

    waiting = await _listing(gate, _approved(stored), CandidateTerms(stored), is_open=False)
    assert waiting.action is GateAction.HOLD and waiting.awaiting
    assert report.of(AWAITING_APPROVAL)[0]["pending_digest"] == stored.digest

    store.approve(KEY, stored)
    reopening = await _listing(gate, _approved(stored), CandidateTerms(stored), is_open=False)
    assert reopening.action is GateAction.APPLY
    assert store.states[KEY].closed
    await gate.reopened(KEY)
    assert not store.states[KEY].closed


async def test_an_availability_close_reopens_at_unchanged_terms_without_approval() -> None:
    gate, _ = await _gate(MemoryStore())
    stored = _terms()

    decision = await _listing(gate, _approved(stored), CandidateTerms(stored), is_open=False)

    assert decision.action is GateAction.APPLY


async def test_a_refused_candidate_with_nothing_ruled_out_is_held_as_it_is() -> None:
    gate, report = await _gate(MemoryStore())

    decision = await _listing(gate, _approved(_terms()), None)

    assert decision.action is GateAction.HOLD and decision.reason is None
    assert report.actions == []


async def test_a_preview_raises_no_epoch_and_clears_no_mark() -> None:
    store = MemoryStore()
    store.states[KEY] = WithdrawalState(1, True, "then")
    gate, _ = await _gate(store, dry_run=True)

    narrowed = await gate.listing(
        "other-key", listing_id="lst_2", is_open=True,
        approved=_approved(_terms(), keep=("escrow",)), fresh=None, source=SOURCE,
    )
    await gate.reopened(KEY)

    assert narrowed.action is GateAction.NARROW
    assert store.raises == [] and store.cleared == []


async def test_automatic_mode_applies_everything_and_raises_no_epoch() -> None:
    store = MemoryStore()
    store.states[KEY] = WithdrawalState(1, True, "then")
    gate, report = await _gate(store, mode=AUTOMATIC)

    decisions = [
        await gate.candidate(KEY, CandidateTerms(_terms(), hold=SETTLEMENT_MECHANISM_UNKNOWN), source=SOURCE),
        await _listing(gate, _approved(_terms(), keep=()), None),
        await _listing(gate, _approved(_terms()), CandidateTerms(_terms("2.40")), is_open=False),
    ]
    await gate.reopened(KEY)

    assert all(decision.action is GateAction.APPLY for decision in decisions)
    assert report.actions == [] and store.raises == [] and store.cleared == []
    assert not gate.gates


# -- the epoch an entry names ----------------------------------------------------


async def test_a_new_candidates_entry_names_the_epoch_read_before_its_terms() -> None:
    store = MemoryStore()
    await store.raise_epoch(KEY)
    await store.raise_epoch(KEY)
    gate, report = await _gate(store)
    # A withdrawal committing after the read, while the terms are derived.
    await store.raise_epoch(KEY)

    await gate.candidate(KEY, CandidateTerms(_terms()), source=SOURCE)

    (entry,) = report.of(AWAITING_APPROVAL)
    assert entry["epoch"] == 2


async def test_a_key_never_withdrawn_is_reported_in_epoch_zero() -> None:
    gate, report = await _gate(MemoryStore())

    await gate.candidate(KEY, CandidateTerms(_terms()), source=SOURCE)

    assert report.of(AWAITING_APPROVAL)[0]["epoch"] == 0


async def test_a_change_waiting_beside_this_cycles_withdrawal_names_the_raised_epoch() -> None:
    store = MemoryStore()
    stored = _terms()
    gate, report = await _gate(store)

    decision = await _listing(
        gate, _approved(stored, keep=("escrow",)), CandidateTerms(_terms("2.40", ("escrow",)))
    )

    assert decision.action is GateAction.NARROW
    (entry,) = report.of(AWAITING_APPROVAL)
    assert entry["epoch"] == 1 == (await store.withdrawal(KEY)).epoch


async def test_a_held_entry_names_no_epoch() -> None:
    gate, report = await _gate(MemoryStore())

    await gate.candidate(
        KEY, CandidateTerms(_terms(), hold=SETTLEMENT_MECHANISM_UNKNOWN), source=SOURCE
    )

    assert "epoch" not in report.of("hold")[0]


async def test_a_cycle_that_read_no_epochs_reports_none_it_would_have_to_guess() -> None:
    gate = PublicationGate(
        mode=OPERATOR, store=MemoryStore(), report=PublicationCycleReport()
    )

    with pytest.raises(RuntimeError):
        await gate.candidate(KEY, CandidateTerms(_terms()), source=SOURCE)


async def test_another_withdrawal_since_the_read_is_not_named_beside_earlier_terms() -> None:
    store = MemoryStore()
    stored = _terms()
    gate, report = await _gate(store)
    # Another writer withdraws after the read, before this cycle's own raise.
    await store.raise_epoch(KEY)

    await _listing(
        gate, _approved(stored, keep=("escrow",)), CandidateTerms(_terms("2.40", ("escrow",)))
    )

    assert report.of(AWAITING_APPROVAL)[0]["epoch"] == 0
    assert (await store.withdrawal(KEY)).epoch == 2



# -- removal and an interrupted close -------------------------------------


@pytest.mark.parametrize("hold", [None, SETTLEMENT_MECHANISM_UNKNOWN, DISPUTE_AUTHORITIES_UNREAD])
async def test_a_removal_closes_ahead_of_either_hold(hold) -> None:
    store = MemoryStore()
    gate, report = await _gate(store)

    decision = await gate.listing(
        KEY, listing_id="lst_1", is_open=True, approved=_approved(_terms(), hold=hold),
        fresh=None, source=SOURCE, choices=SettlementChoices.REMOVED,
    )

    assert decision.action is GateAction.CLOSE
    assert store.raises == [(KEY, True)]
    assert report.actions == []


async def test_automatic_mode_leaves_a_removal_and_a_mark_alone() -> None:
    store = MemoryStore()
    store.states[KEY] = WithdrawalState(1, True, "then")
    gate, _ = await _gate(store, mode=AUTOMATIC)

    assert await gate.closing(
        KEY, listing_id="lst_1", choices=SettlementChoices.REMOVED
    ) is None
    assert store.raises == []


async def test_an_interrupted_close_completes_though_the_choices_are_restored() -> None:
    """A stop left the key marked and the listing open; its terms are the
    approved ones again, and approved in the current epoch."""
    store = MemoryStore()
    store.states[KEY] = WithdrawalState(1, True, "then")
    store.approve(KEY, _terms())
    gate, _ = await _gate(store)

    decision = await _listing(gate, _approved(_terms()), CandidateTerms(_terms()))

    assert decision.action is GateAction.CLOSE
    assert store.raises == []


async def test_a_reopen_whose_send_fails_clears_the_mark_and_owes_convergence() -> None:
    store = MemoryStore()
    store.states[KEY] = WithdrawalState(1, True, "then")
    gate, _ = await _gate(store)
    repository = operator.Repository(operator.listing(status="closed"))
    registries = operator.Registries(repository)
    registries.failing = {("publish", operator.A)}
    publication = operator.runtime(repository, registries, locks=ListingLocks())

    await publication.reopen(
        operator.candidate(repository),
        reopened_by="reconciliation",
        written=partial(gate.reopened, KEY),
    )

    assert not store.states[KEY].closed
    assert repository.listings["listing-1"]["status"] == "open"
    (divergence,) = await publication.publication_divergence()
    assert divergence.registry_urls == (operator.A,)


async def test_a_local_reopen_clears_the_mark_under_the_state_lock() -> None:
    store = MemoryStore()
    store.states[KEY] = WithdrawalState(1, True, "then")
    locks = ListingLocks()
    gate = PublicationGate(
        mode=OPERATOR, store=store, report=PublicationCycleReport(), locks=locks
    )
    held: list[bool] = []

    async def write() -> str:
        held.append(locks.held == 1)
        return "written"

    await gate.read_epochs()

    assert await gate.write_reopen(KEY, listing_id="lst_1", write=write)
    assert held == [True] and locks.held == 0
    assert not store.states[KEY].closed


async def test_a_reopen_decided_before_another_paths_withdrawal_is_given_up() -> None:
    """A resume or acceptance judgement raises the epoch between a cycle's
    decision and its write: neither the listing nor the mark is touched."""
    store = MemoryStore()
    gate, _ = await _gate(store)
    await store.raise_epoch(KEY, close=True)
    repository = operator.Repository(operator.listing(status="closed"))
    registries = operator.Registries(repository)
    publication = operator.runtime(repository, registries, locks=ListingLocks())
    written: list[str] = []

    async def write() -> None:
        written.append("write")

    assert not await gate.write_reopen(KEY, listing_id="lst_1", write=write)
    result = await publication.reopen(
        operator.candidate(repository),
        reopened_by="reconciliation",
        admitted=partial(gate.unwithdrawn, KEY),
        written=partial(gate.reopened, KEY),
    )

    assert written == [] and result["status"] == "withdrawn"
    assert repository.listings["listing-1"]["status"] == "closed"
    assert store.states[KEY].closed
    assert await publication.publication_divergence() == ()


async def test_removing_some_choices_awaits_approval_like_any_narrowing() -> None:
    store = MemoryStore()
    gate, report = await _gate(store)

    decision = await gate.listing(
        KEY, listing_id="lst_1", is_open=True, approved=_approved(_terms()),
        fresh=CandidateTerms(_terms(options=("escrow",))), source=SOURCE,
        choices=SettlementChoices.STATED,
    )

    assert decision.action is GateAction.KEEP
    assert [item["action"] for item in report.actions] == ["awaiting_approval"]
    assert store.raises == []
