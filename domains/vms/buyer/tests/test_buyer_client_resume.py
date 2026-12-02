"""Unit tests for `negotiate_with_seller(resume=...)`.

Resume mode is the path used by `market negotiate --from <id>` and
the negotiation-half of `market buy --from <id>`. The buyer
reconstructs `ResumeState` from a run-log and skips the round-0
``/negotiate/new`` POST: instead the seller's last counter is
synthesized as the in-loop ``reply`` and the round loop runs against
the existing thread.

These tests cover the orchestration in isolation: HTTP is mocked,
the strategy is pinned, and we assert on:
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
from dataclasses import dataclass
from unittest.mock import patch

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
from identity_helpers import (
    BUYER_SIGNER,
    seller_principals,
    signed_response_headers,
)


_BUYER_PK = "0x" + "11" * 32
_BUYER_ADDR = "0x" + "cc" * 20


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


@dataclass
class _MockResponse:
    status: int
    text: str
    headers: dict[str, str] | None = None

    def read(self):
        return self.text.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def _with_accepted_agreement(req, body):
    if body.get("action") != "accept":
        return body
    request_body = json.loads(req.data.decode("utf-8")) if req.data else {}
    negotiation_id = body.get("negotiation_id") or req.full_url.rstrip("/").rsplit("/", 1)[-1]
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


def _urlopen_capture(responses):
    """Return a urlopen replacement that yields the given responses in
    order and records every Request seen.

    The recorded list lets a test assert which URL the buyer POSTed
    to, which headers it set, and which body it sent — the resume
    contract is largely about routing, so observability matters.
    """
    seen: list[dict] = []
    it = iter(responses)

    def _fn(req, timeout=None):
        seen.append({
            "url": req.full_url,
            "headers": dict(req.header_items()),
            "body": json.loads(req.data.decode("utf-8")) if req.data else None,
        })
        body = _with_accepted_agreement(req, next(it))
        return _MockResponse(
            status=200,
            text=json.dumps(body),
            headers=signed_response_headers(req, body),
        )

    return _fn, seen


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


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_resume_buyer_accepts_recovered_seller_price(mock_urlopen):
    """Resume from a run-log where seller last countered at 90, buyer
    decides to accept. The seller echoes accept → outcome.agreed at 90."""
    fake, seen = _urlopen_capture([
        # Single response: seller's accept echo to our continue-with-accept.
        {"action": "accept", "proposal": {"fields": {"amount": 90}}},
    ])
    mock_urlopen.side_effect = fake

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, signer=BUYER_SIGNER, resolve_seller_principals=seller_principals, listing_id="L-1",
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
    assert len(seen) == 1
    assert seen[0]["url"].endswith("/negotiate/neg-resumed")
    assert "/negotiate/new" not in seen[0]["url"]


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_resume_signed_message_uses_continue_not_new(mock_urlopen):
    """Resume signs the version 3 request profile on the existing thread."""

    fake, seen = _urlopen_capture([
        {"action": "accept", "proposal": {"fields": {"amount": 80}}},
    ])
    mock_urlopen.side_effect = fake

    negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, signer=BUYER_SIGNER, resolve_seller_principals=seller_principals, listing_id="L-1",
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

    hdrs = {k.lower(): v for k, v in seen[0]["headers"].items()}
    assert hdrs["market-operation"] == "negotiate_continue"
    assert hdrs["market-resource"] == "neg-xyz"
    assert 'tag="arkhai.market-request-signature.v3"' in hdrs["signature-input"]
    assert f'keyid="{principal_text(BUYER_SIGNER.identity)}"' in hdrs["signature-input"]
    assert seen[0]["url"].endswith("/api/v1/negotiate/neg-xyz")


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_resume_buyer_counters_then_seller_accepts(mock_urlopen):
    """Two-round resume: buyer counters at 70, seller accepts."""
    fake, seen = _urlopen_capture([
        {"action": "accept", "proposal": {"fields": {"amount": 70}}},
    ])
    mock_urlopen.side_effect = fake

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, signer=BUYER_SIGNER, resolve_seller_principals=seller_principals, listing_id="L-1",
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
    assert seen[0]["body"]["action"] == "counter"
    # The body the buyer signed: amounts are decimal-digit strings, so a
    # uint256 counter can be canonicalized at all.
    assert seen[0]["body"]["proposal"]["fields"]["amount"] == "70"


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_resume_buyer_exits(mock_urlopen):
    """Buyer's strategy chooses exit → outcome.exited, reason carried."""
    fake, _seen = _urlopen_capture([
        # Seller's terminal echo to our exit. Body unused beyond the
        # round-loop's terminal-state detection.
        {"action": "exit", "reason": "buyer_exit"},
    ])
    mock_urlopen.side_effect = fake

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, signer=BUYER_SIGNER, resolve_seller_principals=seller_principals, listing_id="L-1",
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


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_resume_without_last_seller_price_raises(mock_urlopen):
    """Cannot resume the round loop without knowing the seller's last
    counter — the strategy needs `their_proposed_price`."""
    mock_urlopen.side_effect = AssertionError("must not be called")

    with pytest.raises(RuntimeError, match="no seller counter proposal"):
        negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, signer=BUYER_SIGNER, resolve_seller_principals=seller_principals, listing_id="L-1",
        initial_price=0,
        max_price=100,
        chain=_fixed_chain([]),
        resume=ResumeState(
            negotiation_id="neg-x",
            transcript=[],
            last_seller_proposal=None,
            rounds_completed=0,
        ),)


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_resume_carries_rounds_completed_into_outcome(mock_urlopen):
    """When resume points at rounds_completed=3, an immediate accept
    in the next round should report rounds=3 (not 1)."""
    fake, _ = _urlopen_capture([
        {"action": "accept", "proposal": {"fields": {"amount": 60}}},
    ])
    mock_urlopen.side_effect = fake

    outcome = negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, signer=BUYER_SIGNER, resolve_seller_principals=seller_principals, listing_id="L-1",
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


@patch("core_buyer.negotiation_client.urllib.request.urlopen")
def test_resume_skips_negotiate_new_endpoint_entirely(mock_urlopen):
    """Cross-cutting check: every HTTP call's URL contains the neg_id
    (i.e. /negotiate/{id}); none hit /negotiate/new."""
    fake, seen = _urlopen_capture([
        {"action": "counter", "proposal": {"fields": {"amount": 75}}},
        {"action": "accept", "proposal": {"fields": {"amount": 70}}},
    ])
    mock_urlopen.side_effect = fake

    negotiate_with_seller(seller_url="http://seller:8001", principal=BUYER_SIGNER.identity, signer=BUYER_SIGNER, resolve_seller_principals=seller_principals, listing_id="L-1",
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

    assert len(seen) == 2
    for call in seen:
        assert "/negotiate/neg-multi" in call["url"]
        assert call["url"].endswith("/negotiate/neg-multi")
