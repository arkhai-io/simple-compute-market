"""Each credits route declares how an exact retry is resolved, and whether its
operation has a target, as the service's design gives them.

A relative balance adjustment is the one recorded route: its domain cannot
recognise a repeat as applied. Consume and consume-batch are keyed by their
required idempotency key, issuance by its fulfillment and request digest, revoke
and the time-set only move forward, and the rest are reads, so each re-runs. A
change to a declaration changes what an exact retry is answered, so it fails
here before it ships.
"""

from __future__ import annotations

from market_identity import ExactRetry

from apicredits_service.middleware.route_contracts import CREDITS_ROUTE_CONTRACTS

RECORDED = ExactRetry.RECORDED
RERUN = ExactRetry.RERUN

#: Operation -> (declaration, whether its operation has a target).
DECLARATIONS = {
    "credits_key_adjust": (RECORDED, True),
    "credits_key_consume": (RERUN, True),
    "credits_key_consume_batch": (RERUN, False),
    "credits_issue": (RERUN, True),
    "credits_key_revoke": (RERUN, True),
    "credits_system_time": (RERUN, False),
    "credits_key_verify": (RERUN, True),
    "credits_issuance_get": (RERUN, True),
    "credits_key_grants_list": (RERUN, True),
    "credits_key_usage_list": (RERUN, True),
    "credits_keys_list": (RERUN, False),
    "credits_key_get": (RERUN, True),
    "credits_system_status": (RERUN, False),
}


def test_every_credits_route_is_declared_as_the_design_gives_it() -> None:
    declared = {
        contract.operation: (contract.exact_retry, contract.has_target) for contract in CREDITS_ROUTE_CONTRACTS
    }

    assert declared == DECLARATIONS


def test_issuance_targets_the_fulfillment_its_body_names() -> None:
    (issue,) = [contract for contract in CREDITS_ROUTE_CONTRACTS if contract.operation == "credits_issue"]

    assert (issue.body_resource, issue.path_resource) == ("fulfillment_id", None)
