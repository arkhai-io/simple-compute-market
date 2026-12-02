"""Version 2's signed frame and envelope models, kept only to read retained evidence.

Nothing signs or accepts version 2 on the wire: these tests hold the frame a
retained version 2 message was signed over, which the evidence verifiers rebuild,
and the strictness of the models a retained message decodes into.
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
from pydantic import ValidationError

import market_identity
from market_identity import (
    EMPTY_BODY,
    REQUEST_PROTOCOL,
    AuthenticatedRequest,
    AuthenticatedResponse,
    Ed25519Signer,
    Eip191Signer,
    Signer,
    TrustedIdentitySet,
    VerificationCode,
    canonical_body_hash,
    canonical_json,
    verify_request_evidence,
    verify_response_evidence,
)
from market_identity.canonical import canonical_request_bytes
from market_identity.fixtures.messages import build_v2_request, build_v2_response
from market_identity.models import RequestEnvelope
from conftest import BODY, NOW

_FIELDS = dict(
    role="buyer", operation="negotiation.advance", resource="negotiation/thread-17",
    request_id="7f0ed41b-6ad8-4a1f-94dc-80691c28b841",
)


def test_canonical_json_and_empty_body_hash_are_deterministic() -> None:
    left = {"z": [3, None, True], "a": {"é": "value"}}
    right = {"a": {"é": "value"}, "z": [3, None, True]}
    assert canonical_json(left) == canonical_json(right)
    assert canonical_json(left) == b'{"a":{"\xc3\xa9":"value"},"z":[3,null,true]}'
    assert canonical_body_hash(left) == hashlib.sha256(canonical_json(left)).hexdigest()
    assert canonical_body_hash() == hashlib.sha256(b"").hexdigest()
    assert canonical_body_hash(None) == hashlib.sha256(b"null").hexdigest()
    assert canonical_body_hash(EMPTY_BODY) != canonical_body_hash(None)


def test_request_canonical_fixture_is_four_byte_length_delimited(
    request_envelope: RequestEnvelope,
) -> None:
    fields = (
        REQUEST_PROTOCOL,
        request_envelope.role,
        request_envelope.principal.scheme.value,
        request_envelope.principal.identifier,
        request_envelope.method,
        request_envelope.operation,
        request_envelope.resource,
        request_envelope.request_id,
        str(request_envelope.timestamp),
        request_envelope.body_hash,
    )
    expected = b"".join(
        len(field.encode()).to_bytes(4, "big") + field.encode() for field in fields
    )
    assert canonical_request_bytes(request_envelope) == expected


def test_length_delimiting_prevents_operation_resource_collisions(
    request_envelope: RequestEnvelope,
) -> None:
    first = RequestEnvelope.model_validate(
        {**request_envelope.model_dump(mode="python"), "operation": "ab", "resource": "c"}
    )
    second = RequestEnvelope.model_validate(
        {**request_envelope.model_dump(mode="python"), "operation": "a", "resource": "bc"}
    )
    assert first.operation + first.resource == second.operation + second.resource
    assert canonical_request_bytes(first) != canonical_request_bytes(second)


def _other_principal(signer: Signer):
    if signer.identity.scheme.value == "ed25519":
        return Ed25519Signer(b"\x01" * 32).identity
    return Eip191Signer(b"\x01" * 32).identity


@pytest.mark.parametrize(
    "field", ("role", "method", "operation", "resource", "request_id", "timestamp", "body_hash", "principal"),
)
def test_every_signed_field_of_a_retained_version_2_request_is_bound_by_its_proof(
    signer: Signer, field: str
) -> None:
    request = build_v2_request(signer=signer, body=BODY, timestamp=NOW, **_FIELDS)
    changes: dict[str, Any] = {
        "role": "seller",
        "method": "PUT",
        "operation": "negotiation.cancel",
        "resource": "negotiation/thread-18",
        "request_id": "changed-request-id",
        "timestamp": NOW + 1,
        "body_hash": canonical_body_hash({"changed": True}),
        "principal": _other_principal(signer),
    }
    mutated = AuthenticatedRequest.model_validate({**request.model_dump(mode="python"), field: changes[field]})
    body = canonical_json({"changed": True} if field == "body_hash" else BODY)
    trusted = TrustedIdentitySet(identities=(mutated.principal,))

    assert verify_request_evidence(request, body=canonical_json(BODY), trusted=TrustedIdentitySet(
        identities=(signer.identity,))).verified
    assert verify_request_evidence(mutated, body=body, trusted=trusted).code == VerificationCode.INVALID_PROOF


@pytest.mark.parametrize(
    "field", ("method", "operation", "resource", "request_id", "timestamp", "status", "body_hash", "principal"),
)
def test_every_signed_field_of_a_retained_version_2_response_is_bound_by_its_proof(
    signer: Signer, field: str
) -> None:
    body = {"state": "accepted"}
    response = build_v2_response(signer=signer, body=body, status=202, timestamp=NOW, **_FIELDS | {"role": "storefront"})
    changes: dict[str, Any] = {
        "method": "PUT",
        "operation": "negotiation.cancel",
        "resource": "negotiation/thread-18",
        "request_id": "changed-response-id",
        "timestamp": NOW + 1,
        "status": 200,
        "body_hash": canonical_body_hash({"state": "changed"}),
        "principal": _other_principal(signer),
    }
    mutated = AuthenticatedResponse.model_validate({**response.model_dump(mode="python"), field: changes[field]})
    sent = canonical_json({"state": "changed"} if field == "body_hash" else body)
    trusted = TrustedIdentitySet(identities=(mutated.principal,))

    assert verify_response_evidence(response, body=canonical_json(body), trusted=TrustedIdentitySet(
        identities=(signer.identity,))).verified
    assert verify_response_evidence(mutated, body=sent, trusted=trusted).code == VerificationCode.INVALID_PROOF


@pytest.mark.parametrize(
    "name",
    (
        "sign_request", "sign_response", "verify_request", "verify_response", "classify_replay",
        "request_hash", "ReplayCode", "ReplayResult", "VerificationResult", "ReplayIdentity",
        "ReplayReservation", "RequestEnvelope", "ResponseEnvelope", "canonical_request_bytes",
        "canonical_response_bytes",
    ),
)
def test_the_kit_offers_no_version_2_signing_or_acceptance(name: str) -> None:
    """Version 2 is read only as retained evidence, through the evidence verifiers;
    its frame and unsigned envelopes stay inside the kit, for them."""
    assert not hasattr(market_identity, name)


def test_envelope_models_are_frozen_and_reject_extra_fields(
    request_envelope: RequestEnvelope,
) -> None:
    with pytest.raises(ValidationError):
        request_envelope.role = "seller"
    with pytest.raises(ValidationError):
        RequestEnvelope(
            **request_envelope.model_dump(mode="python"),
            unsigned_query="changes-behavior",
        )
