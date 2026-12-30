"""A buyer's evidence store keeps the seller's acceptance before the buyer pays.

Library integration: the shared negotiation loop over the clients' signing transport, whose
capture is the store, on disk. The seller answers in process.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import Callable
from typing import Any

import httpx
import injected_time
from core_buyer.negotiation_client import negotiate_with_seller
from market_authenticated_requests.fixtures.small_specification import signed, small_specification
from market_core.schemas import Agreement
from market_deal_lifecycle_buyer import FileEvidenceStore
from market_identity import Ed25519Signer, TrustedIdentitySet, sign_market_response, stated_request_binding
from market_policy.negotiation_middleware import NegotiationDecision
from market_signed_http import SigningTransport, request_identity

# Deterministic development identities; never use these keys on a public network.
BUYER = Ed25519Signer(bytes([17]) * 32)
SELLER = Ed25519Signer(bytes([34]) * 32)
TRUSTED = TrustedIdentitySet(identities=(SELLER.identity,))
SELLER_URL = "http://seller.example"
OPENING = signed("negotiate_new", roles=("buyer",), resource="{$request.body#/listing_id}")
DOCUMENT = small_specification({("post", "/openings"): ("negotiate_new", OPENING)})
TERMS = {"kind": "example.v1", "version": 1, "payload": {}}


class Calls:
    """The storefront calls of a buyer whose every signed message goes to ``store``."""

    def __init__(
        self, store: FileEvidenceStore, seller: httpx.BaseTransport, trusted: Callable[[], TrustedIdentitySet]
    ) -> None:
        self._http = httpx.Client(
            base_url=SELLER_URL,
            transport=SigningTransport(
                seller, document=DOCUMENT, base_url=SELLER_URL, signer=BUYER, role="buyer", trusted=trusted,
                capture=store.capture,
            ),
        )

    def negotiate_new(self, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        return self._http.post("/openings", json=body, headers=request_identity(request_id=request_id)).json()

    def negotiate_continue(self, negotiation_id: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        raise AssertionError("the seller accepts the opening")

    def settle_escrow(self, escrow_uid: str, body: dict[str, Any], *, request_id: str) -> dict[str, Any]:
        raise AssertionError("a negotiation settles nothing")

    def settle_status(self, escrow_uid: str) -> dict[str, Any]:
        raise AssertionError("a negotiation settles nothing")


def test_acceptance_is_durable_before_payment(tmp_path) -> None:
    agreement = Agreement(
        negotiation_id="neg-1", listing_id="listing-1", listing_hash="0" * 64,
        buyer=BUYER.identity.model_dump(mode="json"), seller=SELLER.identity.model_dump(mode="json"),
        amount=4200, duration_seconds=3600, start_utc="2025-01-01T00:00:00Z", accepted_at="2025-01-01T00:00:00Z",
    )
    raw = json.dumps(
        {
            "negotiation_id": "neg-1", "action": "accept", "proposal": {"fields": {"amount": 4200}},
            "buyer_principal": agreement.buyer, "seller_principal": agreement.seller,
            "accepted_provision_terms": TERMS, "agreement": agreement.model_dump(mode="json", exclude_none=True),
            "agreement_bytes": base64.b64encode(agreement.model_dump_json(exclude_none=True).encode()).decode(),
        },
        indent=2,
    ).encode()

    def accept(request: httpx.Request) -> httpx.Response:
        binding = stated_request_binding(method=request.method, headers=dict(request.headers))
        proof = sign_market_response(signer=SELLER, status=200, body=raw, request=binding, created=injected_time.now())
        return httpx.Response(200, headers=proof.headers, content=raw)

    def open_at_4200(_history, context):
        return NegotiationDecision(action="counter", proposal={"fields": {"amount": 4200}}), context

    store = FileEvidenceStore(tmp_path / "evidence")
    checked = []

    def before_payment(_outcome) -> None:
        items = asyncio.run(FileEvidenceStore(store.root).read("neg-1")).items
        assert items[0].body == raw
        assert items[0].headers == {}
        assert items[0].context["response"]["request_id"]
        assert items[1].kind == "signed_request"
        checked.append("neg-1")

    outcome = negotiate_with_seller(
        seller_url=SELLER_URL, principal=BUYER.identity,
        storefront_calls=lambda _url, trusted: Calls(store, httpx.MockTransport(accept), trusted),
        listing_id="listing-1", resolve_seller_principals=lambda: TRUSTED,
        initial_price=4200, max_price=4200, unit_count=1, provision_terms=TERMS, escrow_proposal={},
        encode_escrow_proposal=lambda _: {"fields": {"amount": 4200}}, chain=[open_at_4200],
        validate_acceptance=before_payment,
    )

    assert outcome.status == "agreed"
    assert checked == ["neg-1"]
    store.remember_commitment("neg-1", "first")
    store.remember_commitment("neg-1", "second")
    store.remember_commitment("neg-1", "second")
    reopened = asyncio.run(FileEvidenceStore(store.root).read("neg-1"))
    assert [(kept.commitment_ref, kept.superseded) for kept in reopened.commitments] == [
        ("first", True), ("second", False),
    ]
    assert reopened.items[0].body == raw
