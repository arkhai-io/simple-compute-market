"""The capacity calls the shared kit makes, answered by the credits service's client.

Unit: over a credits service that answers in memory and signs.
"""

from __future__ import annotations

import inspect
from typing import Any

import httpx
import pytest
from apicredits_service_client import RefusalError
from market_capacity_publication import SiteCapacityCalls
from market_identity import TrustedIdentitySet
from market_identity.fixtures.messages import development_signer

from apicredits_storefront.services.quota_site import QuotaSite
from tests.credits_authority import AUTHORITY, CreditsAuthority, declared_resource

RESERVATION: dict[str, Any] = {
    **dict.fromkeys(
        (
            "escrow_uid", "hold_expires_at", "lease_start_utc", "lease_end_utc", "claim_attributes",
            "failure_reason", "failure_message", "released_at", "activated_at_utc", "activation_deadline_utc",
            "pool_id", "executor_target", "release_job_id", "host_id", "create_job_id", "release_requested_at",
        )
    ),
    "capacity_reservation_id": "r-1",
    "settlement_resource_id": "quota-main",
    "units": 3,
    "dimensions": {"units": 3},
    "state": "reserved",
    "deal_ref": {},
    "offering_mode": "api_credits",
}
PLACED = {
    **{name: RESERVATION[name] for name in (
        "capacity_reservation_id", "settlement_resource_id", "state", "hold_expires_at", "offering_mode", "dimensions",
    )},
    "allocated_units": 3,
}
RESOURCE = declared_resource("quota-main", 100)
MATCH = {
    **{name: RESOURCE[name] for name in (
        "resource_id", "host_id", "resource_subtype", "unit", "state", "value", "available", "capacity", "attributes",
        "available_units",
    )},
    "allocated_units": 3,
    "dimensions": {"units": 3},
    "pool_id": "default",
    "member_id": None,
}
EVENT = {"version": 8, "kind": "released", "resource_id": "quota-main", "dimensions": None, "occurred_at": None}

#: Each call: how it is made, the operation it signs, what that is answered, the body it
#: sends, and what the call gives.
CALLS = {
    "snapshot": ({}, "capacity_snapshot", {"resources": [RESOURCE]}, None, [RESOURCE]),
    "probe": (
        {"claim": {"units": 3}}, "capacity_probe", {"match": MATCH}, {"claim": {"units": 3}}, MATCH,
    ),
    "reserve": (
        {"placement_key": "p-1", "claim": {"units": 3}, "ttl_seconds": 60.0},
        "capacity_reserve",
        {"reservation": PLACED},
        {"placement_key": "p-1", "claim": {"units": 3}, "deal_ref": {}, "ttl_seconds": 60.0},
        PLACED,
    ),
    "commit": (
        {"capacity_reservation_id": "r-1", "idempotency_ref": "deal-1", "delivery_deadline_seconds": 60},
        "capacity_commit",
        {"reservation": RESERVATION},
        {"idempotency_ref": "deal-1", "delivery_deadline_seconds": 60},
        RESERVATION,
    ),
    "release": (
        {"capacity_reservation_id": "r-1", "failure_reason": "issuance_refused"},
        "capacity_release",
        {"reservation": RESERVATION},
        {"capacity_reservation_id": "r-1", "failure_reason": "issuance_refused"},
        RESERVATION,
    ),
    "truncate_lease": (
        {"capacity_reservation_id": "r-1", "lease_end_utc": "2098-01-01T00:00:00+00:00"},
        "capacity_truncate_lease",
        {"reservation": RESERVATION},
        {"lease_end_utc": "2098-01-01T00:00:00+00:00"},
        RESERVATION,
    ),
    "activate_lease": (
        {"capacity_reservation_id": "r-1"}, "capacity_activate_lease", {"reservation": RESERVATION}, None, RESERVATION,
    ),
    "events_after": (
        {"after_version": 7}, "capacity_events", {"events": [EVENT], "latest_version": 8}, None, ([EVENT], 8),
    ),
}


@pytest.fixture
async def site_of():
    made = []

    def build(authority) -> QuotaSite:
        made.append(
            QuotaSite(
                "http://credits-service:8082",
                signer=development_signer("ed25519"),
                trusted=TrustedIdentitySet(identities=(AUTHORITY.identity,)),
                transport=httpx.MockTransport(authority),
            )
        )
        return made[-1]

    yield build
    for site in made:
        await site.close()


def _stated_calls() -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(SiteCapacityCalls, inspect.isfunction)
        if not name.startswith("_")
    }


def test_every_call_the_kit_states_is_answered_with_the_parameters_it_states(site_of):
    assert _stated_calls() == set(CALLS)
    for name in _stated_calls():
        stated, supplied = (inspect.signature(getattr(of, name)).parameters for of in (SiteCapacityCalls, QuotaSite))
        assert [(p.name, p.kind, p.default) for p in stated.values()] == [
            (p.name, p.kind, p.default) for p in supplied.values()
        ], name
    assert site_of(CreditsAuthority()).base_url == "http://credits-service:8082"


@pytest.mark.parametrize("name", sorted(CALLS))
async def test_a_call_sends_what_it_is_given_and_gives_what_the_site_answers(site_of, name):
    given, operation, answer, body, result = CALLS[name]
    authority = CreditsAuthority({operation: (200, answer)})

    assert await getattr(site_of(authority), name)(**given) == result
    assert authority.sent == [(operation, body)]


async def test_a_claim_nothing_holds_is_none(site_of):
    authority = CreditsAuthority(
        {"capacity_reserve": (200, {"reservation": None}), "capacity_probe": (200, {"match": None})}
    )

    assert await site_of(authority).reserve(placement_key="p-1", claim={"units": 9}) is None
    assert await site_of(authority).probe(claim={"units": 9}) is None


async def test_a_refusal_raises_the_clients_error(site_of):
    authority = CreditsAuthority({"capacity_commit": (409, {"detail": "the reservation is released"})})

    with pytest.raises(RefusalError) as refused:
        await site_of(authority).commit(capacity_reservation_id="r-1")

    assert refused.value.status == 409


async def test_a_commit_naming_no_reservation_is_refused_unsent(site_of):
    authority = CreditsAuthority()

    with pytest.raises(ValueError, match="capacity_reservation_id"):
        await site_of(authority).commit(resource_id="quota-main")

    assert authority.sent == []
