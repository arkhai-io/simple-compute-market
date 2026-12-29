"""The site's handlers by operation, the router that mounts them, and how their
requests are read.

Unit: no request is served and no ledger is reached.
"""

from __future__ import annotations

from typing import Any

import pytest
from market_site.handlers import capacity_handlers
from market_site.http_models import (
    CommitRequest,
    ProbeRequest,
    ReleaseRequest,
    ReserveRequest,
    ResourceRegisterRequest,
    TruncateLeaseRequest,
)
from market_site.ledger import CapacityLedgerService
from market_site.router import make_capacity_router
from pydantic import BaseModel, ValidationError

#: The capacity operations' names, which a hosting service's specification gives them.
OPERATIONS = {
    "activate_lease",
    "capacity_bucket_projection",
    "capacity_bucket_projection_version",
    "commit",
    "events_after",
    "get_reservation",
    "list_reservations",
    "list_resources",
    "probe",
    "register_resource",
    "release",
    "reserve",
    "resource_pool_projection",
    "resource_pool_projection_version",
    "snapshot",
    "truncate_lease",
}


def _no_ledger() -> CapacityLedgerService:
    raise AssertionError("no request is served here")


def test_each_operation_has_a_handler_of_its_name() -> None:
    handlers = capacity_handlers(_no_ledger)

    assert set(handlers) == OPERATIONS
    assert {name: handler.__name__ for name, handler in handlers.items()} == {name: name for name in OPERATIONS}


def test_the_router_serves_every_operation_once() -> None:
    routes = make_capacity_router(_no_ledger).routes

    assert sorted(route.name for route in routes) == sorted(OPERATIONS)  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("request_class", "body", "field"),
    [
        (ResourceRegisterRequest, {"pool_id": "pool-a", "total_units": "8"}, "total_units"),
        (ResourceRegisterRequest, {"pool_id": "pool-a", "total_units": 8, "enabled": "yes"}, "enabled"),
        (ResourceRegisterRequest, {"pool_id": "pool-a", "total_units": 8, "resource_type": ""}, "resource_type"),
        (ProbeRequest, {"lease_duration_seconds": "60"}, "lease_duration_seconds"),
        (ReserveRequest, {"placement_key": "placement-1", "ttl_seconds": "60"}, "ttl_seconds"),
        (CommitRequest, {"delivery_deadline_seconds": "60"}, "delivery_deadline_seconds"),
        (ReleaseRequest, {"capacity_reservation_id": 1}, "capacity_reservation_id"),
        (TruncateLeaseRequest, {"lease_end_utc": 1_800_000_000}, "lease_end_utc"),
    ],
)
def test_a_request_is_read_without_conversion(request_class: type[BaseModel], body: dict[str, Any], field: str) -> None:
    with pytest.raises(ValidationError) as refused:
        request_class.model_validate(body)

    assert [error["loc"] for error in refused.value.errors()] == [(field,)]
