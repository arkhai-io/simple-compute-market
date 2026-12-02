"""End-delivery receipt binding and offline verification under Agreement principals."""

from __future__ import annotations

import json

from market_deal_lifecycle_contracts.models import (
    EndDeliveryAcknowledgement, EndDeliveryMessage, SignedEndDeliveryReceipt,
)
from market_deal_lifecycle_contracts.routes import lifecycle_route
from market_identity import (
    Identity, TrustedIdentitySet, verify_request_evidence, verify_response_evidence,
)


def verify_end_acknowledgement(
    receipt: SignedEndDeliveryReceipt, *, negotiation_id: str, buyer: Identity, seller: Identity,
) -> EndDeliveryAcknowledgement:
    """Verify kept evidence, not transport freshness, against the exact Agreement.

    Freshness and replay admission belong to the live routes; a kept receipt stays
    verifiable long after it was signed, whichever version signed it. The request
    must be the Agreement buyer's signed surrender of this negotiation, and the
    response the Agreement seller's answer to that request: the seller alone is
    trusted for it, which binds its signer, so no role is asked of it.
    """
    request_body = json.loads(receipt.request_body)
    response_body = json.loads(receipt.response_body)
    request = EndDeliveryMessage.model_validate(request_body)
    acknowledgement = EndDeliveryAcknowledgement.model_validate(response_body)
    if (request.negotiation_id != negotiation_id or acknowledgement.negotiation_id != negotiation_id or
            acknowledgement.operation_key != request.operation_key):
        raise ValueError("end acknowledgement changed request identity")
    operation = lifecycle_route("lifecycle_peer")["operation"]
    request_result = verify_request_evidence(
        receipt.request, body=receipt.request_body,
        trusted=TrustedIdentitySet(identities=(buyer,)),
        expected_role="buyer", expected_operation=operation, expected_resource=negotiation_id,
    )
    if not request_result.verified or request_result.evidence is None:
        raise ValueError(f"end request signature binding failed: {request_result.code.value}")
    response_result = verify_response_evidence(
        receipt.response, body=receipt.response_body,
        trusted=TrustedIdentitySet(identities=(seller,)),
        expected_operation=operation, expected_resource=negotiation_id,
    )
    if not response_result.verified or response_result.evidence is None:
        raise ValueError(f"end response signature binding failed: {response_result.code.value}")
    if response_result.evidence.request_id != request_result.evidence.request_id:
        raise ValueError("end response signature binding failed: it answers another request")
    if not 200 <= response_result.evidence.status < 300:
        raise ValueError("a rejected response is not an end acknowledgement")
    return acknowledgement
