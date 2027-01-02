"""What the storefront's specification declares of each signed operation: who may call it,
whether it has a target, and how an exact retry of it is resolved; and what its routes refuse
to be built without.

Unit: read from the specification the package ships. A change to a declaration changes
who is admitted or what a retry is answered, so it fails here before it ships.
"""

from __future__ import annotations

import pytest
from market_authenticated_requests import Access, ServiceRoutes, ServiceRoutesError
from market_identity import ExactRetry

from market_storefront.routes import CAPABILITY_HANDLERS, HANDLERS, SPECIFICATION, storefront_routes

RECORDED, RERUN = ExactRetry.RECORDED, ExactRetry.RERUN
ADMINISTRATOR, BUYER, SELLER, SERVICE = {"admin"}, {"buyer"}, {"seller"}, {"service"}

#: Each signed operation: how an exact retry is resolved, the roles it admits, and whether it
#: acts on one object.
DECLARED = {
    # Administrator writes whose outcome is recorded.
    "admin_pause": (RECORDED, ADMINISTRATOR, False),
    "admin_resume": (RECORDED, ADMINISTRATOR, False),
    "admin_pause_lifecycle_loops": (RECORDED, ADMINISTRATOR, False),
    "admin_resume_lifecycle_loops": (RECORDED, ADMINISTRATOR, False),
    "admin_run_lifecycle_cycle": (RECORDED, ADMINISTRATOR, True),
    "admin_pause_listing": (RECORDED, ADMINISTRATOR, True),
    "admin_resume_listing": (RECORDED, ADMINISTRATOR, True),
    "admin_reserve_capacity": (RECORDED, ADMINISTRATOR, False),
    "admin_release_reservations": (RECORDED, ADMINISTRATOR, False),
    "admin_refresh_site_projections": (RECORDED, ADMINISTRATOR, False),
    "admin_put_pool_override": (RECORDED, ADMINISTRATOR, True),
    "admin_delete_pool_override": (RECORDED, ADMINISTRATOR, True),
    "admin_delete_introduction_payloads": (RECORDED, ADMINISTRATOR, True),
    "admin_advance_negotiation": (RECORDED, ADMINISTRATOR, True),
    "admin_force_accept_negotiation": (RECORDED, ADMINISTRATOR, True),
    # The storefront's own seller writes and the buyer's reclaim and rounds.
    "create_listing": (RECORDED, SELLER, False),
    "close_listing": (RECORDED, SELLER, True),
    "refund_listing": (RECORDED, SELLER, True),
    "claim_listing": (RECORDED, SELLER, True),
    "arbitrate_listing": (RECORDED, SELLER, True),
    "reclaim_listing": (RECORDED, BUYER, True),
    "negotiate_new": (RECORDED, BUYER, True),
    "negotiate_continue": (RECORDED, BUYER, True),
    # Re-run: keyed, monotonic, credential- or contact-bearing, and reads.
    "settle_escrow": (RERUN, BUYER, True),
    "settle_status": (RERUN, BUYER, True),
    "refund_settlement": (RERUN, SELLER, True),
    "deal_heartbeat": (RERUN, BUYER, True),
    "introduction_start": (RERUN, BUYER, True),
    "introduction_read": (RERUN, BUYER | SELLER, True),
    "introduction_end": (RERUN, BUYER | SELLER, True),
    "admin_interrupt_deal": (RERUN, ADMINISTRATOR, True),
    "admin_rotate_identity": (RERUN, ADMINISTRATOR, True),
    "admin_retire_identity": (RERUN, ADMINISTRATOR, True),
    "admin_time": (RERUN, ADMINISTRATOR, False),
    "fulfillment_capacity_released": (RERUN, SERVICE, True),
    "lease_ended": (RERUN, SERVICE, True),
    "lifecycle_submit": (RERUN, ADMINISTRATOR, True),
    "lifecycle_peer": (RERUN, BUYER, True),
    "admin_evaluate_negotiation": (RERUN, ADMINISTRATOR, True),
    "admin_verify_settlement": (RERUN, ADMINISTRATOR, True),
    "admin_evaluate_settlement": (RERUN, ADMINISTRATOR, True),
    "admin_dry_run_lifecycle_cycle": (RERUN, ADMINISTRATOR, True),
    "admin_system_status": (RERUN, ADMINISTRATOR | SERVICE, False),
    "admin_system_events": (RERUN, ADMINISTRATOR, False),
    "admin_list_negotiations": (RERUN, ADMINISTRATOR, True),
    "admin_get_negotiation": (RERUN, ADMINISTRATOR, True),
    "admin_settle_wait": (RERUN, ADMINISTRATOR, True),
    "admin_list_pool_overrides": (RERUN, ADMINISTRATOR, False),
    "admin_get_pool_override": (RERUN, ADMINISTRATOR, True),
    "admin_identity_status": (RERUN, ADMINISTRATOR, False),
    "lifecycle_list": (RERUN, ADMINISTRATOR, False),
    "lifecycle_seller_read": (RERUN, ADMINISTRATOR, True),
    "lifecycle_buyer_read": (RERUN, BUYER, True),
    "lifecycle_buyer_delivery_read": (RERUN, BUYER, True),
}


def test_every_signed_operation_admits_its_roles_and_resolves_a_retry_as_listed() -> None:
    declared = {
        operation.signed_operation: (operation.exact_retry, operation.roles, operation.resource is not None)
        for operation in SPECIFICATION.operations
        if operation.access is Access.SIGNED
    }

    assert declared == DECLARED


def test_health_and_the_listing_reads_alone_are_unsigned() -> None:
    unsigned = {operation.path for operation in SPECIFICATION.operations if operation.access is not Access.SIGNED}

    assert unsigned == {
        "/health",
        "/api/v1/system/health",
        "/api/v1/listings",
        "/api/v1/listings/{listing_id}",
    }


@pytest.mark.parametrize("injected", (False, True))
def test_the_time_setting_operation_is_served_only_where_time_is_injected(injected: bool) -> None:
    served = {operation.operation_id for operation in storefront_routes(injected_time=injected).served}

    assert {operation.operation_id for operation in SPECIFICATION.operations} - served == (
        set() if injected else {"set_time"}
    )


def test_the_routes_refuse_a_condition_left_unstated() -> None:
    with pytest.raises(ServiceRoutesError, match="injected-time"):
        ServiceRoutes(SPECIFICATION, HANDLERS, *CAPABILITY_HANDLERS, conditions={})


def test_the_routes_refuse_an_operation_with_no_handler() -> None:
    handlers = {name: handler for name, handler in HANDLERS.items() if name != "settle_escrow"}

    with pytest.raises(ServiceRoutesError, match="settle_escrow"):
        ServiceRoutes(SPECIFICATION, handlers, *CAPABILITY_HANDLERS, conditions={"injected-time": False})
