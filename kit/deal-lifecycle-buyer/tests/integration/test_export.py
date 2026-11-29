"""Case export binds each commitment to its own exact accepted Agreement."""

import asyncio
import base64
import hashlib
import json

import pytest

from market_core.schemas import Agreement
from market_deal_lifecycle_contracts.models import CasePayload, EvidenceItem
from market_deal_lifecycle_buyer import FileEvidenceStore, create_evidence_command_group, export_case, retained_message
from market_identity import (
    Ed25519Signer, MarketRequest, ResponseEnvelope, TrustedIdentitySet, canonical_body_hash, capture_envelope,
    sign_market_request, sign_market_response, sign_response, verify_request_evidence, verify_response,
    verify_response_evidence,
)
from typer.testing import CliRunner


def _capture_v3(store, buyer, seller, *, request_id, raw):
    """The buyer's request and the seller's acceptance, captured as the client's
    transport captures them: each a version 3 record with its exact body."""

    request_body = b'{"negotiation_id":"neg-1"}'
    sent = MarketRequest(method="POST", role="buyer", operation="negotiate_continue", resource="neg-1",
                         request_id=request_id, origin=2000)
    request = sign_market_request(signer=buyer, request=sent, body=request_body, created=2000,
                                  audience=TrustedIdentitySet(identities=(seller.identity,))).record
    response = sign_market_response(signer=seller, status=200, body=raw, request=sent.binding, created=2000).record
    capture_envelope(store.capture, envelope=response, raw_body=raw, verified_at=2000,
                     expected_principals=TrustedIdentitySet(identities=(seller.identity,)))
    capture_envelope(store.capture, envelope=request, raw_body=request_body, verified_at=2000,
                     expected_principals=TrustedIdentitySet(identities=(buyer.identity,)))


def _capture_v2(store, seller, *, request_id, raw, payload):
    """A seller's acceptance as a 0.4.0 buyer captured it: a version 2 envelope
    with the headers it arrived under."""

    envelope = sign_response(signer=seller, envelope=ResponseEnvelope(
        role="seller", principal=seller.identity, method="POST", operation="negotiate_continue",
        resource="neg-1", request_id=request_id, timestamp=2000, status=200,
        body_hash=canonical_body_hash(payload),
    ))
    result = verify_response(envelope, body=payload, now=2000, max_skew=0, expected_role="seller",
                             expected_principals=TrustedIdentitySet(identities=(seller.identity,)),
                             expected_method="POST", expected_operation="negotiate_continue", expected_resource="neg-1",
                             expected_request_id=envelope.request_id, capture=store.capture, raw_body=raw,
                             headers={"X-Market-Signature": envelope.proof.value})
    assert result.verified


@pytest.mark.parametrize("version", [3, 2])
def test_export_preserves_original_bytes_and_superseded_commitments(tmp_path, version):
    # Deterministic development identities; never use these keys on a public network.
    buyer = Ed25519Signer(bytes([17]) * 32)
    seller = Ed25519Signer(bytes([34]) * 32)
    store = FileEvidenceStore(tmp_path)
    def accept(amount):
        agreement = Agreement(negotiation_id="neg-1", listing_id="listing-1", listing_hash="0" * 64,
                              buyer=buyer.identity.model_dump(mode="json"), seller=seller.identity.model_dump(mode="json"),
                              amount=amount, duration_seconds=3600, start_utc="2025-01-01T00:00:00Z", accepted_at="2025-01-01T00:00:00Z")
        exact_agreement = json.dumps(agreement.model_dump(mode="json"), indent=4).encode()
        payload = {"negotiation_id": "neg-1", "action": "accept", "agreement_bytes": base64.b64encode(exact_agreement).decode()}
        raw = json.dumps(payload, indent=2).encode()
        if version == 3:
            _capture_v3(store, buyer, seller, request_id=f"request-{amount}", raw=raw)
        else:
            _capture_v2(store, seller, request_id=f"request-{amount}", raw=raw, payload=payload)
        return exact_agreement, raw
    first, raw = accept(4200)
    store.remember_commitment("neg-1", "first")
    observation = EvidenceItem(evidence_id="observation", kind="connectivity", classification="buyer_observation",
                               recorded_at=2001, body=base64.b64encode(b"\x00\xff"),
                               context={"producer": buyer.identity.model_dump(mode="json")})
    asyncio.run(store.put("neg-1", observation))
    second, _ = accept(4300)
    store.remember_commitment("neg-1", "second")
    store.remember_commitment("neg-1", "first")
    def terms_from_agreement(raw):
        option = Agreement.model_validate_json(raw).settlement
        return option.lifecycle if option is not None else None
    requested = {"kind": "effects", "effects": []}
    case = asyncio.run(export_case(FileEvidenceStore(tmp_path), "neg-1", claim="No access", requested_outcome=requested, commitment_ref="first", terms_from_agreement=terms_from_agreement))
    assert case.agreement == first
    assert case.commitment_ref == "first"
    assert case.items[0].body == raw
    observed = next(item for item in case.items if item.evidence_id == "observation")
    assert observed.body == b"\x00\xff"
    assert observed.context["digest"] == hashlib.sha256(b"\x00\xff").hexdigest()
    assert observed.context["producer"] == buyer.identity.model_dump(mode="json")
    parties = TrustedIdentitySet(identities=(buyer.identity, seller.identity))
    signed = [item for item in case.items if retained_message(item) is not None]
    assert signed and all(item.headers == {} for item in signed) is (version == 3)
    for item in signed:
        verifier = verify_response_evidence if item.kind == "signed_response" else verify_request_evidence
        assert verifier(retained_message(item), body=item.body, trusted=parties).verified
    assert case.request == {"terms": None, "claim": "No access", "request": requested}
    assert CasePayload.model_validate_json(case.model_dump_json()) == case
    async def unavailable(_):
        raise ConnectionError("offline")
    app = create_evidence_command_group(lambda: store, unavailable, clock=lambda: 10000, terms_from_agreement=terms_from_agreement)
    result = CliRunner().invoke(app, ["export", "neg-1", "--claim", "No access", "--requested-outcome", json.dumps(requested)])
    assert result.exit_code == 0, result.output
    assert CasePayload.model_validate_json(result.output).agreement == second
    result = CliRunner().invoke(app, ["prune"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["kept"] == {"neg-1": "read_unavailable"}
