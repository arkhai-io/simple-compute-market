"""The wire models reproduce the API-credits service's OpenAPI components under its label."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from arkhai_api.labels import IssuanceLabel
from arkhai_api_contracts import models

BASELINE = Path(__file__).resolve().parents[1] / "fixtures" / "baseline"
COMPONENTS = json.loads((BASELINE / "openapi.json").read_text(encoding="utf-8"))["components"]["schemas"]
API_CREDITS = IssuanceLabel("api-credits", "api-credit-fulfillment.v1")
INFERENCE = IssuanceLabel("inference")


def _without_nulls(value):
    if isinstance(value, dict):
        return {k: _without_nulls(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_without_nulls(v) for v in value]
    return value


def _component(model, mode: str) -> dict:
    """The model's schema as the service's OpenAPI document renders it, null defaults omitted."""

    schema = model.model_json_schema(ref_template="#/components/schemas/{model}", mode=mode)
    schema.pop("$defs", None)
    return _without_nulls(schema)


@pytest.mark.parametrize(
    ("model", "mode"),
    [
        (models.issuance_request_model(API_CREDITS), "validation"),
        (models.KeyDisposition, "validation"),
        (models.ConsumeRequest, "validation"),
        (models.ConsumeBatchItem, "validation"),
        (models.ConsumeBatchRequest, "validation"),
        (models.VerifyRequest, "validation"),
        (models.AdjustRequest, "validation"),
        (models.issuance_response_model(API_CREDITS), "serialization"),
        (models.ConsumeBatchResponse, "serialization"),
        (models.KeyListResponse, "serialization"),
        (models.GrantListResponse, "serialization"),
        (models.UsageListResponse, "serialization"),
        (models.RouteDocument, "validation"),
        (models.RouteDefinitionsImportRequest, "validation"),
        (models.Route, "serialization"),
        (models.RouteListResponse, "serialization"),
        (models.RouteDefinitionsImportResponse, "serialization"),
    ],
    ids=lambda value: value if isinstance(value, str) else value.__name__,
)
def test_a_wire_model_is_the_recorded_openapi_component(model, mode):
    assert _component(model, mode) == COMPONENTS[model.__name__]


def test_the_response_is_bound_to_its_label_and_carries_the_secret():
    identity = "api-credit-fulfillment.v1:" + "a" * 64
    wire = {
        "schema": API_CREDITS.issuance_result_schema,
        "fulfillment_id": identity,
        "grant_id": identity,
        "negotiation_id": "neg-1",
        # A development value never used on any network.
        "owner": {"scheme": "eip191", "identifier": "0xabcdef0000000000000000000000000000000001"},
        "service": "weather-api",
        "resource_id": "weather-quota",
        "quantity": 3,
        "key_mode": "new",
        "key_id": "ak_1",
        "balance": 3,
        "request_digest": "sha256:" + "b" * 64,
        "committed_at_unix": 2_000_000_000,
        "secret": "ak_1.private",
    }
    response = models.issuance_response_model(API_CREDITS).model_validate(wire)
    assert response.model_dump(mode="json")["secret"] == "ak_1.private"
    assert "private" not in repr(response)
    assert "base_url" not in response.model_dump(mode="json")
    addressed = models.issuance_response_model(API_CREDITS).model_validate(
        {**wire, "schema": API_CREDITS.addressed_issuance_result_schema, "base_url": "https://api.provider.example"}
    )
    assert addressed.model_dump(mode="json")["base_url"] == "https://api.provider.example"
    with pytest.raises(ValidationError):
        models.issuance_response_model(INFERENCE).model_validate(wire)
    assert models.issuance_response_model(API_CREDITS) is models.issuance_response_model(API_CREDITS)


@pytest.mark.parametrize(
    ("model", "body"),
    [
        (models.ConsumeOutcome, {"ok": True, "balance": 1, "unexpected": 1}),
        (models.ConsumeOutcome, {"ok": True}),
        (models.VerifyResponse, {"valid": True, "status": "active", "balance": 1, "unexpected": 1}),
        (models.ConsumeRefusal, {"error": "insufficient_credits", "balance": 0, "unexpected": 1}),
    ],
    ids=["outcome with an unknown field", "outcome missing a field", "verify with an unknown field", "refusal with an unknown field"],
)
def test_a_gate_facing_response_refuses_a_body_it_does_not_declare(model, body):
    with pytest.raises(ValidationError):
        model.model_validate(body)


# Optional key scope and pinned terms


def test_unset_scope_and_terms_are_omitted_from_the_bodies():
    assert models.VerifyRequest(secret="s").model_dump(mode="json") == {"secret": "s"}
    assert models.ConsumeRequest(amount=1, idempotency_key="i").model_dump(mode="json") == {
        "amount": 1, "idempotency_key": "i",
    }
    assert models.ConsumeBatchItem(key_id="k", amount=1, idempotency_key="i").model_dump(mode="json") == {
        "key_id": "k", "amount": 1, "idempotency_key": "i",
    }
    assert models.VerifyResponse(valid=True, status="active", balance=3).model_dump(mode="json") == {
        "valid": True, "status": "active", "balance": 3,
    }


def test_set_scope_and_terms_are_carried():
    scoped = {"service": "svc", "resource_id": "quota"}
    assert models.VerifyRequest(secret="s", **scoped).model_dump(mode="json") == {"secret": "s", **scoped}
    assert models.ConsumeRequest(amount=1, idempotency_key="i", **scoped).model_dump(mode="json")["service"] == "svc"
    batch = models.ConsumeBatchRequest(
        items=[models.ConsumeBatchItem(key_id="k", amount=1, idempotency_key="i", **scoped)]
    )
    assert batch.model_dump(mode="json")["items"][0] == {"key_id": "k", "amount": 1, "idempotency_key": "i", **scoped}
    pinned = {"accepted_terms": {"rate_card": {}}, "terms_digest": "sha256:" + "a" * 64, "request_charge": 1}
    response = models.VerifyResponse.model_validate({"valid": True, "status": "active", "balance": 3, **pinned})
    assert response.model_dump(mode="json") == {"valid": True, "status": "active", "balance": 3, **pinned}


@pytest.mark.parametrize("charge", [0, 2**53])
def test_a_verified_charge_outside_the_ledger_domain_is_refused(charge):
    with pytest.raises(ValidationError):
        models.VerifyResponse.model_validate({"valid": True, "status": "active", "balance": 3, "request_charge": charge})


@pytest.mark.parametrize("model", [models.ConsumeRequest, models.ConsumeBatchItem])
@pytest.mark.parametrize("key", [None, "", "k" * 256])
def test_a_consumption_without_a_usable_idempotency_key_is_refused(model, key):
    body = {"key_id": "k", "amount": 1} if model is models.ConsumeBatchItem else {"amount": 1}
    if key is not None:
        body["idempotency_key"] = key
    with pytest.raises(ValidationError):
        model.model_validate(body)


def _route_document(**overrides):
    fields = {
        "pool_id": "default",
        "capacity": {"units": 5},
        "endpoint": {"base_url": "https://api.provider.example/v1"},
        "resource": {"kind": "example.v1", "service": "weather"},
    }
    return {**fields, **overrides}


def test_a_route_document_is_enabled_unless_it_says_otherwise_and_carries_its_block_as_given():
    document = models.RouteDocument.model_validate(_route_document())

    assert document.enabled is True
    assert document.resource == {"kind": "example.v1", "service": "weather"}
    assert models.RouteDocument.model_validate(_route_document(enabled=False)).enabled is False


@pytest.mark.parametrize(
    "base_url",
    [
        "http://models.provider.example",
        "https://models.provider.example:8443/v1",
        "https://models.provider.example/v1/",
        "http://127.0.0.1:8000",
        "http://[::1]:8000/v1",
        "https://api.provider.example/a%20b",
        "http://inference-gateway:8090/v1",
    ],
)
def test_an_absolute_http_or_https_address_is_admitted_and_kept_as_given(base_url):
    assert models.RouteEndpoint(base_url=base_url).base_url == base_url


@pytest.mark.parametrize(
    "base_url",
    [
        "",
        "models.provider.example/v1",
        "/v1",
        "ftp://models.provider.example",
        "https://",
        "https:///v1",
        "http://[::1",
        " https://api.provider.example",
        "https://api.provider.example ",
        "https://api.provider.example/a b",
        "https://api.provider.example/\nx",
        "https://api\t.provider.example",
        "https://api.provider.example/\x7f",
        "https://user:secret@api.provider.example",
        "https://user@api.provider.example",
        "https://api.provider.example/v1?key=1",
        "https://api.provider.example/v1?",
        "https://api.provider.example/v1#top",
        "https://api.provider.example:0",
        "https://api.provider.example:/v1",
        "https://api.provider.example:65536",
        "https://api.provider.example:port",
    ],
)
def test_an_address_the_rule_refuses(base_url):
    with pytest.raises(ValidationError):
        models.RouteEndpoint(base_url=base_url)


@pytest.mark.parametrize(
    "overrides",
    [
        {"capacity": {"units": -1}},
        {"capacity": {"units": "5"}},
        {"capacity": {"units": 5, "requests_per_minute": 60}},
        {"enabled": "true"},
        {"pool_id": ""},
        {"address": "https://api.provider.example"},
    ],
)
def test_a_malformed_route_document_is_refused(overrides):
    with pytest.raises(ValidationError):
        models.RouteDocument.model_validate(_route_document(**overrides))


@pytest.mark.parametrize(
    "route_id",
    ["weather", "svc_quota", "a b", " a ", "a?b#c", "100%", ".hidden", "...", "é", "a\u0085b", "a\u009f", "a" * 255],
)
def test_a_route_identity_a_release_could_have_declared_is_admitted(route_id):
    assert models.Route.model_validate(_route_document(route_id=route_id)).route_id == route_id


@pytest.mark.parametrize("route_id", ["", "a/b", "/", ".", "..", "a\nb", "a\x00", "a\x1f", "a\x7f", "a" * 256])
def test_a_route_identity_is_one_path_segment_of_at_most_255_characters(route_id):
    with pytest.raises(ValidationError):
        models.Route.model_validate(_route_document(route_id=route_id))
