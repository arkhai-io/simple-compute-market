"""What the service's specification declares of each signed operation: who may call it,
whether it has a target, and how an exact retry of it is resolved.

Unit: read from the specification the package ships. A change to a declaration changes
who is admitted or what a retry is answered, so it fails here before it ships.
"""

from __future__ import annotations

from market_authenticated_requests import Access, load_specification
from market_identity import ExactRetry

SPECIFICATION = load_specification("apicredits_service")
SIGNED = {
    operation.signed_operation: operation
    for operation in SPECIFICATION.operations
    if operation.access is Access.SIGNED
}

RECORDED, RERUN = ExactRetry.RECORDED, ExactRetry.RERUN
SELLER, GATED, OPERATOR = {"seller", "admin"}, {"service", "admin"}, {"admin"}

#: Each signed operation: its roles, whether it has a target, and its retry. The gated
#: application spends credits and mints or revokes none; the storefront mints and revokes
#: and spends none; either verifies a secret, and the storefront alone reaches the quota.
#: Two operations are recorded: a relative adjustment, whose domain cannot recognise a
#: repeat as applied, and a resource's declaration, which replaces the whole one, so that
#: a retry run again would undo a later one. A consumption is keyed by its idempotency
#: key, an issuance by its fulfillment and digest, and a hold by its placement; a
#: revocation, a time and a lease only move forward; the rest are reads.
DECLARED = {
    "credits_issue": (SELLER, True, RERUN),
    "credits_issuance_get": (SELLER, True, RERUN),
    "credits_key_consume": (GATED, True, RERUN),
    "credits_key_consume_batch": (GATED, False, RERUN),
    "credits_key_verify": (SELLER | GATED, True, RERUN),
    "credits_keys_list": (SELLER, False, RERUN),
    "credits_key_get": (SELLER, True, RERUN),
    "credits_key_revoke": (SELLER, True, RERUN),
    "credits_key_adjust": (SELLER, True, RECORDED),
    "credits_key_grants_list": (SELLER, True, RERUN),
    "credits_key_usage_list": (SELLER, True, RERUN),
    "credits_system_status": (OPERATOR, False, RERUN),
    "credits_system_time": (OPERATOR, False, RERUN),
    "capacity_resource_put": (SELLER, True, RECORDED),
    "capacity_resources_list": (SELLER, False, RERUN),
    "capacity_resource_pools_get": (SELLER, False, RERUN),
    "capacity_resource_pools_version": (SELLER, False, RERUN),
    "capacity_buckets_get": (SELLER, False, RERUN),
    "capacity_buckets_version": (SELLER, False, RERUN),
    "capacity_snapshot": (SELLER, False, RERUN),
    "capacity_probe": (SELLER, False, RERUN),
    "capacity_reserve": (SELLER, False, RERUN),
    "capacity_commit": (SELLER, True, RERUN),
    "capacity_release": (SELLER, True, RERUN),
    "capacity_truncate_lease": (SELLER, True, RERUN),
    "capacity_activate_lease": (SELLER, True, RERUN),
    "capacity_reservations_list": (SELLER, False, RERUN),
    "capacity_reservation_get": (SELLER, True, RERUN),
    "capacity_events": (SELLER, False, RERUN),
}


def test_every_signed_operation_admits_its_roles_and_resolves_a_retry_as_listed() -> None:
    declared = {
        name: (operation.roles, operation.resource is not None, operation.exact_retry)
        for name, operation in SIGNED.items()
    }

    assert declared == DECLARED


def test_every_signed_operation_admits_the_operator_and_status_and_time_no_one_else() -> None:
    assert [name for name, operation in SIGNED.items() if "admin" not in operation.roles] == []
    assert {name for name, operation in SIGNED.items() if operation.roles == OPERATOR} == {
        "credits_system_status",
        "credits_system_time",
    }


def test_the_probes_alone_are_unsigned() -> None:
    unsigned = {operation.path for operation in SPECIFICATION.operations if operation.access is not Access.SIGNED}

    assert unsigned == {"/health", "/api/v1/system/health", "/api/v1/system/version"}
