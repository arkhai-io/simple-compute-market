"""Stands in for the provisioning service's client in the harness's own unit tests, its
bodies the mappings the harness states and its answers the client's classes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from compute_provisioning_client import RefusalError
from compute_provisioning_client.generated.models import (
    FulfillmentStatus,
    Lease,
    Pool,
    PoolCreate,
    PoolUpdate,
)
from compute_provisioning_contracts import LeaseView


def refusal(operation_id: str, status: int) -> RefusalError:
    return RefusalError(f"{operation_id} was refused with HTTP {status}", operation_id=operation_id, status=status)


class FakePools:
    """The service's resource pools, of which it holds one at most.

    ``operations`` is each call's operation, and of a write the members it stated.
    """

    def __init__(self) -> None:
        self.pool: dict[str, Any] | None = None
        self.operations: list[tuple[str, dict[str, Any] | None]] = []

    def get_pool_sync(self, pool_id: str) -> Pool:
        self.operations.append(("get_pool", None))
        if self.pool is None:
            raise refusal("get_pool", 404)
        assert pool_id == self.pool["id"]
        return Pool.model_validate(self.pool)

    def create_pool_sync(self, body: dict[str, Any]) -> Pool:
        members = PoolCreate.model_validate(body).to_dict()
        self.operations.append(("create_pool", members))
        self.pool = {
            "enabled": True,
            "created_at": "2027-01-01T00:00:00Z",
            "updated_at": "2027-01-01T00:00:00Z",
            **members,
        }
        return Pool.model_validate(self.pool)

    def patch_pool_sync(self, pool_id: str, body: dict[str, Any]) -> Pool:
        assert self.pool is not None and pool_id == self.pool["id"]
        members = PoolUpdate.model_validate(body).to_dict()
        self.operations.append(("patch_pool", members))
        self.pool.update(members)
        return Pool.model_validate(self.pool)


def fulfillment_answer(*, state: str, reservation: str) -> FulfillmentStatus:
    return FulfillmentStatus(
        contract_version="3.0",
        fulfillment_id="fulfillment",
        capacity_reservation_id=reservation,
        state=state,
        failure_reason=None,
        failure_message=None,
    )


def lease_answer(*, reservation: str, status: str, end: datetime, **members: Any) -> Lease:
    """The answer for a lease ending at ``end``, whose instants are text as the service sends
    them; ``members`` are the contract's others that a test states."""

    view = LeaseView(
        capacity_reservation_id=reservation,
        deal_ref={},
        offering_mode="vm",
        executor_target="executor",
        lease_end_utc=end,
        status=status,
    ).model_copy(update=members)
    answer = Lease.from_dict(view.model_dump(mode="json"))
    assert answer is not None
    return answer
