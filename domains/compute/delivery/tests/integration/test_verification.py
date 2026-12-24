"""Delivery verification after availability: library integration.

The path runs over the real servicing journal on SQLite with port fakes: a fake
provisioning service answering the delivery and the endpoint identity, and an access
probe double. Verification here is a diagnostic: whatever it finds, the deal is
available, billed and converged as it would have been without it.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import struct
from dataclasses import dataclass, field

import pytest
from compute_provisioning_contracts import EndpointIdentity, IdentifiedEndpoint
from market_capacity_publication import CapacityEffects
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import EvidenceSession
from market_identity import canonical_json

from compute_delivery import (
    ComputeDeliveryPath,
    DeliveryVerifier,
    OutcomeKind,
    ProbeObservation,
    VerificationTarget,
)

NOW = 1_800_001_800  # the rig's clock: half an hour into the Agreement

HOST, PORT, USER = "relay.example.net", 42017, "vmneg3d9a"
PASSWORD = "tenant-password-never-recorded"
EVIDENCE_ID = "delivery_verification:ful-1"


def openssh_key(seed: int) -> str:
    """An ed25519 public-key line over a deterministic blob."""
    blob = struct.pack(">I", 11) + b"ssh-ed25519" + struct.pack(">I", 32) + bytes([seed]) * 32
    return "ssh-ed25519 " + base64.b64encode(blob).decode()


SERVER_KEY, BUYER_KEY = openssh_key(1), openssh_key(2)


def access_result(*, host=HOST, port=PORT, user=USER, delivery_version=1, **envelope):
    """What an active fulfillment's result carries as its version 1 delivery."""
    endpoint = {"protocol": "ssh", "host": host, "port": port, "user": user}
    return {
        "fulfillment_id": "ful-1", "capacity_reservation_id": "res-1", "state": "active", **envelope,
        "domain_result": {"kind": "compute.access-delivery", "schema_version": delivery_version, "payload": {
        "endpoints": [{key: value for key, value in endpoint.items() if value is not None}],
        "credentials": [{"role": "tenant", "password": PASSWORD}],
        "ready_at": "2027-01-15T08:00:00Z",
    }}}


def identity(*, host=HOST, port=PORT, user=USER, fulfillment="ful-1", reservation="res-1"):
    return EndpointIdentity(
        fulfillment_id=fulfillment, capacity_reservation_id=reservation,
        endpoints=(IdentifiedEndpoint(
            protocol="ssh", host=host, port=port, user=user, host_keys=(SERVER_KEY,),
            source="guest_generated_at_create",
        ),),
        recorded_at="2027-01-15T07:59:00Z",
    )


@dataclass
class ProbeDouble:
    """The access probe: what it saw is the test's to set, and what it was asked is kept."""

    observation: ProbeObservation = field(default_factory=lambda: ProbeObservation("SHA256:server", True, "accepted"))
    error: Exception | None = None
    asked: list[dict] = field(default_factory=list)

    async def probe(self, **question):
        self.asked.append(question)
        if self.error is not None:
            raise self.error
        return self.observation


@pytest.fixture
def probe() -> ProbeDouble:
    return ProbeDouble()


@pytest.fixture
def verified(rig, probe):
    """The rig's deal, delivered with an endpoint identity, its path running verification."""
    rig.fulfillment.result = access_result()
    rig.fulfillment.endpoint_identity = identity()
    rig.domain.target = VerificationTarget(agreement_digest="d" * 64, buyer_public_key=BUYER_KEY)
    rig.delivery = ComputeDeliveryPath(
        end=rig.end, progress=rig.progress, domain=rig.domain, capacity=CapacityEffects(rig.site),
        fulfillment=rig.fulfillment,
        verifier=DeliveryVerifier(fulfillment=rig.fulfillment, probe=probe, clock=rig.end.clock),
    )
    return rig


async def checked(rig):
    """Drive the deal, then check its endpoint, as a storefront does."""
    outcome = await rig.drive()
    await rig.delivery.diagnose("deal")
    return outcome


def items(rig):
    with rig.session() as conn:
        return EvidenceSession(conn).read("deal").items


def failure(rig):
    return rig.progress.row(rig.path, "deal")["verification_failure"]


def assert_delivered_as_without_a_check(rig, outcome):
    record = rig.record()
    assert outcome.kind is OutcomeKind.CONVERGED
    assert record.available_at is not None and record.progress == "active"
    with rig.session() as conn:
        assert EndSession(conn).requests("deal") == []
    assert rig.adapter.calls.count("start_billing") == 1


async def test_a_pass_is_journaled_as_the_sellers_assertion_with_digests_only(verified, probe):
    outcome = await checked(verified)

    assert_delivered_as_without_a_check(verified, outcome)
    [item] = items(verified)
    assert (item.evidence_id, item.kind, item.classification) == (EVIDENCE_ID, "delivery_verification", "seller_assertion")
    body = json.loads(item.body)
    assert body["observed_at"] == NOW and item.recorded_at == NOW
    endpoint = {"protocol": "ssh", "host": HOST, "port": PORT, "user": USER}
    assert body["endpoint_sha256"] == hashlib.sha256(canonical_json(endpoint)).hexdigest()
    assert body["tenant_user_sha256"] == hashlib.sha256(canonical_json(USER)).hexdigest()
    assert body["buyer_key_sha256"] == hashlib.sha256(canonical_json(BUYER_KEY)).hexdigest()
    assert (body["capacity_reservation_id"], body["fulfillment_id"]) == ("res-1", "ful-1")
    assert body["agreement_sha256"] == "d" * 64 and body["answer"] == "accepted"
    assert body["host_key_fingerprint"] == "SHA256:server" and body["instructions_retrievable"] is True
    assert failure(verified) is None
    # No host, port, tenant user, key or credential appears in the clear.
    for clear in (HOST, str(PORT), USER, BUYER_KEY, SERVER_KEY, PASSWORD):
        assert clear.encode() not in item.body
    assert probe.asked == [{
        "address": HOST, "port": PORT, "user": USER, "pinned_server_keys": (SERVER_KEY,), "public_key": BUYER_KEY,
    }]


async def test_a_journaled_pass_is_not_checked_again(verified, probe):
    await checked(verified)
    [first] = items(verified)

    verified.clock[0] += 60
    await checked(verified)

    assert items(verified) == [first] and len(probe.asked) == 1


@pytest.mark.parametrize(("observation", "reason"), [
    (ProbeObservation("SHA256:server", True, "refused"), "answer to the buyer's key is refused"),
    (ProbeObservation("SHA256:server", True, "no_answer"), "answer to the buyer's key is no_answer"),
    (ProbeObservation("SHA256:other", False, "not_asked"), "host key the identity does not bind"),
], ids=["buyer-key-refused", "no-answer", "another-host-key"])
async def test_a_failed_probe_leaves_the_deal_delivered_with_no_item_and_its_reason_on_the_row(
        verified, probe, observation, reason):
    probe.observation = observation

    outcome = await checked(verified)

    assert_delivered_as_without_a_check(verified, outcome)
    assert items(verified) == []
    assert reason in failure(verified)


@pytest.mark.parametrize(("setup", "reason"), [
    (lambda rig: setattr(rig.fulfillment, "endpoint_identity", RuntimeError("404")), "provisioning's read failed"),
    (lambda rig: setattr(rig.fulfillment, "endpoint_identity", identity(port=2222)), "differs from the delivered endpoint"),
    (lambda rig: setattr(rig.fulfillment, "endpoint_identity", identity(host="other.example.net")),
     "differs from the delivered endpoint"),
    (lambda rig: setattr(rig.fulfillment, "endpoint_identity", identity(fulfillment="ful-9")),
     "another fulfillment or reservation"),
    (lambda rig: setattr(rig.fulfillment, "result", access_result(user=None)), "names no tenant user"),
    (lambda rig: setattr(rig.fulfillment, "result", {"domain_result": {"kind": "other", "schema_version": 1}}),
     "cannot be read"),
], ids=["no-identity", "another-port", "another-host", "another-fulfillment", "no-user", "another-delivery"])
async def test_a_missing_or_unequal_record_fails_closed_without_probing(verified, probe, setup, reason):
    setup(verified)

    outcome = await checked(verified)

    assert_delivered_as_without_a_check(verified, outcome)
    assert items(verified) == [] and probe.asked == []
    assert reason in failure(verified)


async def test_a_probe_that_raises_is_a_failed_check_and_nothing_more(verified, probe):
    probe.error = TimeoutError("unreachable")

    outcome = await checked(verified)

    assert_delivered_as_without_a_check(verified, outcome)
    assert "could not be probed: TimeoutError" in failure(verified)


async def test_the_reason_is_the_latest_attempts_and_a_pass_clears_it(verified, probe):
    probe.observation = ProbeObservation("SHA256:server", True, "refused")
    await checked(verified)
    assert "refused" in failure(verified)

    probe.observation = ProbeObservation("SHA256:server", True, "accepted")
    await checked(verified)

    assert failure(verified) is None and len(items(verified)) == 1


async def test_a_deal_with_no_verification_target_is_not_checked(verified, probe):
    verified.domain.target = None

    outcome = await checked(verified)

    assert_delivered_as_without_a_check(verified, outcome)
    assert probe.asked == [] and "identity" not in verified.fulfillment.reads
    assert items(verified) == []


async def test_a_check_adds_no_credential_to_anything_the_path_keeps(verified):
    await checked(verified)

    row = verified.progress.row(verified.path, "deal")
    assert PASSWORD not in json.dumps(row, default=str)
    for item in items(verified):
        assert PASSWORD.encode() not in item.body


@pytest.mark.parametrize("setup", [
    lambda rig: setattr(rig.fulfillment, "result_kind", "fulfillment.other.v1"),
    lambda rig: setattr(rig.fulfillment, "result_version", 2),
    lambda rig: setattr(rig.fulfillment, "result", access_result(state="provisioning")),
    lambda rig: setattr(rig.fulfillment, "result", access_result(fulfillment_id="ful-9")),
    lambda rig: setattr(rig.fulfillment, "result", access_result(capacity_reservation_id="res-9")),
    lambda rig: setattr(rig.fulfillment, "result", access_result(delivery_version=2)),
], ids=["outer-kind", "outer-version", "not-active", "other-fulfillment", "other-reservation", "delivery-version"])
async def test_a_result_that_is_not_the_deals_active_delivery_fails_closed_without_probing(verified, probe, setup):
    setup(verified)

    outcome = await checked(verified)

    assert_delivered_as_without_a_check(verified, outcome)
    assert items(verified) == [] and probe.asked == []
    assert "cannot be read" in failure(verified)


async def test_a_drive_never_waits_on_the_check(verified):
    class Blocked(ProbeDouble):
        async def probe(self, **question):
            await asyncio.Event().wait()

    verified.delivery = ComputeDeliveryPath(
        end=verified.end, progress=verified.progress, domain=verified.domain,
        capacity=CapacityEffects(verified.site), fulfillment=verified.fulfillment,
        verifier=DeliveryVerifier(fulfillment=verified.fulfillment, probe=Blocked(), clock=verified.end.clock),
    )

    outcome = await asyncio.wait_for(verified.drive(), 5)

    assert_delivered_as_without_a_check(verified, outcome)
