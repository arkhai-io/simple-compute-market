"""What the site's answers carry, and leave out, of its inventory.

Library integration: the site's handlers over a real ledger, served from a small
specification through the admission core, and read through the authority's caller. A raw
request appears only on a rejection path, and asserts its status alone.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from .site_authority import (
    CLAIM,
    HOST_ID,
    POOL_ID,
    SiteAuthority,
    migrated_ledger,
    migrated_replay_database,
    send_signed,
    start_authority,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("source")]


def _authority(tmp_path: Path, **options: Any) -> SiteAuthority:
    ledger = migrated_ledger(tmp_path / "ledger.sqlite3")
    ledger.register_resource(
        resource_id=HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID,
        resource_type="compute.vm", resource_subtype="h100", attributes={"region": "eu"},
    )
    return start_authority(ledger, migrated_replay_database(tmp_path / "replay.sqlite3"), **options)


async def test_a_reservation_hides_the_site_s_accounting_and_placement(tmp_path: Path):
    """`site-capacity`'s opaque reservation: neither the ledger's own identities nor the
    host it placed the reservation on crosses the boundary."""
    answer = await _authority(tmp_path).caller().call(
        "reserve", placement_key="neg-1:settlement", claim=CLAIM
    )
    reservation = answer["reservation"]

    assert reservation["capacity_reservation_id"]
    assert not {"resource_id", "capacity_bucket_id", "backing_resource_id", "host_id"} & set(reservation)


async def test_the_two_projections_are_versioned_apart_and_name_the_inventory(tmp_path: Path):
    caller = _authority(tmp_path).caller()

    pools = await caller.call("resource_pool_projection")
    buckets = await caller.call("capacity_bucket_projection")

    assert (pools["revision"], buckets["revision"]) == (1, 1)
    assert pools["resource_pools"][0]["resources"][0]["physical_resource_id"] == HOST_ID
    assert buckets["capacity_buckets"][0]["resource_count"] == 1
    assert buckets["capacity_buckets"][0]["capacity_group_key"]


async def test_the_pool_projection_holds_the_inventory_its_host_supplies(tmp_path: Path):
    inventory = [{
        "resource_id": "host-from-repository",
        "pool_id": POOL_ID,
        "resource_type": "compute.gpu",
        "capacity": {"gpu_count": 8},
        "attributes": {"host_id": "host-from-repository"},
        "enabled": True,
    }]

    projection = await _authority(
        tmp_path, get_resource_inventory=lambda: inventory
    ).caller().call("resource_pool_projection")

    resources = projection["resource_pools"][0]["resources"]
    assert [row["physical_resource_id"] for row in resources] == ["host-from-repository"]


async def test_the_pool_projection_carries_the_directory_s_metadata_only_where_one_is_supplied(tmp_path: Path):
    metadata = {"label": "Pool A", "enabled": True, "mechanism": "ansible"}
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()

    supplied = await _authority(
        tmp_path / "with", get_pool_directory=lambda: {POOL_ID: metadata}
    ).caller().call("resource_pool_projection")
    none = await _authority(tmp_path / "without").caller().call("resource_pool_projection")

    assert supplied["resource_pools"][0]["pool_metadata"] == metadata
    assert "pool_metadata" not in none["resource_pools"][0]


@pytest.mark.parametrize("units", [0, -1, "not-a-number", True])
async def test_a_claim_of_no_countable_units_is_refused(tmp_path: Path, units: Any):
    # Rejection path: a claim no storefront makes.
    authority = _authority(tmp_path)

    response = await send_signed(
        authority.app,
        "POST",
        "/api/v1/capacity/reservations",
        operation="capacity_reserve",
        request_id="reserve-uncountable",
        body={"placement_key": "neg-1:settlement", "claim": {**CLAIM, "units": units}, "deal_ref": {}},
    )

    assert response.status_code == 422
    assert authority.ledger.list_reservations() == []
