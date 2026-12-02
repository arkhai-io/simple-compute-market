"""The VM buyer's acceptance-bound pricing record and its archived evidence.

The record keeps the seller-signed publication beside the inputs the amount codec
reads, and every one of those inputs must equal what the seller signed. A resumed
run verifies accepted pricing again from the signed exchange it archived: the
seller's acceptance, made at once or answering the buyer's accept of a counter,
and the buyer's request it answered.

Every key and identity here is a deterministic development value; none may be
used on a public network.
"""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path

import pytest
from market_deal_lifecycle_buyer import FileEvidenceStore
from market_deal_lifecycle_buyer.fixtures.evidence import build_v2_evidence_item
from market_identity import (
    CapturedEnvelope,
    MarketRequest,
    TrustedIdentitySet,
    sign_market_request,
    sign_market_response,
)
from market_identity.fixtures.messages import build_v2_request, build_v2_response

from arkhai_vms_buyer.pricing_record import (
    verified_pricing_publication,
    verify_pricing_acceptance,
    verify_recovered_pricing,
)
from identity_helpers import BUYER_SIGNER, SELLER_SIGNER, SELLER_TRUST
from test_per_period_acceptance import (
    PERIOD_PRICE,
    QUARTER_HOUR,
    _accepting_reply,
    _agreement,
    _signed_record,
)

_BUYER_TRUST = TrustedIdentitySet(identities=(BUYER_SIGNER.identity,))


def _project(_option):
    return QUARTER_HOUR


@pytest.mark.parametrize("key", [
    "listing_id", "storefront_url", "listing_resource", "pricing", "settlement_options",
    "rate_structure",
])
def test_a_record_input_differing_from_the_signed_publication_is_refused(key):
    """``rate_structure`` is the codec's copy of ``pricing.rate_structure``; it is
    held to the signed one like every input the seller published."""
    record = _signed_record()
    record[key] = "substituted"
    with pytest.raises(ValueError, match=f"retained pricing differs from seller publication: {key}$"):
        verified_pricing_publication(record)


def test_a_publication_proof_for_another_operation_or_publisher_is_refused():
    record = _signed_record()
    record["publication"]["request"]["operation"] = "listing.update"
    with pytest.raises(ValueError, match="seller publication verification failed"):
        verified_pricing_publication(record)
    record = _signed_record()
    record["publisher_principals"] = _BUYER_TRUST.model_dump(mode="json")
    with pytest.raises(ValueError, match="seller publication verification failed"):
        verified_pricing_publication(record)


def _altered_body(publication: dict) -> None:
    body = json.loads(base64.b64decode(publication["body_base64"]))
    body["pricing"]["rate_structure"] = {"altered": True}
    publication["body_base64"] = base64.b64encode(json.dumps(body).encode()).decode()


def _altered_signing_time(publication: dict) -> None:
    publication["request"]["timestamp"] += 1


def _altered_audience(publication: dict) -> None:
    publication["request"]["audience"] = [publication["request"]["principal"]]


@pytest.mark.parametrize("alter", [_altered_body, _altered_signing_time, _altered_audience])
def test_a_publication_record_altered_after_signing_is_refused(alter):
    """The record keeps every value the seller's signature covers beside the exact
    body, so changing any of them, or the body, fails its proof."""
    record = _signed_record()
    alter(record["publication"])
    body = json.loads(base64.b64decode(record["publication"]["body_base64"]))
    record["pricing"] = body["pricing"]
    with pytest.raises(ValueError, match="seller publication verification failed: "):
        verified_pricing_publication(record)


def test_a_version_2_publication_retained_under_its_old_key_verifies():
    record = _signed_record(version=2)
    assert "publication" not in record
    assert verified_pricing_publication(record)["listing_id"] == record["listing_id"]


def test_a_version_2_publication_the_registry_carried_under_publication_verifies():
    """A registry migrated from 0.4.0 serves a listing published then with its
    version 2 publication under ``publication``."""
    record = _signed_record(version=2)
    record["publication"] = record.pop("publisher_publication")
    assert verified_pricing_publication(record)["listing_id"] == record["listing_id"]


@pytest.mark.parametrize("version", [3, 2])
def test_a_record_that_kept_no_publication_proof_fails_closed(version):
    record = {key: value for key, value in _signed_record(version=version).items()
              if key not in {"publication", "publisher_publication", "publisher_principals"}}
    with pytest.raises(ValueError, match="requires retained seller publication proof and trust"):
        verified_pricing_publication(record)


@pytest.mark.parametrize(("pin", "refusal"), [
    ({"multiplier": "9999"}, "signed pricing multiplier differs from transcript"),
    ({"rate_structure_digest": "0" * 64}, "accepted pricing requires a matching signed pricing pin"),
    ({"multiplier": "010000"}, "signed pricing pin has an invalid multiplier"),
])
def test_an_acceptance_pinning_another_multiplier_or_structure_is_refused(pin, refusal):
    record = _signed_record()
    reply = _accepting_reply(record)
    reply["pricing_pin"] = {**reply["pricing_pin"], **pin}
    with pytest.raises(ValueError, match=refusal):
        verify_pricing_acceptance(
            record, _agreement(record, PERIOD_PRICE), reply,
            multiplier=10_000, project_billing=_project,
        )


class _Exchange:
    """The signed requests and responses of one negotiation, archived as the
    buyer's evidence store keeps them: version 3 records, or version 2 envelopes as
    a negotiation before the cutover left them."""

    def __init__(self, path: Path, version: int = 3) -> None:
        self.version = version
        self.store = FileEvidenceStore(path)
        self.record = _signed_record()
        self.agreement = _agreement(self.record, PERIOD_PRICE)
        self.agreement_bytes = base64.b64encode(self.agreement.model_dump_json().encode()).decode()
        self._timestamp = 1_793_966_341

    def acceptance(self, **changes) -> dict:
        return {
            **_accepting_reply(self.record),
            "negotiation_id": self.agreement.negotiation_id,
            "buyer_principal": self.agreement.buyer,
            "seller_principal": self.agreement.seller,
            "agreement": self.agreement.model_dump(mode="json"),
            "agreement_bytes": self.agreement_bytes,
            **changes,
        }

    def counter(self) -> dict:
        reply = _accepting_reply(self.record)
        return {
            "action": "counter", "negotiation_id": self.agreement.negotiation_id,
            "rate_structure_digest": reply["rate_structure_digest"],
            "proposal": {"fields": {"amount": "10000"}},
        }

    def exchange(self, operation: str, request_body: dict, reply: dict, *, archive_request: bool = True) -> None:
        resource = self.agreement.listing_id if operation == "negotiate_new" else self.agreement.negotiation_id
        request_id = f"exchange-{self._timestamp}"
        request_bytes, reply_bytes = json.dumps(request_body).encode(), json.dumps(reply).encode()
        if self.version == 3:
            sent = MarketRequest(
                method="POST", role="buyer", operation=operation, resource=resource,
                request_id=request_id, origin=self._timestamp,
            )
            request = sign_market_request(
                signer=BUYER_SIGNER, request=sent, body=request_bytes, created=self._timestamp,
                audience=SELLER_TRUST,
            ).record
            response = sign_market_response(
                signer=SELLER_SIGNER, status=200, body=reply_bytes, request=sent.binding,
                created=self._timestamp + 1,
            ).record
            assert request is not None
            self.store.capture(CapturedEnvelope(response, reply_bytes, response.timestamp, SELLER_TRUST))
            if archive_request:
                self.store.capture(CapturedEnvelope(request, request_bytes, request.timestamp, _BUYER_TRUST))
        else:
            # A negotiation before the cutover left version 2 items, as the store
            # kept them then.
            fields = dict(method="POST", operation=operation, resource=resource, request_id=request_id)
            v2_request = build_v2_request(
                signer=BUYER_SIGNER, body=request_body, role="buyer", timestamp=self._timestamp, **fields,
            )
            v2_response = build_v2_response(
                signer=SELLER_SIGNER, body=reply, role="seller", timestamp=self._timestamp + 1, **fields,
            )
            negotiation_id = self.agreement.negotiation_id
            asyncio.run(self.store.put(negotiation_id, build_v2_evidence_item(
                v2_response, body=reply_bytes, expected_principals=SELLER_TRUST,
            )))
            if archive_request:
                asyncio.run(self.store.put(negotiation_id, build_v2_evidence_item(
                    v2_request, body=request_bytes, expected_principals=_BUYER_TRUST,
                )))
        self._timestamp += 2

    def opening(self, multiplier: str = "10000") -> dict:
        return {
            "listing_id": self.agreement.listing_id, "buyer_principal": self.agreement.buyer,
            "proposal": {"fields": {"amount": multiplier}},
        }

    def verify(self, evidence=None) -> None:
        verify_recovered_pricing(
            self.record, self.agreement, self.agreement_bytes,
            evidence if evidence is not None else self.evidence(), project_billing=_project,
        )

    def evidence(self):
        return asyncio.run(self.store.read(self.agreement.negotiation_id))


@pytest.mark.parametrize("version", [3, 2])
def test_an_immediate_acceptance_verifies_from_its_archived_exchange(tmp_path, version):
    archive = _Exchange(tmp_path, version)
    archive.exchange("negotiate_new", archive.opening(), archive.acceptance(
        proposal={"fields": {"amount": "10000"}},
    ))
    archive.verify()


@pytest.mark.parametrize("version", [3, 2])
def test_an_accepted_counter_verifies_at_the_multiplier_the_seller_countered(tmp_path, version):
    """The seller's acceptance of the buyer's accept carries no proposal: the
    multiplier it pins is the one the seller's signed counter offered."""
    archive = _Exchange(tmp_path, version)
    archive.exchange("negotiate_new", archive.opening("9000"), archive.counter())
    archive.exchange(
        "negotiate_continue", {"action": "accept", "buyer_principal": archive.agreement.buyer},
        archive.acceptance(),
    )
    archive.verify()


@pytest.mark.parametrize("version", [3, 2])
def test_an_archived_acceptance_altered_after_signing_is_refused(tmp_path, version):
    archive = _Exchange(tmp_path, version)
    archive.exchange("negotiate_new", archive.opening(), archive.acceptance(
        proposal={"fields": {"amount": "10000"}},
    ))
    raw = json.loads(archive.evidence().model_dump_json())
    for item in raw["items"]:
        body = json.loads(base64.b64decode(item["body"]))
        if item["kind"] == "signed_response":
            body["pricing_pin"]["multiplier"] = "9999"
            item["body"] = base64.b64encode(json.dumps(body).encode()).decode()
    altered = type(archive.evidence()).model_validate(raw)
    with pytest.raises(ValueError, match="retained pricing response signature/context is invalid"):
        archive.verify(altered)


def test_an_acceptance_without_its_archived_buyer_request_is_refused(tmp_path):
    archive = _Exchange(tmp_path)
    archive.exchange("negotiate_new", archive.opening(), archive.acceptance(
        proposal={"fields": {"amount": "10000"}},
    ), archive_request=False)
    with pytest.raises(ValueError, match="has no matching signed buyer request"):
        archive.verify()


def test_an_archive_without_the_signed_acceptance_is_refused(tmp_path):
    archive = _Exchange(tmp_path)
    archive.exchange("negotiate_new", archive.opening(), archive.counter())
    with pytest.raises(ValueError, match="requires retained signed acceptance evidence"):
        archive.verify()
