from __future__ import annotations
import base64

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from market_identity import Ed25519Signer
from market_negotiation_runtime import (
    Acceptance,
    AgreementTerms,
    NegotiationDomainHooks,
    NegotiationRuntime,
    NegotiationStateError,
    NegotiationTerms,
    NegotiationUnavailableError,
    ResolvedNegotiation,
    RoundEvaluation,
    RoundRequest,
)
from market_policy.negotiation_middleware import NegotiationDecision

_BUYER = Ed25519Signer(b"\x11" * 32).identity
_OTHER_BUYER = Ed25519Signer(b"\x12" * 32).identity
_SELLER = Ed25519Signer(b"\x21" * 32).identity


class RecordingRepository:
    def __init__(self) -> None:
        self.listings = {"listing-1": {"listing_id": "listing-1", "open": True}}
        self.threads: dict[str, dict[str, Any]] = {}
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self.agreements: list[dict[str, Any]] = []
        self.effects: list[tuple[str, Any]] = []

    async def load_listing(self, *, listing_id: str) -> dict[str, Any] | None:
        return self.listings.get(listing_id)

    async def is_listing_paused(self, *, listing_id: str) -> bool:
        return False

    async def create_negotiation_thread(self, **values: Any) -> None:
        negotiation_id = values["negotiation_id"]
        self.threads[negotiation_id] = {
            **values,
            "negotiation_id": negotiation_id,
            "buyer_principal": values["buyer_principal"].model_dump(mode="json"),
            "seller_principal": values["seller_principal"].model_dump(mode="json"),
            "terminal_state": None,
        }
        self.messages[negotiation_id] = []

    async def save_negotiation_message(self, **values: Any) -> int:
        rows = self.messages[values["negotiation_id"]]
        round_number = len(rows)
        rows.append(
            {
                **values,
                "round": round_number,
                "sender_principal": values["sender_principal"].model_dump(mode="json"),
            }
        )
        return round_number

    async def update_negotiation_thread_terminal(
        self,
        *,
        negotiation_id: str,
        terminal_state: str,
    ) -> None:
        self.threads[negotiation_id]["terminal_state"] = terminal_state

    async def load_negotiation_thread_row(
        self,
        *,
        negotiation_id: str,
    ) -> dict[str, Any] | None:
        row = self.threads.get(negotiation_id)
        return dict(row) if row is not None else None

    async def load_negotiation_thread(
        self,
        *,
        negotiation_id: str,
    ) -> list[dict[str, Any]]:
        return [dict(row) for row in self.messages[negotiation_id]]

    async def commit_agreed_terms(self, **values: Any) -> None:
        self.agreements.append(values)


class HookHarness:
    def __init__(self, *, proposal_key: str = "price") -> None:
        self.proposal_key = proposal_key
        self.policy_calls: list[RoundRequest] = []
        self.events: list[tuple[str, str, dict[str, Any]]] = []
        self.reference_calls: list[dict[str, Any] | None] = []
        self.revision_decoder = None
        self.prepare_acceptance = None
        self.built: list[tuple[Acceptance, bool]] = []
        self.next_decision = NegotiationDecision(
            action="counter",
            proposal={proposal_key: 12},
        )

    def reference_amount(
        self,
        _listing: Any,
        _record: Mapping[str, Any],
        _terms: Any,
        scalar: bool,
        pinned: Mapping[str, Any] | None,
    ) -> int:
        self.reference_calls.append(dict(pinned) if pinned is not None else None)
        return 15 if scalar else 0

    def amount(self, proposal: Mapping[str, Any] | None) -> int | None:
        if proposal is None or self.proposal_key not in proposal:
            return None
        return int(proposal[self.proposal_key])

    def proposal_from_amount(
        self,
        pinned: Mapping[str, Any] | None,
        amount: int | None,
    ) -> dict[str, Any] | None:
        if pinned is None and amount is None:
            return None
        result = dict(pinned or {})
        if amount is not None:
            result[self.proposal_key] = amount
        return result

    async def evaluate(self, request: RoundRequest) -> RoundEvaluation:
        self.policy_calls.append(request)
        return RoundEvaluation(
            our_amount=15,
            strategy_label="domain-policy",
            decision=self.next_decision,
            pinned_proposal=dict(request.history[0].proposal or {}),
            uses_scalar_amount=True,
            buyer_amount=self.amount(request.history[-1].proposal),
            domain_state={"codec": self.proposal_key},
        )

    def build_artifacts(
        self,
        acceptance: Acceptance,
        accepted: bool,
    ) -> Mapping[str, Any]:
        self.built.append((acceptance, accepted))
        if not accepted:
            return {"accepted_offer": dict(acceptance.pinned_proposal or {})}
        return {
            "accepted_artifact": {
                "amount": acceptance.negotiated_scalar,
                "terms": dict(acceptance.terms.wire or {}),
                "buyer": acceptance.buyer_principal.model_dump(mode="json"),
            },
            "agreement_bytes": base64.b64encode(b'{"accepted":true}').decode("ascii"),
            "settlement_data": {"transaction_id": "a" * 64},
            "prepared": acceptance.prepared,
        }

    def event(self, component: str, event: str, **fields: Any) -> None:
        self.events.append((component, event, fields))

    def hooks(self) -> NegotiationDomainHooks:
        async def validate_continuation(
            repository: RecordingRepository,
            _listing: Any,
            _listing_record: Mapping[str, Any],
            _terms: NegotiationTerms,
            thread: Mapping[str, Any],
            _revised_terms: NegotiationTerms | None,
        ) -> None:
            if thread.get("binding") == "mismatch":
                raise NegotiationStateError("recorded binding mismatch")

        async def listing_is_paused(
            repository: RecordingRepository,
            listing_id: str,
        ) -> bool:
            return await repository.is_listing_paused(listing_id=listing_id)

        async def persist_opening(
            repository: RecordingRepository,
            opening: Any,
        ) -> None:
            repository.effects.append(("opening", opening.terms.decoded))

        async def place_hold(
            repository: RecordingRepository,
            acceptance: Acceptance,
        ) -> None:
            repository.effects.append(("hold", acceptance.negotiated_scalar))

        async def persist_artifacts(
            repository: RecordingRepository,
            _acceptance: Acceptance,
            artifacts: Mapping[str, Any],
        ) -> None:
            repository.effects.append(("artifacts", dict(artifacts)))

        return NegotiationDomainHooks(
            decode_terms=lambda raw: NegotiationTerms(
                decoded={"decoded": raw["units"]},
                wire={"units": int(raw["units"])},
            ),
            validate_opening=lambda _listing, _record, terms: (
                None
                if terms.decoded["decoded"] > 0
                else (_ for _ in ()).throw(ValueError("units must be positive"))
            ),
            validate_continuation=validate_continuation,
            decode_revised_terms=self.revision_decoder,
            evaluate_round=self.evaluate,
            determine_strategy=lambda _listing, _record: "domain-policy",
            reference_amount=self.reference_amount,
            amount_from_proposal=self.amount,
            proposal_from_amount=self.proposal_from_amount,
            agreement_terms=lambda _listing, _record, _terms: AgreementTerms(0),
            build_artifacts=self.build_artifacts,
            decision_wire=lambda decision: decision.to_dict(),
            listing_is_live=lambda record: bool(record["open"]),
            listing_is_paused=listing_is_paused,
            storefront_is_paused=lambda: False,
            stage_event=self.event,
            persist_opening=persist_opening,
            place_hold=place_hold,
            persist_artifacts=persist_artifacts,
            prepare_acceptance=self.prepare_acceptance,
        )


def runtime_for(
    repository: RecordingRepository,
    harness: HookHarness,
    now: Callable[[], datetime] = lambda: datetime(2026, 8, 15, tzinfo=UTC),
) -> NegotiationRuntime:
    hooks = harness.hooks()

    async def resolve_opening(
        candidate: RecordingRepository,
        listing_id: str,
    ) -> ResolvedNegotiation:
        assert candidate is repository
        listing = await candidate.load_listing(listing_id=listing_id)
        assert listing is not None
        return ResolvedNegotiation(listing_id, listing, listing, hooks, "binding-1")

    async def resolve_continuation(
        candidate: RecordingRepository,
        thread: Mapping[str, Any],
    ) -> ResolvedNegotiation:
        assert candidate is repository
        listing_id = str(thread["our_listing_id"])
        listing = await candidate.load_listing(listing_id=listing_id)
        assert listing is not None
        return ResolvedNegotiation(listing_id, listing, listing, hooks, "binding-1")

    return NegotiationRuntime(
        resolve_opening=resolve_opening,
        resolve_continuation=resolve_continuation,
        id_factory=lambda: "neg-fixed",
        now=now,
    )


@pytest.mark.asyncio
async def test_round_zero_uses_domain_codec_and_persists_canonical_principals() -> None:
    repository = RecordingRepository()
    harness = HookHarness(proposal_key="credits")
    runtime = runtime_for(repository, harness)

    response = await runtime.start(
        repository=repository,
        listing_id="listing-1",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        actor_principal=_BUYER,
        proposal={"credits": 10, "opaque": {"domain": True}},
        terms={"units": 3},
        seller_agent_url="https://seller.example",
        buyer_agent_url="https://buyer.example",
    )

    thread = repository.threads["neg-fixed"]
    assert thread["buyer_principal"] == _BUYER.model_dump(mode="json")
    assert thread["seller_principal"] == _SELLER.model_dump(mode="json")
    assert thread["buyer_escrow_proposal"]["opaque"] == {"domain": True}
    assert thread["provision_terms"] == {"units": 3}
    assert harness.policy_calls[0].terms.decoded == {"decoded": 3}
    assert response["buyer_principal"] == _BUYER.model_dump(mode="json")
    assert response["proposal"] == {"credits": 12}


@pytest.mark.asyncio
async def test_a_round_without_revision_and_acceptance_resume_the_last_quoted_terms() -> None:
    repository = RecordingRepository()
    harness = HookHarness()
    harness.revision_decoder = lambda previous, raw: NegotiationTerms(
        decoded={"decoded": int(raw["units"])}, wire={"units": int(raw["units"])}
    )
    runtime = runtime_for(repository, harness)
    await runtime.start(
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
    continuation = dict(
        repository=repository,
        negotiation_id="neg-fixed",
        buyer_reason=None,
        buyer_principal=_BUYER,
        actor_principal=_BUYER,
        actor_role="buyer",
    )
    await runtime.continue_negotiation(
        **continuation, buyer_action="counter",
        buyer_proposal={"price": 11, "provision_terms": {"units": 3}},
    )
    assert harness.policy_calls[-1].revised_terms.decoded == {"decoded": 3}
    assert repository.messages["neg-fixed"][-1]["provision_terms"] == {"units": 3}
    # Reconstruct the runtime, so no in-memory policy state can carry the shape.
    runtime = runtime_for(repository, harness)
    await runtime.continue_negotiation(
        **continuation, buyer_action="counter", buyer_proposal={"price": 11},
    )
    assert harness.policy_calls[-1].terms.decoded == {"decoded": 3}
    assert harness.policy_calls[-1].revised_terms is None
    response = await runtime.continue_negotiation(
        **continuation, buyer_action="accept", buyer_proposal=None,
    )
    assert response["accepted_artifact"]["terms"] == {"units": 3}
    assert repository.threads["neg-fixed"]["provision_terms"] == {"units": 7}


@pytest.mark.asyncio
async def test_opening_actor_mismatch_fails_before_resolution_or_policy() -> None:
    repository = RecordingRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)

    with pytest.raises(NegotiationStateError, match="opening buyer"):
        await runtime.start(
            repository=repository,
            listing_id="listing-1",
            buyer_principal=_BUYER,
            seller_principal=_SELLER,
            actor_principal=_OTHER_BUYER,
            proposal={"price": 10},
            terms={"units": 1},
            seller_agent_url="https://seller.example",
            buyer_agent_url="https://buyer.example",
        )

    assert repository.threads == {}
    assert harness.policy_calls == []


@pytest.mark.asyncio
async def test_continuation_principal_mismatch_fails_before_policy_and_effects() -> (
    None
):
    repository = RecordingRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)
    await runtime.start(
        repository=repository,
        listing_id="listing-1",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        actor_principal=_BUYER,
        proposal={"price": 10},
        terms={"units": 2},
        seller_agent_url="https://seller.example",
        buyer_agent_url="https://buyer.example",
    )
    policy_count = len(harness.policy_calls)
    effect_count = len(repository.effects)

    with pytest.raises(NegotiationStateError, match="does not own"):
        await runtime.continue_negotiation(
            repository=repository,
            negotiation_id="neg-fixed",
            buyer_action="accept",
            buyer_proposal=None,
            buyer_reason=None,
            buyer_principal=_OTHER_BUYER,
            actor_principal=_OTHER_BUYER,
            actor_role="buyer",
        )

    assert len(harness.policy_calls) == policy_count
    assert len(repository.effects) == effect_count
    assert repository.threads["neg-fixed"]["terminal_state"] is None


@pytest.mark.asyncio
async def test_accept_resumes_recorded_terms_and_builds_artifact_before_effects() -> (
    None
):
    repository = RecordingRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)
    await runtime.start(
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

    response = await runtime.continue_negotiation(
        repository=repository,
        negotiation_id="neg-fixed",
        buyer_action="accept",
        buyer_proposal={"price": 999},
        buyer_reason=None,
        buyer_principal=_BUYER,
        actor_principal=_BUYER,
        actor_role="buyer",
    )

    assert response["accepted_artifact"]["terms"] == {"units": 7}
    assert response["accepted_artifact"]["amount"] == 12
    assert response["agreement_bytes"] == base64.b64encode(b'{"accepted":true}').decode(
        "ascii"
    )
    # The domain sees the buyer's pinned proposal, whose selected option it
    # negotiates from.
    assert harness.reference_calls == [{"price": 10}]
    assert repository.agreements[0]["negotiated_scalar"] == 12
    assert repository.agreements[0]["agreement_bytes"] == b'{"accepted":true}'
    assert repository.agreements[0]["settlement_data"] == {"transaction_id": "a" * 64}
    assert repository.agreements[0]["accepted_at"] == "2026-08-15T00:00:00Z"
    assert repository.agreements[0]["agreed_start_utc"] == "2026-08-15T00:00:00Z"
    assert repository.threads["neg-fixed"]["terminal_state"] == "success"
    assert repository.effects[-2][0] == "hold"
    assert repository.effects[-1][0] == "artifacts"


@pytest.mark.asyncio
async def test_recorded_binding_mismatch_fails_before_acceptance_effects() -> None:
    repository = RecordingRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)
    await runtime.start(
        repository=repository,
        listing_id="listing-1",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        actor_principal=_BUYER,
        proposal={"price": 10},
        terms={"units": 1},
        seller_agent_url="https://seller.example",
        buyer_agent_url="https://buyer.example",
    )
    repository.threads["neg-fixed"]["binding"] = "mismatch"
    effect_count = len(repository.effects)

    with pytest.raises(NegotiationStateError, match="binding mismatch"):
        await runtime.continue_negotiation(
            repository=repository,
            negotiation_id="neg-fixed",
            buyer_action="accept",
            buyer_proposal=None,
            buyer_reason=None,
            buyer_principal=_BUYER,
            actor_principal=_BUYER,
            actor_role="buyer",
        )

    assert len(repository.effects) == effect_count
    assert repository.agreements == []
    assert repository.threads["neg-fixed"]["terminal_state"] is None


@pytest.mark.asyncio
async def test_second_domain_owns_a_different_proposal_schema() -> None:
    repository = RecordingRepository()
    harness = HookHarness(proposal_key="tokens")
    harness.next_decision = NegotiationDecision(
        action="accept",
        proposal={"tokens": 44},
    )
    runtime = runtime_for(repository, harness)

    response = await runtime.start(
        repository=repository,
        listing_id="listing-1",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        actor_principal=_BUYER,
        proposal={"tokens": 41},
        terms={"units": 4},
        seller_agent_url="https://seller.example",
        buyer_agent_url="https://buyer.example",
    )

    assert response["accepted_artifact"]["amount"] == 44
    assert repository.agreements[0]["negotiated_scalar"] == 44
    assert repository.threads["neg-fixed"]["buyer_escrow_proposal"] == {
        "tokens": 41
    }


async def test_policy_rounds_receive_the_resolved_binding() -> None:
    repository = RecordingRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)
    await runtime.start(
        repository=repository,
        listing_id="listing-1",
        buyer_principal=_BUYER,
        seller_principal=_SELLER,
        actor_principal=_BUYER,
        proposal={"price": 10},
        terms={"units": 2},
        seller_agent_url="https://seller.example",
        buyer_agent_url="https://buyer.example",
    )
    await runtime.continue_negotiation(
        repository=repository,
        negotiation_id="neg-fixed",
        buyer_action="counter",
        buyer_proposal={"price": 11},
        buyer_reason=None,
        buyer_principal=_BUYER,
        actor_principal=_BUYER,
        actor_role="buyer",
    )

    assert len(harness.policy_calls) == 2
    assert [call.binding for call in harness.policy_calls] == [
        "binding-1",
        "binding-1",
    ]


class _LoggedEffects(list):
    def __init__(self, log: list[str]) -> None:
        super().__init__()
        self._log = log

    def append(self, item: Any) -> None:
        self._log.append(item[0])
        super().append(item)


class OrderedRepository(RecordingRepository):
    """Records every durable write in order, as a real repository would see them."""

    def __init__(self) -> None:
        super().__init__()
        self.log: list[str] = []
        self.effects = _LoggedEffects(self.log)

    async def save_negotiation_message(self, **values: Any) -> int:
        self.log.append(f"message:{values['action_taken']}")
        return await super().save_negotiation_message(**values)

    async def commit_agreed_terms(self, **values: Any) -> None:
        self.log.append("agreed")
        self.threads[values["negotiation_id"]]["agreed_at"] = "2026-08-15T00:00:00"
        await super().commit_agreed_terms(**values)

    async def update_negotiation_thread_terminal(
        self, *, negotiation_id: str, terminal_state: str
    ) -> None:
        self.log.append(f"terminal:{terminal_state}")
        await super().update_negotiation_thread_terminal(
            negotiation_id=negotiation_id, terminal_state=terminal_state
        )


async def _open(
    runtime: NegotiationRuntime, repository: RecordingRepository
) -> dict[str, Any]:
    return await runtime.start(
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


async def _continue(
    runtime: NegotiationRuntime,
    repository: RecordingRepository,
    action: str,
    proposal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await runtime.continue_negotiation(
        repository=repository,
        negotiation_id="neg-fixed",
        buyer_action=action,  # type: ignore[arg-type]
        buyer_proposal=proposal,
        buyer_reason=None,
        buyer_principal=_BUYER,
        actor_principal=_BUYER,
        actor_role="buyer",
        seller_principal=_SELLER,
    )


_ACCEPTANCE_ORDER = ["agreed", "hold", "artifacts", "terminal:success"]


@pytest.mark.asyncio
async def test_an_accepting_opening_records_success_after_its_agreement() -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 15})
    await _open(runtime_for(repository, harness), repository)

    assert repository.log[-5:] == ["message:accept_offer", *_ACCEPTANCE_ORDER]


@pytest.mark.asyncio
async def test_a_counter_round_acceptance_records_success_after_its_agreement() -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)
    await _open(runtime, repository)
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 14})
    repository.log.clear()

    await _continue(runtime, repository, "counter", {"price": 14})

    assert repository.log == [
        "message:counter_offer",
        "message:accept_offer",
        *_ACCEPTANCE_ORDER,
    ]


@pytest.mark.asyncio
async def test_a_buyer_accept_records_success_after_its_agreement() -> None:
    repository = OrderedRepository()
    runtime = runtime_for(repository, HookHarness())
    await _open(runtime, repository)
    repository.log.clear()

    await _continue(runtime, repository, "accept")

    assert repository.log == ["message:accept_offer", *_ACCEPTANCE_ORDER]


@pytest.mark.asyncio
async def test_an_administrative_accept_records_success_after_its_agreement() -> None:
    repository = OrderedRepository()
    runtime = runtime_for(repository, HookHarness())
    await _open(runtime, repository)
    repository.log.clear()

    await runtime.accept_administratively(
        repository=repository,
        listing_id="listing-1",
        negotiation_id="neg-fixed",
        amount=13,
        actor_principal=_OTHER_BUYER,
    )

    assert repository.log == ["message:accept_offer", *_ACCEPTANCE_ORDER]


@pytest.mark.asyncio
async def test_an_exit_records_its_terminal_state_with_its_message() -> None:
    repository = OrderedRepository()
    runtime = runtime_for(repository, HookHarness())
    await _open(runtime, repository)
    repository.log.clear()

    await _continue(runtime, repository, "exit")

    assert repository.log == ["message:exit_negotiation", "terminal:failure"]


def _interrupt_with_agreement(repository: RecordingRepository) -> None:
    repository.threads["neg-fixed"]["agreed_at"] = "2026-08-15T00:00:00"


def _interrupt_with_plan(repository: RecordingRepository) -> None:
    repository.threads["neg-fixed"]["settlement_plan"] = {"obligations": []}


def _interrupt_with_accepted_message(repository: RecordingRepository) -> None:
    rows = repository.messages["neg-fixed"]
    rows.append(
        {
            **rows[-1],
            "round": len(rows),
            "sender_role": "buyer",
            "sender_principal": _BUYER.model_dump(mode="json"),
            "action_taken": "accept_offer",
            "message_type": "accepted",
        }
    )


def _interrupt_before_the_seller_opened(repository: RecordingRepository) -> None:
    # The opening recorded the buyer's offer; the seller's decision never landed.
    repository.messages["neg-fixed"].pop()


def _interrupt_before_the_seller_answered(repository: RecordingRepository) -> None:
    # A counter round recorded the buyer's counter; the seller's answer never landed.
    rows = repository.messages["neg-fixed"]
    rows.append(
        {
            **rows[-1],
            "round": len(rows),
            "sender_role": "buyer",
            "sender_principal": _BUYER.model_dump(mode="json"),
            "proposed_amount": 14,
            "action_taken": "counter_offer",
            "message_type": "counter_proposal",
        }
    )


_INTERRUPTIONS = [
    _interrupt_with_agreement,
    _interrupt_with_plan,
    _interrupt_with_accepted_message,
    _interrupt_before_the_seller_opened,
    _interrupt_before_the_seller_answered,
]


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", _INTERRUPTIONS)
@pytest.mark.parametrize("action", ["counter", "accept", "force-accept"])
async def test_an_interrupted_thread_is_not_resumed(interrupt, action) -> None:
    repository = RecordingRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)
    await _open(runtime, repository)
    interrupt(repository)
    messages_before = len(repository.messages["neg-fixed"])
    effects_before = list(repository.effects)

    with pytest.raises(NegotiationStateError, match="interrupted"):
        if action == "force-accept":
            await runtime.accept_administratively(
                repository=repository,
                listing_id="listing-1",
                negotiation_id="neg-fixed",
                amount=13,
                actor_principal=_OTHER_BUYER,
            )
        else:
            await _continue(runtime, repository, action, {"price": 14})

    assert len(repository.messages["neg-fixed"]) == messages_before
    assert repository.effects == effects_before
    assert repository.threads["neg-fixed"]["terminal_state"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", _INTERRUPTIONS)
async def test_a_buyer_may_exit_an_interrupted_thread(interrupt) -> None:
    repository = RecordingRepository()
    runtime = runtime_for(repository, HookHarness())
    await _open(runtime, repository)
    interrupt(repository)

    response = await _continue(runtime, repository, "exit")

    assert response["action"] == "exit"
    assert repository.threads["neg-fixed"]["terminal_state"] == "failure"


class PreparationStep:
    """An acceptance preparation step recording when it ran and what it saw."""

    def __init__(self, repository: OrderedRepository) -> None:
        self._repository = repository
        self.calls: list[tuple[Acceptance, list[str]]] = []
        self.refusal: Exception | None = None

    async def __call__(self, repository: Any, acceptance: Acceptance) -> Acceptance:
        assert repository is self._repository
        self.calls.append((acceptance, list(self._repository.log)))
        if self.refusal is not None:
            raise self.refusal
        return replace(acceptance, prepared={"prepared_at": acceptance.accepted_at})


async def _accept_by(path: str, runtime: NegotiationRuntime, repository) -> dict[str, Any]:
    if path == "buyer":
        return await _continue(runtime, repository, "accept")
    if path == "seller":
        return await _continue(runtime, repository, "counter", {"price": 14})
    return await runtime.accept_administratively(
        repository=repository,
        listing_id="listing-1",
        negotiation_id="neg-fixed",
        amount=13,
        actor_principal=_OTHER_BUYER,
    )


_CONTINUATION_PATHS = ["buyer", "seller", "admin"]


@pytest.mark.asyncio
async def test_an_accepting_opening_awaits_the_preparation_step_before_any_write() -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    step = PreparationStep(repository)
    harness.prepare_acceptance = step
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 15})

    response = await _open(runtime_for(repository, harness), repository)

    assert len(step.calls) == 1
    acceptance, writes_before = step.calls[0]
    assert acceptance.accepted_at == datetime(2026, 8, 15, tzinfo=UTC)
    assert writes_before == []
    built_accepted = [built for built, accepted in harness.built if accepted]
    assert [built.prepared for built in built_accepted] == [
        {"prepared_at": datetime(2026, 8, 15, tzinfo=UTC)}
    ]
    assert response["prepared"] == {"prepared_at": datetime(2026, 8, 15, tzinfo=UTC)}
    assert repository.log[-4:] == _ACCEPTANCE_ORDER


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _CONTINUATION_PATHS)
async def test_each_continued_acceptance_awaits_the_preparation_step_before_any_write(
    path,
) -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    step = PreparationStep(repository)
    harness.prepare_acceptance = step
    runtime = runtime_for(repository, harness)
    await _open(runtime, repository)
    assert step.calls == []
    writes_before_acceptance = list(repository.log)
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 14})

    response = await _accept_by(path, runtime, repository)

    assert len(step.calls) == 1
    acceptance, writes_at_step = step.calls[0]
    assert acceptance.accepted_at == datetime(2026, 8, 15, tzinfo=UTC)
    assert acceptance.prepared is None
    assert writes_at_step == writes_before_acceptance
    built_accepted = [built for built, accepted in harness.built if accepted]
    assert [built.prepared for built in built_accepted] == [
        {"prepared_at": datetime(2026, 8, 15, tzinfo=UTC)}
    ]
    assert response["prepared"] == {"prepared_at": datetime(2026, 8, 15, tzinfo=UTC)}
    assert repository.log[-4:] == _ACCEPTANCE_ORDER


@pytest.mark.asyncio
async def test_a_refused_opening_preparation_records_nothing() -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    step = PreparationStep(repository)
    step.refusal = NegotiationUnavailableError("preparation_unavailable")
    harness.prepare_acceptance = step
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 15})

    with pytest.raises(NegotiationUnavailableError, match="preparation_unavailable"):
        await _open(runtime_for(repository, harness), repository)

    assert len(step.calls) == 1
    assert repository.log == []
    assert repository.threads == {}
    assert repository.agreements == []
    assert harness.events == []


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _CONTINUATION_PATHS)
async def test_a_refused_preparation_leaves_the_thread_open_and_a_retry_fixes_a_new_time(
    path,
) -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    step = PreparationStep(repository)
    harness.prepare_acceptance = step
    clock = [datetime(2026, 8, 15, tzinfo=UTC)]
    runtime = runtime_for(repository, harness, now=lambda: clock[0])
    await _open(runtime, repository)
    messages_before = list(repository.messages["neg-fixed"])
    effects_before = list(repository.effects)
    events_before = list(harness.events)
    step.refusal = NegotiationUnavailableError("preparation_unavailable")
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 14})

    with pytest.raises(NegotiationUnavailableError, match="preparation_unavailable"):
        await _accept_by(path, runtime, repository)

    assert repository.messages["neg-fixed"] == messages_before
    assert repository.effects == effects_before
    assert repository.agreements == []
    assert repository.threads["neg-fixed"]["terminal_state"] is None
    assert harness.events == events_before

    step.refusal = None
    clock[0] = datetime(2026, 8, 15, 0, 5, tzinfo=UTC)
    await _accept_by(path, runtime, repository)

    assert [call[0].accepted_at for call in step.calls] == [
        datetime(2026, 8, 15, tzinfo=UTC),
        datetime(2026, 8, 15, 0, 5, tzinfo=UTC),
    ]
    assert len(repository.agreements) == 1
    assert repository.agreements[0]["accepted_at"] == "2026-08-15T00:05:00Z"
    assert repository.threads["neg-fixed"]["terminal_state"] == "success"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _CONTINUATION_PATHS)
async def test_a_retry_in_the_same_second_fixes_the_same_time_and_prepares_again(path) -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    step = PreparationStep(repository)
    harness.prepare_acceptance = step
    clock = [datetime(2026, 8, 15, tzinfo=UTC)]
    runtime = runtime_for(repository, harness, now=lambda: clock[0])
    await _open(runtime, repository)
    step.refusal = NegotiationUnavailableError("preparation_unavailable")
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 14})

    with pytest.raises(NegotiationUnavailableError, match="preparation_unavailable"):
        await _accept_by(path, runtime, repository)

    step.refusal = None
    # The clock reads whole seconds: the retry is at the same instant, so it
    # addresses the same deal, and the preparation runs again and is what the
    # acceptance is recorded under.
    await _accept_by(path, runtime, repository)

    assert [call[0].accepted_at for call in step.calls] == [clock[0], clock[0]]
    assert len(repository.agreements) == 1
    assert repository.agreements[0]["accepted_at"] == "2026-08-15T00:00:00Z"
    assert repository.threads["neg-fixed"]["terminal_state"] == "success"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _CONTINUATION_PATHS)
async def test_a_domain_with_no_preparation_step_builds_its_artifacts_unprepared(
    path,
) -> None:
    repository = OrderedRepository()
    harness = HookHarness()
    runtime = runtime_for(repository, harness)
    await _open(runtime, repository)
    harness.next_decision = NegotiationDecision(action="accept", proposal={"price": 14})

    response = await _accept_by(path, runtime, repository)

    built_accepted = [built for built, accepted in harness.built if accepted]
    assert [built.prepared for built in built_accepted] == [None]
    assert response["prepared"] is None
    assert repository.log[-4:] == _ACCEPTANCE_ORDER
