"""Every re-run mutation the VM storefront serves has a double-dispatch case.

The re-run mutations are read from the application's own route table: each route
admitting a non-read request under a re-run declaration. The dry runs write
nothing and owe no case. The lifecycle routes and the introduction start and end
are the storefront kits' route services, whose cases their kits' suites hold
(``kit/deal-servicing``'s ``test_route_double_dispatch.py``,
``kit/contact-exchange-storefront``'s ``test_introduction_admission.py``), as a
shared runtime is tested once. Every
other one names the test running its case through the storefront.
"""

from __future__ import annotations

import importlib

import injected_time
from fastapi.routing import APIRoute
from market_authenticated_requests import RouteAdmission
from market_authenticated_requests.application import served_routes
from market_identity import ExactRetry

import market_storefront.server as server
from market_storefront.domain_runtime import build_vm_storefront_domain, build_vm_storefront_registry

#: Re-run operations that write nothing.
DRY_RUNS = {
    "admin_evaluate_negotiation",
    "admin_verify_settlement",
    "admin_evaluate_settlement",
    "admin_dry_run_lifecycle_cycle",
}

#: Re-run mutations whose cases their route services' kits hold.
KIT_CASES = {"lifecycle_submit", "lifecycle_peer", "introduction_start", "introduction_end"}

#: Each re-run mutation's case, by module and test.
CASES = {
    "settle_escrow": ("tests.integration.test_payment_settlement", "test_a_settle_retried_after_its_deal_moved_on_changes_nothing"),
    "refund_settlement": ("tests.integration.test_payment_settlement", "test_a_refund_retried_after_a_later_settle_changes_nothing"),
    "deal_heartbeat": ("tests.integration.test_deals_controller", "test_a_heartbeat_retried_after_a_newer_one_changes_nothing"),
    "admin_time": ("tests.integration.test_time_controls", "test_a_time_setting_retried_after_a_later_one_changes_nothing"),
    "admin_interrupt_deal": ("tests.integration.test_interrupt_retries", "test_an_interrupt_retried_after_a_later_write_truncates_nothing_again"),
    "fulfillment_capacity_released": ("tests.integration.test_site_trust", "test_a_capacity_released_notification_retried_after_a_later_hold_changes_nothing"),
    "lease_ended": ("tests.integration.test_lifecycle_ends", "test_a_lease_end_report_retried_after_a_later_report_changes_nothing"),
    "admin_rotate_identity": ("tests.integration.test_site_trust", "test_an_identity_rotation_retried_after_its_retirement_and_expiry_changes_nothing"),
    "admin_retire_identity": ("tests.integration.test_site_trust", "test_an_identity_retirement_retried_after_a_later_rotation_and_expiry_changes_nothing"),
}


def _rerun_mutations() -> set[str]:
    previous = injected_time.installed()
    # The time-setting route is mounted only under injected time.
    injected_time.install(injected_time.InjectedTime(1_800_000_000))
    try:
        app = server.build_vm_storefront_app(registry=build_vm_storefront_registry(build_vm_storefront_domain()))
    finally:
        injected_time.install(previous)
    operations = set()
    for route in served_routes(app.wrapped):
        original = getattr(route, "original_route", route)
        if not isinstance(original, APIRoute) or set(route.methods or ()) <= {"GET", "HEAD"}:
            continue
        for dependency in original.dependant.dependencies:
            admission = dependency.call
            if isinstance(admission, RouteAdmission) and admission.exact_retry is ExactRetry.RERUN:
                operations.add(admission.operation)
    return operations


def test_every_rerun_mutation_has_a_double_dispatch_case() -> None:
    owed = _rerun_mutations() - DRY_RUNS - KIT_CASES

    assert set(CASES) == owed
    for operation, (module, test) in CASES.items():
        assert callable(getattr(importlib.import_module(module), test, None)), operation
