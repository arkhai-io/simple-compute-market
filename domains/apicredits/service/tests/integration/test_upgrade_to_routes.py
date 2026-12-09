"""A credits service database written without routes, started with a route document.

Application integration: the service composed under injected time over one
database file, its quota declared and its keys issued as a caller naming no
result version issues them, then composed again with a mounted route-definitions
document naming each quota resource, as an upgraded deployment starts. Every
read is through the family's typed client; the durable rows are read from the
database file.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from arkhai_api_authority import RouteDefinitionsRejected
from arkhai_api_contracts import refusals

from .composition import (
    OPERATOR_SIGNER,
    Service,
    ServiceTransport,
    credit_request,
    seed_quota,
    seller_client,
)

ADDRESS = "http://sample-app:8085"
V1 = "arkhai.api-credits.issuance-result.v1"
V2 = "arkhai.api-credits.issuance-result.v2"
# The rows an upgrade must keep as they were.
DURABLE = (
    "SELECT key_id, balance, status FROM api_keys ORDER BY key_id",
    "SELECT fulfillment_id, key_id, service, resource_id, quantity FROM credit_grants ORDER BY fulfillment_id",
)


def document(service: str) -> str:
    return (
        "routes:\n"
        "  - route_id: svc-quota\n"
        "    pool_id: default\n"
        "    capacity: {units: 1000}\n"
        "    enabled: true\n"
        f"    endpoint: {{base_url: \"{ADDRESS}\"}}\n"
        f"    resource: {{kind: api_credits.route.v1, service: {service}}}\n"
    )


def mount(service: Service, text: str) -> None:
    path: Path = service.directory / "routes.yaml"
    path.write_text(text, encoding="utf-8")
    service.monkeypatch.setenv("APICREDITS_ROUTE_DEFINITIONS_PATH", str(path))


def durable(service: Service) -> list[list[tuple]]:
    return [service.rows(query) for query in DURABLE]


async def _earlier_release_state(service: Service):
    """Quota declared and two purchases granted to a caller naming no result version."""
    await seed_quota(service.app)
    earlier = seller_client(service.app)
    first = await earlier.submit_issuance(credit_request("neg-earlier-1", 5))
    await earlier.submit_issuance(credit_request("neg-earlier-2", 3, existing_key=first.key_id))
    return first


async def test_an_existing_quota_resource_named_by_the_document_becomes_a_route_with_its_state_kept(
    service: Service,
) -> None:
    first = await _earlier_release_state(service)
    before = durable(service)

    mount(service, document("weather-api"))
    service.start()

    admin = seller_client(service.app, transport=ServiceTransport(service), signer=OPERATOR_SIGNER, role="admin")
    (route,) = await admin.list_routes()
    assert (route.route_id, route.endpoint.base_url, route.resource["service"]) == (
        "svc-quota", ADDRESS, "weather-api",
    )
    assert durable(service) == before
    assert (await admin.get_key(first.key_id))["balance"] == 8


async def test_a_document_naming_a_service_no_grant_records_stops_the_start_with_the_state_kept(
    service: Service,
) -> None:
    await _earlier_release_state(service)
    before = durable(service)

    mount(service, document("forecast-api"))
    with pytest.raises(RouteDefinitionsRejected) as rejected:
        service.start()

    assert [problem.code for problem in rejected.value.problems] == [refusals.ROUTE_SERVICE_UNRECORDED]
    assert "weather-api" in str(rejected.value)
    assert durable(service) == before
    assert service.rows("SELECT COUNT(*) FROM route_endpoints") == [(0,)]


async def test_after_the_upgrade_an_earlier_caller_is_answered_as_before_and_a_lost_answer_gets_its_address(
    service: Service,
) -> None:
    first = await _earlier_release_state(service)
    mount(service, document("weather-api"))
    service.start()
    transport = ServiceTransport(service)

    # A storefront of the earlier release names no result version.
    earlier = seller_client(service.app, transport=transport)
    issued = await earlier.submit_issuance(credit_request("neg-after", 2))
    assert issued.schema == V1 and "base_url" not in issued.model_fields_set

    # The upgraded storefront repeats a purchase whose first answer was lost.
    upgraded = seller_client(service.app, transport=transport, result_versions=(2,))
    repeated = await upgraded.submit_issuance(credit_request("neg-earlier-1", 5))
    assert (repeated.schema, repeated.base_url, repeated.key_id, repeated.already_issued) == (
        V2, ADDRESS, first.key_id, True,
    )
