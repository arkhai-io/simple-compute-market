"""The evidence's route service and its reader's check, without HTTP.

The route service is exercised over an in-memory store and signer. The operation a
storefront serves with it is exercised through that storefront's client in its own
tests.
"""

from __future__ import annotations

import asyncio
import base64

import pytest

from arkhai_bare_metal import CanonicalPrincipal, build_bare_metal_lease_ready_evidence
from arkhai_bare_metal.evidence import bare_metal_digest
from arkhai_bare_metal.evidence_routes import (
    BareMetalEvidenceContractError,
    BareMetalEvidenceRouteError,
    BareMetalEvidenceRouteService,
    BareMetalSignedLeaseReadyEvidence,
    evidence_resource,
    signed_lease_ready_evidence,
)

from test_evidence import alkahest_binding, lease_ready_result

SELLER = CanonicalPrincipal(scheme="ed25519", identifier="seller")
ADMIN = CanonicalPrincipal(scheme="ed25519", identifier="admin")
DIGEST = "sha256:" + "ab" * 32


def _alkahest():
    binding = alkahest_binding()
    return build_bare_metal_lease_ready_evidence(
        binding=binding,
        condition_anchor=binding.escrow_uid,
        result=lease_ready_result(),
    )


def _service(*stored):
    by_digest = {evidence.evidence_digest: evidence for evidence in stored}

    async def load(digest):
        return by_digest.get(digest)

    return BareMetalEvidenceRouteService(
        load_evidence=load,
        seller_principal=SELLER,
        sign=lambda material: b"signed:" + material,
        admin_principals=(ADMIN,),
    )


def test_the_resource_is_the_digest_with_or_without_its_prefix():
    assert evidence_resource(DIGEST) == "ab" * 32
    assert evidence_resource("ab" * 32) == "ab" * 32
    for malformed in ("sha256:AB" + "ab" * 31, "ab" * 31, "sha256:"):
        with pytest.raises(BareMetalEvidenceContractError):
            evidence_resource(malformed)


def test_unknown_or_malformed_evidence_is_not_found():
    service = _service()
    for digest in (DIGEST, "not-a-digest"):
        with pytest.raises(BareMetalEvidenceRouteError) as refused:
            asyncio.run(service.evidence(digest))
        assert refused.value.status_code == 404


def test_readers_follow_the_evidence_binding():
    evidence = _alkahest()
    service = _service(evidence)

    readers = service.readers(asyncio.run(service.evidence(evidence.evidence_digest)))

    assert readers == {
        "buyer": (evidence.buyer_principal,),
        "seller": (evidence.claimant_principal,),
        "admin": (ADMIN,),
    }


def test_the_response_carries_the_sellers_proof_over_the_canonical_body():
    evidence = _alkahest()

    signed = _service(evidence).respond(evidence)

    padded = signed.proof + "=" * (-len(signed.proof) % 4)
    assert base64.urlsafe_b64decode(padded) == (
        b"signed:" + evidence.canonical_json().encode("utf-8")
    )
    assert signed.seller_principal == SELLER
    assert signed.evidence == evidence


def _answer() -> dict:
    """The storefront's answer to a read of the evidence, as JSON."""
    return _service(_alkahest()).respond(_alkahest()).model_dump(mode="json")


def test_a_reader_is_given_the_evidence_it_asked_for():
    evidence = _alkahest()

    for digest in (evidence.evidence_digest, evidence_resource(evidence.evidence_digest)):
        assert signed_lease_ready_evidence(_answer(), digest).evidence == evidence


def test_a_reader_refuses_a_valid_document_with_the_wrong_requested_digest():
    with pytest.raises(ValueError, match="expected digest"):
        signed_lease_ready_evidence(_answer(), DIGEST)


@pytest.mark.parametrize("answer", [None, [], {}, {"proof": "x"}])
def test_a_reader_refuses_an_answer_with_no_evidence(answer):
    with pytest.raises(BareMetalEvidenceContractError, match="no evidence object"):
        signed_lease_ready_evidence(answer, DIGEST)


def test_a_reader_refuses_malformed_content():
    answer = _answer()
    answer["evidence"]["result"].pop("expires_at")
    answer["evidence"]["result_digest"] = bare_metal_digest(answer["evidence"]["result"])

    with pytest.raises(ValueError):
        signed_lease_ready_evidence(answer, bare_metal_digest(answer["evidence"]))


@pytest.mark.parametrize("access_ready", [1, 1.0])
def test_a_reader_refuses_numeric_readiness_with_matching_requested_digest(access_ready):
    answer = _answer()
    answer["evidence"]["result"]["access_ready"] = access_ready
    answer["evidence"]["result_digest"] = bare_metal_digest(answer["evidence"]["result"])

    with pytest.raises(ValueError, match="access_ready must be JSON true"):
        signed_lease_ready_evidence(answer, bare_metal_digest(answer["evidence"]))


def test_signed_carrier_has_original_envelope_and_all_field_reads():
    evidence = _alkahest()
    signed = _service(evidence).respond(evidence)
    assert set(signed.model_dump(mode="json")) == {
        "protocol",
        "seller_principal",
        "evidence",
        "proof",
    }
    assert signed.model_dump(mode="json")["evidence"] == evidence.to_wire()
    for name in type(evidence.value).model_fields:
        if name == "result":
            continue
        assert getattr(signed.evidence, name) == getattr(evidence.value, name)
    for name in type(evidence.result.value).model_fields:
        assert getattr(signed.evidence.result, name) == getattr(
            evidence.result.value, name
        )


def test_signed_carrier_schema_describes_existing_wire_in_both_modes():
    for mode in ("validation", "serialization"):
        schema = BareMetalSignedLeaseReadyEvidence.model_json_schema(mode=mode)
        assert set(schema["properties"]) == {
            "protocol",
            "seller_principal",
            "evidence",
            "proof",
        }
        assert schema["properties"]["evidence"]["properties"]["result"][
            "$ref"
        ].endswith("BareMetalLeaseReadyResult")
