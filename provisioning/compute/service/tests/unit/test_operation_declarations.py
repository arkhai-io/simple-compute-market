"""What the service's specification declares of each signed operation: who may call it,
whether it acts on a target, and how an exact retry of it is resolved.

Unit: read from the specification the package ships, held to the identity specification's
table of declarations operation by operation. A change to a declaration changes who is
admitted or what a retry is answered, so it fails here before it ships.
"""

from __future__ import annotations

from market_authenticated_requests import Access
from market_identity import ExactRetry

from compute_provisioning_service.routes import SPECIFICATION

SIGNED = {
    operation.signed_operation: operation
    for operation in SPECIFICATION.operations
    if operation.access is Access.SIGNED
}

_RECORDED = ExactRetry.RECORDED
_RERUN = ExactRetry.RERUN

# Each operation's declaration and whether it has a target, grouped as the
# specification's table groups them.
EXPECTED: dict[str, tuple[ExactRetry, bool]] = {
    # Absolute setters and toggles, one transaction each.
    "provisioning_relay_update": (_RECORDED, True),
    "provisioning_relay_enable": (_RECORDED, True),
    "provisioning_relay_disable": (_RECORDED, True),
    "provisioning_relay_grant_key_stage": (_RECORDED, True),
    "provisioning_relay_rotate_token": (_RECORDED, True),
    "provisioning_host_update": (_RECORDED, True),
    "provisioning_host_enable": (_RECORDED, True),
    "provisioning_host_disable": (_RECORDED, True),
    "provisioning_host_key_capture": (_RECORDED, True),
    "provisioning_hosts_import": (_RECORDED, False),
    "provisioning_host_definitions_import": (_RECORDED, False),
    "provisioning_pool_replace": (_RECORDED, True),
    "provisioning_pool_update": (_RECORDED, True),
    "provisioning_pool_disable": (_RECORDED, True),
    "provisioning_pools_import": (_RECORDED, False),
    # Cycles acting on whatever is due, and process-memory toggles.
    "provisioning_check_leases": (_RECORDED, False),
    "provisioning_fulfillment_convergence": (_RECORDED, False),
    "provisioning_fulfillment_convergence_advance": (_RECORDED, False),
    "provisioning_fulfillment_convergence_pause": (_RECORDED, False),
    "provisioning_fulfillment_convergence_resume": (_RECORDED, False),
    "provisioning_lease_watchdog_pause": (_RECORDED, False),
    "provisioning_lease_watchdog_resume": (_RECORDED, False),
    "provisioning_event_delivery_cycle": (_RECORDED, False),
    "provisioning_event_delivery_pause": (_RECORDED, False),
    "provisioning_event_delivery_resume": (_RECORDED, False),
    "provisioning_capacity_reservation_watchdog_cycle": (_RECORDED, False),
    "provisioning_capacity_reservation_watchdog_pause": (_RECORDED, False),
    "provisioning_capacity_reservation_watchdog_resume": (_RECORDED, False),
    # Resuming a parked event destination, one transaction.
    "provisioning_event_destination_resume": (_RECORDED, True),
    "provisioning_lease_retry_release": (_RECORDED, True),
    # The mock profile's rule writes, VM's and bare metal's.
    "provisioning_test_rule_add": (_RECORDED, False),
    "provisioning_test_rule_delete": (_RECORDED, True),
    "provisioning_test_rule_resume": (_RECORDED, True),
    "provisioning_test_bare_metal_rule_add": (_RECORDED, False),
    "provisioning_test_bare_metal_rule_delete": (_RECORDED, True),
    "provisioning_test_bare_metal_rule_resume": (_RECORDED, True),
    # Keyed creates and the activation naming its staged key.
    "provisioning_relay_create": (_RERUN, False),
    "provisioning_relay_grant_key_activate": (_RERUN, True),
    "provisioning_host_create": (_RERUN, False),
    "provisioning_pool_create": (_RERUN, False),
    # Job routes keyed by their request.
    "provisioning_host_capacity": (_RERUN, True),
    "provisioning_host_diagnostics": (_RERUN, True),
    "provisioning_vm_create": (_RERUN, True),
    "provisioning_vm_list": (_RERUN, True),
    "provisioning_vm_start": (_RERUN, True),
    "provisioning_vm_shutdown": (_RERUN, True),
    "provisioning_vm_reboot": (_RERUN, True),
    "provisioning_vm_destroy": (_RERUN, True),
    "provisioning_vm_undefine": (_RERUN, True),
    "provisioning_vm_monitor": (_RERUN, True),
    "provisioning_vm_reset_password": (_RERUN, True),
    "provisioning_job_cancel_admin": (_RERUN, True),
    # Keyed by the lease, the reservation, the fulfillment, the nonce.
    "provisioning_lease_terminate": (_RERUN, True),
    "provisioning_lease_release_oversight": (_RERUN, True),
    "provisioning_lease_force_release": (_RERUN, True),
    "provisioning_fulfillment_schedule": (_RERUN, True),
    "provisioning_fulfillment_begin": (_RERUN, True),
    "provisioning_fulfillment_teardown": (_RERUN, True),
    "provisioning_identity_rotate": (_RERUN, True),
    "provisioning_system_time": (_RERUN, False),
    # Dry runs and a probe.
    "provisioning_pools_validate": (_RERUN, False),
    "provisioning_fulfillment_validate": (_RERUN, True),
    "provisioning_test_job_evaluate": (_RERUN, False),
    "provisioning_test_bare_metal_job_evaluate": (_RERUN, False),
    "provisioning_host_connectivity": (_RERUN, True),
    # Reads answering credentials, recording no body.
    "provisioning_job_credentials_admin": (_RERUN, True),
    "provisioning_fulfillment_result": (_RERUN, True),
    # Reads.
    "provisioning_fulfillment_endpoint_identity": (_RERUN, True),
    "provisioning_system_health": (_RERUN, False),
    "provisioning_system_status": (_RERUN, False),
    "provisioning_system_version": (_RERUN, False),
    "provisioning_jobs_list": (_RERUN, False),
    "provisioning_job_status": (_RERUN, True),
    "provisioning_job_logs": (_RERUN, True),
    "provisioning_hosts_list": (_RERUN, False),
    "provisioning_host_get": (_RERUN, True),
    "provisioning_host_definitions_export": (_RERUN, False),
    "provisioning_relays_list": (_RERUN, False),
    "provisioning_relay_get": (_RERUN, True),
    "provisioning_relay_leases": (_RERUN, True),
    "provisioning_pools_list": (_RERUN, False),
    "provisioning_pools_export": (_RERUN, False),
    "provisioning_pool_get": (_RERUN, True),
    "provisioning_lease_list": (_RERUN, False),
    "provisioning_lease_get": (_RERUN, True),
    "provisioning_fulfillment_status": (_RERUN, True),
    "provisioning_test_jobs_summary": (_RERUN, False),
    "provisioning_test_jobs_drain": (_RERUN, False),
    "provisioning_test_job_wait": (_RERUN, True),
    "provisioning_test_rules_list": (_RERUN, False),
    "provisioning_events_list": (_RERUN, False),
    "provisioning_event_deliveries": (_RERUN, False),
    "provisioning_test_bare_metal_rules_list": (_RERUN, False),
    # The hosted site: an absolute replace and an upsert recorded; a reserve
    # keyed by its placement, a release by its reservation; monotonic moves of
    # the reservation they name; a dry run and reads.
    "capacity_resource_put": (_RECORDED, True),
    "provisioning_capacity_definitions_import": (_RECORDED, False),
    "capacity_reserve": (_RERUN, False),
    "capacity_release": (_RERUN, True),
    "capacity_commit": (_RERUN, True),
    "capacity_activate_lease": (_RERUN, True),
    "capacity_truncate_lease": (_RERUN, True),
    "capacity_probe": (_RERUN, False),
    "capacity_resources_list": (_RERUN, False),
    "capacity_resource_pools_version": (_RERUN, False),
    "capacity_resource_pools_get": (_RERUN, False),
    "capacity_buckets_version": (_RERUN, False),
    "capacity_buckets_get": (_RERUN, False),
    "capacity_snapshot": (_RERUN, False),
    "capacity_reservations_list": (_RERUN, False),
    "capacity_reservation_get": (_RERUN, True),
    "capacity_events": (_RERUN, False),
}


#: The operations a storefront calls beside the administrator: its deals' fulfillment and
#: leases, and the site authority's own.
STOREFRONT = {
    "provisioning_lease_get",
    "provisioning_lease_terminate",
    "provisioning_fulfillment_schedule",
    "provisioning_fulfillment_validate",
    "provisioning_fulfillment_begin",
    "provisioning_fulfillment_teardown",
    "provisioning_fulfillment_status",
    "provisioning_fulfillment_result",
    "provisioning_fulfillment_endpoint_identity",
    "capacity_resource_put",
    "capacity_resources_list",
    "capacity_resource_pools_version",
    "capacity_resource_pools_get",
    "capacity_buckets_version",
    "capacity_buckets_get",
    "capacity_snapshot",
    "capacity_probe",
    "capacity_reserve",
    "capacity_release",
    "capacity_commit",
    "capacity_activate_lease",
    "capacity_truncate_lease",
    "capacity_reservations_list",
    "capacity_reservation_get",
    "capacity_events",
}


def test_every_signed_operation_resolves_a_retry_and_has_a_target_as_listed() -> None:
    declared = {
        name: (operation.exact_retry, operation.resource is not None)
        for name, operation in SIGNED.items()
    }

    assert declared == EXPECTED


def test_every_signed_operation_admits_the_administrator_and_the_storefront_its_own() -> None:
    assert {name: operation.roles for name, operation in SIGNED.items()} == {
        name: {"seller", "admin"} if name in STOREFRONT else {"admin"} for name in EXPECTED
    }


def test_the_liveness_probe_alone_is_unsigned() -> None:
    unsigned = [each.path for each in SPECIFICATION.operations if each.access is not Access.SIGNED]

    assert unsigned == ["/health"]


def test_the_lease_operations_read_and_end_leases_and_none_writes_one() -> None:
    """A lease's window is its commit's, moved only by the site's truncation, and its
    activation is written only through the site's own operations."""
    leases = {
        (operation.method, operation.signed_operation)
        for operation in SPECIFICATION.operations
        if "leases" in operation.path.split("/") and "relays" not in operation.path.split("/")
    }

    assert leases == {
        ("GET", "provisioning_lease_list"),
        ("GET", "provisioning_lease_get"),
        ("POST", "provisioning_lease_release_oversight"),
        ("POST", "provisioning_lease_terminate"),
        ("POST", "provisioning_lease_retry_release"),
        ("POST", "provisioning_lease_force_release"),
    }


def test_the_conditional_operations_are_the_time_setting_and_the_mock_profile_s() -> None:
    conditional = {
        name: operation.served_when for name, operation in SIGNED.items() if operation.served_when
    }

    assert conditional == {
        "provisioning_system_time": "injected-time",
        **{name: "mock-profile" for name in EXPECTED if name.startswith("provisioning_test_")},
    }
