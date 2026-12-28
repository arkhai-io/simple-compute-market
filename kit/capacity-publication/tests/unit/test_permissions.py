"""What a storefront permits of one stored listing now.

Unit level: the judgement over an in-memory approval store, in-memory listings
and a hook that answers from what it holds and fails on anything else.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from approval_doubles import MemoryStore

from market_capacity_publication import (
    ApprovedTerms,
    GateAction,
    ListingLocks,
    PermissionRefusal,
    PublicationApprovalMode,
    PublicationCycleReport,
    PublicationGate,
    PublicationPermissions,
    ResumeDue,
    SettlementChoices,
    TermsDocument,
    WithdrawalState,
)

KEY = "derivation-key-1"
LISTING = "lst_1"
BOUND = 4


class _Listings:
    def __init__(self, status: str = "open") -> None:
        self.status = status
        self.closed_by: str | None = None
        self.bound = True

    async def load_listing(self, *, listing_id):
        return {
            "listing_id": listing_id,
            "status": self.status,
            "closed_by": self.closed_by,
        }

    async def load_listing_binding(self, *, listing_id):
        return SimpleNamespace(derivation_key=KEY) if self.bound else None


class _Hook:
    """Answers the two reads of held state, and fails on any other service."""

    def __init__(
        self,
        *,
        keep=("escrow", "payments"),
        hold: str | None = None,
        choices: SettlementChoices = SettlementChoices.STATED,
    ) -> None:
        self.keep = keep
        self.hold = hold
        self.choices = choices

    def __getattr__(self, name):
        raise AssertionError(f"the judgement asked a service for {name}")

    async def approved_terms(self, listing):
        options = ["escrow", "payments"]
        kept = [option for option in options if option in self.keep]
        approved = TermsDocument.of({"settlement_options": options})
        return ApprovedTerms(
            approved=approved,
            narrowed=approved if kept == options
            else TermsDocument.of({"settlement_options": kept}),
            remaining_options=len(kept),
            ruled_out=tuple(option for option in options if option not in kept),
            hold=self.hold,
        )

    async def listing_choices(self, listing):
        return self.choices


class _Arriving(ListingLocks):
    """Signals as a second task asks for a state lock."""

    def __init__(self) -> None:
        super().__init__()
        self.second = asyncio.Event()
        self._asked = 0

    def state(self, listing_id: str):
        self._asked += 1
        if self._asked == 2:
            self.second.set()
        return super().state(listing_id)


class _World:
    def __init__(self, hook: _Hook | None = None, *, status: str = "open") -> None:
        self.store = MemoryStore()
        self.locks = _Arriving()
        self.listings = _Listings(status)
        self.permissions = PublicationPermissions(
            store=self.store,
            locks=self.locks,
            listings=self.listings,
            hook=hook or _Hook(),
        )
        self.applied: list[tuple] = []

    async def judge(self, commits: str = "payments"):
        async with self.permissions.accepting(LISTING, commits=commits) as judgement:
            return judgement.refusal

    async def resume(self) -> ResumeDue:
        async def close():
            self.applied.append(("close", self.store.states[KEY].closed))

        async def narrow(terms):
            self.applied.append(
                ("narrow", self.store.states[KEY].epoch, terms.ruled_out)
            )

        return await self.permissions.apply_due(LISTING, close=close, narrow=narrow)


@pytest.mark.parametrize(
    "hook, status, marked, refusal",
    [
        (_Hook(), "closed", False, PermissionRefusal.NOT_OPEN),
        (_Hook(), "open", True, PermissionRefusal.MARKED_CLOSED),
        (_Hook(keep=()), "open", False, PermissionRefusal.NO_OPTION_LEFT),
        (
            _Hook(choices=SettlementChoices.REMOVED),
            "open",
            False,
            PermissionRefusal.CHOICES_REMOVED,
        ),
        (_Hook(keep=("escrow",)), "open", False, PermissionRefusal.OPTION_RULED_OUT),
    ],
    ids=["closed", "marked", "no-option", "removed", "ruled-out"],
)
async def test_each_ground_refuses_an_acceptance(hook, status, marked, refusal) -> None:
    world = _World(hook, status=status)
    if marked:
        world.store.states[KEY] = WithdrawalState(1, True, "then")

    assert await world.judge() is refusal
    assert world.store.raises == []


@pytest.mark.parametrize(
    "hook",
    [
        _Hook(),
        _Hook(hold="settlement_mechanism_unknown"),
        _Hook(hold="dispute_authorities_unread"),
        _Hook(choices=SettlementChoices.UNREADABLE),
        _Hook(keep=("payments",)),
    ],
    ids=["unchanged", "unknown", "unread", "unreadable", "another-option-ruled-out"],
)
async def test_anything_else_refuses_nothing(hook) -> None:
    assert await _World(hook).judge() is None


async def test_a_withdrawal_waits_until_the_acceptance_context_ends() -> None:
    world = _World()
    gate = PublicationGate(
        mode=PublicationApprovalMode.OPERATOR,
        store=world.store,
        report=PublicationCycleReport(),
        locks=world.locks,
    )
    async with world.permissions.accepting(LISTING, commits="payments"):
        withdrawing = asyncio.create_task(
            gate.closing(KEY, listing_id=LISTING, choices=SettlementChoices.REMOVED)
        )
        await asyncio.wait_for(world.locks.second.wait(), BOUND)
        assert world.store.raises == []
    decision = await asyncio.wait_for(withdrawing, BOUND)

    assert decision is not None and decision.action is GateAction.CLOSE
    assert world.store.raises == [(KEY, True)]
    assert await world.judge() is PermissionRefusal.MARKED_CLOSED


async def test_a_resume_with_nothing_due_changes_nothing() -> None:
    world = _World(_Hook(hold="settlement_mechanism_unknown"))

    assert await world.resume() is ResumeDue.NOTHING
    assert world.applied == [] and world.store.raises == []


async def test_a_resume_narrows_after_raising_the_epoch() -> None:
    world = _World(_Hook(keep=("escrow",)))

    assert await world.resume() is ResumeDue.NARROWED
    assert world.applied == [("narrow", 1, ("payments",))]
    assert world.store.raises == [(KEY, False)]


@pytest.mark.parametrize(
    "hook", [_Hook(keep=()), _Hook(choices=SettlementChoices.REMOVED)],
    ids=["no-option", "removed"],
)
@pytest.mark.parametrize("status", ["open", "closed"])
async def test_a_resume_closes_behind_the_mark(hook, status) -> None:
    world = _World(hook, status=status)

    assert await world.resume() is ResumeDue.CLOSED
    assert world.store.raises == [(KEY, True)]
    # An already closed listing keeps who closed it.
    assert world.applied == ([("close", True)] if status == "open" else [])


async def test_a_resume_of_a_marked_listing_completes_its_close() -> None:
    world = _World()
    world.store.states[KEY] = WithdrawalState(1, True, "then")

    assert await world.resume() is ResumeDue.CLOSED
    assert world.applied == [("close", True)] and world.store.raises == []


@pytest.mark.parametrize("hook", [_Hook(keep=()), _Hook(keep=("escrow",))], ids=["close", "narrow"])
async def test_a_resume_writes_under_the_state_lock(hook) -> None:
    world = _World(hook)
    held: list[int] = []

    async def write(*_terms):
        held.append(world.locks.held)

    await world.permissions.apply_due(LISTING, close=write, narrow=write)

    assert held == [1] and world.locks.held == 0


async def test_an_unbound_listing_with_nothing_due_resumes() -> None:
    world = _World()
    world.listings.bound = False

    assert await world.resume() is ResumeDue.NOTHING


async def test_an_unbound_listing_with_something_due_is_refused() -> None:
    world = _World(_Hook(keep=()))
    world.listings.bound = False

    with pytest.raises(ValueError, match="no durable binding"):
        await world.resume()
    assert world.applied == [] and world.store.raises == []


@pytest.mark.parametrize("marked", [False, True], ids=["due", "already-marked"])
async def test_a_close_due_on_a_seller_closed_listing_is_reconciliations(
    marked,
) -> None:
    """Its seller's reopen asks: only reconciliation's close can be lifted
    again by a current approval."""
    world = _World(_Hook(keep=()), status="closed")
    world.listings.closed_by = "seller"
    if marked:
        world.store.states[KEY] = WithdrawalState(1, True, "then")

    assert await world.resume() is ResumeDue.CLOSED
    assert world.applied == [("close", True)]


async def test_a_reconciliation_closed_listing_is_not_closed_again() -> None:
    world = _World(_Hook(keep=()), status="closed")
    world.listings.closed_by = "reconciliation"

    assert await world.resume() is ResumeDue.CLOSED
    assert world.applied == []
