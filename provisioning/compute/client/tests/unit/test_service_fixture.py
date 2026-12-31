"""What a double of the service reads of a request, and builds an answer with."""

from __future__ import annotations

import httpx
import pytest
from compute_provisioning_client.fixtures.service import build_answer, requested_operation
from compute_provisioning_client.generated import models


@pytest.mark.parametrize(
    ("request_", "requested"),
    [
        (httpx.Request("GET", "http://site/api/v1/capacity/snapshot"), ("capacity_snapshot", None)),
        (
            httpx.Request("POST", "http://site/api/v1/capacity/reservations/r-1/commit", json={}),
            ("capacity_commit", "r-1"),
        ),
    ],
)
def test_a_request_names_the_operation_and_resource_its_client_signs(
    request_: httpx.Request, requested: tuple[str, str | None]
) -> None:
    assert requested_operation(request_) == requested


def test_an_unsigned_request_names_no_signed_operation() -> None:
    with pytest.raises(ValueError, match="get_health is unsigned"):
        requested_operation(httpx.Request("GET", "http://site/health"))


def test_an_answer_states_every_member_its_schema_requires() -> None:
    event = build_answer("CapacityEvent", version=1, kind="released")

    assert event == {
        "version": 1, "kind": "released", "resource_id": None, "dimensions": None, "occurred_at": None,
    }
    models.CapacityEvent.model_validate(event)
    with pytest.raises(ValueError, match="CapacityEvent must also state kind"):
        build_answer("CapacityEvent", version=1)
