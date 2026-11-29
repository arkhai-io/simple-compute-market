"""Accepted pricing checked against a listing read through the registry client.

The buyer's pricing record is the listing as the registry served it, lifted into
the VM buyer's domain record. The registry double stands where a registry answers
its listing read: it verifies the signed read, then answers ``GET /listings/{id}``
with the seller's published document, the seller's signed publication beside it as
the registry kept it -- the exact body and the record of the seller's version 3
publish -- signed over the request it answers, as the registry signs every answer.

Every key and identity here is a deterministic development value; none may be
used on a public network.
"""

from __future__ import annotations

import json

import httpx
import injected_time
import pytest
from market_identity import Ed25519Signer, principal_text, sign_market_response, verify_market_request
from registry_client import SyncRegistryClient

from arkhai_vms_buyer.pricing_record import retained_pricing_record, verify_pricing_acceptance
from arkhai_vms_buyer.registry_listing import domain_listing_record
from identity_helpers import BUYER_SIGNER, SELLER_TRUST
from test_per_period_acceptance import (
    PERIOD_PRICE,
    QUARTER_HOUR,
    REGISTRY_SIGNER,
    REGISTRY_TRUST,
    _accepting_reply,
    _agreement,
    priced_listing,
    publication_body,
    signed_publication,
)

_REGISTRY_URL = "http://registry.test"


def _registry(listing: dict, publication: dict) -> httpx.MockTransport:
    """A registry serving one listing: the seller's document with the registry's
    fields laid over it, as the registry's listing read lays them."""

    document = {key: value for key, value in listing.items() if key != "rate_structure"}
    served = {
        **document,
        "publication": publication,
        "updates": {},
        "publisher_id": 7,
        "publisher_principals": SELLER_TRUST.model_dump(mode="json"),
        "status": "open",
        "created_at": "2026-11-12T00:00:00+00:00",
        "updated_at": "2026-11-12T00:00:00+00:00",
    }

    def answer(request: httpx.Request) -> httpx.Response:
        query = request.url.query.decode()
        verification = verify_market_request(
            method=request.method, headers=request.headers, body=request.content,
            query=f"?{query}" if query else "",
        )
        assert verification.verified and verification.request is not None, verification.code
        assert request.url.path == f"/listings/{listing['listing_id']}"
        body = json.dumps(served).encode()
        signed = sign_market_response(
            signer=REGISTRY_SIGNER, status=200, body=body, request=verification.request.binding,
            created=injected_time.now(),
        )
        return httpx.Response(200, content=body, headers={**signed.headers, "Content-Type": "application/json"})

    return httpx.MockTransport(answer)


def _read(listing: dict, publication: dict) -> dict:
    client = SyncRegistryClient(
        _REGISTRY_URL, signer=BUYER_SIGNER, caller_role="buyer", expected_registries=REGISTRY_TRUST,
        registry_authority="registry.test", transport=_registry(listing, publication),
    )
    with client:
        return domain_listing_record(client.get_listing(listing["listing_id"]).to_dict())


def test_an_acceptance_against_a_version_3_publication_read_through_the_registry_client():
    listing = priced_listing()
    record = retained_pricing_record(_read(listing, signed_publication(publication_body(listing))))
    assert record["publication"]["request"]["protocol"] == "arkhai.market-request-signature.v3"
    verify_pricing_acceptance(
        record, _agreement(record, PERIOD_PRICE), _accepting_reply(record),
        multiplier=10_000, project_billing=lambda _option: QUARTER_HOUR,
    )


def test_a_publication_another_seller_signed_is_refused_after_the_registry_read():
    listing = priced_listing()
    other = Ed25519Signer(b"\x34" * 32)
    publication = signed_publication(publication_body(listing))
    publication["request"]["principal"] = principal_text(other.identity)
    record = retained_pricing_record(_read(listing, publication))
    with pytest.raises(ValueError, match="seller publication verification failed"):
        verify_pricing_acceptance(
            record, _agreement(record, PERIOD_PRICE), _accepting_reply(record),
            multiplier=10_000, project_billing=lambda _option: QUARTER_HOUR,
        )

