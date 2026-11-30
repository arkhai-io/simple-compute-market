"""A version 2 signed message as a buyer's evidence store keeps it.

A buyer's store captures version 3 records; an item it holds for a version 2
message stays in it for its deal's retention, and every reader of the store reads
it as it is. ``build_v2_evidence_item()`` gives such an item, laid out exactly
as the store wrote it -- the envelope's fields beside the principals it was
verified against, the producer and the body's digest, and the headers it arrived
under -- for a test to ``put`` into a store. The envelope comes from
``market_identity.fixtures.messages``' version 2 builders.

Usage in a consumer test::

    from market_identity.fixtures.messages import build_v2_response
    from market_deal_lifecycle_buyer.fixtures.evidence import build_v2_evidence_item

    envelope = build_v2_response(signer=seller, body=payload, role="seller", ...)
    await store.put("neg-1", build_v2_evidence_item(envelope, body=raw, expected_principals=trust))
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping

from market_deal_lifecycle_contracts.models import EvidenceItem
from market_identity import AuthenticatedRequest, AuthenticatedResponse, TrustedIdentitySet


def build_v2_evidence_item(
    envelope: AuthenticatedRequest | AuthenticatedResponse,
    *,
    body: bytes,
    expected_principals: TrustedIdentitySet,
    headers: Mapping[str, str] | None = None,
) -> EvidenceItem:
    """The item a buyer's store kept for a version 2 ``envelope`` over the exact
    ``body`` it arrived with."""

    kept_headers = dict(headers or {})
    context = envelope.model_dump(mode="json")
    context["expected_principals"] = expected_principals.model_dump(mode="json")
    context["producer"] = envelope.principal.model_dump(mode="json")
    context["digest"] = hashlib.sha256(body).hexdigest()
    identity = json.dumps([context, kept_headers], sort_keys=True).encode() + body
    return EvidenceItem(
        evidence_id=hashlib.sha256(identity).hexdigest(),
        kind="signed_response" if isinstance(envelope, AuthenticatedResponse) else "signed_request",
        classification="seller_assertion" if envelope.role == "seller" else "buyer_observation",
        recorded_at=envelope.timestamp,
        body=base64.b64encode(body),
        headers=kept_headers,
        context=context,
    )
