"""Bare metal's part of the canonical compute deal: what the shared stages ask of it.

The stages in ``helpers/compute_deal_stages.py`` hold the deal's control flow
and every assertion that is not bare metal's. This driver holds bare metal's: a
backed pool, the host record, and one whole machine declared at the site; the
``bare_metal.v2`` provision terms; the access playbook's grant and reclaim mock
rules, on the bare-metal mock's own routes (its ``MockGates``, which only the
mock-lane stages use); the settlement preview's expectations; what settle
answers and where the dispatched fulfillment is read; the delivery a ready lease
serves, through the storefront's client signed as the buyer; the lease view over the
lane's site; and the claim that re-reserves the released machine and its release
at the site.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from arkhai_bare_metal import NODE_GRANT_ACCESS_ACTION, NODE_RECLAIM_ACCESS_ACTION
from compute_provisioning_contracts import (
    ConnectionSubmission,
    HostCreate,
    MockJobEvaluation,
    MockRuleCreate,
)
from market_resource_pools_contracts import PoolCreate
from market_resource_pools_contracts.hints import UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG

from tests.e2e.roles.helpers.compute_deal import (
    DealLease,
    SiteCapacity,
    advance_storefront,
    delete_mock_rules_if_present,
)
from tests.e2e.roles.helpers.compute_deal_stages import DURATION_HOURS
from tests.helpers.provisioning import stated

BARE_METAL = "bare_metal"
REGION = "us-central"
GPU_MODEL = "L40S"
#: One whole machine: the unit a bare-metal claim reserves, and the hardware it
#: contains, which its listing publishes.
WHOLE_HOST_CAPACITY = {"units": 1, "gpu_count": 4, "ram_gb": 512}
#: The resource kind a bare-metal declaration is, and fulfillment schedules.
BARE_METAL_RESOURCE_KIND = "compute.bare-metal"
#: Where the mock grant tells the buyer to connect: a documentation address
#: (TEST-NET-2), never dialled, since the mock profile runs no playbook.
MACHINE_ADDRESS = "198.51.100.7"


class BareMetalDealLease(DealLease):
    """The shared lease view, reading a whole machine's hold by its units.

    A whole-machine claim reserves the declaration's one ``units`` and none of
    the hardware it describes one by one, so whether the machine is held is
    read from ``units``, not from the dimension the site mirrors.
    """

    def resource_consumed(self, storefront_admin_client: Any, resource_id: str) -> bool:
        for row in self._site.snapshot():
            if str(row.get("resource_id")) == resource_id:
                capacity = int((row.get("capacity") or {}).get("units") or 0)
                available = int((row.get("available") or {}).get("units") or 0)
                return available < capacity
        raise AssertionError(f"Resource {resource_id!r} not found in site capacity snapshot")


@dataclass
class BareMetalDealDriverBase:
    """Bare-metal commercial and lease behavior, independent of executor mocking."""

    site_operator: Any
    site_capacity_admin: Any
    provisioning_client: Any
    storefront_admin_client: Any
    #: The bare-metal storefront's client, signed as the deal's buyer.
    storefront_client: Any
    site_capacity: SiteCapacity
    buyer_config: dict[str, str]
    site_id: str

    @property
    def listing_status_after_first_fulfillment(self) -> str:
        return "closed"

    def recorded_fulfillment(self, deal_state: Any) -> str | None:
        """The fulfillment the buyer's status read reports for the deal."""
        return self.storefront_client.get_fulfillment_status_sync(deal_state.negotiation_id).fulfillment_id or None

    def deal_reservations(self, deal_state: Any) -> list[dict]:
        """Every reservation the site holds for the deal, in any state: delivery
        names the negotiation on each placement it makes."""
        return self.site_capacity.reservations_for_negotiation(deal_state.negotiation_id)

    def _held_generation(self) -> tuple[Any, Any]:
        """The resource-pool generation the storefront holds for the lane's site."""
        health = self.storefront_admin_client.get_health_sync()
        held = health.site_projections[self.site_id]["resource_pool"]
        return held.revision, held.digest

    def provision_terms(self) -> dict[str, Any]:
        return {
            "kind": "bare_metal.v2",
            "version": 1,
            "payload": {
                "duration_seconds": DURATION_HOURS * 3600,
                "access_method": "ssh",
                "ssh_public_key": self.buyer_config["ssh_public_key"],
            },
        }

    def evaluate_settle_arguments(self) -> dict[str, Any]:
        return {"duration_seconds": DURATION_HOURS * 3600}

    def check_evaluate_settle(self, result: dict[str, Any]) -> str:
        # The preview names the listing's machine and the claim settlement
        # would reserve for it.
        assert result.get("physical_resource_id") == self.reserved_resource_id, result
        claim = result.get("required_attributes") or {}
        assert claim.get("resource_id") == self.reserved_resource_id, result
        assert result.get("site_id") == self.site_id, result
        return result.get("host_id")

    def settle_dispatched(self, settle_response: Any, deal_state: Any, *, events_since: int) -> str:
        """Bare metal's settle verifies; its first servicing pass begins delivery.

        So the fulfillment exists when settle returns, and the buyer reads it
        through the fulfillments route rather than settle status; with no event
        to wait for, ``events_since`` goes unused.
        """
        assert settle_response.status == "settlement_verified", (
            f"Expected status=settlement_verified, got: {settle_response.status!r}. "
            f"Full response: {settle_response}"
        )
        status = self.storefront_client.get_fulfillment_status_sync(deal_state.negotiation_id).to_dict()
        assert status.get("fulfillment_id"), (
            f"the settlement's servicing pass began no fulfillment: {status}"
        )
        return str(status["fulfillment_id"])

    def opening_selection(self, alkahest_option: dict, expiration_unix: int) -> None:
        # The bare-metal storefront projects the Alkahest selection from the
        # escrow carrier and refuses a selection stated beside it.
        return None

    def lease_view(self, deal_state: Any) -> BareMetalDealLease:
        # Bare metal's Alkahest fulfillment commits its hold under the escrow.
        return BareMetalDealLease(
            self.provisioning_client,
            self.site_capacity,
            escrow_uid=deal_state.real_escrow_uid,
        )

    def release_reserved(self, reservation: Any) -> None:
        # An administrative reservation exists only at the site, which releases
        # it; the storefront records releases of its deals' leases alone.
        released = self.site_capacity.release(reservation.capacity_reservation_id)
        assert released is not None, (
            f"the site did not release {reservation.capacity_reservation_id!r}"
        )


@dataclass
class BareMetalComputeDealDriver(BareMetalDealDriverBase):
    """Bare metal's ``ComputeDealDriver`` and ``MockGates``, over the bare-metal
    lane's clients."""

    provisioning_test_client: Any
    run: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    #: The pool's ``unconfirmed_funding_seconds`` tag: a whole number of
    #: seconds or ``none``; the pool states nothing when unset.
    unconfirmed_funding: int | str | None = None


    def __post_init__(self) -> None:
        self.pool_id = f"bm-deal-{self.run}"
        self.reserved_resource_id = f"bm-deal-host-{self.run}"
        self.host_id = f"machine-{self.reserved_resource_id}"
        self.physical_host_id = f"physical-{self.reserved_resource_id}"
        self.create_rule_id = f"e2e-bm-grant-pause-{self.run}"
        self.teardown_rule_id = f"e2e-bm-reclaim-pause-{self.run}"

    # -- supply -------------------------------------------------------------

    def seed_supply(self) -> None:
        """A backed pool advertising bare metal, its host, and one whole machine.

        The host record is what dispatch renders the job's inventory from; the
        declaration, a bare-metal resource, is what admission, publication,
        scheduling, and the seller's inventory guard read. The declaration names
        its host and physical machine once, and the storefront checks the
        scheduled resource's own host and machine against the accepted terms.
        """
        held_before = self._held_generation()
        self.site_operator.create_pool_sync(
            stated(PoolCreate(
                id=self.pool_id,
                label=self.pool_id,
                provider="bare_metal.ansible",
                policy_tags={
                    "deliverable_modes": [BARE_METAL],
                    "advertisable_modes": [BARE_METAL],
                    "capacity_backing": "backed",
                    "region": REGION,
                    **(
                        {UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG: self.unconfirmed_funding}
                        if self.unconfirmed_funding is not None
                        else {}
                    ),
                },
                provider_config={},
            ))
        )
        self.provisioning_client.register_host_sync(
            stated(HostCreate(
                host_id=self.host_id,
                connection=ConnectionSubmission(
                    kind="ssh",
                    version=3,
                    public={
                        "ssh_host": MACHINE_ADDRESS,
                        "ssh_user": "stub",
                        "key_path": "/dev/null",
                    },
                ),
                enabled=True,
                pool_id=self.pool_id,
            ))
        )
        self.site_capacity_admin.register_resource_sync(
            self.reserved_resource_id,
            {
                "pool_id": self.pool_id,
                "host_id": self.host_id,
                # Settlement schedules the deal's machine among resources of
                # this kind only.
                "resource_type": BARE_METAL_RESOURCE_KIND,
                "capacity": dict(WHOLE_HOST_CAPACITY),
                "attributes": {
                    "gpu_model": GPU_MODEL,
                    "physical_host_id": self.physical_host_id,
                    "allocation_mode": "exclusive",
                    # The publication settings repeat neither the host nor the
                    # machine named above.
                    "bare_metal_publication": {
                        "enabled": True,
                        "access_methods": ["ssh"],
                    },
                },
            },
        )
        # The storefront reads the site's projection from the state its poller
        # holds, and the scenario holds that poller: one step of it loads the
        # new supply, which publication and the seller's inventory guard read.
        stepped = advance_storefront(self.storefront_admin_client, "site-projections")
        held = stepped["sites"][self.site_id]["resource_pool"]
        assert held["state"] == "loaded", stepped
        # The step fetched the generation carrying the new pool and machine,
        # not merely confirmed the one held before the supply was declared.
        assert (held["revision"], held["digest"]) != held_before, (held_before, stepped)


    # -- negotiation --------------------------------------------------------


    # -- mock rules ---------------------------------------------------------

    def _arm(self, rule_id: str, action: str) -> None:
        rules = self.provisioning_test_client.bare_metal_rules
        delete_mock_rules_if_present(rules, rule_id)
        # Matched on this deal's host, so no other scenario's job is held.
        rules.add_rule(
            MockRuleCreate(
                rule_id=rule_id,
                match={"action": action, "host_id": self.host_id},
                pause_before_result=True,
            )
        )

    def arm_create_gate(self) -> None:
        self._arm(self.create_rule_id, NODE_GRANT_ACCESS_ACTION)

    def release_create_gate(self) -> None:
        self.provisioning_test_client.bare_metal_rules.resume_rule(self.create_rule_id)

    def evaluate_create_job(self, host_id: str) -> MockJobEvaluation:
        # A job's parameters are bare metal's: the access action, and the
        # machine it grants.
        return self.provisioning_test_client.bare_metal_rules.evaluate_job(
            {
                "host": host_id,
                "action": NODE_GRANT_ACCESS_ACTION,
                "physical_host_id": self.physical_host_id,
            }
        )

    def arm_teardown_gate(self) -> None:
        self._arm(self.teardown_rule_id, NODE_RECLAIM_ACCESS_ACTION)

    def release_teardown_gate(self) -> None:
        self.provisioning_test_client.bare_metal_rules.resume_rule(self.teardown_rule_id)

    def disarm_gates(self) -> None:
        """Remove both rules, so a later deal's jobs run ungated."""
        delete_mock_rules_if_present(
            self.provisioning_test_client.bare_metal_rules,
            self.create_rule_id,
            self.teardown_rule_id,
        )

    # -- settlement and delivery -------------------------------------------




    def assert_delivery(self, deal_state: Any) -> None:
        """An active lease, a result naming no endpoint, and live access."""
        status = self.storefront_client.get_fulfillment_status_sync(deal_state.negotiation_id).to_dict()
        assert status.get("state") == "active", status
        delivered = self.storefront_client.get_fulfillment_result_sync(deal_state.negotiation_id).to_dict()
        assert delivered["receipt"]["status"] == "ready", delivered
        result = delivered["result"]
        # Where to connect is served live by the access route, never stored.
        assert "host" not in result and "port" not in result, result
        access = self.storefront_client.get_fulfillment_access_sync(deal_state.negotiation_id).to_dict()
        assert access.get("host") == MACHINE_ADDRESS, access
        assert int(access.get("port") or 0) > 0, access
        assert access.get("username") == result.get("ssh_user"), (access, result)

    # -- lease and release --------------------------------------------------



    def reserve_released_capacity(
        self, storefront_admin_client: Any, *, listing_id: str, escrow_uid: str
    ) -> Any:
        # A whole machine is reserved as its listing describes it, so the only
        # attribute stated is one the listing's claim carries.
        return storefront_admin_client.reserve_capacity_sync({
            "required_attributes": {"gpu_model": GPU_MODEL},
            "listing_id": listing_id,
            "escrow_uid": escrow_uid,
        })
