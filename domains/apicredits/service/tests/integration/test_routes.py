"""The provider's routes at the credits service: who may register and read them,
what an import answers, and what a start does with a mounted document.

Application integration: the service composed under injected time and driven
through the family's typed client in the operator's, the storefront's and the
gated application's roles. A document reaches a start through the configured
path, and a restart is a second composition over the same database. A request
no typed client sends is raw, for a refusal alone.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest
from arkhai_api_authority import RouteDefinitionsRejected, create_db_engine, migrate_database
from arkhai_api_client import AuthorityError
from arkhai_api_client.client import ROUTE_DEFINITIONS_REFUSED
from arkhai_api_contracts import refusals
from arkhai_api_contracts.models import Route, RouteDocument
from market_identity import canonical_json
from market_site_client.fixtures.resource_pools import validate_resource_pool_projection

from apicredits_service.migrate import CHAIN

from .composition import (
    GATED_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    Service,
    ServiceTransport,
    capacity_client,
    configure,
    credit_request,
    forget_modules,
    seed_quota,
    send_signed,
    seller_client,
)

ADDRESS = "https://api.provider.example"


def document(service: str = "weather", *, units: int = 50, base_url: str = ADDRESS, kind: str = "apicredits.v1"):
    return RouteDocument(
        pool_id="default",
        capacity={"units": units},
        endpoint={"base_url": base_url},
        resource={"kind": kind, "service": service},
    )


def entry(route_id: str, service: str, *, units: int = 50, kind: str = "apicredits.v1") -> str:
    return (
        f"  - route_id: {route_id}\n"
        f"    pool_id: default\n"
        f"    capacity: {{units: {units}}}\n"
        f"    endpoint: {{base_url: \"{ADDRESS}\"}}\n"
        f"    resource: {{kind: {kind}, service: {service}}}\n"
    )


def operator(service: Service):
    return seller_client(service.app, transport=ServiceTransport(service), signer=OPERATOR_SIGNER, role="admin")


def mount(service: Service, text: str) -> Path:
    path = service.directory / "routes.yaml"
    path.write_text(text, encoding="utf-8")
    service.monkeypatch.setenv("APICREDITS_ROUTE_DEFINITIONS_PATH", str(path))
    return path


async def test_the_operator_registers_a_route_and_the_seller_and_the_service_read_it(service: Service) -> None:
    registered = await operator(service).register_route("weather", document())

    expected = Route(route_id="weather", **document().model_dump())
    assert registered == expected
    assert await seller_client(service.app).list_routes() == [expected]
    assert await seller_client(service.app, signer=GATED_SIGNER, role="service").list_routes() == [expected]
    (declared,) = await capacity_client(service.app).list_resources()
    assert (declared["resource_id"], declared["resource_type"], declared["capacity"]) == (
        "weather", "api_credits", {"units": 50},
    )
    assert ADDRESS not in canonical_json(declared).decode()


async def test_a_seller_registers_no_route_and_submits_no_document(service: Service) -> None:
    seller = seller_client(service.app)

    for call in (
        lambda: seller.register_route("weather", document()),
        lambda: seller.import_route_definitions("routes:\n" + entry("weather", "weather")),
        lambda: seller.import_route_definitions("routes:\n" + entry("weather", "weather"), validate_only=True),
    ):
        with pytest.raises(AuthorityError) as refused:
            await call()
        assert refused.value.status_code == 403
    assert await seller.list_routes() == []
    assert service.rows("SELECT COUNT(*) FROM route_endpoints") == [(0,)]


async def test_an_address_that_is_not_a_url_is_refused_and_nothing_is_written(service: Service) -> None:
    body = {**document().model_dump(mode="json"), "endpoint": {"base_url": "api.provider.example"}}

    # Raw: the typed client's own model refuses this address before sending.

    answer = await send_signed(
        service.app, method="PUT", path="/api/v1/routes/weather", operation="credits_route_put",
        resource="weather", signer=OPERATOR_SIGNER, role="admin", body=canonical_json(body),
    )

    assert answer.status == 422 and answer.signed
    assert service.rows("SELECT COUNT(*) FROM route_endpoints") == [(0,)]
    assert await capacity_client(service.app).list_resources() == []


async def test_a_registration_the_authority_refuses_names_its_reason(service: Service) -> None:
    admin = operator(service)
    await admin.register_route("weather", document())

    refusals_seen = {}
    for name, call in {
        "kind": lambda: admin.register_route("model", document(kind="inference.v1")),
        "taken": lambda: admin.register_route("weather-2", document()),
        "changed": lambda: admin.register_route("weather", document("forecast")),
    }.items():
        with pytest.raises(AuthorityError) as refused:
            await call()
        refusals_seen[name] = (refused.value.reason, refused.value.status_code)

    assert refusals_seen == {
        "kind": (refusals.ROUTE_RESOURCE_INVALID, 422),
        "taken": (refusals.ROUTE_SERVICE_TAKEN, 409),
        "changed": (refusals.ROUTE_SERVICE_CHANGED, 409),
    }
    assert [route.route_id for route in await admin.list_routes()] == ["weather"]


async def test_an_existing_quota_resource_is_adopted_as_a_route_with_its_grants_kept(service: Service) -> None:
    await seed_quota(service.app)
    seller = seller_client(service.app)
    issued = await seller.submit_issuance(credit_request("neg-adopt", 5))
    admin = operator(service)

    with pytest.raises(AuthorityError) as refused:
        await admin.register_route("svc-quota", document("wether-api", units=1000))
    assert refused.value.reason == refusals.ROUTE_SERVICE_UNRECORDED
    assert "'weather-api'" in refused.value.detail

    await admin.register_route("svc-quota", document("weather-api", units=1000))

    assert [route.route_id for route in await admin.list_routes()] == ["svc-quota"]
    assert (await seller.get_key(issued.key_id))["balance"] == 5
    (declared,) = await capacity_client(service.app).list_resources()
    assert declared["available_units"] == 995


async def test_a_validating_import_changes_nothing_and_an_applying_one_answers_what_it_did(
    service: Service,
) -> None:
    admin = operator(service)
    await admin.register_route("weather", document())
    text = "routes:\n" + entry("weather", "weather", units=7) + entry("forecast", "forecast")

    planned = await admin.import_route_definitions(text, validate_only=True)

    assert (planned.applied, planned.diff.created, planned.diff.updated) == (False, ["forecast"], ["weather"])
    assert await admin.list_routes() == [Route(route_id="weather", **document().model_dump())]

    applied = await admin.import_route_definitions(text)

    assert (applied.applied, applied.diff.created, applied.diff.updated) == (True, ["forecast"], ["weather"])
    assert [(route.route_id, route.capacity.units) for route in await admin.list_routes()] == [
        ("forecast", 50), ("weather", 7),
    ]
    again = await admin.import_route_definitions(text)
    assert (again.applied, again.diff.unchanged) == (True, ["weather", "forecast"])


async def test_an_import_with_a_refused_entry_applies_nothing(service: Service) -> None:
    admin = operator(service)
    text = "routes:\n" + entry("weather", "weather") + entry("model", "model", kind="inference.v1")

    with pytest.raises(AuthorityError) as refused:
        await admin.import_route_definitions(text)

    assert (refused.value.reason, refused.value.status_code) == (ROUTE_DEFINITIONS_REFUSED, 422)
    assert f"routes[1] ({refusals.ROUTE_RESOURCE_INVALID})" in refused.value.detail
    assert await admin.list_routes() == []
    planned = await admin.import_route_definitions(text, validate_only=True)
    assert [problem.code for problem in planned.problems] == [refusals.ROUTE_RESOURCE_INVALID]


async def test_an_exact_retry_of_a_registration_does_not_restore_it_over_a_later_one(service: Service) -> None:
    admin = operator(service)
    first = await admin.register_route("weather", document(units=50), request_id="put-1")
    await admin.register_route("weather", document(units=7), request_id="put-2")

    retried = await admin.register_route("weather", document(units=50), request_id="put-1")

    assert retried == first
    assert [route.capacity.units for route in await admin.list_routes()] == [7]


async def test_a_mounted_document_is_applied_at_the_start_and_an_unchanged_one_is_not_reapplied(
    service: Service,
) -> None:
    mount(service, "routes:\n" + entry("weather", "weather"))
    service.start()
    admin = operator(service)
    assert [route.capacity.units for route in await admin.list_routes()] == [50]
    await admin.register_route("weather", document(units=7))

    service.start()

    assert [route.capacity.units for route in await admin.list_routes()] == [7]


async def test_a_changed_document_replaces_a_route_changed_by_request_and_keeps_one_it_omits(
    service: Service,
) -> None:
    mount(service, "routes:\n" + entry("weather", "weather") + entry("forecast", "forecast"))
    service.start()
    admin = operator(service)
    await admin.register_route("weather", document(units=7))

    mount(service, "routes:\n" + entry("weather", "weather", units=9))
    service.start()

    assert [(route.route_id, route.capacity.units) for route in await admin.list_routes()] == [
        ("forecast", 50), ("weather", 9),
    ]


async def test_a_document_with_a_refused_entry_stops_the_start_before_the_service_serves(
    service: Service,
) -> None:
    mount(service, "routes:\n" + entry("weather", "weather") + entry("weather-2", "weather"))
    database = configure(service.directory, service.monkeypatch, with_identity=True)
    forget_modules()
    main = importlib.import_module("apicredits_service.main")
    engine = create_db_engine(f"sqlite:///{database}", is_sqlite=True)
    migrate_database(engine, CHAIN)
    engine.dispose()
    served = False

    with pytest.raises(RouteDefinitionsRejected) as rejected:
        async with main.lifespan(main.api):
            served = True

    assert not served
    assert [problem.code for problem in rejected.value.problems] == [refusals.ROUTE_SERVICE_TAKEN]
    assert service.rows("SELECT COUNT(*) FROM route_endpoints") == [(0,)]
    assert service.rows("SELECT COUNT(*) FROM definition_document_imports") == [(0,)]


async def test_the_resource_pool_projection_carries_a_routes_served_facts_as_its_view(service: Service) -> None:
    await operator(service).register_route("weather", document())
    await seed_quota(service.app)

    projection = await capacity_client(service.app, admin=False).resource_pool_projection()

    validate_resource_pool_projection(projection)
    rows = {row["physical_resource_id"]: row for pool in projection["resource_pools"] for row in pool["resources"]}
    assert rows["weather"]["publication_views"] == {"apicredits.v1": {"kind": "apicredits.v1", "service": "weather"}}
    assert rows["weather"]["attributes"] == {}
    assert "publication_views" not in rows["svc-quota"]
    assert rows["svc-quota"]["attributes"] == {"service": "weather-api"}
    assert ADDRESS not in canonical_json(projection).decode()


async def test_an_issuance_over_a_route_carries_its_address_and_a_repeat_the_one_recorded(service: Service) -> None:
    admin = operator(service)
    await admin.register_route("svc-quota", document("weather-api", units=1000))
    seller = seller_client(service.app)

    issued = await seller.submit_issuance(credit_request("neg-addressed", 5))
    await admin.register_route("svc-quota", document("weather-api", units=1000, base_url="https://moved.example"))
    repeated = await seller.submit_issuance(credit_request("neg-addressed", 5))

    assert (issued.base_url, repeated.base_url, repeated.already_issued) == (ADDRESS, ADDRESS, True)
    assert (await seller.get_issuance(issued.fulfillment_id)).base_url == ADDRESS
    assert (await seller.submit_issuance(credit_request("neg-later", 5))).base_url == "https://moved.example"


async def test_an_issuance_over_a_plain_quota_resource_is_answered_without_an_address(service: Service) -> None:
    await seed_quota(service.app)
    request = credit_request("neg-plain", 5)

    assert (await seller_client(service.app).submit_issuance(request)).base_url is None
    # Raw, to read the answer's own fields: the typed client fills an absent address with None.
    answer = await send_signed(
        service.app, method="GET", path=f"/api/v1/issuance/{request.fulfillment_id}",
        operation="credits_issuance_get", resource=request.fulfillment_id, signer=STOREFRONT_SIGNER, role="seller",
    )
    assert answer.status == 200 and "base_url" not in answer.response.json()
