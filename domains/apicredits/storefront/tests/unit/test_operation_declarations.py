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

from apicredits_storefront.routes import HANDLERS, SHARED_HANDLERS, SPECIFICATION, storefront_routes

RECORDED, RERUN = ExactRetry.RECORDED, ExactRetry.RERUN
BUYER, SELLER, ADMINISTRATOR = {"buyer"}, {"seller"}, {"admin"}

#: Each signed operation: its roles, whether it has a target, and its retry. The buyer
#: opens, continues and settles a deal, the seller publishes, closes and refunds, and the
#: administrator reads and controls. A publication and a round are answered as recorded,
#: since running either again would make a second, and a close, since running it again
#: after a later write would write again; a settle, a refund and a time converge, and the
#: rest that rerun are reads.
DECLARED = {
    "admin_system_status": (ADMINISTRATOR, False, RERUN),
    "admin_system_events": (ADMINISTRATOR, False, RERUN),
    "admin_pause_listing": (ADMINISTRATOR, True, RECORDED),
    "admin_resume_listing": (ADMINISTRATOR, True, RECORDED),
    "create_listing": (SELLER, False, RECORDED),
    "close_listing": (SELLER, True, RECORDED),
    "negotiate_new": (BUYER, True, RECORDED),
    "negotiate_continue": (BUYER, True, RECORDED),
    "admin_list_negotiations": (ADMINISTRATOR, True, RERUN),
    "admin_get_negotiation": (ADMINISTRATOR, True, RERUN),
    "admin_advance_negotiation": (ADMINISTRATOR, True, RECORDED),
    "admin_force_accept_negotiation": (ADMINISTRATOR, True, RECORDED),
    "settle_escrow": (BUYER, True, RERUN),
    "settle_status": (BUYER, True, RERUN),
    "refund_settlement": (SELLER, True, RERUN),
    "admin_settle_wait": (ADMINISTRATOR, True, RERUN),
    "admin_pause": (ADMINISTRATOR, False, RECORDED),
    "admin_resume": (ADMINISTRATOR, False, RECORDED),
    "admin_pause_lifecycle_loops": (ADMINISTRATOR, False, RECORDED),
    "admin_resume_lifecycle_loops": (ADMINISTRATOR, False, RECORDED),
    "admin_run_lifecycle_cycle": (ADMINISTRATOR, True, RECORDED),
    "admin_dry_run_lifecycle_cycle": (ADMINISTRATOR, True, RERUN),
    "admin_time": (ADMINISTRATOR, False, RERUN),
}


def test_every_signed_operation_admits_its_roles_and_resolves_a_retry_as_listed() -> None:
    declared = {
        operation.signed_operation: (operation.roles, operation.resource is not None, operation.exact_retry)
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
        ServiceRoutes(SPECIFICATION, HANDLERS, SHARED_HANDLERS, conditions={})


def test_the_routes_refuse_an_operation_with_no_handler() -> None:
    handlers = {name: handler for name, handler in HANDLERS.items() if name != "settle_escrow"}

    with pytest.raises(ServiceRoutesError, match="settle_escrow"):
        ServiceRoutes(SPECIFICATION, handlers, SHARED_HANDLERS, conditions={"injected-time": False})
