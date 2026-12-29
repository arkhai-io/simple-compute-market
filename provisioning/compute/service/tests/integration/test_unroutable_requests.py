"""Rejection path: the service answers a request that resolves to no route.

The typed clients resolve their own route table before sending, so they never
send an unknown path, an unserved method, or a body missing its resource;
these requests are built by hand against the composed application. A request
stating a request identity is answered by the admission core, signed over the
identity it states; one stating none is answered unsigned. Only the status, the
refusal's code, ``Allow`` and the signature are asserted.
"""

from __future__ import annotations

import json

import httpx
import pytest
import pytest_asyncio
from market_signed_http.fixtures.answer_check import rejection_test


from .conftest import UNSIGNED_MARKER, served, sign_raw, signed_by_the_service

pytestmark = pytest.mark.asyncio

_SCHEDULE = "provisioning_fulfillment_schedule"
_NOT_SERVED = rejection_test(404, "operation_not_served")


@pytest_asyncio.fixture
async def raw(client_and_queue):
    async with httpx.AsyncClient(
        transport=served(), base_url="http://test"
    ) as http:
        yield http


async def test_an_unknown_path_answers_a_signed_404(raw) -> None:
    headers, binding = sign_raw("GET", "/api/v1/nowhere", operation=_SCHEDULE, resource="r")

    response = await raw.get("/api/v1/nowhere", headers=headers, extensions=_NOT_SERVED)

    assert response.status_code == 404
    assert signed_by_the_service(response, binding)


async def test_an_unknown_path_stating_no_identity_answers_an_unsigned_404(raw) -> None:
    response = await raw.get(
        "/api/v1/nowhere", headers={UNSIGNED_MARKER: "1"}, extensions=rejection_test(404)
    )

    assert response.status_code == 404
    assert "signature" not in response.headers


@pytest.mark.parametrize(
    ("path", "allow"),
    [
        ("/api/v1/fulfillment/schedule", "POST"),
        ("/api/v1/hosts", "GET, POST"),
        ("/api/v1/capacity/snapshot", "GET"),
    ],
    ids=["family", "family-two-methods", "site"],
)
async def test_a_known_path_under_another_method_answers_a_signed_405_with_allow(
    raw, path, allow
) -> None:
    headers, binding = sign_raw("DELETE", path, operation=_SCHEDULE, resource="r")

    response = await raw.delete(
        path, headers=headers, extensions=rejection_test(405, "operation_not_served")
    )

    assert response.status_code == 405
    assert response.headers["Allow"] == allow
    assert signed_by_the_service(response, binding)


async def test_a_route_whose_body_resource_is_missing_answers_a_signed_400(raw) -> None:
    body = json.dumps({}).encode()
    headers, binding = sign_raw(
        "POST", "/api/v1/fulfillment/schedule", operation=_SCHEDULE, resource="r", body=body
    )

    response = await raw.post("/api/v1/fulfillment/schedule", content=body, headers=headers)

    assert response.status_code == 400
    assert signed_by_the_service(response, binding)
