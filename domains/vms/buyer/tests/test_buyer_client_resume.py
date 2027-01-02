"""Unit tests for `negotiate_with_seller(resume=...)`.

Resume mode is the path used by `market negotiate --from <id>` and
the negotiation-half of `market buy --from <id>`. The buyer
reconstructs `ResumeState` from a run-log and skips the round-0
``/negotiate/new`` POST: instead the seller's last counter is
synthesized as the in-loop ``reply`` and the round loop runs against
the existing thread.

These tests cover the orchestration in isolation: a stand-in answers as the
seller beneath the storefront client, the strategy is pinned, and we assert on:
- which URL the buyer POSTs to (must be /negotiate/{id}, never /new)
- the signed canonical message (must be negotiate_continue:..., never
  negotiate_new:...)
- the returned NegotiationOutcome shape
- guard rails (missing last_seller_price, immediate-terminal seller).

Decision logic itself is policy-package territory; here we plug in a
deterministic fake strategy.
"""

from __future__ import annotations

import base64
import json

import pytest

from market_identity import principal_text
from market_core.schemas import Agreement
from identity_helpers import alkahest_option
from market_policy.negotiation_middleware import (
    NegotiationContext,
    NegotiationDecision,
    NegotiationRound,
    NegotiationStep,
)

from arkhai_vms_buyer.buyer_client import (
    NegotiationOutcome,
    ResumeState,
    negotiate_with_seller,
)
from arkhai_vms_buyer.storefront_calls import vm_storefront_calls
from identity_helpers import (
    BUYER_SIGNER,
    seller_principals,
)


_BUYER_PK = "0x" + "11" * 32
_BUYER_ADDR = "0x" + "cc" * 20


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


def _with_accepted_agreement(req, body):
    if body.get("action") != "accept":
        return body
    request_body = json.loads(req.content) if req.content else {}
    negotiation_id = body.get("negotiation_id") or req.url.path.rsplit("/", 1)[-1]
    buyer = BUYER_SIGNER.identity
    seller = seller_principals().identities[0]
    body.setdefault("buyer_principal", buyer.model_dump(mode="json"))
    body.setdefault("seller_principal", seller.model_dump(mode="json"))
    proposal = body.get("proposal")
    fields = proposal.get("fields") if isinstance(proposal, dict) else None
    amount = int(fields.get("amount", 0)) if isinstance(fields, dict) else 0
    body.setdefault("accepted_escrow_proposal", {
        "chain_name": "anvil", "escrow_address": "0x" + "cd" * 20,
        "fields": {}, "expiration_unix": 1_800_000_000,
    })
    agreement = Agreement(
        negotiation_id=negotiation_id,
        listing_id=request_body.get("listing_id") or "L-1",
        listing_hash="0" * 64,
        buyer=buyer.model_dump(mode="json"),
        seller=seller.model_dump(mode="json"),
        settlement=alkahest_option(),
        amount=amount,
        asset="usd",
        duration_seconds=0,
        start_utc="2025-01-01T00:00:00Z",
        accepted_at="2025-01-01T00:00:00Z",
    )
    return {
        **body,
        "agreement": agreement.model_dump(mode="json", exclude_none=True),
        "agreement_bytes": base64.b64encode(
            agreement.model_dump_json(exclude_none=True).encode("utf-8")
        ).decode("ascii"),
    }


def _in_turn(responses):
    """Answers each request with the next of ``responses``."""

    remaining = iter(responses)
    return lambda req: _with_accepted_agreement(req, next(remaining))


def _fixed_chain(decisions: list[NegotiationDecision]):
    """Build a single-middleware chain that returns pre-baked decisions in order.

    Lets tests pin the buyer's response to a specific seller counter
    without depending on the real ceiling-bisection or RL middlewares.
    """
    state = {"idx": 0}

    def _mw(history, context):
        if state["idx"] >= len(decisions):
            raise AssertionError(
                "_fixed_chain exhausted — test scripted too few decisions"
            )
        d = decisions[state["idx"]]
        state["idx"] += 1
        return d, context

    return [_mw]


# ---------------------------------------------------------------------------
# Resume happy paths
# ---------------------------------------------------------------------------


def test_resume_buyer_accepts_recovered_seller_price(seller):
    """Resume from a run-log where seller last countered at 90, buyer
    decides to accept. The seller echoes accept → outcome.agreed at 90."""
    seller.answer = _in_turn([
        # Single response: seller's accept echo to our continue-with-accept.
        {"action": "accept", "proposal": {"fields": {"amount": 90}}},
    ])

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, storefront_calls=vm_storefront_calls(BUYER_SIGNER), resolve_seller_principals=seller_principals, listing_id="L-1",
    initial_price=0,           # ignored in resume mode
    max_price=100,
    chain=_fixed_chain([
        NegotiationDecision(action="accept", proposal={"fields": {"amount": 90}}),
    ]),
    resume=ResumeState(
        negotiation_id="neg-resumed",
        transcript=[
            NegotiationRound(round_number=0, sender="us", action="initial", proposal={"fields": {"amount": 50}}),
            NegotiationRound(round_number=0, sender="them", action="counter", proposal={"fields": {"amount": 90}}),
        ],
        last_seller_proposal={"fields": {"amount": 90}},
        rounds_completed=1,
    ),)

    assert outcome.status == "agreed"
    assert outcome.agreed_amount == 90
    assert outcome.negotiation_id == "neg-resumed"
    # We made exactly one HTTP call — to /negotiate/{id}, never to /new.
    assert [request.url.path for request in seller.received] == ["/api/v1/negotiate/neg-resumed"]


def test_resume_signed_message_uses_continue_not_new(seller):
    """Resume signs the version 3 request profile on the existing thread."""

    seller.answer = _in_turn([
        {"action": "accept", "proposal": {"fields": {"amount": 80}}},
    ])

    negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, storefront_calls=vm_storefront_calls(BUYER_SIGNER), resolve_seller_principals=seller_principals, listing_id="L-1",
    initial_price=0,
    max_price=100,
    chain=_fixed_chain([
        NegotiationDecision(action="accept", proposal={"fields": {"amount": 80}}),
    ]),
    resume=ResumeState(
        negotiation_id="neg-xyz",
        transcript=[],
        last_seller_proposal={"fields": {"amount": 80}},
        rounds_completed=1,
    ),)

    [request] = seller.received
    hdrs = request.headers
    assert hdrs["market-operation"] == "negotiate_continue"
    assert hdrs["market-resource"] == "neg-xyz"
    assert 'tag="arkhai.market-request-signature.v3"' in hdrs["signature-input"]
    assert f'keyid="{principal_text(BUYER_SIGNER.identity)}"' in hdrs["signature-input"]
    assert request.url.path == "/api/v1/negotiate/neg-xyz"


def test_resume_buyer_counters_then_seller_accepts(seller):
    """Two-round resume: buyer counters at 70, seller accepts."""
    seller.answer = _in_turn([
        {"action": "accept", "proposal": {"fields": {"amount": 70}}},
    ])

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, storefront_calls=vm_storefront_calls(BUYER_SIGNER), resolve_seller_principals=seller_principals, listing_id="L-1",
    initial_price=0,
    max_price=100,
    chain=_fixed_chain([
        NegotiationDecision(action="counter", proposal={"fields": {"amount": 70}}),
    ]),
    resume=ResumeState(
        negotiation_id="neg-2",
        transcript=[],
        last_seller_proposal={"fields": {"amount": 80}},
        rounds_completed=1,
    ),)

    assert outcome.status == "agreed"
    assert outcome.agreed_amount == 70
    assert outcome.negotiation_id == "neg-2"
    [countered] = seller.bodies()
    assert countered["action"] == "counter"
    # The body the buyer signed: amounts are decimal-digit strings, so a
    # uint256 counter can be canonicalized at all.
    assert countered["proposal"]["fields"]["amount"] == "70"


def test_resume_buyer_exits(seller):
    """Buyer's strategy chooses exit → outcome.exited, reason carried."""
    seller.answer = _in_turn([
        # Seller's terminal echo to our exit. Body unused beyond the
        # round-loop's terminal-state detection.
        {"action": "exit", "reason": "buyer_exit"},
    ])

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, storefront_calls=vm_storefront_calls(BUYER_SIGNER), resolve_seller_principals=seller_principals, listing_id="L-1",
    initial_price=0,
    max_price=100,
    chain=_fixed_chain([
        NegotiationDecision(action="exit", reason="ceiling_breached"),
    ]),
    resume=ResumeState(
        negotiation_id="neg-3",
        transcript=[],
        last_seller_proposal={"fields": {"amount": 500}},
        rounds_completed=2,
    ),)

    assert outcome.status == "exited"
    assert outcome.reason == "ceiling_breached"


# ---------------------------------------------------------------------------
# Resume guards
# ---------------------------------------------------------------------------


def test_resume_without_last_seller_price_raises(seller):
    """Cannot resume the round loop without knowing the seller's last
    counter — the strategy needs `their_proposed_price`."""
    with pytest.raises(RuntimeError, match="no seller counter proposal"):
        negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, storefront_calls=vm_storefront_calls(BUYER_SIGNER), resolve_seller_principals=seller_principals, listing_id="L-1",
        initial_price=0,
        max_price=100,
        chain=_fixed_chain([]),
        resume=ResumeState(
            negotiation_id="neg-x",
            transcript=[],
            last_seller_proposal=None,
            rounds_completed=0,
        ),)


def test_resume_carries_rounds_completed_into_outcome(seller):
    """When resume points at rounds_completed=3, an immediate accept
    in the next round should report rounds=3 (not 1)."""
    seller.answer = _in_turn([
        {"action": "accept", "proposal": {"fields": {"amount": 60}}},
    ])

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, storefront_calls=vm_storefront_calls(BUYER_SIGNER), resolve_seller_principals=seller_principals, listing_id="L-1",
    initial_price=0,
    max_price=100,
    chain=_fixed_chain([
        NegotiationDecision(action="accept", proposal={"fields": {"amount": 60}}),
    ]),
    resume=ResumeState(
        negotiation_id="neg-late",
        transcript=[],
        last_seller_proposal={"fields": {"amount": 60}},
        rounds_completed=3,
    ),)

    assert outcome.rounds == 3


def test_resume_skips_negotiate_new_endpoint_entirely(seller):
    """Cross-cutting check: every HTTP call's URL contains the neg_id
    (i.e. /negotiate/{id}); none hit /negotiate/new."""
    seller.answer = _in_turn([
        {"action": "counter", "proposal": {"fields": {"amount": 75}}},
        {"action": "accept", "proposal": {"fields": {"amount": 70}}},
    ])

    negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, storefront_calls=vm_storefront_calls(BUYER_SIGNER), resolve_seller_principals=seller_principals, listing_id="L-1",
    initial_price=0,
    max_price=100,
    chain=_fixed_chain([
        NegotiationDecision(action="counter", proposal={"fields": {"amount": 70}}),
        NegotiationDecision(action="accept", proposal={"fields": {"amount": 70}}),
    ]),
    resume=ResumeState(
        negotiation_id="neg-multi",
        transcript=[],
        last_seller_proposal={"fields": {"amount": 85}},
        rounds_completed=1,
    ),)

    assert [request.url.path for request in seller.received] == ["/api/v1/negotiate/neg-multi"] * 2
