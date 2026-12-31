from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from functools import partial
from typing import Any
from unittest.mock import patch

import httpx
import injected_time
from arkhai_vms_buyer import storefront_calls
from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import (
    Ed25519Signer,
    Signer,
    TrustedIdentitySet,
    sign_market_response,
    verify_market_request,
)

BUYER_SIGNER = Ed25519Signer(b"\x31" * 32)
SELLER_SIGNER = Ed25519Signer(b"\x32" * 32)
SELLER_TRUST = TrustedIdentitySet(identities=(SELLER_SIGNER.identity,))

#: What a seller answers a request with: a body, or a status and a body.
Answer = Callable[[httpx.Request], "dict[str, Any] | tuple[int, dict[str, Any]]"]


def seller_principals() -> TrustedIdentitySet:
    return SELLER_TRUST

def alkahest_option(proposal: dict[str, Any] | None = None) -> SettlementOption:
    params = {"accepted_escrow": proposal or {}}
    token = (proposal or {}).get("fields", {}).get("token") or "usd"
    return SettlementOption(
        option_id=derive_settlement_option_id(
            price={"asset": token, "rates": []},
            settlement={"schema": "alkahest.v1", **(params or {})},
        ),
        price={"asset": token, "rates": []},
        settlement={"schema": "alkahest.v1", **(params or {})},
    )


def accepted_alkahest_agreement(negotiation_id, listing_id, amount, provision, proposal):
    option = alkahest_option(proposal.model_dump(mode="json"))
    return Agreement(
        negotiation_id=negotiation_id,
        listing_id=listing_id,
        listing_hash="0" * 64,
        buyer=BUYER_SIGNER.identity.model_dump(mode="json"),
        seller=SELLER_SIGNER.identity.model_dump(mode="json"),
        settlement=option,
        asset=option.price_asset,
        amount=amount,
        duration_seconds=provision.duration_seconds,
        provision_terms=provision.model_dump(mode="json"),
        start_utc="2025-01-01T00:00:00Z",
        accepted_at="2025-01-01T00:00:00Z",
    )


def with_accepted_agreement(request: httpx.Request, body: dict[str, Any]) -> dict[str, Any]:
    if body.get("action") != "accept" or body.get("agreement") is not None:
        return body

    request_body = json.loads(request.content) if request.content else {}
    negotiation_id = body.get("negotiation_id") or request.url.path.rsplit("/", 1)[-1]
    listing_id = request_body.get("listing_id") or "L-1"
    provision_terms = body.get("accepted_provision_terms") or request_body.get("provision_terms")
    if not isinstance(provision_terms, dict):
        provision_terms = None
    payload = provision_terms.get("payload", {}) if provision_terms else {}
    duration = payload.get("duration_seconds", 0) if isinstance(payload, dict) else 0
    start_utc = payload.get("start_utc") if isinstance(payload, dict) else None
    accepted_at = "2025-01-01T00:00:00Z"
    if not isinstance(start_utc, str) or start_utc.strip().lower() in {"", "now"}:
        start_utc = accepted_at
    body = dict(body)
    body.setdefault("accepted_escrow_proposal", {
        "chain_name": "anvil", "escrow_address": "0x" + "cd" * 20,
        "fields": {}, "expiration_unix": 1_800_000_000,
    })
    proposal = body.get("proposal")
    fields = proposal.get("fields") if isinstance(proposal, dict) else None
    amount = int(fields.get("amount", 0)) if isinstance(fields, dict) else 0
    buyer = request_body.get("buyer_principal") or BUYER_SIGNER.identity.model_dump(mode="json")
    seller = SELLER_SIGNER.identity.model_dump(mode="json")
    agreement = Agreement(
        negotiation_id=str(negotiation_id),
        listing_id=str(listing_id),
        listing_hash="0" * 64,
        buyer=buyer,
        seller=seller,
        settlement=alkahest_option(body.get("accepted_escrow_proposal")),
        asset=alkahest_option(body.get("accepted_escrow_proposal")).price_asset,
        amount=amount,
        duration_seconds=int(duration),
        start_utc=start_utc,
        provision_terms=provision_terms,
        accepted_at=accepted_at,
    )
    agreement_bytes = agreement.model_dump_json(exclude_none=True).encode("utf-8")
    return {
        **body,
        "buyer_principal": buyer,
        "seller_principal": seller,
        "agreement": agreement.model_dump(mode="json", exclude_none=True),
        "agreement_bytes": base64.b64encode(agreement_bytes).decode("ascii"),
    }


class Seller(httpx.AsyncBaseTransport):
    """The seller's storefront, reached by the buyer's own client.

    ``answer`` gives the body answering a request, or its status and body. A request is first
    verified as the storefront verifies it: signed by the buyer, and addressed to the seller.
    Its answer is signed by the seller, with the parties and the escrow every negotiation and
    settlement answer names where ``answer`` leaves them out.
    """

    def __init__(self, answer: Answer, signer: Signer = SELLER_SIGNER) -> None:
        self.answer = answer
        self._signer = signer
        self.received: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=content, query="",
        )
        assert verified.verified and verified.request is not None, verified.code
        assert verified.request.principal == BUYER_SIGNER.identity
        assert verified.request.addressed_to(self._signer.identity)
        self.received.append(request)
        answered = self.answer(request)
        status, body = answered if isinstance(answered, tuple) else (200, answered)
        if status == 200:
            body = {**_named(request), **body}
        answer = json.dumps(body).encode("utf-8")
        signed = sign_market_response(
            signer=self._signer, status=status, body=answer, request=verified.request.binding,
            created=injected_time.now(),
        )
        return httpx.Response(
            status, content=answer, headers={**signed.headers, "Content-Type": "application/json"},
        )

    def bodies(self) -> list[Any]:
        """The body of each request received, ``None`` for one with none."""

        return [json.loads(request.content) if request.content else None for request in self.received]


def _named(request: httpx.Request) -> dict[str, Any]:
    parts = request.url.path.split("/")
    if "negotiate" not in parts and "settle" not in parts:
        return {}
    parties = {
        "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
        "seller_principal": SELLER_SIGNER.identity.model_dump(mode="json"),
    }
    return {**parties, "escrow_uid": parts[parts.index("settle") + 1]} if "settle" in parts else parties


@contextmanager
def reaching(answer: Answer, signer: Signer = SELLER_SIGNER) -> Iterator[Seller]:
    """Every client the buyer builds reaches a :class:`Seller` giving ``answer``."""

    seller = Seller(answer, signer)
    built = partial(storefront_calls.storefront_client, transport=seller)
    with patch.object(storefront_calls, "storefront_client", built):
        yield seller


def in_turn(answers: Iterable[dict[str, Any]]) -> Answer:
    """Answers each request with the next of ``answers``, an acceptance with its Agreement."""

    remaining = iter(answers)
    return lambda request: with_accepted_agreement(request, next(remaining))
