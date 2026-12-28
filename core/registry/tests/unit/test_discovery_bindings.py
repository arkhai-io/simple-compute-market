"""The generated discovery bindings: the request each client operation hands its
transport, what the models keep, and what a server route hands its handler."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.contract_bindings.discovery_client import DiscoveryApi, OperationRefused, OperationRequest, VerifiedAnswer
from tests.contract_bindings.discovery_client import contract as client_contract
from tests.contract_bindings.discovery_client.models import Listing, ListingPage, Refusal, RegistryAccess
from tests.contract_bindings.discovery_server.apis.discovery_api import DECLARATIONS, create_router
from tests.contract_bindings.discovery_server import contract as server_contract

BUNDLE = Path(__file__).resolve().parents[4] / "sdk" / "contracts" / "discovery"
LISTING = {
    "listing_id": "one", "status": "open", "publisher_id": 2**70, "publisher_principals": None,
    "publication": None, "updates": {}, "created_at": "2026-01-01T00:00:00", "updated_at": "2026-01-01T00:00:00",
    "unnamed": {"amount": 2**70, "absent": None},
}


class _Transport:
    """Answers every request with one answer, taken as verified."""

    def __init__(self, status: int, document: Any) -> None:
        self.answer = VerifiedAnswer(status, {}, json.dumps(document).encode(), document)
        self.requests: list[OperationRequest] = []

    async def send(self, request: OperationRequest, read: Any) -> Any:
        self.requests.append(request)
        return read(self.answer)


@pytest.mark.parametrize("contract", [client_contract, server_contract])
def test_each_tree_records_the_contract_it_was_generated_from(contract: Any) -> None:
    manifest = json.loads((BUNDLE / "manifest.json").read_text("utf-8"))

    assert (contract.CONTRACT_VERSION, contract.CONTRACT_DIGEST) == (manifest["version"], manifest["digest"])


async def test_a_detail_binds_its_listing_and_encodes_it_as_one_segment() -> None:
    transport = _Transport(200, {"listing": LISTING})

    result = await DiscoveryApi(transport).get_listing("a/b?c")

    request = transport.requests[0]
    assert (request.method, request.path, request.query, request.body) == ("GET", "/listings/a%2Fb%3Fc", "", b"")
    assert request.operation_id == "get_listing_listings__listing_id__get"
    assert (request.declaration.signed_operation, request.resource) == ("listing.get", "a/b?c")
    assert result.model.to_wire() == {"listing": LISTING}


async def test_a_search_sends_what_it_is_given_and_each_filter_as_its_own_parameter() -> None:
    transport = _Transport(200, {"items": [], "count": 0, "total_after_filter": 0})

    await DiscoveryApi(transport).list_listings(limit=5, filter_spec_etag="", filters={"region": "a b/é"})

    assert transport.requests[0].query == "limit=5&filter_spec_etag=&region=a%20b%2F%C3%A9"
    assert transport.requests[0].resource is None


@pytest.mark.parametrize(("method", "path", "signed_operation", "access"), [
    ("get_filter_spec", "/filter-spec", "filter.get", "signed"),
    ("get_registry_descriptor", "/.well-known/arkhai/registry-descriptor.json", "registry.descriptor.read", "public"),
])
async def test_an_operation_without_parameters_sends_its_path_alone(
        method: str, path: str, signed_operation: str, access: str) -> None:
    transport = _Transport(500, {"detail": "Internal Server Error"})

    with pytest.raises(OperationRefused):
        await getattr(DiscoveryApi(transport), method)()

    request = transport.requests[0]
    assert (request.path, request.query, request.resource) == (path, "", None)
    assert (request.declaration.signed_operation, request.declaration.access) == (signed_operation, access)


async def test_a_filter_named_as_a_parameter_is_refused_unsent() -> None:
    transport = _Transport(200, {})

    with pytest.raises(ValueError, match="limit is a parameter of the operation"):
        await DiscoveryApi(transport).list_listings(filters={"limit": "1"})

    assert transport.requests == []


async def test_a_refusal_is_read_by_its_status() -> None:
    with pytest.raises(OperationRefused) as refused:
        await DiscoveryApi(_Transport(404, {"detail": "Listing not found"})).get_listing("one")

    assert isinstance(refused.value.refusal, Refusal)
    assert refused.value.refusal.to_wire() == {"detail": "Listing not found"}


def test_a_model_keeps_unnamed_fields_exact_integers_and_nulls() -> None:
    assert Listing.model_validate(LISTING).to_wire() == LISTING


@pytest.mark.parametrize("altered", [
    {**LISTING, "status": None}, {**LISTING, "publisher_id": "1"},
    {name: value for name, value in LISTING.items() if name != "publication"},
], ids=["null", "wrong-type", "absent"])
def test_a_model_refuses_what_the_contract_does_not_allow(altered: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        Listing.model_validate(altered)


def test_a_model_writes_the_contract_s_field_names_and_only_the_fields_it_read() -> None:
    gated = {"posture": "key-gated", "acquisitionPointer": "https://registry.example/keys"}

    assert RegistryAccess.model_validate(gated).acquisition_pointer == gated["acquisitionPointer"]
    assert RegistryAccess.model_validate(gated).to_wire() == gated
    assert RegistryAccess.model_validate({"posture": "public"}).to_wire() == {"posture": "public"}


@pytest.mark.parametrize(("model", "document"), [
    (RegistryAccess, {"posture": "closed"}),
    (RegistryAccess, {"posture": "key-gated", "acquisitionPointer": "x" * 2049}),
    (ListingPage, {"items": [], "count": -1, "total_after_filter": 0}),
], ids=["unlisted-value", "too-long", "below-its-minimum"])
def test_a_model_refuses_a_value_out_of_its_bounds(model: Any, document: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        model.model_validate(document)


def test_each_route_hands_its_handler_its_admission_and_parameters() -> None:
    received: list[Any] = []

    async def handler(request: Any, admitted: Any, **parameters: Any) -> dict[str, Any]:
        received.append((admitted, parameters))
        return {}

    app = FastAPI()
    app.include_router(create_router(
        lambda declaration: lambda: declaration.signed_operation,
        get_registry_descriptor=handler, get_filter_spec=handler, list_listings=handler, get_listing=handler,
    ))
    with TestClient(app) as client:
        client.get("/listings", params={"limit": "5", "region": "north", "strict.region": "true"})
        client.get("/listings/one")
        client.get("/filter-spec")
        client.get("/.well-known/arkhai/registry-descriptor.json")

    assert received == [
        ("listing.list", {
            "status": "open", "publisher_scheme": None, "publisher_identifier": None, "limit": 5, "offset": 0,
            "filter_spec_etag": None, "filters": {"region": "north", "strict.region": "true"},
        }),
        ("listing.get", {"listing_id": "one"}),
        ("filter.get", {}),
        ("registry.descriptor.read", {}),
    ]
    assert {(method, path) for method, path in DECLARATIONS} == {
        (method.upper(), path) for path, item in app.openapi()["paths"].items() for method in item}
