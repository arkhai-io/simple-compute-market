"""Acceptance-bound pricing inputs and their seller publication proof."""

import base64
import json
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from arkhai_vms import normalize_vm_provision_terms, vm_listing_resource_shape
from arkhai_vms_listings.models import registry_rate_structure
from arkhai_vms_negotiation.amounts import (
    quote_from_multiplier, rate_structure_digest, selected_billing_basis,
)
from market_core.schemas import Agreement, BillingProjection, agreed_price
from market_policy.scalar_policies import parse_wire_amount
from market_deal_lifecycle_buyer import retained_message
from market_identity import (
    Identity, TrustedIdentitySet, VerificationCode, verify_request_evidence, verify_response_evidence,
)

#: The listing fields a pricing record keeps. ``publication`` and ``updates`` are
#: the seller's signed publication and updates as the registry serves them; a
#: record may hold them as ``publisher_publication`` and ``publisher_updates``, the
#: names it was retained under, and still verifies.
_RETAINED_FIELDS = (
    "listing_id", "storefront_url", "seller_principal", "listing_resource",
    "pricing", "rate_structure", "settlement_options", "accepted_escrows",
    "publication", "updates", "publisher_publication", "publisher_updates",
    "publisher_principals", "publisher_id", "source_registry_url",
    "source_registry_authority",
)

#: The resource a seller's signed publish names: none under version 3, where a
#: publish has no target, or the constant ``listings`` a version 2 publish signed.
_PUBLISH_RESOURCES = (None, "listings")


def retained_pricing_record(listing: Mapping[str, Any]) -> dict[str, Any]:
    """Keep pricing inputs and seller proof together for accepted recovery.

    This is retention, not verification. The raw publication preserves signed
    bytes and request context that a reconstructed listing subset cannot prove.
    Copy nested values so later selection or listing edits cannot rewrite them.
    """
    return deepcopy({key: listing[key] for key in _RETAINED_FIELDS if key in listing})


def verified_pricing_publication(record: Mapping[str, Any]) -> dict[str, Any]:
    """Verify the retained seller publication through the request evidence verifier.

    The publication's request is a version 3 record or a version 2 envelope,
    which the verifier tells apart by its ``protocol``, checked against the
    listing's publisher principals with no freshness: historical evidence is not a
    live request. Accepted trust and signed bytes must remain together; a current
    registry listing cannot replace either the publication or its pricing.

    A publication carries its listing-level prices in one ``pricing`` object,
    so the whole object is compared, its asking rate with its family rates. The
    record's ``rate_structure`` is the copy the amount codec reads, lifted from
    ``pricing.rate_structure``; it must equal the signed one, or a quote could
    derive from rates the seller never published.
    """
    try:
        proof = record.get("publication")
        if proof is None:
            proof = record["publisher_publication"]
        signed = base64.b64decode(proof["body_base64"], validate=True)
        body = json.loads(signed)
        trust = TrustedIdentitySet.model_validate(record["publisher_principals"])
        checked = verify_request_evidence(
            proof["request"], body=signed, trusted=trust,
            expected_role="seller", expected_operation="listing.publish",
        )
        if not checked.verified:
            raise ValueError(f"seller publication verification failed: {checked.code.value}")
        if checked.evidence is None or checked.evidence.resource not in _PUBLISH_RESOURCES:
            raise ValueError("seller publication verification failed: context_mismatch")
        for key in ("listing_id", "storefront_url", "listing_resource", "pricing", "settlement_options"):
            if key not in body or body[key] != record.get(key):
                raise ValueError(f"retained pricing differs from seller publication: {key}")
        if registry_rate_structure(body) != record.get("rate_structure"):
            raise ValueError("retained pricing differs from seller publication: rate_structure")
        return body
    except (KeyError, TypeError) as exc:
        raise ValueError("accepted pricing requires retained seller publication proof and trust") from exc


def verify_pricing_reply(record: Mapping[str, Any], reply: Mapping[str, Any]) -> None:
    if reply.get("action") not in {"counter", "accept"}:
        return
    publication = verified_pricing_publication(record)
    digest = rate_structure_digest({"rate_structure": registry_rate_structure(publication)})
    if digest is None or reply.get("rate_structure_digest") != digest:
        raise ValueError("seller round changed the published rate-structure identity")


def verify_pricing_acceptance(
    record: Mapping[str, Any], agreement: Agreement, reply: Mapping[str, Any], *,
    multiplier: int | None, project_billing: BillingProjection,
) -> None:
    """Bind published rates, transcript scalar and exact accepted monetary terms."""
    verify_pricing_reply(record, reply)
    pin = reply.get("pricing_pin")
    if not isinstance(pin, Mapping) or pin.get("rate_structure_digest") != rate_structure_digest(record):
        raise ValueError("accepted pricing requires a matching signed pricing pin")
    raw = pin.get("multiplier")
    if not isinstance(raw, str) or not raw.isascii() or not raw.isdecimal() or str(int(raw)) != raw:
        raise ValueError("signed pricing pin has an invalid multiplier")
    if multiplier is None or int(raw) != multiplier:
        raise ValueError("signed pricing multiplier differs from transcript")
    trust = TrustedIdentitySet.model_validate(record["publisher_principals"])
    if Identity.model_validate(agreement.seller) not in trust:
        raise ValueError("accepted seller differs from retained publisher trust")
    if agreement.settlement is None:
        raise ValueError("accepted pricing requires the exact published settlement option")
    price = agreed_price(agreement, record, project_billing=project_billing)
    terms = normalize_vm_provision_terms(agreement.provision_terms)
    # The seller keeps the buyer's provision terms as signed; they carry a
    # duration only when the buyer named one. An omitted horizon is the seller's
    # to resolve, and the buyer's accepted-horizon check holds it to the bounds.
    if terms.duration_seconds is not None and terms.duration_seconds != agreement.duration_seconds:
        raise ValueError("Agreement duration differs from accepted provision terms")
    proposal = {"settlement_selection": {
        "option_id": agreement.settlement.option_id,
        "settlement": {"schema": agreement.settlement.settlement_schema},
    }}
    expected = quote_from_multiplier(
        record, proposal, multiplier, agreement.duration_seconds,
        vm_listing_resource_shape(terms.compute_resource) if terms.compute_resource is not None else None,
        price_basis=selected_billing_basis(record, proposal, project_billing),
    )
    if price.amount != expected:
        raise ValueError("accepted monetary amount differs from authenticated pricing")


def verify_recovered_pricing(
    record: Mapping[str, Any], agreement: Agreement, agreement_bytes: str,
    evidence: Any, *, project_billing: BillingProjection,
) -> None:
    """Require the archived seller acceptance, not an unsigned reconstructed pin.

    The buyer store's signed messages are read through the evidence verifiers,
    which tell a version 3 record from a version 2 envelope by its ``protocol``,
    against the Agreement's parties alone, with no freshness: a retained message
    is not a live answer.
    """
    seller = TrustedIdentitySet(identities=(Identity.model_validate(agreement.seller),))
    buyer = TrustedIdentitySet(identities=(Identity.model_validate(agreement.buyer),))
    previous_counter = None
    for item in evidence.items:
        retained = retained_message(item)
        if item.kind != "signed_response" or retained is None:
            continue
        reply = json.loads(item.body)
        operation = retained.get("operation")
        if operation not in {"negotiate_new", "negotiate_continue"}:
            continue
        if (operation == "negotiate_new" and reply.get("negotiation_id") != agreement.negotiation_id or
                operation == "negotiate_continue" and retained.get("resource") != agreement.negotiation_id):
            continue
        resource = agreement.listing_id if operation == "negotiate_new" else agreement.negotiation_id
        checked = verify_response_evidence(
            retained, body=item.body, trusted=seller,
            expected_operation=operation, expected_resource=resource,
        )
        response = checked.evidence
        if checked.code != VerificationCode.VERIFIED or response is None or not 200 <= response.status < 300:
            raise ValueError("retained pricing response signature/context is invalid")
        verify_pricing_reply(record, reply)
        scalar = parse_wire_amount(((reply.get("proposal") or {}).get("fields") or {}).get("amount"))
        if reply.get("action") == "counter":
            previous_counter = scalar
            continue
        if reply.get("action") != "accept" or reply.get("agreement_bytes") != agreement_bytes:
            continue
        if (Agreement.model_validate(reply.get("agreement")) != agreement or
                reply.get("buyer_principal") != agreement.buyer or reply.get("seller_principal") != agreement.seller):
            raise ValueError("retained pricing acceptance differs from accepted Agreement")
        for request_item in evidence.items:
            request = retained_message(request_item)
            if (request_item.kind != "signed_request" or request is None
                    or request.get("request_id") != response.request_id):
                continue
            request_checked = verify_request_evidence(
                request, body=request_item.body, trusted=buyer, expected_role="buyer",
                expected_operation=operation, expected_resource=resource,
            )
            request_body = json.loads(request_item.body)
            if (request_checked.code != VerificationCode.VERIFIED
                    or request_body.get("buyer_principal") != agreement.buyer):
                raise ValueError("retained pricing request signature/context is invalid")
            if scalar is None:
                scalar = previous_counter if request_body.get("action") == "accept" else parse_wire_amount(
                    ((request_body.get("proposal") or {}).get("fields") or {}).get("amount"),
                )
            verify_pricing_acceptance(record, agreement, reply, multiplier=scalar, project_billing=project_billing)
            return
        raise ValueError("retained pricing acceptance has no matching signed buyer request")
    raise ValueError("accepted pricing requires retained signed acceptance evidence")
