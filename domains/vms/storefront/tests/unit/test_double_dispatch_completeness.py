"""Every re-run mutation the VM storefront serves has a double-dispatch case.

The re-run mutations are read from the storefront's specification: each operation
that is no read and whose exact retry runs again. The dry runs write
nothing and owe no case. The lifecycle routes and the introduction start and end
are the storefront kits' route services, whose cases their kits' suites hold
(``kit/deal-servicing``'s ``test_route_double_dispatch.py``,
``kit/contact-exchange-storefront``'s ``test_introduction_admission.py``), as a
shared runtime is tested once. Every
other one names the test running its case through the storefront.
"""

from __future__ import annotations

import importlib

from market_identity import ExactRetry

from market_storefront.routes import SPECIFICATION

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
    return {
        operation.signed_operation
        for operation in SPECIFICATION.operations
        if operation.exact_retry is ExactRetry.RERUN and operation.method != "GET"
    }


def test_every_rerun_mutation_has_a_double_dispatch_case() -> None:
    owed = _rerun_mutations() - DRY_RUNS - KIT_CASES

    assert set(CASES) == owed
    for operation, (module, test) in CASES.items():
        assert callable(getattr(importlib.import_module(module), test, None)), operation
