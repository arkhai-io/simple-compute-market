"""One evidence item's envelope: exact bytes, their hash, and the producer the caller states."""

import base64

from market_deal_lifecycle_contracts.models import EvidenceItem
from market_identity import Identity, IdentityScheme, canonical_json

from market_arkhai_mediation.contract import validate
from market_arkhai_mediation.evidence import MARKET_EVIDENCE, evidence_item

# Public deterministic development identities; never use on a public network.
SELLER = Identity(scheme=IdentityScheme.ED25519, identifier="6kpsY-KcUgq-9VB7Ey7F-ZVHdq6-vnuSQh7qaRRG0iw")
PAYMENTS = Identity(scheme=IdentityScheme.EIP191, identifier="0x" + "11" * 20)


def test_a_market_evidence_item_s_envelope_is_its_canonical_json():
    item = EvidenceItem(
        evidence_id="receipt", kind="payment_receipt", classification="buyer_observation",
        recorded_at=1800000000, body=base64.b64encode(b"exact body"),
    )
    envelope = evidence_item(MARKET_EVIDENCE, producer=SELLER, at=item.recorded_at, body=canonical_json(item))
    validate("EvidenceItem", envelope)
    assert envelope == {
        "kind": "arkhai.market-evidence.v1",
        "producer": "ed25519:6kpsY-KcUgq-9VB7Ey7F-ZVHdq6-vnuSQh7qaRRG0iw",
        "at": 1800000000,
        "sha256": "cb390565c12c5aad536dae0472ec8ba478ee6ef8166775e858d95e085eafa866",
        "bytes": (
            "eyJib2R5IjoiWlhoaFkzUWdZbTlrZVE9PSIsImNsYXNzaWZpY2F0aW9uIjoiYnV5ZXJfb2JzZXJ2YXRpb24iLCJjb250ZXh0Ijp7fSwi"
            "ZXZpZGVuY2VfaWQiOiJyZWNlaXB0IiwiaGVhZGVycyI6e30sImtpbmQiOiJwYXltZW50X3JlY2VpcHQiLCJyZWNvcmRlZF9hdCI6MTgw"
            "MDAwMDAwMH0"
        ),
    }


def test_another_service_s_signed_document_keeps_its_bytes_and_names_that_service():
    signed = b'{"proof":"signature","snapshot":{"observedAt":1800001800}}'
    envelope = evidence_item(
        "arkhai.payments.signed-snapshot.v1", producer=PAYMENTS, at=1800001800, body=signed,
    )
    validate("EvidenceItem", envelope)
    assert envelope == {
        "kind": "arkhai.payments.signed-snapshot.v1",
        "producer": "eip191:0x" + "11" * 20,
        "at": 1800001800,
        "sha256": "30dd079fdf3278732aa591fcf5ea96e1b6c114fc26dc9908683e1930ea3de726",
        "bytes": "eyJwcm9vZiI6InNpZ25hdHVyZSIsInNuYXBzaG90Ijp7Im9ic2VydmVkQXQiOjE4MDAwMDE4MDB9fQ",
    }
