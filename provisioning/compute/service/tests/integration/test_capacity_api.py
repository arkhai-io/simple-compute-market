"""Capacity API: the full reserve→commit→release lifecycle over HTTP.

Exercises the /api/v1/capacity surface the storefront's remote
SiteCapacityClient will speak — payload shapes here are the wire contract.
"""

from __future__ import annotations
from compute_provisioning_ansible import ssh_connection

import itertools
import uuid
from typing import Any

import pytest
from compute_provisioning.hosts import ConnectionEnvelope
from compute_provisioning.hosts.db import Host
from httpx import ASGITransport, AsyncClient

from market_site.ledger import ALLOCATION_MODE_EXCLUSIVE, ALLOCATION_MODE_SHAREABLE
from compute_provisioning_service import container as _container_module
from compute_provisioning_service.main import app
from market_site_client import (
    SiteCapacityAdminClient,
    SiteCapacityAdminClientError,
    SiteCapacityAuthenticationError,
    SiteCapacityClient,
    SiteCapacityClientError,
)
from arkhai_bare_metal.fixtures.publication_view import (
    validate_bare_metal_publication_view,
)
from market_resource_pools_contracts.backing import BACKED, UNBACKED
from market_resource_pools_contracts import PoolCreate
from market_resource_pools_contracts import read_site_declarations, resolve_pool_declarations
from market_site_client.fixtures.resource_pools import (
    validate_resource_pool_projection,
)
from compute_provisioning_client import ComputeProvisioningClient
from compute_provisioning_contracts import HostCreate

from .conftest import SERVICE_AUTHORITIES, STOREFRONT_SIGNER


def _host_row(**fields) -> Host:
    """A host row reached over ssh; its connection is incidental here."""
    host = Host(**fields)
    host.set_connection(ConnectionEnvelope(
        kind="ssh",
        version=3,
        public={"ssh_host": "10.0.0.1", "ssh_user": "root", "key_path": "/dev/null"},
    ))
    return host


def _site_capacity_client(base_url: str, *, transport):
    return SiteCapacityClient(
        base_url,
        STOREFRONT_SIGNER,
        SERVICE_AUTHORITIES,
        transport=transport,
    )


#: Every reserve names its own placement unless a test names one.
_PLACEMENTS = itertools.count(1)


class CapacityApi:
    """The capacity surface as the canonical typed clients present it.

    Every call goes through ``SiteCapacityAdminClient`` (registration) or
    ``SiteCapacityClient`` (everything a storefront does), so a route, body,
    or response-shape change breaks these tests through the clients rather
    than through a second, test-local copy of the wire contract. This class
    only shortens call sites; it builds no request of its own and holds no
    raw HTTP client, so a test that bypasses the clients has to say so
    locally.
    """

    def __init__(
        self,
        admin: SiteCapacityAdminClient,
        site: SiteCapacityClient,
        family: ComputeProvisioningClient,
    ) -> None:
        self.admin = admin
        self.site = site
        self.family = family

    async def register(self, resource_id: str, **declaration: Any) -> dict:
        return await self.admin.register_resource(resource_id, **declaration)

    async def register_hosts(self, *host_ids: str) -> None:
        """Register the hosts declarations name, through the family client: a
        declaration in a backed pool whose provider needs a host is admitted
        and offered only while its host is registered and enabled. The address
        is a documentation-range placeholder nothing connects to."""
        for host_id in host_ids:
            await self.family.register_host(HostCreate(
                host_id=host_id,
                connection=ssh_connection(
                    ssh_host="192.0.2.1", ssh_user="ubuntu", key_path="/keys/id"
                ),
            ))

    async def snapshot(self) -> list[dict]:
        return await self.site.snapshot()

    async def probe(self, claim: dict) -> dict | None:
        return await self.site.probe(claim=claim)

    async def reserve(
        self,
        claim: dict,
        deal_ref: dict,
        ttl_seconds: float | None = None,
        *,
        placement_key: Any = None,
    ) -> dict | None:
        """Reserve under ``placement_key``, or a placement of its own."""
        return await self.site.reserve(
            placement_key=(
                f"placement-{next(_PLACEMENTS)}" if placement_key is None else placement_key
            ),
            claim=claim,
            deal_ref=deal_ref,
            ttl_seconds=ttl_seconds,
        )

    async def commit(
        self,
        capacity_reservation_id: str,
        *,
        resource_id: str,
        lease_start_utc: str | None = None,
        lease_end_utc: str | None = None,
        deal_ref: dict | None = None,
    ) -> dict | None:
        return await self.site.commit(
            capacity_reservation_id=capacity_reservation_id,
            resource_id=resource_id,
            lease_start_utc=lease_start_utc,
            lease_end_utc=lease_end_utc,
            deal_ref=deal_ref,
        )

    async def release(self, **target: Any) -> dict | None:
        return await self.site.release(**target)

    async def truncate(self, capacity_reservation_id: str, lease_end_utc: str) -> dict | None:
        return await self.site.truncate_lease(
            capacity_reservation_id=capacity_reservation_id,
            lease_end_utc=lease_end_utc,
        )

    async def events(self, after: int = 0) -> tuple[list[dict], int]:
        return await self.site.events_after(after)


async def _create_pool(provisioning_client, pool_id: str) -> None:
    """A declaration's pool must exist; create it through the operator client."""
    await provisioning_client.pools.create_pool(PoolCreate(
        id=pool_id, label=pool_id, provider="vm.ansible",
        policy_tags={"advertisable_modes": [], "capacity_backing": "backed"},
        provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
    ))


@pytest.fixture
async def capacity(client_and_queue) -> CapacityApi:
    transport = ASGITransport(app=app)
    admin = SiteCapacityAdminClient(
        "http://test", STOREFRONT_SIGNER, SERVICE_AUTHORITIES, transport=transport,
    )
    site = _site_capacity_client("http://test", transport=transport)
    provisioning_client, _ = client_and_queue
    return CapacityApi(admin, site, provisioning_client.family)


@pytest.mark.asyncio
async def test_the_claim_names_the_offering_mode_through_the_canonical_client(
    capacity: CapacityApi,
):
    """The offering mode a storefront names crosses the site boundary through
    `SiteCapacityClient` and is persisted on the reservation as sent, not
    re-derived from the resource or reported under a second key."""
    await capacity.register_hosts("kvm1")
    await capacity.register(
        "site-claim-1", pool_id="default",
        total_units=4,
        host_id="kvm1",
        attributes={"gpu_model": "H200"},
    )

    reservation = await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        {"escrow_uid": "escrow-claim-1"},
    )

    assert reservation is not None
    assert reservation["offering_mode"] == "vm"
    assert "executor_kind" not in reservation


@pytest.mark.asyncio
async def test_a_claim_omitting_the_offering_mode_is_refused(capacity: CapacityApi):
    """The field is required, so its absence is refused before any resource is
    matched — never inferred from `host_id` or a default. The refusal reaches
    the storefront as the client's own error, carrying the site's status."""
    await capacity.register(
        "site-claim-2", pool_id="default", total_units=4, host_id="kvm1",
        attributes={}
    )

    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity.reserve({"gpu_count": 1, "host_id": "kvm1"}, {})

    assert refused.value.status_code == 422


@pytest.mark.asyncio
async def test_a_claim_naming_the_mode_under_the_retired_key_is_refused(
    capacity: CapacityApi,
):
    """The retired key is not the required one, so the claim carries no
    offering mode and is refused rather than being honoured under a second
    spelling."""
    await capacity.register(
        "site-claim-3", pool_id="default", total_units=4, host_id="kvm1",
        attributes={}
    )

    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity.reserve(
            {"executor_kind": "vm", "gpu_count": 1, "host_id": "kvm1"}, {}
        )

    assert refused.value.status_code == 422


@pytest.mark.asyncio
async def test_reserve_commit_release_lifecycle(capacity: CapacityApi):
    await capacity.register_hosts("kvm1")
    await capacity.register(
        "compute-kvm1-001", pool_id="default",
        total_units=8,
        resource_subtype="h200",
        host_id="kvm1",
        attributes={"gpu_model": "H200"},
    )

    assert (await capacity.snapshot())[0]["available_units"] == 8
    assert await capacity.probe(
        {"offering_mode": "vm", "gpu_model": "H200", "host_id": "kvm1"}
    ) is not None
    assert await capacity.probe(
        {"offering_mode": "vm", "gpu_model": "A100"}
    ) is None

    reserved = await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 3, "host_id": "kvm1"},
        {"listing_id": "lst-1", "escrow_uid": "0xesc"},
    )
    # host_id is intentionally opaque across this boundary (see
    # openspec/specs/site-capacity/spec.md's "Capacity accounting is
    # private to the site authority" requirement) -- the claim above
    # already proves host_id-attribute matching selected the right
    # resource, evidenced by the unit counts below, not by reading a
    # physical-placement field back off the reservation.
    assert "host_id" not in reserved
    assert reserved["available_gpu_count"] == 5
    assert (await capacity.snapshot())[0]["available_units"] == 5

    # The commit answers with the reservation as the site recorded it.
    committed = await capacity.commit(
        reserved["capacity_reservation_id"],
        resource_id="compute-kvm1-001",
        lease_start_utc="2099-01-01T00:00:00Z",
        lease_end_utc="2099-01-01T01:00:00Z",
    )
    assert committed["state"] == "leased"
    assert committed["lease_end_utc"] == "2099-01-01T01:00:00Z"

    truncated = await capacity.truncate(reserved["capacity_reservation_id"], "2026-06-01 00:00")
    assert truncated["lease_end_utc"] == "2026-06-01 00:00"

    released = await capacity.release(
        capacity_reservation_id=reserved["capacity_reservation_id"]
    )
    assert released["state"] == "released"
    assert (await capacity.snapshot())[0]["available_units"] == 8

    events, latest = await capacity.events()
    assert [e["kind"] for e in events] == [
        "released", "reserved", "committed", "lease_truncated", "released",
    ]
    assert latest == events[-1]["version"]
    # Anonymity on the wire: events never carry deal context.
    # "dimensions" is anonymous capacity-delta data, not deal context,
    # so it belongs in the allowed set alongside kind/resource_id/version.
    assert all(set(e) <= {"version", "kind", "resource_id", "occurred_at", "dimensions"}
               for e in events)


@pytest.mark.asyncio
async def test_a_placement_key_replays_through_the_canonical_client(
    capacity: CapacityApi,
):
    """A reserve repeated under its placement key answers with the reservation
    the first call recorded and admits nothing; one asking for another window
    is refused as a conflict, with nothing written."""
    await capacity.register_hosts("kvm1")
    await capacity.register(
        "site-placement-1", pool_id="default", total_units=4, host_id="kvm1",
        attributes={},
    )
    request = {
        "placement_key": "neg-4c1e:settlement",
        "claim": {"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        "deal_ref": {"negotiation_id": "neg-4c1e"},
        "lease_start_utc": "2099-01-01T00:00:00Z",
        "lease_duration_seconds": 3600,
    }
    first = await capacity.site.reserve(**request)
    _, version = await capacity.events()

    replay = await capacity.site.reserve(**request)

    assert replay["capacity_reservation_id"] == first["capacity_reservation_id"]
    assert replay["state"] == "reserved"
    assert (await capacity.events())[1] == version

    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity.site.reserve(
            **{**request, "lease_start_utc": "2099-01-01T00:30:00Z"}
        )

    assert refused.value.status_code == 409
    assert (await capacity.events())[1] == version
    assert len(await capacity.site.list_reservations()) == 1
    recorded = await capacity.site.get_reservation(first["capacity_reservation_id"])
    assert recorded["lease_start_utc"] == "2099-01-01T00:00:00+00:00"


@pytest.mark.asyncio
async def test_a_reserve_for_an_escrow_another_placement_holds_is_a_conflict(
    capacity: CapacityApi,
):
    """A reserve for an escrow whose held reservation another placement made
    is refused as a conflict, not a server error, and writes nothing."""
    await capacity.register_hosts("kvm1")
    await capacity.register(
        "site-escrow-mode-1", pool_id="default", total_units=4, host_id="kvm1",
        attributes={},
    )
    await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        {"escrow_uid": "escrow-mode-1"},
    )

    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity.reserve(
            {"offering_mode": "bare_metal", "gpu_count": 1, "host_id": "kvm1"},
            {"escrow_uid": "escrow-mode-1"},
        )

    assert refused.value.status_code == 409
    assert len(await capacity.site.list_reservations()) == 1


@pytest.mark.asyncio
async def test_a_placement_key_that_is_not_a_string_is_refused_as_invalid(
    capacity: CapacityApi,
):
    await capacity.register(
        "site-placement-2", pool_id="default", total_units=4, host_id="kvm1",
        attributes={},
    )

    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity.reserve(
            {"offering_mode": "vm", "gpu_count": 1}, {}, placement_key=7
        )

    assert refused.value.status_code == 422


@pytest.mark.asyncio
async def test_no_capacity_is_a_null_answer_not_an_error(capacity: CapacityApi):
    assert await capacity.reserve({"offering_mode": "vm", "gpu_count": 1}, {}) is None
    assert await capacity.release(capacity_reservation_id="missing") is None


@pytest.mark.asyncio
async def test_vm_and_bare_metal_claims_use_domain_attributes(capacity: CapacityApi):
    await capacity.register_hosts("bm-node-1")
    await capacity.register(
        "bare-metal-node-1", pool_id="default", host_id="bm-node-1",
        total_units=1,
        attributes={
            "physical_host_id": "host-physical-1",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
    )

    assert await capacity.probe(
        {"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"}
    ) is None
    reserved = await capacity.reserve(
        {
            "offering_mode": "bare_metal",
            "physical_host_id": "host-physical-1",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
        {"escrow_uid": "0xbm-capacity"},
    )

    assert reserved is not None
    assert "resource_id" not in reserved
    assert "host_id" not in reserved


@pytest.mark.asyncio
async def test_capacity_snapshot_blocks_cross_mode_siblings(capacity: CapacityApi):
    await capacity.register_hosts("kvm1", "node-1")
    await capacity.register(
        "compute-host-1", pool_id="default",
        total_units=8,
        resource_subtype="h200",
        host_id="kvm1",
        attributes={
            "gpu_model": "H200",
            "physical_host_id": "host-physical-1",
            "allocation_mode": ALLOCATION_MODE_SHAREABLE,
        },
    )
    await capacity.register(
        "bare-metal-node-1", pool_id="default",
        total_units=1,
        resource_subtype="h200",
        host_id="node-1",
        attributes={
            "gpu_model": "H200",
            "physical_host_id": "host-physical-1",
            "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
        },
    )

    initial = {row["resource_id"]: row for row in await capacity.snapshot()}
    assert initial["compute-host-1"]["available_units"] == 8
    assert initial["bare-metal-node-1"]["available_units"] == 1

    reserved = await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 2, "host_id": "kvm1"},
        {"escrow_uid": "0xvm-cross-mode"},
    )

    assert reserved is not None
    blocked = {row["resource_id"]: row for row in await capacity.snapshot()}
    assert blocked["compute-host-1"]["available_units"] == 6
    assert blocked["bare-metal-node-1"]["available_units"] == 0
    assert await capacity.probe({
        "offering_mode": "bare_metal",
        "physical_host_id": "host-physical-1",
        "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
    }) is None

    released = await capacity.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    assert released is not None
    restored = {row["resource_id"]: row for row in await capacity.snapshot()}
    assert restored["compute-host-1"]["available_units"] == 8
    assert restored["bare-metal-node-1"]["available_units"] == 1


@pytest.mark.asyncio
async def test_a_repeat_commit_answers_with_the_recorded_window_and_records_the_escrow(
    capacity: CapacityApi,
):
    """A lease's window is its first commit's: a repeat leaves it alone and the
    answer says so. A hold placed at negotiation learns the deal's escrow at
    commit, over the wire."""
    await capacity.register_hosts("kvm1")
    await capacity.register(
        "compute-kvm1-001", pool_id="default", total_units=8, host_id="kvm1", attributes={}
    )
    reserved = await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        {"listing_id": "lst-window"},
    )
    reservation_id = reserved["capacity_reservation_id"]
    await capacity.commit(
        reservation_id,
        resource_id="compute-kvm1-001",
        lease_start_utc="2099-01-01T00:00:00+00:00",
        lease_end_utc="2099-01-01 01:00",
        deal_ref={"escrow_uid": "0xwindow-escrow"},
    )

    again = await capacity.commit(
        reservation_id,
        resource_id="compute-kvm1-001",
        lease_start_utc="2099-02-01T00:00:00+00:00",
        lease_end_utc="2099-02-01 01:00",
    )

    assert (again["lease_start_utc"], again["lease_end_utc"]) == (
        "2099-01-01T00:00:00+00:00",
        "2099-01-01 01:00",
    )
    found = await capacity.site.list_reservations(escrow_uid="0xwindow-escrow")
    assert [row["capacity_reservation_id"] for row in found] == [reservation_id]


@pytest.mark.asyncio
async def test_commit_unknown_reservation_404s(capacity: CapacityApi):
    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity.commit(
            "missing", resource_id="r", lease_end_utc="2099-01-01 00:00"
        )

    assert refused.value.status_code == 404


async def _committed_lease(
    capacity: CapacityApi, escrow: str, *, lease_end_utc: str | None = "2099-01-01 01:00"
) -> str:
    reserved = await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        {"escrow_uid": escrow},
    )
    await capacity.commit(
        reserved["capacity_reservation_id"],
        resource_id="compute-kvm1-001",
        lease_start_utc="2099-01-01T00:00:00+00:00",
        lease_end_utc=lease_end_utc,
    )
    return reserved["capacity_reservation_id"]


@pytest.mark.asyncio
async def test_a_lease_is_activated_once_through_the_canonical_client(
    capacity: CapacityApi,
):
    """Activation answers as commit does: the reservation with the site's
    instant, the same instant on a retry, 404 for a reservation the site does
    not hold, and 409 for one a release claimed or one with no lease tail."""
    await capacity.register_hosts("kvm1")
    await capacity.register(
        "compute-kvm1-001", pool_id="default", total_units=8, host_id="kvm1", attributes={}
    )
    lease = await _committed_lease(capacity, "0xactivated")
    assert (await capacity.site.get_reservation(lease))["activated_at_utc"] is None

    activated = await capacity.site.activate_lease(capacity_reservation_id=lease)
    again = await capacity.site.activate_lease(capacity_reservation_id=lease)

    assert activated["state"] == "leased"
    assert activated["activated_at_utc"] is not None
    assert again["activated_at_utc"] == activated["activated_at_utc"]
    read = await capacity.site.get_reservation(lease)
    assert read["activated_at_utc"] == activated["activated_at_utc"]

    with pytest.raises(SiteCapacityClientError) as unknown:
        await capacity.site.activate_lease(capacity_reservation_id="missing")
    assert unknown.value.status_code == 404

    released = await _committed_lease(capacity, "0xreleased-first")
    await capacity.release(capacity_reservation_id=released)
    with pytest.raises(SiteCapacityClientError) as claimed:
        await capacity.site.activate_lease(capacity_reservation_id=released)
    assert claimed.value.status_code == 409
    assert "released" in str(claimed.value)

    open_ended = await _committed_lease(capacity, "0xopen-ended", lease_end_utc=None)
    with pytest.raises(SiteCapacityClientError) as tailless:
        await capacity.site.activate_lease(capacity_reservation_id=open_ended)
    assert tailless.value.status_code == 409
    assert "no lease tail" in str(tailless.value)
    assert (await capacity.site.get_reservation(open_ended))["activated_at_utc"] is None


@pytest.mark.asyncio
async def test_site_resource_pools_projection_surfaces_pool_metadata(
    capacity: CapacityApi, client_and_queue,
):
    """Proves the full path, through both canonical typed clients rather
    than a direct DB insert on the write side or a raw HTTP call on the
    read side:

    ResourcePoolClient.create_pool(default_vm_* in provider_config)
        -> real /api/v1/pools API -> real AnsiblePoolConfigHandler -> DB
        -> resource-pool projection
        -> SiteCapacityClient.resource_pool_projection()

    default_vm_* must be settable through the admin API and visible
    through the storefront's actual projection consumer, not only
    reachable by writing directly to the database or reading an HTTP
    route by hand.
    """
    provisioning_client, _ = client_and_queue
    await provisioning_client.pools.create_pool(
        PoolCreate(
            id="hetzner-eu",
            label="Hetzner EU",
            provider="vm.ansible",
            policy_tags={"advertisable_modes": [], "capacity_backing": "backed"},
            provider_config={
                "playbook_path": "playbooks/vm-operations.yaml",
                "default_vm_ram": 65536,
                "default_vm_vcpus": 16,
                "default_vm_disk_size": "500G",
            },
        )
    )

    await capacity.register(
        "compute-kvm1-001",
        pool_id="hetzner-eu",
        total_units=8,
        resource_subtype="h200",
        host_id="kvm1",
        attributes={"gpu_model": "H200"},
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    data = await remote.resource_pool_projection()
    rows = data["resource_pools"]
    pool_row = next(row for row in rows if row["pool_id"] == "hetzner-eu")

    assert pool_row["pool_metadata"]["label"] == "Hetzner EU"
    assert pool_row["pool_metadata"]["enabled"] is True
    assert pool_row["pool_metadata"]["mechanism"] == "vm.ansible"
    assert pool_row["pool_metadata"]["pool_views"] == {
        "vm.ansible_pool_defaults.v1": {
            "default_vm_ram": 65536,
            "default_vm_vcpus": 16,
            "default_vm_disk_size": "500G",
        },
    }
    # The declaration's own attribute -> resource-pool projection -> the real
    # SiteCapacityClient response.
    resource_row = next(
        r for r in pool_row["resources"] if r["physical_resource_id"] == "compute-kvm1-001"
    )
    assert resource_row["attributes"]["gpu_model"] == "H200"


@pytest.mark.asyncio
async def test_the_projection_carries_the_deadline_each_pool_resolves_and_commits_meet(
    capacity: CapacityApi, client_and_queue,
):
    """The projected deadline is the one the ledger bounds a commit with: a VM
    pool stating nothing projects its provider's default, a pool stating
    ``none`` projects no key, and a commit above the projected value is refused
    while one at it is recorded."""
    provisioning_client, _ = client_and_queue
    for pool_id, tags in (
        ("vm-defaulted", {}),
        ("vm-unbounded", {"delivery_deadline_seconds": "none"}),
    ):
        await provisioning_client.pools.create_pool(
            PoolCreate(
                id=pool_id,
                label=pool_id,
                provider="vm.ansible",
                policy_tags={
                    "advertisable_modes": ["vm"],
                    "deliverable_modes": ["vm"],
                    "capacity_backing": "backed",
                    **tags,
                },
                provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
            )
        )
    await capacity.register_hosts("kvm-deadline-1", "kvm-deadline-2")
    await capacity.register(
        "deadline-defaulted-001", pool_id="vm-defaulted", total_units=8,
        host_id="kvm-deadline-1",
    )
    await capacity.register(
        "deadline-unbounded-001", pool_id="vm-unbounded", total_units=8,
        host_id="kvm-deadline-2",
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    data = await remote.resource_pool_projection()
    validate_resource_pool_projection(data)
    metadata = {row["pool_id"]: row["pool_metadata"] for row in data["resource_pools"]}

    projected = metadata["vm-defaulted"]["delivery_deadline_seconds"]
    assert projected == 1800
    assert "delivery_deadline_seconds" not in metadata["vm-unbounded"]

    async def commit(accepted: int) -> dict:
        reserved = await capacity.site.reserve(
            placement_key=f"placement-{uuid.uuid4()}",
            claim={"offering_mode": "vm", "gpu_count": 1, "pool_id": "vm-defaulted"},
        )
        return await capacity.site.commit(
            capacity_reservation_id=reserved["capacity_reservation_id"],
            lease_end_utc="2099-01-01T00:00:00+00:00",
            delivery_deadline_seconds=accepted,
        )

    with pytest.raises(SiteCapacityClientError) as refused:
        await commit(projected + 1)
    assert refused.value.status_code == 409
    assert (await commit(projected))["activation_deadline_utc"] is not None


@pytest.mark.asyncio
async def test_site_resource_pools_projection_surfaces_region_sla_pricing_policy_tags(
    capacity: CapacityApi, client_and_queue,
):
    """`region`/`sla`/`pricing` need no new wire shape -- they're just
    more keys inside the already-projected `policy_tags` dict (see the
    pool-metadata test above). Proves the full path:

    ResourcePoolClient.create_pool(policy_tags={region, sla, pricing})
        -> real /api/v1/pools API -> real ResourcePoolService -> DB
        -> resource-pool projection
        -> SiteCapacityClient.resource_pool_projection()
    """
    from market_site_client import SiteCapacityClient
    from compute_provisioning_service.db.models import Host
    from compute_provisioning_service.container import container

    provisioning_client, _ = client_and_queue
    await provisioning_client.pools.create_pool(
        PoolCreate(
            id="hetzner-eu",
            label="Hetzner EU",
            provider="vm.ansible",
            policy_tags={
                "advertisable_modes": [],
                "capacity_backing": "backed",
                "region": "California, US",
                "sla": 99.9,
                "pricing": {"gpu": {"H200": {"min_price": "5.00"}}},
            },
            provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
        )
    )

    with container.session_factory()() as db:
        db.add(_host_row(
            host_id="kvm1", pool_id="hetzner-eu",
        ))
        db.commit()

    await capacity.register(
        "compute-kvm1-001",
        pool_id="hetzner-eu",
        total_units=8,
        resource_subtype="h200",
        host_id="kvm1",
        attributes={"gpu_model": "H200"},
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    data = await remote.resource_pool_projection()
    rows = data["resource_pools"]
    pool_row = next(row for row in rows if row["pool_id"] == "hetzner-eu")

    assert pool_row["pool_metadata"]["policy_tags"] == {
        "advertisable_modes": [],
        "capacity_backing": "backed",
        "region": "California, US",
        "sla": 99.9,
        "pricing": {"gpu": {"H200": {"min_price": "5.00"}}},
    }


@pytest.mark.asyncio
async def test_the_projection_carries_each_unconfirmed_funding_bound_verbatim(
    capacity: CapacityApi, client_and_queue,
):
    """A pool's `unconfirmed_funding_seconds` reaches the storefront as stored:
    a number, `none`, or no key where the pool states nothing, since no
    provider declares a default."""
    provisioning_client, _ = client_and_queue
    stated = {"vm-bounded": 900, "vm-unbounded": "none", "vm-silent": None}
    for pool_id, value in stated.items():
        tags = {"advertisable_modes": ["vm"], "deliverable_modes": ["vm"],
                "capacity_backing": "backed"}
        if value is not None:
            tags["unconfirmed_funding_seconds"] = value
        await provisioning_client.pools.create_pool(
            PoolCreate(
                id=pool_id, label=pool_id, provider="vm.ansible", policy_tags=tags,
                provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
            )
        )
    hosts = [f"kvm-funding-{index}" for index in range(len(stated))]
    await capacity.register_hosts(*hosts)
    for host_id, pool_id in zip(hosts, stated):
        await capacity.register(
            f"{pool_id}-001", pool_id=pool_id, total_units=8, host_id=host_id,
        )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    data = await remote.resource_pool_projection()
    tags = {
        row["pool_id"]: row["pool_metadata"]["policy_tags"] for row in data["resource_pools"]
    }

    assert tags["vm-bounded"]["unconfirmed_funding_seconds"] == 900
    assert tags["vm-unbounded"]["unconfirmed_funding_seconds"] == "none"
    assert "unconfirmed_funding_seconds" not in tags["vm-silent"]


@pytest.mark.asyncio
async def test_site_resource_pools_projection_carries_listing_shapes_verbatim(
    capacity: CapacityApi, client_and_queue,
):
    """A pool's `listing_shapes` hint reaches the storefront exactly as stored:
    policy tags are projected verbatim, and the reading domain interprets them."""
    shapes = {
        "vm": [
            {"gpu": {"count": 1, "model": "H200"}, "cpu": {"count": 8},
             "memory": {"gib": 64}, "storage": {"gib": 200}},
            {"gpu": {"count": 2, "model": "H200"}},
        ],
    }
    provisioning_client, _ = client_and_queue
    await provisioning_client.pools.create_pool(
        PoolCreate(
            id="shaped",
            label="Shaped",
            provider="vm.ansible",
            policy_tags={
                "advertisable_modes": [],
                "capacity_backing": "backed",
                "listing_shapes": shapes,
            },
            provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
        )
    )

    # A pool is projected with its members, so it needs one declaration.
    await capacity.register(
        "shaped-001", pool_id="shaped", total_units=2, attributes={"gpu_model": "H200"},
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    data = await remote.resource_pool_projection()
    pool_row = next(row for row in data["resource_pools"] if row["pool_id"] == "shaped")
    assert pool_row["pool_metadata"]["policy_tags"]["listing_shapes"] == shapes


@pytest.mark.asyncio
async def test_site_resource_pools_projection_declares_every_pool(
    capacity: CapacityApi, client_and_queue,
):
    """Every projected pool carries both advertisement and backing
    declarations, and each resolves through the shared resolver.

    A consumer distinguishes a site predating these declarations (no pool
    carries them) from a defective one (some pool lacks them) only because
    the producer emits them on every pool; that is a property of this side
    of the projection, which the consumer cannot verify on its own.
    """
    provisioning_client, _ = client_and_queue
    await provisioning_client.pools.create_pool(PoolCreate(
        id="bare-metal-west",
        label="Bare metal west",
        provider="vm.ansible",
        policy_tags={
            "deliverable_modes": ["bare_metal", "vm"],
            "advertisable_modes": ["bare_metal"],
            "capacity_backing": "backed",
        },
        provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
    ))
    await capacity.register("default-001", pool_id="default", total_units=4, host_id="kvm1")
    await capacity.register(
        "west-001", pool_id="bare-metal-west", total_units=4, host_id="kvm2",
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    rows = (await remote.resource_pool_projection())["resource_pools"]

    resolved = {
        row["pool_id"]: resolve_pool_declarations(
            row["pool_metadata"]["policy_tags"]
        )
        for row in rows
    }
    assert set(resolved) == {"default", "bare-metal-west"}
    assert resolved["bare-metal-west"].advertisable_modes == frozenset({"bare_metal"})
    assert all(declarations.backing is BACKED for declarations in resolved.values())


@pytest.mark.asyncio
async def test_the_projection_carries_both_declarations_as_storefronts_read_them(
    capacity: CapacityApi, client_and_queue,
):
    """The producer half of the resource-pool projection contract.

    A backed and an unbacked pool, written through the pool API, reach the
    canonical site client in the shape storefront tests build with the same
    contract fixture, and resolve through the reader a storefront uses. The
    unbacked pool's member names no host, as a declaration with no admission
    authority behind it may.
    """
    provisioning_client, _ = client_and_queue
    await provisioning_client.pools.create_pool(PoolCreate(
        id="vm-backed",
        label="VM backed",
        provider="vm.ansible",
        policy_tags={
            "deliverable_modes": ["vm"],
            "advertisable_modes": ["vm"],
            "capacity_backing": "backed",
        },
        provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
    ))
    await provisioning_client.pools.create_pool(PoolCreate(
        id="broker-unbacked",
        label="Broker",
        provider="vm.ansible",
        policy_tags={
            "deliverable_modes": [],
            "advertisable_modes": ["vm"],
            "capacity_backing": "unbacked",
        },
        provider_config={"playbook_path": "playbooks/vm-operations.yaml"},
    ))
    await capacity.register(
        "backed-001",
        pool_id="vm-backed",
        total_units=4,
        host_id="kvm1",
        attributes={"gpu_model": "H100"},
    )
    await capacity.register(
        "broker-001",
        pool_id="broker-unbacked",
        total_units=8,
        attributes={"gpu_model": "H100"},
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    projection = await remote.resource_pool_projection()

    validate_resource_pool_projection(projection)
    reading = read_site_declarations(projection["resource_pools"])
    assert reading.compatibility_rule is False
    assert dict(reading.unresolvable) == {}
    assert reading.resolved["vm-backed"].backing is BACKED
    assert reading.resolved["broker-unbacked"].backing is UNBACKED
    assert reading.resolved["broker-unbacked"].advertises("vm")
    assert reading.resolved["broker-unbacked"].enabled


@pytest.mark.asyncio
async def test_a_bare_metal_view_reaches_the_canonical_client_as_storefronts_read_it(
    capacity: CapacityApi, client_and_queue,
):
    """The producer half of the bare-metal publication view contract, over HTTP.

    A whole-host declaration registered through the operator client reaches the
    canonical site client carrying a ``bare_metal.v2`` view that meets the
    bare-metal contract, naming the resource and the pool entry containing it,
    and a declaration it disabled still carries its enablement beside the view.
    """
    provisioning_client, _ = client_and_queue
    await provisioning_client.pools.create_pool(PoolCreate(
        id="whole-host",
        label="Whole host",
        provider="bare_metal.ansible",
        policy_tags={
            "deliverable_modes": ["bare_metal"],
            "advertisable_modes": ["bare_metal"],
            "capacity_backing": "backed",
        },
        provider_config={},
    ))
    await capacity.register_hosts("bm-1-host", "bm-2-host")
    for resource_id, enabled in (("bm-1", True), ("bm-2", False)):
        await capacity.register(
            resource_id,
            pool_id="whole-host",
            host_id=f"{resource_id}-host",
            total_units=1,
            enabled=enabled,
            attributes={
                "physical_host_id": f"physical-{resource_id}",
                "allocation_mode": ALLOCATION_MODE_EXCLUSIVE,
                "bare_metal_publication": {
                    "enabled": True,
                    "access_methods": ["ssh"],
                    "capabilities": {},
                },
            },
        )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    projection = await remote.resource_pool_projection()

    validate_resource_pool_projection(projection)
    (pool,) = [
        row for row in projection["resource_pools"] if row["pool_id"] == "whole-host"
    ]
    members = {member["physical_resource_id"]: member for member in pool["resources"]}
    for resource_id in ("bm-1", "bm-2"):
        validate_bare_metal_publication_view(
            members[resource_id]["publication_views"]["bare_metal.v2"],
            backing=BACKED,
            physical_resource_id=resource_id,
            pool_id="whole-host",
        )
    assert members["bm-1"]["enabled"] is True
    assert members["bm-1"]["publication_views"]["bare_metal.v2"]["available"] is True
    assert members["bm-2"]["enabled"] is False
    assert members["bm-2"]["publication_views"]["bare_metal.v2"]["available"] is False


@pytest.mark.asyncio
async def test_bare_metal_views_follow_each_pools_backing_and_problems_stay_local(
    capacity: CapacityApi, client_and_queue,
):
    """Each declaration's view is built with its pool's context, over HTTP.

    In an unbacked pool a host-less declaration and a host-bearing one both
    project a ``bare_metal.v2`` view carrying no delivery terms; a backed
    declaration no view can be built from projects without one and with its
    problem, and every other pool and member still projects.
    """
    provisioning_client, _ = client_and_queue
    for pool_id, backing in (("whole-host", "backed"), ("broker", "unbacked")):
        await provisioning_client.pools.create_pool(PoolCreate(
            id=pool_id,
            label=pool_id,
            provider="bare_metal.ansible",
            policy_tags={
                "deliverable_modes": ["bare_metal"] if backing == "backed" else [],
                "advertisable_modes": ["bare_metal"],
                "capacity_backing": backing,
            },
            provider_config={},
        ))

    def publication(**overrides):
        return {
            "physical_host_id": overrides.pop("physical_host_id", "physical-x"),
            "allocation_mode": overrides.pop("allocation_mode", ALLOCATION_MODE_EXCLUSIVE),
            "bare_metal_publication": {
                "enabled": True,
                "access_methods": ["ssh"],
                "capabilities": {},
            },
        }

    await capacity.register(
        "broker-no-host", pool_id="broker", total_units=1,
        attributes=publication(physical_host_id="physical-b1"),
    )
    await capacity.register(
        "broker-host", pool_id="broker", host_id="broker-host-1", total_units=1,
        attributes=publication(physical_host_id="physical-b2"),
    )
    await capacity.register(
        "backed-good", pool_id="whole-host", host_id="good-host", total_units=1,
        attributes=publication(physical_host_id="physical-g"),
    )
    await capacity.register(
        "backed-malformed", pool_id="whole-host", host_id="bad-host", total_units=1,
        attributes=publication(physical_host_id="physical-m", allocation_mode="shareable"),
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    projection = await remote.resource_pool_projection()

    validate_resource_pool_projection(projection)
    members = {
        member["physical_resource_id"]: member
        for row in projection["resource_pools"]
        for member in row["resources"]
    }
    delivery_terms = {"host_id", "physical_host_id", "access_methods", "available"}
    for resource_id in ("broker-no-host", "broker-host"):
        view = members[resource_id]["publication_views"]["bare_metal.v2"]
        validate_bare_metal_publication_view(
            view, backing=UNBACKED, physical_resource_id=resource_id, pool_id="broker"
        )
        assert delivery_terms.isdisjoint(view), view
        assert "publication_view_problems" not in members[resource_id]
    validate_bare_metal_publication_view(
        members["backed-good"]["publication_views"]["bare_metal.v2"],
        backing=BACKED, physical_resource_id="backed-good", pool_id="whole-host",
    )
    malformed = members["backed-malformed"]
    assert "publication_views" not in malformed
    (problem,) = malformed["publication_view_problems"]["bare_metal.v2"]
    assert "allocation_mode" in problem


@pytest.mark.asyncio
async def test_site_resource_pools_projection_omits_pool_views_with_no_defaults(
    capacity: CapacityApi,
):
    """A pool with no configured VM size defaults gets pool_metadata (from
    ResourcePool's own columns) but no pool_views key at all -- read
    through the real SiteCapacityClient, not a raw HTTP call."""
    from market_site_client import SiteCapacityClient
    from compute_provisioning_service.container import container
    from compute_provisioning_service.db.models import Host

    with container.session_factory()() as db:
        db.add(_host_row(
            host_id="kvm1", pool_id="default",
        ))
        db.commit()

    await capacity.register(
        "compute-kvm1-001",
        pool_id="default",
        total_units=8,
        host_id="kvm1",
        attributes={},
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    data = await remote.resource_pool_projection()
    rows = data["resource_pools"]
    default_row = next(row for row in rows if row["pool_id"] == "default")

    assert "pool_views" not in default_row["pool_metadata"]


@pytest.mark.asyncio
async def test_site_capacity_projection_version_endpoints_through_the_real_client(
    capacity: CapacityApi, client_and_queue,
):
    """The one gap left after the four projection-data tests above: the
    `_version()` siblings (a cheap poll-for-change check, not the full
    payload) had no real-client coverage of their own. Proves both
    through a real in-process app, and that each version's revision
    advances when the corresponding projection's own content changes."""
    from market_site_client import SiteCapacityClient
    from compute_provisioning_service.container import container
    from compute_provisioning_service.db.models import Host

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    await _create_pool(client_and_queue[0], "version-pool")

    pool_version_before = await remote.resource_pool_projection_version()
    bucket_version_before = await remote.capacity_bucket_projection_version()
    assert "revision" in pool_version_before
    assert "digest" in pool_version_before
    assert "revision" in bucket_version_before
    assert "digest" in bucket_version_before

    with container.session_factory()() as db:
        db.add(_host_row(
            host_id="kvm-version-test", pool_id="version-pool",
        ))
        db.commit()
    await capacity.register(
        "compute-version-test-001",
        pool_id="version-pool",
        total_units=4,
        host_id="kvm-version-test",
        attributes={},
    )

    pool_version_after = await remote.resource_pool_projection_version()
    bucket_version_after = await remote.capacity_bucket_projection_version()
    assert pool_version_after != pool_version_before
    assert bucket_version_after != bucket_version_before


@pytest.mark.asyncio
async def test_site_capacity_buckets_projection_through_the_real_client(
    capacity: CapacityApi, client_and_queue,
):
    """Proves the real `SiteCapacityClient.capacity_bucket_projection()`
    wire contract end to end, mirroring `resource_pool_projection()`'s own
    proof above -- capacity buckets are a first-class fungible-mode
    publication input and need the same real-client coverage. Proves the
    full path:

    two registered resources with different availability
        -> real /api/v1/capacity/site-capacity-buckets route
        -> real SiteCapacityClient.capacity_bucket_projection()

    and that the response has the exact shape reconciler.py's
    `_fungible_availability_from_buckets` actually consumes
    (`pool_id`, `available.gpu_count`, `resource_count`,
    `grouping_attributes`).
    """
    from market_site_client import SiteCapacityClient

    await _create_pool(client_and_queue[0], "hetzner-eu")
    await capacity.register_hosts("kvm1", "kvm1-b")
    await capacity.register(
        "compute-kvm1-001",
        pool_id="hetzner-eu",
        total_units=8,
        resource_subtype="h200",
        host_id="kvm1",
        attributes={"gpu_model": "H200"},
    )
    await capacity.register(
        "compute-kvm1-002",
        pool_id="hetzner-eu",
        total_units=6,
        resource_subtype="h200",
        host_id="kvm1-b",
        attributes={"gpu_model": "H200"},
    )

    remote = _site_capacity_client("http://test", transport=ASGITransport(app=app))
    data = await remote.capacity_bucket_projection()
    buckets = [
        b for b in data["capacity_buckets"] if b.get("pool_id") == "hetzner-eu"
    ]

    # Two freshly-registered resources with different capacity (hence
    # different current availability) form two distinct buckets, each
    # resource_count=1 -- not one bucket summing to 14, which is exactly
    # the shape `_fungible_availability_from_buckets` relies on to
    # compute a per-member ceiling rather than a pool total.
    by_available = {b["available"]["gpu_count"]: b for b in buckets}
    assert set(by_available) == {8, 6}
    assert by_available[8]["resource_count"] == 1
    assert by_available[6]["resource_count"] == 1
    assert by_available[8]["grouping_attributes"].get("gpu_model") == "H200"



async def test_a_registration_restating_a_field_as_an_attribute_is_refused(
    capacity: CapacityApi,
):
    """The admin client sends any attributes mapping, so the refusal is
    observed through it: a 422 the site acknowledged, and nothing written."""
    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await capacity.register(
            "restated", pool_id="default", total_units=1,
            attributes={"host_id": "kvm1", "gpu_model": "H200"},
        )

    assert not isinstance(refused.value, SiteCapacityAuthenticationError)
    assert refused.value.status_code == 422
    assert "host_id" in str(refused.value)
    assert await capacity.snapshot() == []

async def test_a_registration_without_a_pool_is_rejected(capacity: CapacityApi):
    """Rejection-path test (docs/guidance/engineering/integration-tests.md,
    "No raw calls: the typed client is the contract"): the typed admin client
    requires ``pool_id`` and cannot construct this registration, so the body is
    posted by hand to prove the server's own validation boundary
    refuses it. Status code only."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        resp = await http.put(
            "/api/v1/capacity/resources/no-pool", json={"total_units": 1},
        )
    assert resp.status_code == 422


async def test_the_resource_pool_projection_publishes_declarations_not_hosts(
    capacity: CapacityApi, client_and_queue,
):
    """A declaration is projected, with live availability; a host is not,
    however it was written. Written through the
    canonical clients, read through SiteCapacityClient.resource_pool_projection."""
    provisioning_client, _ = client_and_queue
    await provisioning_client.host_import.import_hosts_from_text(
        "[kvm_hosts]\n"
        "kvm1  ansible_host=10.0.0.1  ansible_user=ubuntu  "
        "ansible_ssh_private_key_file=/keys/id  pool_id=default\n",
        ssh_key_type="path",
    )
    await provisioning_client.family.register_host(HostCreate(
        host_id="kvm2", connection=ssh_connection(ssh_host="10.0.0.2", ssh_user="ubuntu", key_path="/keys/id"),
    ))
    assert await capacity.admin.list_resources() == []
    await capacity.register(
        "kvm1", pool_id="default", total_units=4, host_id="kvm1",
        attributes={"gpu_model": "H200"},
    )
    reserved = await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 1, "resource_id": "kvm1"}, {}
    )
    assert reserved is not None

    projection = await capacity.site.resource_pool_projection()

    resources = {
        row["physical_resource_id"]: row
        for pool in projection["resource_pools"]
        for row in pool["resources"]
    }
    assert set(resources) == {"kvm1"}
    assert resources["kvm1"]["capacity"] == {"gpu_count": 4}
    assert resources["kvm1"]["available"] == {"gpu_count": 3}
    assert resources["kvm1"]["attributes"]["gpu_model"] == "H200"
    assert "gpu_count" not in resources["kvm1"]["attributes"]


async def test_a_registration_naming_an_unknown_pool_is_refused(capacity: CapacityApi):
    """The same rule a capacity document meets: the declaration's pool must
    exist, and the refusal writes nothing."""
    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await capacity.register("r-nowhere", pool_id="no-such-pool", total_units=1)

    assert not isinstance(refused.value, SiteCapacityAuthenticationError)
    assert refused.value.status_code == 422
    assert "no-such-pool" in str(refused.value)
    assert await capacity.snapshot() == []


async def test_a_reserve_in_a_pool_not_declaring_the_claims_mode_is_a_conflict(
    capacity: CapacityApi, client_and_queue,
):
    """The site reads the pool's deliverable modes through the composition's
    pool reader, in the reservation's own transaction: a claim for a mode the
    matching declaration's pool does not deliver is refused as a conflict
    before any hold is written, though the declaration has capacity and a
    usable host."""
    await _create_pool(client_and_queue[0], "pool-b")
    await capacity.register_hosts("kvm-b")
    await capacity.register("in-b", pool_id="pool-b", host_id="kvm-b", total_units=4)
    _, version = await capacity.events()

    with pytest.raises(SiteCapacityClientError) as refused:
        await capacity.reserve(
            {"offering_mode": "vm", "gpu_count": 1, "resource_id": "in-b"}, {}
        )

    assert refused.value.status_code == 409
    assert "pool-b" in str(refused.value)
    (listed,) = await capacity.admin.list_resources()
    assert listed["available_units"] == 4
    assert (await capacity.events())[1] == version


async def test_a_declaration_naming_no_compute_dimension_is_stored_as_declared(
    capacity: CapacityApi,
):
    """Through the typed admin client: a declaration naming only memory has no
    GPU dimension added, and no scalar total, since it names no dimension
    the scalar mirrors."""
    resource = await capacity.register(
        "memory-only", pool_id="default", capacity={"ram_gb": 64},
    )

    assert resource["capacity"] == {"ram_gb": 64}
    assert resource["value"] is None
    assert resource["available_units"] is None
    (listed,) = await capacity.admin.list_resources()
    assert listed["capacity"] == {"ram_gb": 64}


async def test_a_held_resource_moves_pools_only_once_released(
    capacity: CapacityApi, client_and_queue,
):
    """Both halves in one test, so the refusal cannot be mistaken for a
    resource that could never move."""
    await _create_pool(client_and_queue[0], "pool-b")
    await capacity.register_hosts("kvm-held")
    await capacity.register("held", pool_id="default", host_id="kvm-held", total_units=4)
    reserved = await capacity.reserve(
        {"offering_mode": "vm", "gpu_count": 1, "resource_id": "held"}, {}
    )
    assert reserved is not None

    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await capacity.register("held", pool_id="pool-b", host_id="kvm-held", total_units=4)
    assert refused.value.status_code == 409
    assert (await capacity.admin.list_resources())[0]["pool_id"] == "default"

    await capacity.release(capacity_reservation_id=reserved["capacity_reservation_id"])
    moved = await capacity.register("held", pool_id="pool-b", host_id="kvm-held", total_units=4)

    assert moved["pool_id"] == "pool-b"


async def test_a_declaration_naming_no_host_is_not_admitted_in_a_host_requiring_pool(
    capacity: CapacityApi,
):
    """The default pool's Ansible provider delivers through a host, so a
    declaration naming none is refused the ordinary way, while one naming a
    host is admitted. Registered and reserved through the canonical clients."""
    await capacity.register("no-host", pool_id="default", total_units=4)

    assert await capacity.probe({"offering_mode": "vm", "gpu_count": 1}) is None
    assert await capacity.reserve({"offering_mode": "vm", "gpu_count": 1}, {}) is None

    await capacity.register_hosts("kvm1")
    await capacity.register("hosted", pool_id="default", host_id="kvm1", total_units=4)
    reserved = await capacity.reserve({"offering_mode": "vm", "gpu_count": 1}, {})

    assert reserved is not None
    # The snapshot offers only declarations with a usable host, so the
    # untouched availability of the one naming none is read from the
    # operator's listing.
    declared = {row["resource_id"]: row for row in await capacity.admin.list_resources()}
    assert declared["no-host"]["available_units"] == 4
    assert declared["hosted"]["available_units"] == 3
    assert {row["resource_id"] for row in await capacity.snapshot()} == {"hosted"}



async def test_a_declaration_naming_no_host_reaches_the_resource_pool_projection(
    capacity: CapacityApi, client_and_queue,
):
    """The projection is built from declarations, so one naming no host is
    visible to storefronts with its declared shape, and no entry carries host
    connection identity. Registered and read through the canonical clients."""
    provisioning_client, _ = client_and_queue
    await provisioning_client.family.register_host(HostCreate(
        host_id="kvm1", connection=ssh_connection(ssh_host="10.0.0.1", ssh_user="ubuntu", public_host="203.0.113.10", key_path="/keys/id"),
    ))
    await capacity.register(
        "no-host", pool_id="default",
        capacity={"gpu_count": 2, "ram_gb": 64},
        attributes={"gpu_model": "H200"},
    )
    await capacity.register(
        "hosted", pool_id="default", host_id="kvm1", total_units=4,
    )

    projection = await capacity.site.resource_pool_projection()

    resources = {
        row["physical_resource_id"]: row
        for pool in projection["resource_pools"]
        for row in pool["resources"]
    }
    assert set(resources) == {"no-host", "hosted"}
    assert resources["no-host"]["capacity"] == {"gpu_count": 2, "ram_gb": 64}
    assert resources["no-host"]["attributes"] == {"gpu_model": "H200"}
    # A declaration's attributes are its own; none comes from the host it names.
    assert resources["hosted"]["attributes"] == {}
    for row in resources.values():
        assert "host_id" not in row["attributes"]
        assert "public_host" not in row["attributes"]
