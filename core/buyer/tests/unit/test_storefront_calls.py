"""The shared buyer loop over a stand-in for its storefront's calls."""

from __future__ import annotations

import uuid
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from market_core.schemas import (
    RateValue,
    SettlementOption,
    SettlementSelection,
    derive_settlement_option_id,
)
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_policy.negotiation_middleware import (
    NegotiationContext,
    NegotiationDecision,
    NegotiationRound,
)
from market_signed_http import RefusalError
from pydantic import BaseModel, ValidationError

from core_buyer import BuyConfig, BuyConstraints, RegistryAuthority
from core_buyer.negotiation_client import negotiate_with_seller
from core_buyer.orchestration import make_negotiate_hook, submit_settlement_request
from core_buyer.storefront_calls import failure_text

# Deterministic development keys for these tests only; never used on any network.
BUYER = Ed25519Signer(b"\x41" * 32)
REGISTRY = Ed25519Signer(b"\x42" * 32)
SELLER = Ed25519Signer(b"\x43" * 32)

RATES = [RateValue(field="amount", per="hour", value=300)]
OPTION = SettlementOption(
    option_id=derive_settlement_option_id(
        price={"asset": "USD/2", "rates": RATES}, settlement={"schema": "example.v1"}
    ),
    price={"asset": "USD/2", "rates": RATES},
    settlement={"schema": "example.v1"},
)
SELECTION = SettlementSelection(option_id=OPTION.option_id, settlement={"schema": "example.v1"})
STATED = SELECTION.model_dump(mode="json")


class Storefront:
    """Answers each call with the next of ``answers``, raising one that is an error."""

    def __init__(self, *answers: Any) -> None:
        self._answers = list(answers)
        self.calls: list[tuple[str, str | None, Any, str | None]] = []
        self.trusted: list[TrustedIdentitySet] = []

    def __call__(self, _seller_url: str, trusted) -> Storefront:
        self._resolve = trusted
        return self

    def _answer(self, name: str, resource: str | None, body: Any, request_id: str | None) -> dict[str, Any]:
        self.calls.append((name, resource, body, request_id))
        self.trusted.append(self._resolve())
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def negotiate_new(self, body, *, request_id):
        return self._answer("negotiate_new", None, body, request_id)

    def negotiate_continue(self, negotiation_id, body, *, request_id):
        return self._answer("negotiate_continue", negotiation_id, body, request_id)

    def settle_escrow(self, escrow_uid, body, *, request_id):
        return self._answer("settle_escrow", escrow_uid, body, request_id)

    def settle_status(self, escrow_uid):
        return self._answer("settle_status", escrow_uid, None, None)


def _trusted() -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=(SELLER.identity,))


def _negotiate(storefront: Storefront, answer: NegotiationDecision | None, **kwargs: Any):
    """A negotiation whose policy opens at 250 and makes ``answer`` to the first counter."""

    def policy(history: list[NegotiationRound], context: NegotiationContext):
        if history:
            return answer, context
        opening = {**(context.our_escrow_proposal or {}), "fields": {"amount": "250"}}
        return NegotiationDecision(action="counter", proposal=opening), context

    arguments: dict[str, Any] = {
        "seller_url": "http://seller",
        "principal": BUYER.identity,
        "storefront_calls": storefront,
        "listing_id": "L1",
        "resolve_seller_principals": _trusted,
        "initial_price": 250,
        "max_price": 400,
        "unit_count": 1,
        "provision_terms": TERMS,
        "encode_escrow_proposal": lambda proposal: proposal,
        "settlement_selection": SELECTION,
        "chain": [policy],
        **kwargs,
    }
    return negotiate_with_seller(**arguments)


TERMS = {"kind": "example.v1", "version": 1, "payload": {}}
COUNTER = {
    "negotiation_id": "N1",
    "action": "counter",
    "proposal": {"fields": {"amount": "350"}},
    "accepted_provision_terms": TERMS,
    "settlement_selection": STATED,
}


def test_a_request_states_its_selection_beside_the_proposal() -> None:
    storefront = Storefront(COUNTER, {"negotiation_id": "N1", "action": "exit", "reason": "done"})

    _negotiate(
        storefront,
        NegotiationDecision(
            action="counter",
            proposal={"settlement_selection": STATED, "fields": {"amount": "300"}},
        ),
    )

    [(opened, _, opening, first), (continued, thread, continuation, second)] = storefront.calls
    assert (opened, continued, thread) == ("negotiate_new", "negotiate_continue", "N1")
    for body, amount in ((opening, "250"), (continuation, "300")):
        assert body["settlement_selection"] == STATED
        assert "settlement_selection" not in body["proposal"]
        assert body["proposal"]["fields"] == {"amount": amount}
    assert first and second and first != second


@pytest.mark.parametrize(("reason", "stated"), [("too_dear", "too_dear"), (None, "buyer_reject")])
def test_a_policy_s_rejection_leaves_the_negotiation_with_its_reason(reason, stated) -> None:
    storefront = Storefront(COUNTER, {"negotiation_id": "N1", "action": "exit", "reason": stated})

    outcome = _negotiate(storefront, NegotiationDecision(action="reject", reason=reason))

    assert storefront.calls[-1][:3] == (
        "negotiate_continue",
        "N1",
        {"action": "exit", "reason": stated, "buyer_principal": BUYER.identity.model_dump(mode="json")},
    )
    assert (outcome.status, outcome.reason) == ("exited", stated)


def test_a_chain_with_no_answer_leaves_the_negotiation() -> None:
    storefront = Storefront(COUNTER, {"negotiation_id": "N1", "action": "exit"})

    with pytest.raises(RuntimeError):
        _negotiate(storefront, None)

    name, thread, body, _ = storefront.calls[-1]
    assert (name, thread, body["action"], body["reason"]) == (
        "negotiate_continue", "N1", "exit", "buyer_chain_no_decision",
    )


def test_the_seller_s_principals_are_resolved_once_for_each_request() -> None:
    resolved: list[TrustedIdentitySet] = []

    def resolve() -> TrustedIdentitySet:
        resolved.append(_trusted())
        return resolved[-1]

    storefront = Storefront(COUNTER, {"negotiation_id": "N1", "action": "exit"})

    _negotiate(
        storefront,
        NegotiationDecision(action="exit", reason="done"),
        resolve_seller_principals=resolve,
    )

    assert storefront.trusted == resolved
    assert len(resolved) == 2


def _refused(operation_id: str, status: int, detail: str) -> RefusalError:
    return RefusalError(
        f"{operation_id} was refused with HTTP {status}",
        operation_id=operation_id, status=status, body={"detail": detail},
    )


REFUSAL = _refused("settle_escrow", 400, "Failed to read escrow")


def _submit(storefront: Storefront, **kwargs: Any) -> dict[str, Any]:
    return submit_settlement_request(
        calls=storefront("http://seller", _trusted),
        escrow_uid="escrow-1",
        payload={"negotiation_id": "N1"},
        principal=BUYER.identity,
        sleep=lambda _seconds: None,
        **kwargs,
    )


def test_every_attempt_at_a_settle_is_one_request() -> None:
    storefront = Storefront(REFUSAL, httpx.ConnectError("no answer"), {"status": "provisioning"})

    assert _submit(storefront, max_attempts=3, retryable=lambda _exc: True) == {"status": "provisioning"}

    body = {"negotiation_id": "N1", "buyer_principal": BUYER.identity.model_dump(mode="json")}
    assert [call[:3] for call in storefront.calls] == [("settle_escrow", "escrow-1", body)] * 3
    assert len({request_id for *_, request_id in storefront.calls}) == 1


@pytest.mark.parametrize(("attempts", "retryable", "made"), [(3, False, 1), (2, True, 2)])
def test_a_settle_s_failure_is_raised_once_it_is_not_retried(attempts, retryable, made) -> None:
    storefront = Storefront(*[REFUSAL] * attempts)

    with pytest.raises(RefusalError):
        _submit(storefront, max_attempts=attempts, retryable=lambda _exc: retryable)

    assert len(storefront.calls) == made


def _misshapen() -> ValidationError:
    """What a client raises for a verified answer that is not of its operation's class."""

    class Answer(BaseModel):
        status: str
        key: int

    with pytest.raises(ValidationError) as raised:
        Answer.model_validate({"key": "a-secret"})
    return raised.value


def test_a_misshapen_answer_is_reported_without_its_values() -> None:
    said = failure_text(_misshapen())

    assert "status" in said and "key" in said
    assert "a-secret" not in said


@pytest.mark.parametrize(
    ("failure", "stated"),
    [
        (_refused("negotiate_new", 409, "listing is closed"), "listing is closed"),
        (httpx.ConnectError("no route to the seller"), "no route to the seller"),
        (_misshapen(), "invalid Answer: status"),
    ],
    ids=["refused", "unanswered", "misshapen"],
)
def test_a_buy_reports_why_its_storefront_call_failed(failure, stated) -> None:
    listing = {
        "listing_id": "L1",
        "publisher_id": 7,
        "storefront_url": "http://seller",
        "source_registry_url": "http://registry",
        "source_registry_authority": "registry",
        "publisher_principals": _trusted().model_dump(mode="json"),
        "settlement_options": [OPTION.model_dump(mode="json")],
    }
    config = BuyConfig(
        registry_urls=["http://registry"],
        registry_authorities={
            "http://registry": RegistryAuthority(
                authority="registry",
                principals=TrustedIdentitySet(identities=(REGISTRY.identity,)),
            )
        },
        principal=BUYER.identity,
        buyer_profile_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
        signer=BUYER,
    )

    hook = make_negotiate_hook(
        config=config,
        storefront_calls=Storefront(failure),
        constraints=BuyConstraints(),
        provision=TERMS,
        unit_count=1.0,
        build_escrow_proposal=lambda _match: SELECTION,
        encode_escrow_proposal=lambda proposal: proposal,
        decode_provision_terms=lambda value: value,
        decode_escrow_proposal=lambda value: value,
        max_negotiation_rounds=3,
        derive_prices=lambda _match: (300, 300),
        chain=None,
    )
    with patch("core_buyer.orchestration.fetch_listing_dict", return_value=listing):
        result = hook([listing], lambda *_args: None)

    assert result.outcome is None
    assert stated in result.reason
    assert stated in result.attempts[0]["error"]
