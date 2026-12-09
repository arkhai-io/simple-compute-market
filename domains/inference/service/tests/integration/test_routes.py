"""The provider's routes at the inference service: an operator registers what a
model server serves, and the storefront and the gateway read it.

Application integration: the service composed with signed authentication and
driven through the family's typed client in each role; a mounted document
reaches a start through the configured path.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import httpx
import pytest
from arkhai_api.issuance import KeyDisposition, issuance_request
from arkhai_api_authority import RouteDefinitionsRejected
from arkhai_api_client import AuthorityClient, AuthorityError
from arkhai_api_contracts import refusals
from arkhai_api_contracts.models import Route, RouteDocument
from arkhai_inference.label import INFERENCE_LABEL
from market_identity import Ed25519Signer, Identity
from market_identity import canonical_json
from market_site_client.client import SiteCapacityAdminClient, SiteCapacityAdminClientError, SiteCapacityClient
from market_site_client.fixtures.resource_pools import validate_resource_pool_projection

from tests.integration.signed_service import (
    AUTHORITIES,
    GATEWAY_SIGNER,
    OPERATOR_SIGNER,
    STOREFRONT_SIGNER,
    load_signed_app,
    migrate_service_database,
    unload_service_modules,
)

BASE_URL = "http://inference-service"
ADDRESS = "https://models.provider.example/v1"


def block(served_model_name: str = "llama-3.1-8b", **overrides) -> dict:
    return {
        "kind": "inference.route.v1",
        "model_id": "meta-llama/llama-3.1-8b-instruct",
        "served_model_name": served_model_name,
        "artifact_ref": "hf://meta-llama/Llama-3.1-8B-Instruct",
        "api_style": "openai.v1",
        "context_length": 131072,
        "quantization": "fp8",
        "architecture": {"modality": "text->text"},
        "supported_parameters": ["max_tokens", "stream"],
        "provenance": "self-hosted",
        **overrides,
    }


def document(resource: dict | None = None, *, units: int = 1_000_000) -> RouteDocument:
    return RouteDocument(
        pool_id="default",
        capacity={"units": units},
        endpoint={"base_url": ADDRESS},
        resource=block() if resource is None else resource,
    )


def mounted(directory: Path, monkeypatch, *served_model_names: str) -> None:
    entries = "".join(
        f"  - route_id: {name}\n"
        f"    pool_id: default\n"
        f"    capacity: {{units: 100}}\n"
        f"    endpoint: {{base_url: \"{ADDRESS}\"}}\n"
        f"    resource:\n"
        + "".join(f"      {key}: {value!r}\n" for key, value in block(name).items() if key != "architecture")
        + "      architecture: {modality: text->text}\n"
        for name in served_model_names
    )
    path = directory / "routes.yaml"
    path.write_text("routes:\n" + entries, encoding="utf-8")
    monkeypatch.setenv("INFERENCE_ROUTE_DEFINITIONS_PATH", str(path))


def client(app, signer: Ed25519Signer, role: str) -> AuthorityClient:
    return AuthorityClient(
        BASE_URL,
        label=INFERENCE_LABEL,
        transport=httpx.ASGITransport(app=app),
        signer=signer,
        expected_authorities=AUTHORITIES,
        caller_role=role,
    )


@pytest.fixture
def app(tmp_path: Path, monkeypatch):
    try:
        yield load_signed_app(tmp_path, monkeypatch)
    finally:
        unload_service_modules()


async def test_the_operator_registers_a_route_and_the_storefront_and_the_gateway_read_it(app) -> None:
    registered = await client(app, OPERATOR_SIGNER, "admin").register_route("llama", document())

    expected = Route(route_id="llama", **document().model_dump())
    assert registered == expected
    assert await client(app, STOREFRONT_SIGNER, "seller").list_routes() == [expected]
    assert await client(app, GATEWAY_SIGNER, "service").list_routes() == [expected]
    (declared,) = await SiteCapacityAdminClient(
        BASE_URL, signer=STOREFRONT_SIGNER, expected_authorities=AUTHORITIES, transport=httpx.ASGITransport(app=app)
    ).list_resources()
    assert (declared["resource_id"], declared["resource_type"], declared["capacity"]) == (
        "llama", "inference", {"units": 1_000_000},
    )
    assert declared["attributes"] == {"api_resource": block()}


async def test_the_storefront_registers_no_route(app) -> None:
    with pytest.raises(AuthorityError) as refused:
        await client(app, STOREFRONT_SIGNER, "seller").register_route("llama", document())

    assert refused.value.status_code == 403
    assert await client(app, STOREFRONT_SIGNER, "seller").list_routes() == []


async def test_a_block_that_is_not_an_inference_resource_and_a_second_route_for_a_served_name_are_refused(
    app,
) -> None:
    admin = client(app, OPERATOR_SIGNER, "admin")
    await admin.register_route("llama", document())

    seen = {}
    for name, route_id, resource in (
        ("another domain's kind", "weather", {"kind": "api_credits.route.v1", "service": "weather"}),
        ("an address in the block", "llama-b", block("llama-b", base_url=ADDRESS)),
        ("a served name taken", "llama-2", block()),
    ):
        with pytest.raises(AuthorityError) as refused:
            await admin.register_route(route_id, document(resource))
        seen[name] = refused.value.reason

    assert seen == {
        "another domain's kind": refusals.ROUTE_RESOURCE_INVALID,
        "an address in the block": refusals.ROUTE_RESOURCE_INVALID,
        "a served name taken": refusals.ROUTE_SERVICE_TAKEN,
    }
    assert [route.route_id for route in await admin.list_routes()] == ["llama"]


async def test_two_builds_of_one_model_are_two_routes_with_two_served_names(app) -> None:
    admin = client(app, OPERATOR_SIGNER, "admin")
    await admin.register_route("llama-fp8", document(block("llama-3.1-8b-fp8")))
    await admin.register_route("llama-int4", document(block("llama-3.1-8b-int4", quantization="int4")))

    assert [(route.route_id, route.resource["model_id"]) for route in await admin.list_routes()] == [
        ("llama-fp8", "meta-llama/llama-3.1-8b-instruct"),
        ("llama-int4", "meta-llama/llama-3.1-8b-instruct"),
    ]


async def test_a_mounted_document_registers_its_routes_when_the_service_is_composed(tmp_path, monkeypatch) -> None:
    mounted(tmp_path, monkeypatch, "llama-a", "llama-b")
    try:
        app = load_signed_app(tmp_path, monkeypatch)

        assert [route.route_id for route in await client(app, GATEWAY_SIGNER, "service").list_routes()] == [
            "llama-a", "llama-b",
        ]
    finally:
        unload_service_modules()


async def test_a_mounted_document_with_a_refused_entry_stops_the_start(tmp_path, monkeypatch) -> None:
    mounted(tmp_path, monkeypatch, "llama-a", "llama-a")
    try:
        with pytest.raises(RouteDefinitionsRejected, match="duplicate_route_id"):
            load_signed_app(tmp_path, monkeypatch)
        main = importlib.import_module("inference_service.main")
        migrate_service_database(tmp_path / "inference.db")
        served = False
        with pytest.raises(RouteDefinitionsRejected):
            async with main.api.router.lifespan_context(main.api):
                served = True
        assert not served
    finally:
        unload_service_modules()


async def test_the_resource_pool_projection_carries_a_routes_served_facts_as_its_view(app) -> None:
    await client(app, OPERATOR_SIGNER, "admin").register_route("llama", document())

    projection = await SiteCapacityClient(
        BASE_URL, signer=STOREFRONT_SIGNER, expected_authorities=AUTHORITIES, transport=httpx.ASGITransport(app=app)
    ).resource_pool_projection()

    validate_resource_pool_projection(projection)
    ((row,),) = [pool["resources"] for pool in projection["resource_pools"]]
    assert row["publication_views"] == {"inference.route.v1": block()}
    assert (row["attributes"], row["enabled"]) == ({}, True)
    assert ADDRESS not in canonical_json(projection).decode()


def purchase(negotiation_id: str):
    return issuance_request(
        INFERENCE_LABEL,
        negotiation_id=negotiation_id,
        # A development principal never used on any network.
        owner=Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001"),
        service="llama-3.1-8b",
        resource_id="llama",
        quantity=5,
        key=KeyDisposition(mode="new"),
    )


async def test_a_caller_accepting_the_second_result_version_is_answered_the_routes_address(app) -> None:
    await client(app, OPERATOR_SIGNER, "admin").register_route("llama", document())
    storefront = AuthorityClient(
        BASE_URL, label=INFERENCE_LABEL, transport=httpx.ASGITransport(app=app), signer=STOREFRONT_SIGNER,
        expected_authorities=AUTHORITIES, result_versions=(1, 2),
    )

    issued = await storefront.submit_issuance(purchase("neg-addressed"))

    assert (issued.schema, issued.base_url, issued.balance) == (
        INFERENCE_LABEL.addressed_issuance_result_schema, ADDRESS, 5,
    )
    assert (await storefront.get_issuance(issued.fulfillment_id)).base_url == ADDRESS


async def test_a_caller_naming_no_result_version_is_answered_the_first_over_a_route(app) -> None:
    await client(app, OPERATOR_SIGNER, "admin").register_route("llama", document())
    storefront = client(app, STOREFRONT_SIGNER, "seller")
    request = purchase("neg-earlier")

    for answer in (await storefront.submit_issuance(request), await storefront.get_issuance(request.fulfillment_id)):
        assert answer.schema == INFERENCE_LABEL.issuance_result_schema
        assert "base_url" not in answer.model_fields_set


def capacity_admin(app, signer=OPERATOR_SIGNER, role: str = "admin") -> SiteCapacityAdminClient:
    return SiteCapacityAdminClient(
        BASE_URL, signer=signer, expected_authorities=AUTHORITIES, transport=httpx.ASGITransport(app=app),
        caller_role=role,
    )


async def test_a_seller_declares_no_capacity(app) -> None:
    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await capacity_admin(app, STOREFRONT_SIGNER, "seller").register_resource(
            "llama", total_units=1, resource_type="inference", pool_id="default"
        )

    assert getattr(refused.value, "status_code", None) == 403
    assert await capacity_admin(app).list_resources() == []
    await capacity_admin(app).register_resource("llama", total_units=1, resource_type="inference", pool_id="default")


async def test_the_sites_capacity_declaration_is_refused_for_a_route(app) -> None:
    await client(app, OPERATOR_SIGNER, "admin").register_route("llama", document())
    capacity = capacity_admin(app)

    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await capacity.register_resource("llama", total_units=1, resource_type="inference", pool_id="default")

    assert getattr(refused.value, "status_code", None) == 409
    assert await client(app, STOREFRONT_SIGNER, "seller").list_routes() == [
        Route(route_id="llama", **document().model_dump())
    ]


async def test_an_export_applied_by_the_operator_leaves_every_route_unchanged(app) -> None:
    admin = client(app, OPERATOR_SIGNER, "admin")
    await admin.register_route("llama", document())
    await admin.register_route(
        "other", document(block("other-instruct", max_completion_tokens=8192, artifact_digest="sha256:" + "0" * 64))
    )
    registered = await admin.list_routes()

    exported = await admin.export_route_definitions()
    applied = await admin.import_route_definitions(exported)

    assert applied.applied and applied.problems == []
    assert (applied.diff.created, applied.diff.updated, sorted(applied.diff.unchanged)) == ([], [], ["llama", "other"])
    assert await admin.list_routes() == registered


async def test_a_seller_and_the_gateway_export_no_routes(app) -> None:
    for signer, role in ((STOREFRONT_SIGNER, "seller"), (GATEWAY_SIGNER, "service")):
        with pytest.raises(AuthorityError) as refused:
            await client(app, signer, role).export_route_definitions()
        assert refused.value.status_code == 403
