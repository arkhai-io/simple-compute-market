"""A failure that recorded no reservation releases nothing at the site.

Integration over a migrated storefront database and the production failure
policy, with the capacity runtime over the in-process fake site injected through
the policy's ``capacity`` argument. The listing's capacity binding and the
configured failure actions have no injection seam, so they are patched where the
failure actions module imported them.
"""

from __future__ import annotations

import pytest
from market_capacity_publication import PublicationBinding
from market_resource_pools_contracts.backing import BACKED

from market_storefront.domain_runtime import build_vm_storefront_domain, build_vm_storefront_registry
from market_storefront.failure_actions import (
    FulfillmentFailureContext,
    apply_fulfillment_failure_policy,
)
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient
from tests.fake_site import FakeSite, capacity_runtime_over


@pytest.mark.asyncio
async def test_a_failure_recording_no_reservation_asks_the_site_to_release_nothing(
    tmp_path, monkeypatch
):
    """The site releases only a reservation it is named, so a failure that
    recorded none sends it no release, whatever escrow the deal names, and
    the capacity another deal holds under that escrow stays held."""
    migrate_storefront_database(tmp_path / "failure-policy.db")
    db = SQLiteClient(db_path=str(tmp_path / "failure-policy.db"), registry=build_vm_storefront_registry(build_vm_storefront_domain()))
    fake = FakeSite(deliverable_modes={"vm"})
    fake.add_resource("gpu-host-1", 2, attributes={"vm_host": "kvm1"})
    binding = PublicationBinding("site-test", "vm", "pool-test", BACKED)
    capacity = capacity_runtime_over(fake, site_name=binding.site_id)

    async def resolve_capacity_binding(repository, listing_id):
        return binding

    monkeypatch.setattr("market_storefront.failure_actions.capacity_binding_for_listing", resolve_capacity_binding)
    monkeypatch.setattr("market_storefront.failure_actions._configured_failure_actions_source", lambda: ["release_capacity"])
    reserved = await capacity.reserve(
        binding, placement_key="neg-held:settlement",
        claim={"offering_mode": "vm", "resource_id": "gpu-host-1", "gpu_count": 1},
        deal_ref={"listing_id": "listing-1x", "escrow_uid": "escrow-1"},
    )
    fake.requests.clear()

    result = await apply_fulfillment_failure_policy(db, FulfillmentFailureContext(
        listing_id="listing-1x", escrow_uid="escrow-1", reason="provisioning_error", source="test",
    ), capacity=capacity)

    assert result.state is None
    assert result.actions == [{"action": "release_capacity", "status": "ok"}]
    assert ("POST", "/api/v1/capacity/releases") not in fake.requests
    assert fake.reservations[reserved["capacity_reservation_id"]]["state"] == "reserved"
