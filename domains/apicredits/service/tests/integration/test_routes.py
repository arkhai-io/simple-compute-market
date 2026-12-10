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
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from arkhai_api_authority import RouteDefinitionsRejected, create_db_engine, migrate_database
from arkhai_api_client import AuthorityError
from arkhai_api_client.client import ROUTE_DEFINITIONS_REFUSED
from arkhai_api_contracts import refusals
from arkhai_api_contracts.models import Route, RouteDocument
from market_identity import canonical_json
from market_site_client.client import SiteCapacityAdminClient, SiteCapacityAdminClientError
from market_site_client.fixtures.resource_pools import validate_resource_pool_projection

from apicredits_service.migrate import CHAIN

from .composition import (
    AUTHORITY,
    BASE_URL,
    GATED_SIGNER,
    OPERATOR_SIGNER,
    Service,
    ServiceTransport,
    STOREFRONT_SIGNER,
    capacity_client,
    configure,
    credit_request,
    forget_modules,
    seed_quota,
    send_signed,
    seller_client,
)

ADDRESS = "https://api.provider.example"


def document(service: str = "weather", *, units: int = 50, base_url: str = ADDRESS, kind: str = "api_credits.route.v1"):
    return RouteDocument(
        pool_id="default",
        capacity={"units": units},
        endpoint={"base_url": base_url},
        resource={"kind": kind, "service": service},
    )


def entry(route_id: str, service: str, *, units: int = 50, kind: str = "api_credits.route.v1") -> str:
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


async def test_an_export_applied_by_the_operator_leaves_every_route_unchanged(service: Service) -> None:
    admin = operator(service)
    await admin.register_route("weather", document(units=7))
    await admin.register_route("weather quota #1 (eu)? 100%", document("escaped"))
    imported = await admin.import_route_definitions("routes:\n" + entry("天気", "tenki") + entry("withdrawn", "retired"))
    assert imported.applied
    await admin.register_route("withdrawn", RouteDocument(**{**document("retired").model_dump(), "enabled": False}))
    await seed_quota(service.app, "no-route")
    registered = await admin.list_routes()

    exported = await admin.export_route_definitions()
    applied = await admin.import_route_definitions(exported)

    assert applied.applied and applied.problems == []
    assert (applied.diff.created, applied.diff.updated) == ([], [])
    assert sorted(applied.diff.unchanged) == sorted(route.route_id for route in registered)
    assert await admin.list_routes() == registered
    assert "no-route" not in exported
    assert [r["resource_id"] for r in await capacity_client(service.app).list_resources()].count("no-route") == 1


async def test_only_the_operator_exports_the_routes(service: Service) -> None:
    await operator(service).register_route("weather", document())

    for caller in (seller_client(service.app), seller_client(service.app, signer=GATED_SIGNER, role="service")):
        with pytest.raises(AuthorityError) as refused:
            await caller.export_route_definitions()
        assert refused.value.status_code == 403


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
        "kind": lambda: admin.register_route("model", document(kind="inference.route.v1")),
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
    text = "routes:\n" + entry("weather", "weather") + entry("model", "model", kind="inference.route.v1")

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
    assert [(problem.path, problem.code) for problem in rejected.value.problems] == [
        ("routes[0]", refusals.ROUTE_SERVICE_TAKEN), ("routes[1]", refusals.ROUTE_SERVICE_TAKEN),
    ]
    assert service.rows("SELECT COUNT(*) FROM route_endpoints") == [(0,)]
    assert service.rows("SELECT COUNT(*) FROM definition_document_imports") == [(0,)]


async def test_the_resource_pool_projection_carries_a_routes_served_facts_as_its_view(service: Service) -> None:
    await operator(service).register_route("weather", document())
    await seed_quota(service.app)

    projection = await capacity_client(service.app, admin=False).resource_pool_projection()

    validate_resource_pool_projection(projection)
    rows = {row["physical_resource_id"]: row for pool in projection["resource_pools"] for row in pool["resources"]}
    assert rows["weather"]["publication_views"] == {"api_credits.route.v1": {"kind": "api_credits.route.v1", "service": "weather"}}
    assert rows["weather"]["attributes"] == {}
    assert "publication_views" not in rows["svc-quota"]
    assert rows["svc-quota"]["attributes"] == {"service": "weather-api"}
    assert ADDRESS not in canonical_json(projection).decode()


V1 = "arkhai.api-credits.issuance-result.v1"
V2 = "arkhai.api-credits.issuance-result.v2"


async def test_a_caller_accepting_the_second_result_version_is_answered_the_routes_address(service: Service) -> None:
    admin = operator(service)
    await admin.register_route("svc-quota", document("weather-api", units=1000))
    seller = seller_client(service.app, result_versions=(1, 2))

    issued = await seller.submit_issuance(credit_request("neg-addressed", 5))
    await admin.register_route("svc-quota", document("weather-api", units=1000, base_url="https://moved.example"))
    repeated = await seller.submit_issuance(credit_request("neg-addressed", 5))

    assert (issued.schema, issued.base_url) == (V2, ADDRESS)
    assert (repeated.base_url, repeated.already_issued) == (ADDRESS, True)
    assert (await seller.get_issuance(issued.fulfillment_id)).base_url == ADDRESS
    assert (await seller.submit_issuance(credit_request("neg-later", 5))).base_url == "https://moved.example"


async def test_a_caller_naming_no_result_version_is_answered_the_first_over_a_route(service: Service) -> None:
    admin = operator(service)
    await admin.register_route("svc-quota", document("weather-api", units=1000))
    seller = seller_client(service.app)
    request = credit_request("neg-earlier", 5)
    assert (await admin.get_system_status())["last_unaddressed_issuance_at"] is None

    issued = await seller.submit_issuance(request)
    read = await seller.get_issuance(request.fulfillment_id)

    for answer in (issued, read):
        # The fields the answer set: the address is absent from it, not null.
        assert answer.schema == V1 and "base_url" not in answer.model_fields_set
    assert (issued.balance, read.balance) == (5, 5)
    assert service.rows("SELECT COUNT(*) FROM grant_addresses") == [(0,)]
    (granted_at,) = service.rows("SELECT granted_at FROM credit_grants")[0]
    reported = (await admin.get_system_status())["last_unaddressed_issuance_at"]
    stored = datetime.fromisoformat(str(granted_at))
    assert datetime.fromisoformat(reported) == stored.replace(tzinfo=stored.tzinfo or timezone.utc)
    assert reported.endswith("+00:00")


async def test_a_grant_answered_the_first_version_is_repeated_with_the_routes_address(service: Service) -> None:
    await operator(service).register_route("svc-quota", document("weather-api", units=1000))
    request = credit_request("neg-upgraded", 5)
    first = await seller_client(service.app).submit_issuance(request)

    repeated = await seller_client(service.app, result_versions=(1, 2)).submit_issuance(request)

    assert (repeated.schema, repeated.base_url, repeated.key_id) == (V2, ADDRESS, first.key_id)
    assert service.rows("SELECT base_url FROM grant_addresses") == [(ADDRESS,)]
    assert (await operator(service).get_system_status())["last_unaddressed_issuance_at"] is None


async def test_a_seller_declares_no_capacity(service: Service) -> None:
    seller = SiteCapacityAdminClient(
        BASE_URL, signer=STOREFRONT_SIGNER, expected_authorities=AUTHORITY,
        transport=httpx.ASGITransport(app=service.app),
    )

    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await seller.register_resource("svc-quota", total_units=10, resource_type="api.credits", pool_id="default")

    assert getattr(refused.value, "status_code", None) == 403
    assert await capacity_client(service.app).list_resources() == []
    await seed_quota(service.app)


async def test_the_sites_capacity_declaration_is_refused_for_a_route(service: Service) -> None:
    await operator(service).register_route("svc-quota", document("weather-api", units=1000))

    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await seed_quota(service.app)

    assert getattr(refused.value, "status_code", None) == 409
    assert [route.capacity.units for route in await seller_client(service.app).list_routes()] == [1000]
    await seed_quota(service.app, resource_id="plain-quota")


async def test_an_issuance_over_a_resource_awaiting_its_route_is_refused_to_a_caller_accepting_the_address(
    service: Service,
) -> None:
    await seed_quota(service.app)
    request = credit_request("neg-plain", 5)

    with pytest.raises(AuthorityError) as refused:
        await seller_client(service.app, result_versions=(1, 2)).submit_issuance(request)

    assert (refused.value.reason, refused.value.status_code) == (refusals.ROUTE_NOT_REGISTERED, 503)
    assert service.rows("SELECT COUNT(*) FROM credit_grants") == [(0,)]
    earlier = seller_client(service.app)
    for answer in (await earlier.submit_issuance(request), await earlier.get_issuance(request.fulfillment_id)):
        assert answer.schema == V1 and "base_url" not in answer.model_fields_set


async def test_an_issuance_naming_another_service_than_its_routes_is_refused(service: Service) -> None:
    await operator(service).register_route("svc-quota", document("weather-api", units=1000))

    with pytest.raises(AuthorityError) as refused:
        await seller_client(service.app, result_versions=(1, 2)).submit_issuance(
            credit_request("neg-other", 5, service="forecast-api")
        )

    assert (refused.value.reason, refused.value.status_code) == (refusals.ROUTE_SERVICE_MISMATCH, 409)


async def test_a_route_whose_identity_needs_escaping_is_registered_read_changed_and_withdrawn(
    service: Service,
) -> None:
    identity = "weather quota #1 (eu)? 100%"
    admin = operator(service)

    registered = await admin.register_route(identity, document())
    assert registered.route_id == identity
    assert [route.route_id for route in await seller_client(service.app).list_routes()] == [identity]

    changed = await admin.register_route(identity, document(units=7))
    withdrawn = await admin.register_route(identity, document(units=7).model_copy(update={"enabled": False}))

    assert (changed.capacity.units, withdrawn.enabled) == (7, False)
    assert [(route.route_id, route.capacity.units, route.enabled) for route in await admin.list_routes()] == [
        (identity, 7, False)
    ]
    assert service.rows("SELECT route_id FROM route_endpoints") == [(identity,)]


async def test_a_caller_naming_only_an_unsupported_result_version_is_refused(service: Service) -> None:
    await operator(service).register_route("svc-quota", document("weather-api", units=1000))
    request = credit_request("neg-unsupported", 5)
    newer = seller_client(service.app, result_versions=(3,))

    for call in (lambda: newer.submit_issuance(request), lambda: newer.get_issuance(request.fulfillment_id)):
        with pytest.raises(AuthorityError) as refused:
            await call()
        assert (refused.value.reason, refused.value.status_code) == (refusals.RESULT_VERSION_UNSUPPORTED, 422)
        assert "supported: 1, 2" in refused.value.detail and "upgrade the issuing service" in refused.value.detail
    assert service.rows("SELECT COUNT(*) FROM credit_grants") == [(0,)]
    assert (await seller_client(service.app, result_versions=(2, 3)).submit_issuance(request)).schema == V2
