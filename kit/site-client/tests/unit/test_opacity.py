"""Opaque reservation boundary over the authenticated capacity client."""

from __future__ import annotations

import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet

from fake_site import FakeSite
from market_site_client import SiteCapacityClient


@pytest.mark.asyncio
async def test_reserve_commit_send_no_placement_fields() -> None:
    caller = Ed25519Signer(b"\x66" * 32)
    authority = Ed25519Signer(b"\x77" * 32)
    site = FakeSite(
        caller=caller,
        authority=authority,
        deliverable_modes={"vm"},
    )
    site.add_resource("host-private", 4, attributes={"host_id": "kvm-private"})
    capacity = SiteCapacityClient(
        "http://capacity.test",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=site.transport(),
    )

    reservation = await capacity.reserve(
        placement_key="neg-opaque:settlement",
        claim={
            "offering_mode": "vm",
            "pool_id": "host-private",
            "gpu_count": 1,
        },
        request_id="opaque-reserve",
    )
    assert reservation is not None
    assert "resource_id" not in reservation
    assert "host_id" not in reservation

    await capacity.commit(
        capacity_reservation_id=reservation["capacity_reservation_id"],
        idempotency_ref="agreement-mock-boundary",
        request_id="opaque-commit",
    )

    reserve_request, commit_request = site.seen_requests
    assert "resource_id" not in reserve_request["body"]
    assert "resource_id" not in commit_request["body"]


@pytest.mark.asyncio
@pytest.mark.parametrize("accepted", [1800, None])
async def test_commit_sends_the_accepted_deadline_and_keeps_the_recorded_one(
    accepted: int | None,
) -> None:
    caller = Ed25519Signer(b"\x66" * 32)
    authority = Ed25519Signer(b"\x77" * 32)
    site = FakeSite(caller=caller, authority=authority, deliverable_modes={"vm"})
    site.add_resource("host-private", 4, attributes={"host_id": "kvm-private"})
    site.activation_deadline_utc = "2026-11-17T10:30:00+00:00"
    capacity = SiteCapacityClient(
        "http://capacity.test",
        caller,
        TrustedIdentitySet(identities=(authority.identity,)),
        transport=site.transport(),
    )
    reservation = await capacity.reserve(
        placement_key="neg-deadline:settlement",
        claim={"offering_mode": "vm", "pool_id": "host-private", "gpu_count": 1},
        request_id="deadline-reserve",
    )

    committed = await capacity.commit(
        capacity_reservation_id=reservation["capacity_reservation_id"],
        lease_end_utc="2026-11-18T10:00:00+00:00",
        delivery_deadline_seconds=accepted,
        request_id="deadline-commit",
    )

    commit_body = site.seen_requests[-1]["body"]
    if accepted is None:
        assert "delivery_deadline_seconds" not in commit_body
    else:
        assert commit_body["delivery_deadline_seconds"] == accepted
    assert committed["activation_deadline_utc"] == "2026-11-17T10:30:00+00:00"
