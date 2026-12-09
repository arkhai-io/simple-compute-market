"""Request shaping: every call is bound from its route declaration and signed over it."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

import httpx
import pytest
from market_identity import (
    Ed25519Signer,
    Identity,
    TrustedIdentitySet,
    canonical_json,
    verify_market_request,
)

from arkhai_api.issuance import issuance_request, issuance_result_model
from arkhai_api_client import ADMIN_KEY_HEADER, AuthorityClient, AuthorityError, SyncAuthorityClient
from arkhai_api_client import client as module
from arkhai_api_contracts import operations
from arkhai_api_contracts.models import IssuanceLabel, KeyDisposition, RouteDocument
from arkhai_api_contracts.routes import ADMIN_ROLE, AUTHORITY_ROUTES, SELLER_ROLE, route

LABEL = IssuanceLabel("example")
# Deterministic development seed for this test only; never used on any network.
SELLER = Ed25519Signer(bytes(range(2, 34)))
AUTHORITY = Ed25519Signer(bytes(range(3, 35)))
AUTHORITIES = TrustedIdentitySet(identities=(AUTHORITY.identity,))
OWNER = Identity(scheme="eip191", identifier="0xabcdef0000000000000000000000000000000001")


def _request(quantity: int = 2):
    return issuance_request(
        LABEL,
        negotiation_id="e1",
        owner=OWNER,
        service="service-main",
        resource_id="q1",
        quantity=quantity,
        key=KeyDisposition(mode="new"),
        capacity_reservation_id="r1",
    )


ISSUANCE = _request()
CALLS = {
    operations.ISSUE: (module._issue(ISSUANCE, 30.0), ISSUANCE.fulfillment_id),
    operations.ISSUANCE_GET: (module._issuance_get("f-1", None, 10.0), "f-1"),
    operations.KEY_GET: (module._key_get("k1", 10.0), "k1"),
    operations.KEYS_LIST: (module._keys_list("active", None, 10.0), None),
    operations.KEY_GRANTS_LIST: (module._key_grants_list("k1", 10.0), "k1"),
    operations.KEY_USAGE_LIST: (module._key_usage_list("k1", 7, 50, 10.0), "k1"),
    operations.KEY_REVOKE: (module._key_revoke("k1", 10.0), "k1"),
    operations.KEY_ADJUST: (module._key_adjust("k1", -3, "rollback:s1", 10.0), "k1"),
    operations.ROUTES_LIST: (module._routes_list(10.0), None),
}


def test_every_seller_route_has_a_call_bound_from_its_declaration():
    # Verify admits the seller too, but spending and checking a key is the gate's call.
    seller_routes = {d["operation"] for d in AUTHORITY_ROUTES if SELLER_ROLE in d["roles"]}
    assert set(CALLS) == seller_routes - {operations.KEY_VERIFY}
    for operation, (call, resource) in CALLS.items():
        declaration = route(operation)
        assert call.method == declaration["method"]
        assert re.fullmatch(declaration["path"], call.path), (operation, call.path)
        assert call.resource == resource, operation


def test_the_issuance_resource_is_the_body_fulfillment_id_which_it_requires():
    assert module._call(operations.ISSUE, body={"fulfillment_id": "f"}, timeout=1.0).resource == "f"
    with pytest.raises(ValueError, match="names no fulfillment_id"):
        module._call(operations.ISSUE, body={"quantity": 1}, timeout=1.0)


def test_a_path_parameter_that_does_not_bind_the_declaration_is_refused():
    with pytest.raises(ValueError, match="do not bind"):
        module._key_get("k1/revoke", 10.0)


def test_query_parameters_are_carried_by_the_call():
    call, _ = CALLS[operations.KEY_USAGE_LIST]
    assert call.params == {"after_id": 7, "limit": 50}
    assert module._keys_list(None, None, 10.0).params is None


def _prepared(call, *, role: str = SELLER_ROLE, signed=None, request_id: str | None = None):
    return module._prepare(
        call,
        service_url="http://authority",
        admin_key="",
        signer=SELLER,
        expected_authorities=AUTHORITIES,
        caller_role=role,
        signed_requests=signed or module._SignedRequests(),
        request_id=request_id,
    )


def _stated(prepared, body: bytes):
    """The request the authority verifies from what is sent, or ``None``."""
    split = urlsplit(prepared.url)
    verified = verify_market_request(
        method=prepared.binding.method,
        headers=prepared.headers,
        body=body,
        query=f"?{split.query}" if split.query else "",
    )
    return verified.request if verified.verified else None


def test_a_signed_request_verifies_against_its_declaration():
    call = module._key_adjust("k1", -3, "rollback:s1", 10.0)
    prepared = _prepared(call)

    assert prepared.url == "http://authority/api/v1/keys/k1/adjust"
    assert prepared.content == canonical_json(call.body)
    assert prepared.json is None
    assert ADMIN_KEY_HEADER not in prepared.headers
    assert prepared.headers["Content-Type"] == "application/json"
    stated = _stated(prepared, prepared.content)
    assert stated is not None
    assert (stated.role, stated.operation, stated.resource) == (SELLER_ROLE, call.operation, "k1")
    assert stated.principal == SELLER.identity and stated.addressed_to(AUTHORITY.identity)


def test_a_bodyless_signed_request_signs_the_empty_body():
    call = module._key_get("k1", 10.0)
    prepared = _prepared(call)
    assert prepared.content is None and "Content-Type" not in prepared.headers
    assert _stated(prepared, b"") is not None
    assert _stated(prepared, b'{"not": "empty"}') is None


def test_a_signed_query_is_sent_as_it_is_signed():
    call = module._key_usage_list("k1", 7, 50, 10.0)
    prepared = _prepared(call)

    assert prepared.url == "http://authority/api/v1/keys/k1/usage?after_id=7&limit=50"
    assert prepared.params is None
    assert _stated(prepared, b"") is not None


def test_the_shared_secret_path_sends_the_admin_header_and_json_body():
    call = module._key_adjust("k1", -3, "rollback:s1", 10.0)
    keyed = module._prepare(
        call, service_url="http://authority/", admin_key="secret", signer=None, expected_authorities=None,
        caller_role=SELLER_ROLE, signed_requests=module._SignedRequests(), request_id=None,
    )
    assert keyed.headers == {ADMIN_KEY_HEADER: "secret"}
    assert keyed.json == call.body and keyed.content is None and keyed.binding is None
    unkeyed = module._prepare(
        call, service_url="http://authority", admin_key="", signer=None, expected_authorities=None,
        caller_role=SELLER_ROLE, signed_requests=module._SignedRequests(), request_id=None,
    )
    assert unkeyed.headers == {}


def test_the_operators_status_and_time_calls_bind_their_declarations_and_sign_as_admin():
    status = module._system_status(10.0)
    setting = module._set_time(1794821400, 10.0)
    assert (status.method, status.path, status.resource, status.body) == (
        "GET", "/api/v1/system/status", None, None
    )
    assert (setting.method, setting.path, setting.resource, setting.body) == (
        "POST", "/api/v1/system/time", None, {"now": 1794821400}
    )
    for call in (status, setting):
        assert route(call.operation)["roles"] == ()
        prepared = _prepared(call, role=ADMIN_ROLE)
        stated = _stated(prepared, prepared.content or b"")
        assert stated is not None
        assert (stated.role, stated.resource) == (ADMIN_ROLE, None)


def test_an_exact_retry_is_signed_with_its_first_origin():
    signed = module._SignedRequests()
    call = module._key_revoke("k1", 10.0)

    first = _stated(_prepared(call, signed=signed, request_id="revoke-1"), b"")
    retry = _stated(_prepared(call, signed=signed, request_id="revoke-1"), b"")

    assert first is not None and retry is not None
    assert (first.request_id, retry.request_id) == ("revoke-1", "revoke-1")
    assert first.origin == retry.origin


def test_a_request_id_reused_for_other_content_is_refused():
    signed = module._SignedRequests()
    _prepared(module._key_revoke("k1", 10.0), signed=signed, request_id="r-1")

    with pytest.raises(ValueError, match="changed request content"):
        _prepared(module._key_revoke("k2", 10.0), signed=signed, request_id="r-1")


def test_a_time_refusal_maps_its_code_to_the_reason():
    refusal = module._service_error(
        httpx.Response(409, json={"code": "time_moves_forward", "detail": "earlier"})
    )
    assert (refusal.reason, refusal.detail, refusal.status_code) == (
        "time_moves_forward", "earlier", 409
    )


def test_a_refusal_maps_to_the_authoritys_reason_and_detail():
    refusal = module._service_error(
        httpx.Response(409, json={"error": "quota_exhausted", "detail": "full"})
    )
    assert (refusal.reason, refusal.detail, refusal.status_code) == ("quota_exhausted", "full", 409)
    assert isinstance(refusal, AuthorityError)
    plain = module._service_error(httpx.Response(502, text="bad gateway"))
    assert (plain.reason, plain.detail) == ("http_502", "bad gateway")


@pytest.mark.parametrize("client_class", [AuthorityClient, SyncAuthorityClient])
def test_signing_requires_both_halves(client_class):
    trusted = TrustedIdentitySet(identities=(SELLER.identity,))
    with pytest.raises(ValueError, match="together"):
        client_class("http://authority", label=LABEL, signer=SELLER)
    with pytest.raises(ValueError, match="together"):
        client_class("http://authority", label=LABEL, expected_authorities=trusted)
    assert client_class("http://authority", label=LABEL).signing_enabled is False
    assert client_class(
        "http://authority", label=LABEL, signer=SELLER, expected_authorities=trusted
    ).signing_enabled is True


def _no_http(request: httpx.Request) -> httpx.Response:
    raise AssertionError("no HTTP call should be made")


async def test_another_labels_request_is_refused_before_anything_is_sent():
    foreign = issuance_request(
        IssuanceLabel("other"), negotiation_id="e1", owner=OWNER, service="service-main",
        resource_id="q1", quantity=1, key=KeyDisposition(mode="new"),
    )
    client = AuthorityClient("http://authority", label=LABEL, transport=httpx.MockTransport(_no_http))
    with pytest.raises(ValueError):
        await client.submit_issuance(foreign)
    sync = SyncAuthorityClient("http://authority", label=LABEL, transport=httpx.MockTransport(_no_http))
    with pytest.raises(ValueError):
        sync.submit_issuance(foreign)


async def test_rollback_with_nothing_to_roll_back_makes_no_call():
    expected = {"key_id": "", "rolled_back": False, "reason": "nothing_to_roll_back"}
    client = AuthorityClient("http://authority", label=LABEL, transport=httpx.MockTransport(_no_http))
    assert await client.rollback_issuance(settlement_ref="p1", issuance={}, key_mode="new") == expected
    sync = SyncAuthorityClient("http://authority", label=LABEL, transport=httpx.MockTransport(_no_http))
    assert sync.rollback_issuance(settlement_ref="p1", issuance={"key_id": "k"}, key_mode="new") == {
        **expected, "key_id": "k",
    }


_ROUTE = RouteDocument(
    pool_id="default",
    capacity={"units": 5},
    endpoint={"base_url": "https://api.provider.example"},
    resource={"kind": "example.v1", "service": "weather"},
)


def test_the_operators_route_calls_bind_their_declarations_and_sign_as_admin():
    put = module._route_put("weather", _ROUTE, 10.0)
    imported = module._route_definitions_import("routes: []", True, 30.0)
    exported = module._route_definitions_export(30.0)
    assert (put.method, put.path, put.resource, put.body) == (
        "PUT", "/api/v1/routes/weather", "weather", {"enabled": True, **_ROUTE.model_dump(mode="json")}
    )
    assert (imported.method, imported.path, imported.resource, imported.body) == (
        "POST", "/api/v1/routes/definitions/import", None, {"yaml_text": "routes: []", "validate_only": True}
    )
    assert (exported.method, exported.path, exported.resource, exported.body) == (
        "GET", "/api/v1/routes/definitions/export", None, None
    )
    for call in (put, imported, exported):
        assert route(call.operation)["roles"] == ()
        prepared = _prepared(call, role=ADMIN_ROLE)
        stated = _stated(prepared, prepared.content or b"")
        assert stated is not None
        assert (stated.role, stated.resource) == (ADMIN_ROLE, call.resource)


def test_a_refused_import_names_every_problem_and_a_validating_answer_is_read():
    answer = {
        "applied": False,
        "diff": {"created": ["new"], "updated": [], "unchanged": []},
        "problems": [{"path": "routes[1]", "code": "route_service_taken", "message": "why"}],
    }

    with pytest.raises(AuthorityError) as refused:
        module._imported(httpx.Response(422, json=answer))
    assert (refused.value.reason, refused.value.status_code) == (module.ROUTE_DEFINITIONS_REFUSED, 422)
    assert "routes[1] (route_service_taken): why" in refused.value.detail
    validated = module._imported(httpx.Response(200, json=answer))
    assert (validated.applied, validated.diff.created, validated.problems[0].code) == (
        False, ["new"], "route_service_taken"
    )


def _answer(**fields) -> dict:
    request = _request()
    return {
        "schema": LABEL.issuance_result_schema,
        "fulfillment_id": request.fulfillment_id,
        "grant_id": request.fulfillment_id,
        "negotiation_id": request.negotiation_id,
        "owner": request.owner.model_dump(mode="json"),
        "service": request.service,
        "resource_id": request.resource_id,
        "quantity": request.quantity,
        "key_mode": "new",
        "key_id": "k1",
        "balance": request.quantity,
        "request_digest": request.request_digest,
        "committed_at_unix": 2_000_000_000,
        **fields,
    }


def test_a_route_identity_is_escaped_in_the_path_and_signed_as_itself():
    call = module._route_put("weather quota?#100%", _ROUTE, 10.0)

    assert call.path == "/api/v1/routes/weather%20quota%3F%23100%25"
    assert call.resource == "weather quota?#100%"
    stated = _stated(_prepared(call, role=ADMIN_ROLE), canonical_json(call.body))
    assert stated is not None and stated.resource == "weather quota?#100%"
    with pytest.raises(ValueError):
        module._route_put("a/b", _ROUTE, 10.0)


@pytest.mark.parametrize("client_class", [AuthorityClient, SyncAuthorityClient])
def test_a_client_names_the_result_versions_it_was_given_and_none_otherwise(client_class):
    naming_none = client_class("http://authority", label=LABEL)
    accepting = client_class("http://authority", label=LABEL, result_versions=(2, 1))

    assert (naming_none._accepting(), naming_none._result_versions) == ({}, None)
    assert (accepting._accepting(), accepting._result_versions) == ({"result_versions": [1, 2]}, [1, 2])
    read = module._issuance_get("f-1", [1, 2], 10.0)
    assert read.params == {"result_versions": [1, 2]}
    assert _prepared(read).url == "http://authority/api/v1/issuance/f-1?result_versions=1&result_versions=2"
    assert _stated(_prepared(read), b"") is not None
    assert module._issuance_get("f-1", None, 10.0).params is None
    with pytest.raises(ValueError):
        client_class("http://authority", label=LABEL, result_versions=())


def test_an_issuance_result_carries_the_address_the_authority_returned():
    model = issuance_result_model(LABEL)

    addressed = _answer(schema=LABEL.addressed_issuance_result_schema, base_url="https://api.provider.example")
    issued = module._issued(model, httpx.Response(200, json=addressed))
    plain = module._issued(model, httpx.Response(200, json=_answer()))

    assert issued.base_url == "https://api.provider.example"
    assert plain.base_url is None and "base_url" not in plain.model_dump(mode="json")
    assert issued.model_dump(mode="json")["base_url"] == "https://api.provider.example"


@pytest.mark.parametrize(
    "route_id", ["wéather", "天気", "a\u0085b", " weather", "weather ", ".", "..", "a\tb", "a\x1fb", "a\x7f"]
)
def test_an_identity_a_signed_request_cannot_carry_is_refused_by_name(route_id):
    with pytest.raises(module.UnaddressableRouteIdentity) as refused:
        module._route_put(route_id, _ROUTE, 10.0)

    assert refused.value.route_id == route_id and repr(route_id) in str(refused.value)
