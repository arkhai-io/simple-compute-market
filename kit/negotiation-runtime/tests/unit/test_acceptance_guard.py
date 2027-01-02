"""The acceptance guard is held around every acceptance the runtime records."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

import pytest
from market_negotiation_runtime import (
    Acceptance,
    NegotiationRuntime,
    NegotiationStateError,
    OfferUnfulfillableError,
)
from market_policy.listing_source import ListingSourceVerdict
from market_policy.negotiation_middleware import NegotiationDecision

from test_runtime import _BUYER, _SELLER, HookHarness, RecordingRepository, runtime_for

_REASON = "listing_not_open"


class OrderedRepository(RecordingRepository):
    """Records each durable write in the order the runtime makes it."""

    def __init__(self) -> None:
        super().__init__()
        self.log: list[str] = []

    async def save_negotiation_message(self, **values: Any) -> int:
        self.log.append(f"message:{values['sender_role']}:{values['action_taken']}")
        return await super().save_negotiation_message(**values)

    async def commit_agreed_terms(self, **values: Any) -> None:
        self.log.append("agreed_terms")
        await super().commit_agreed_terms(**values)


class GuardHarness(HookHarness):
    def __init__(self) -> None:
        super().__init__()
        self.refusal: str | None = None
        self.guarded: list[Acceptance] = []
        self.source_changed = False

    def hooks(self):
        hooks = super().hooks()

        @asynccontextmanager
        async def guard(
            repository: OrderedRepository, acceptance: Acceptance
        ) -> AsyncIterator[str | None]:
            self.guarded.append(acceptance)
            repository.log.append("guard:entered")
            try:
                yield self.refusal
            finally:
                repository.log.append("guard:left")

        async def place_hold(repository: OrderedRepository, _acceptance: Any) -> None:
            repository.log.append("hold")

        async def persist_artifacts(
            repository: OrderedRepository, _acceptance: Any, _artifacts: Mapping
        ) -> None:
            repository.log.append("artifacts")

        async def check_listing_source(_repository: Any, _resolved: Any):
            return ListingSourceVerdict(
                "declared_mismatch" if self.source_changed else "matches"
            )

        return replace(
            hooks,
            guard_acceptance=guard,
            place_hold=place_hold,
            persist_artifacts=persist_artifacts,
            check_listing_source=check_listing_source,
        )


def _accept() -> NegotiationDecision:
    return NegotiationDecision(action="accept", proposal={"price": 12})


def _opening(runtime: NegotiationRuntime, repository: OrderedRepository):
    return runtime.start(
        repository=repository,
        listing_id="listing-1",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        actor_principal=_BUYER,
        proposal={"price": 10},
        terms={"units": 7},
        seller_agent_url="https://seller.example",
        buyer_agent_url="https://buyer.example",
    )


def _continue(
    runtime: NegotiationRuntime, repository: OrderedRepository, action: str
):
    return runtime.continue_negotiation(
        repository=repository,
        negotiation_id="neg-fixed",
        buyer_action=action,
        buyer_proposal={"price": 11} if action == "counter" else None,
        buyer_reason=None,
        buyer_principal=_BUYER,
        actor_principal=_BUYER,
        actor_role="buyer",
    )


async def _accept_on(path: str, repository: OrderedRepository, harness: GuardHarness):
    """Bring a negotiation to ``path``'s acceptance and attempt it."""
    refusal, harness.refusal = harness.refusal, None
    changed, harness.source_changed = harness.source_changed, False
    runtime = runtime_for(repository, harness)
    if path != "opening":
        await _opening(runtime, repository)
    repository.log.clear()
    harness.refusal, harness.source_changed = refusal, changed

    if path == "opening":
        harness.next_decision = _accept()
        return await _opening(runtime, repository)
    if path == "counter":
        harness.next_decision = _accept()
        return await _continue(runtime, repository, "counter")
    if path == "accept":
        return await _continue(runtime, repository, "accept")
    return await runtime.accept_administratively(
        repository=repository,
        listing_id="listing-1",
        negotiation_id="neg-fixed",
        amount=13,
        actor_principal=_SELLER,
    )


# The writes each path makes before its acceptance, and the accepted message.
_PATHS = {
    "opening": (["message:buyer:make_offer"], "message:seller:accept_offer"),
    "counter": (["message:buyer:counter_offer"], "message:seller:accept_offer"),
    "accept": ([], "message:buyer:accept_offer"),
    "force": ([], "message:admin:accept_offer"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_the_guard_is_held_from_the_accepted_message_to_the_agreed_terms(path):
    repository, harness = OrderedRepository(), GuardHarness()

    await _accept_on(path, repository, harness)

    before, accepted_message = _PATHS[path]
    assert repository.log == [
        *before,
        "guard:entered",
        accepted_message,
        "agreed_terms",
        "guard:left",
        "hold",
        "artifacts",
    ]
    assert [acceptance.negotiation_id for acceptance in harness.guarded] == ["neg-fixed"]
    assert repository.threads["neg-fixed"]["terminal_state"] == "success"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_the_guard_is_told_whether_the_acceptance_is_the_opening(path):
    repository, harness = OrderedRepository(), GuardHarness()

    await _accept_on(path, repository, harness)

    assert [acceptance.is_opening for acceptance in harness.guarded] == [
        path == "opening"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_a_refused_acceptance_records_nothing_of_it(path):
    repository, harness = OrderedRepository(), GuardHarness()
    harness.refusal = _REASON

    with pytest.raises(OfferUnfulfillableError) as refused:
        await _accept_on(path, repository, harness)

    assert refused.value.reason == _REASON
    assert refused.value.listing_id == "listing-1"
    before, _accepted_message = _PATHS[path]
    assert repository.log == [*before, "guard:entered", "guard:left"]
    assert repository.agreements == []
    assert repository.threads["neg-fixed"]["terminal_state"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_the_listing_source_refusal_is_kept_when_both_would_refuse(path):
    repository, harness = OrderedRepository(), GuardHarness()
    harness.refusal = _REASON
    harness.source_changed = True

    # A counter on a refused listing ends as the seller's rejection; the other
    # paths raise the source's refusal.
    if path == "counter":
        response = await _accept_on(path, repository, harness)
        assert (response["action"], response["reason"]) == (
            "reject", "no_matching_declaration",
        )
    else:
        with pytest.raises(OfferUnfulfillableError, match="no_matching_declaration"):
            await _accept_on(path, repository, harness)

    assert "guard:entered" not in repository.log
    assert repository.agreements == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["opening", "counter"])
async def test_a_thread_refused_after_the_buyers_message_can_only_be_exited(path):
    repository, harness = OrderedRepository(), GuardHarness()
    harness.refusal = _REASON
    with pytest.raises(OfferUnfulfillableError):
        await _accept_on(path, repository, harness)
    harness.refusal = None
    runtime = runtime_for(repository, harness)

    for action in ("accept", "counter"):
        with pytest.raises(NegotiationStateError):
            await _continue(runtime, repository, action)
    with pytest.raises(NegotiationStateError):
        await runtime.accept_administratively(
            repository=repository,
            listing_id="listing-1",
            negotiation_id="neg-fixed",
            amount=13,
            actor_principal=_SELLER,
        )
    response = await _continue(runtime, repository, "exit")

    assert response["action"] == "exit"
    assert repository.threads["neg-fixed"]["terminal_state"] == "failure"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["accept", "force"])
async def test_a_refused_accept_leaves_the_thread_open_to_accept(path):
    repository, harness = OrderedRepository(), GuardHarness()
    harness.refusal = _REASON
    with pytest.raises(OfferUnfulfillableError):
        await _accept_on(path, repository, harness)
    harness.refusal = None

    response = await _continue(
        runtime_for(repository, harness), repository, "accept"
    )

    assert response["action"] == "accept"
    assert repository.threads["neg-fixed"]["terminal_state"] == "success"


@pytest.mark.asyncio
async def test_a_round_that_accepts_nothing_never_enters_the_guard():
    repository, harness = OrderedRepository(), GuardHarness()
    harness.refusal = _REASON
    runtime = runtime_for(repository, harness)

    await _opening(runtime, repository)
    await _continue(runtime, repository, "counter")
    await _continue(runtime, repository, "exit")

    assert harness.guarded == []


@pytest.mark.asyncio
async def test_a_preview_never_enters_the_guard():
    repository, harness = OrderedRepository(), GuardHarness()
    harness.refusal = _REASON
    harness.next_decision = _accept()

    preview = await runtime_for(repository, harness).preview_opening(
        repository=repository,
        listing_id="listing-1",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        proposal={"price": 10},
        terms={"units": 7},
    )

    assert preview.decision == "accept" and not preview.refused
    assert harness.guarded == [] and repository.log == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_a_domain_with_no_guard_records_each_acceptance(path):
    class Unguarded(GuardHarness):
        def hooks(self):
            return replace(super().hooks(), guard_acceptance=None)

    repository, harness = OrderedRepository(), Unguarded()

    await _accept_on(path, repository, harness)

    before, accepted_message = _PATHS[path]
    assert repository.log == [
        *before, accepted_message, "agreed_terms", "hold", "artifacts",
    ]
    assert harness.guarded == []
