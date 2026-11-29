import asyncio
import json

import httpx
import pytest
from market_identity import (
    EMPTY_BODY,
    Ed25519Signer,
    RotationIntent,
    TrustedIdentitySet,
    sign_rotation,
)

from storefront_client.client import StorefrontClient, StorefrontClientError, SyncStorefrontClient
from storefront_client.models import NegotiationSummary
from storefront_double import SIGNED_HEADERS as _SIGNED_HEADERS, signed_response, verify

_SIGNER = Ed25519Signer(bytes(range(32)))
_PUBLISHER = Ed25519Signer(bytes(range(1, 33)))
_REPLACEMENT = Ed25519Signer(bytes(range(2, 34)))

def _request_body(request: httpx.Request):
    return json.loads(request.content) if request.content else EMPTY_BODY


# A market-neutral route for the generic transport: the storefront would bind this
# operation and resource; the client signs exactly what it is given.
_EXAMPLE_PATH = "/api/v1/admin/example"
_EXAMPLE_OPERATION = "admin_example"
_EXAMPLE_RESOURCE = "example-a"


def _response_body(request: httpx.Request) -> dict:
    if request.url.path == _EXAMPLE_PATH:
        return {"method": request.method, "params": dict(request.url.params)}
    if "/identity/" not in request.url.path:
        return {}
    body = _request_body(request)
    if request.url.path.endswith("/rotations"):
        authority = body["intent"]["authority"]
        subject = body["intent"]["subject"]
    elif request.url.path.endswith("/retirements"):
        authority = body["authority"]
        subject = body["subject"]
    else:
        authority = request.url.params["authority"]
        subject = request.url.params["subject"]
    return {
        "authority": authority,
        "subject": subject,
        "role": "admin",
        "primary": _REPLACEMENT.identity.model_dump(mode="json"),
        "observed_at": 1_000,
        "bindings": [
            {
                "principal": _REPLACEMENT.identity.model_dump(mode="json"),
                "status": "primary",
                "overlap_until": None,
                "active": True,
            }
        ],
    }


def _signed_response(request: httpx.Request) -> httpx.Response:
    verify(request)
    return signed_response(request, _PUBLISHER, body=_response_body(request))


class _AsyncTransport(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return _signed_response(request)


class _SyncTransport(httpx.BaseTransport):
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return _signed_response(request)


def test_admin_list_negotiations_names_its_listing_and_signs_its_filters_as_the_query(held_time):
    transport = _SyncTransport()
    buyer = Ed25519Signer(bytes(range(2, 34))).identity
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(
            identities=(_PUBLISHER.identity,)
        ),
        transport=transport,
    ) as client:
        client.list_negotiations(
            "listing-1",
            terminal_state="accepted",
            buyer_principal=buyer,
            request_id="admin-list-1",
        )

    request = transport.requests[0]
    verified = verify(request)
    assert (verified.operation, verified.resource, verified.role) == (
        "admin_list_negotiations", "listing-1", "admin",
    )
    assert verified.principal == _SIGNER.identity
    # The filters travel as the query, which the signature covers, in the order
    # the client sends them.
    assert verified.record.query == (
        "?limit=50&offset=0&terminal_state=accepted"
        f"&buyer_scheme={buyer.scheme.value}&buyer_identifier={buyer.identifier}"
    )
    assert "buyer_address" not in request.url.params


def test_negotiation_summary_exposes_scheme_tagged_buyer_principal():
    buyer = Ed25519Signer(bytes(range(2, 34))).identity
    seller = Ed25519Signer(bytes(range(3, 35))).identity
    summary = NegotiationSummary.from_dict(
        {
            "negotiation_id": "neg-1",
            "buyer_principal": buyer.model_dump(mode="json"),
            "seller_principal": seller.model_dump(mode="json"),
        }
    )
    assert summary.buyer_principal == buyer
    assert summary.seller_principal == seller
    assert "buyer_principal" not in summary.extra
    assert "seller_principal" not in summary.extra


def test_identity_rotation_sync_async_contract_is_byte_equivalent(held_time):
    authority = "storefront.administrator"
    subject = "tenant/admin"
    rotation = sign_rotation(
        current_signer=_SIGNER,
        replacement_signer=_REPLACEMENT,
        intent=RotationIntent(
            current=_SIGNER.identity,
            replacement=_REPLACEMENT.identity,
            subject=subject,
            authority=authority,
            nonce="rotation-1",
            overlap_seconds=300,
            expires_at=2_000,
        ),
    )
    publishers = TrustedIdentitySet(
        identities=(_PUBLISHER.identity,)
    )
    async_transport = _AsyncTransport()
    sync_transport = _SyncTransport()

    async def run() -> None:
        async with StorefrontClient(
            "http://test",
            signer=_SIGNER,
            caller_role="admin",
            expected_publishers=publishers,
            transport=async_transport,
        ) as client:
            started = await client.admin_initiate_identity_rotation(
                authority=authority,
                subject=subject,
                current_signer=_SIGNER,
                replacement_signer=_REPLACEMENT,
                nonce="rotation-1",
                overlap_seconds=300,
                expires_at=2_000,
                request_id="rotate-1",
            )
            assert started.primary == _REPLACEMENT.identity
        async with StorefrontClient(
            "http://test",
            signer=_REPLACEMENT,
            caller_role="admin",
            expected_publishers=publishers,
            transport=async_transport,
        ) as client:
            await client.admin_complete_identity_rotation(
                rotation=rotation,
                request_id="retire-1",
            )
            status = await client.admin_get_identity_status(
                authority=authority,
                subject=subject,
                request_id="status-1",
            )
            assert status.observed_at == 1_000
            assert status.bindings[0].active is True

    asyncio.run(run())
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="admin",
        expected_publishers=publishers,
        transport=sync_transport,
    ) as client:
        client.admin_initiate_identity_rotation(
            authority=authority,
            subject=subject,
            current_signer=_SIGNER,
            replacement_signer=_REPLACEMENT,
            nonce="rotation-1",
            overlap_seconds=300,
            expires_at=2_000,
            request_id="rotate-1",
        )
    with SyncStorefrontClient(
        "http://test",
        signer=_REPLACEMENT,
        caller_role="admin",
        expected_publishers=publishers,
        transport=sync_transport,
    ) as client:
        client.admin_complete_identity_rotation(
            rotation=rotation,
            request_id="retire-1",
        )
        client.admin_get_identity_status(
            authority=authority,
            subject=subject,
            request_id="status-1",
        )

    assert len(async_transport.requests) == len(sync_transport.requests) == 3
    expected = (
        ("POST", "admin_rotate_identity", "storefront.administrator/tenant%2Fadmin", _SIGNER.identity, "?"),
        ("POST", "admin_retire_identity", "storefront.administrator/tenant%2Fadmin", _REPLACEMENT.identity, "?"),
        (
            "GET",
            "admin_identity_status",
            None,
            _REPLACEMENT.identity,
            "?authority=storefront.administrator&subject=tenant%2Fadmin",
        ),
    )
    for async_request, sync_request, contract in zip(
        async_transport.requests,
        sync_transport.requests,
        expected,
        strict=True,
    ):
        method, operation, resource, principal, query = contract
        assert async_request.content == sync_request.content
        for name in _SIGNED_HEADERS:
            assert async_request.headers.get(name) == sync_request.headers.get(name)
        verified = verify(async_request)
        assert (verified.method, verified.operation, verified.resource, verified.role) == (
            method, operation, resource, "admin",
        )
        assert verified.principal == principal
        assert verified.record.query == query

    assert _request_body(async_transport.requests[0]) == rotation.model_dump(
        mode="json"
    )


def test_administrator_rotation_rejects_wrong_outer_signer():
    rotation = sign_rotation(
        current_signer=_SIGNER,
        replacement_signer=_REPLACEMENT,
        intent=RotationIntent(
            current=_SIGNER.identity,
            replacement=_REPLACEMENT.identity,
            subject="admin-1",
            authority="storefront.administrator",
            nonce="rotation-1",
            overlap_seconds=300,
            expires_at=2_000,
        ),
    )
    publishers = TrustedIdentitySet(
        identities=(_PUBLISHER.identity,)
    )
    transport = _SyncTransport()
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="admin",
        expected_publishers=publishers,
        transport=transport,
    ) as client:
        with pytest.raises(ValueError, match="completion"):
            client.admin_complete_identity_rotation(rotation=rotation)
    with SyncStorefrontClient(
        "http://test",
        signer=_REPLACEMENT,
        caller_role="admin",
        expected_publishers=publishers,
        transport=transport,
    ) as client:
        with pytest.raises(ValueError, match="initiation"):
            client.admin_initiate_identity_rotation(
                authority="storefront.administrator",
                subject="admin-1",
                current_signer=_SIGNER,
                replacement_signer=_REPLACEMENT,
                nonce="rotation-1",
                overlap_seconds=300,
                expires_at=2_000,
            )
    assert transport.requests == []


def _admin_clients(async_transport, sync_transport):
    publishers = TrustedIdentitySet(identities=(_PUBLISHER.identity,))
    return (
        StorefrontClient(
            "http://test", signer=_SIGNER, caller_role="admin",
            expected_publishers=publishers, transport=async_transport,
        ),
        SyncStorefrontClient(
            "http://test", signer=_SIGNER, caller_role="admin",
            expected_publishers=publishers, transport=sync_transport,
        ),
    )


def _example(client, method, **kwargs):
    return client.authenticated_request(
        method,
        _EXAMPLE_PATH,
        role="admin",
        operation=_EXAMPLE_OPERATION,
        resource=_EXAMPLE_RESOURCE,
        **kwargs,
    )


def test_authenticated_requests_are_byte_equivalent_across_variants(held_time):
    async_transport, sync_transport = _AsyncTransport(), _SyncTransport()
    async_client, sync_client = _admin_clients(async_transport, sync_transport)
    body = {"site_id": "a/b", "value": 1}

    async def run() -> None:
        async with async_client as client:
            await _example(client, "PUT", body=body, request_id="put-1")
            await _example(client, "DELETE", params={"id": "a&b"}, request_id="del-1")

    asyncio.run(run())
    with sync_client as client:
        _example(client, "PUT", body=body, request_id="put-1")
        _example(client, "DELETE", params={"id": "a&b"}, request_id="del-1")

    for async_request, sync_request in zip(
        async_transport.requests, sync_transport.requests, strict=True
    ):
        assert async_request.method == sync_request.method
        assert async_request.url == sync_request.url
        assert async_request.content == sync_request.content
        for name in _SIGNED_HEADERS:
            assert async_request.headers.get(name) == sync_request.headers.get(name)


@pytest.mark.parametrize(
    ("method", "kwargs", "body"),
    [
        ("PUT", {"body": {"value": 1}}, {"value": 1}),
        ("DELETE", {"params": {"id": "x"}}, EMPTY_BODY),
        ("GET", {"params": {"id": "x"}}, EMPTY_BODY),
    ],
)
def test_an_authenticated_request_signs_exactly_what_it_is_given(
    held_time, method, kwargs, body
):
    transport = _SyncTransport()
    _, client = _admin_clients(_AsyncTransport(), transport)

    with client:
        answer = _example(client, method, **kwargs)

    (request,) = transport.requests
    verified = verify(request)
    assert (verified.method, verified.operation, verified.resource, verified.role) == (
        method, _EXAMPLE_OPERATION, _EXAMPLE_RESOURCE, "admin",
    )
    assert verified.principal == _SIGNER.identity
    assert _request_body(request) == body
    assert answer["method"] == method


def test_an_unverifiable_answer_to_an_authenticated_request_raises(held_time):
    from storefront_client import StorefrontClientError
    # The client expects a publisher the transport does not sign as.
    client = SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(_REPLACEMENT.identity,)),
        transport=_SyncTransport(),
    )

    with client, pytest.raises(StorefrontClientError):
        _example(client, "PUT", body={"value": 1})


class _UnsignedTransport(httpx.BaseTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"code": "admission_unavailable"}, request=request)


def test_an_unsigned_answer_raises_with_its_status(held_time):
    client = SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=_UnsignedTransport(),
    )

    with client, pytest.raises(StorefrontClientError, match="without response authentication") as raised:
        _example(client, "GET")
    assert raised.value.status_code == 503


def test_a_verified_answer_captures_both_records_without_headers(held_time):
    captured = []
    client = SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=_SyncTransport(), capture=captured.append,
    )

    with client:
        _example(client, "PUT", body={"value": 1}, request_id="put-1")

    response, request = captured
    assert response.envelope.protocol == "arkhai.market-response-signature.v3"
    assert request.envelope.protocol == "arkhai.market-request-signature.v3"
    assert request.envelope.request_id == response.envelope.request_id == "put-1"
    assert request.body == b'{"value":1}'
    assert response.headers == {} and request.headers == {}


def test_a_remembered_request_id_refuses_a_changed_origin(held_time):
    client = SyncStorefrontClient(
        "http://test", signer=_SIGNER, caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=_SyncTransport(),
    )

    with client:
        _example(client, "PUT", body={"value": 1}, request_id="put-1")
        with pytest.raises(ValueError, match="changed origin"):
            _example(client, "PUT", body={"value": 1}, request_id="put-1", origin=1)
