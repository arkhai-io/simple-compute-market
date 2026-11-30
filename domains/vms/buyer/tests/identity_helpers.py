from __future__ import annotations

import base64
import json
import time
from typing import Any
from urllib.parse import urlsplit

from market_core.schemas import Agreement, SettlementOption, derive_settlement_option_id
from market_identity import (
    Ed25519Signer,
    TrustedIdentitySet,
    sign_market_response,
    verify_market_request,
)

BUYER_SIGNER = Ed25519Signer(b"\x31" * 32)
SELLER_SIGNER = Ed25519Signer(b"\x32" * 32)
SELLER_TRUST = TrustedIdentitySet(identities=(SELLER_SIGNER.identity,))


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


def with_accepted_agreement(request: Any, body: dict[str, Any]) -> dict[str, Any]:
    if body.get("action") != "accept" or body.get("agreement") is not None:
        return body

    request_body = (
        json.loads(request.data.decode("utf-8")) if getattr(request, "data", None) else {}
    )
    negotiation_id = body.get("negotiation_id") or request.full_url.rstrip("/").rsplit("/", 1)[-1]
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


def signed_response_headers(
    request: Any,
    body: dict[str, Any],
    *,
    status: int = 200,
) -> dict[str, str]:
    """The seller's signature over ``json.dumps(body)`` answering ``request``.

    The seller first verifies the request as the storefront does: a version 3
    request addressed to it, for the operation and resource the route binds.
    """

    url = request.full_url.rstrip("/")
    path = urlsplit(url).path
    if path.endswith("/negotiate/new"):
        operation = "negotiate_new"
        resource = str(json.loads(request.data.decode("utf-8"))["listing_id"])
    elif path.endswith("/status") and "/settle/" in path:
        operation = "settle_status"
        resource = path.rsplit("/", 2)[-2]
    elif path.endswith("/lifecycle"):
        operation = "lifecycle_peer" if request.get_method() == "POST" else "lifecycle_buyer_read"
        resource = path.rsplit("/", 2)[-2]
    elif "/settle/" in path:
        operation = "settle_escrow"
        resource = path.rsplit("/", 1)[-1]
    else:
        operation = "negotiate_continue"
        resource = path.rsplit("/", 1)[-1]
    query = urlsplit(url).query
    verified = verify_market_request(
        method=request.get_method(),
        headers=dict(request.header_items()),
        body=request.data or b"",
        query="?" + query if query else "",
    )
    assert verified.verified and verified.request is not None, verified.code
    assert (verified.request.operation, verified.request.resource) == (operation, resource)
    assert verified.request.addressed_to(SELLER_SIGNER.identity)
    return sign_market_response(
        signer=SELLER_SIGNER,
        status=status,
        body=json.dumps(body).encode("utf-8"),
        request=verified.request.binding,
        created=int(time.time()),
    ).headers
