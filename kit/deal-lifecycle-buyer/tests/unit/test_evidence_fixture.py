"""The version 2 evidence item fixture is the item the store's version 2 capture wrote.

The vector holds a seller's acceptance and the buyer's request as the buyer store
kept them when it captured version 2 envelopes, with the headers each arrived
under. The fixture, given the same envelopes and bodies, reproduces each item
exactly, its evidence ID included, so a test's version 2 items are what a
deployment's store holds.

Every key and identity here is a deterministic development value; none may be
used on a public network.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest
from market_deal_lifecycle_contracts.models import EvidenceItem
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_identity.fixtures.messages import build_v2_request, build_v2_response

from market_deal_lifecycle_buyer import retained_message
from market_deal_lifecycle_buyer.fixtures.evidence import build_v2_evidence_item

VECTOR = json.loads((Path(__file__).parent / "vectors" / "evidence_item_v2.json").read_text())
BUYER = Ed25519Signer(bytes([17]) * 32)
SELLER = Ed25519Signer(bytes([34]) * 32)


@pytest.mark.parametrize("kept", VECTOR["items"], ids=lambda item: item["kind"])
def test_the_fixture_reproduces_the_item_the_store_kept(kept: dict) -> None:
    context = kept["context"]
    body = base64.b64decode(kept["body"])
    fields = {key: context[key] for key in ("role", "method", "operation", "resource", "request_id")}
    if kept["kind"] == "signed_response":
        envelope = build_v2_response(
            signer=SELLER, body=json.loads(body), status=context["status"], timestamp=context["timestamp"], **fields,
        )
    else:
        envelope = build_v2_request(signer=BUYER, body=json.loads(body), timestamp=context["timestamp"], **fields)

    item = build_v2_evidence_item(
        envelope, body=body,
        expected_principals=TrustedIdentitySet.model_validate(context["expected_principals"]),
        headers=kept["headers"],
    )

    assert item == EvidenceItem.model_validate(kept)
    assert retained_message(item) is not None
