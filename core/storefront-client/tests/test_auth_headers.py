"""Behavioral coverage for the marketplace identity version 3 client contract."""

from __future__ import annotations

import inspect

import pytest
from market_identity import (
    Ed25519Signer,
    Eip191Signer,
    TrustedIdentitySet,
    VerificationCode,
    canonical_json,
    sign_market_response,
    verify_market_request,
)

from storefront_client import (
    StorefrontAuthenticationError,
    SyncStorefrontClient,
    build_authenticated_request,
    verify_authenticated_response,
)

_EIP_PRIVATE_KEY = (
    "0x5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a"
)
_PUBLISHER = Ed25519Signer(bytes(range(1, 33)))
_AUDIENCE = TrustedIdentitySet(identities=(_PUBLISHER.identity,))


def _signers():
    return [Ed25519Signer(bytes(range(32))), Eip191Signer(_EIP_PRIVATE_KEY)]


def _verified(request, *, body=None, query=None):
    return verify_market_request(
        method=request.method,
        headers=request.headers,
        body=(request.content or b"") if body is None else body,
        query=request.query if query is None else query,
    )


def _response_headers(*, signer, request, body: bytes, status=200, created=1_000):
    return sign_market_response(
        signer=signer, status=status, body=body, request=request.binding, created=created
    ).headers


def _negotiate(signer, **overrides):
    values = dict(
        signer=signer,
        role="buyer",
        method="post",
        operation="negotiate_new",
        resource="listing-1",
        audience=_AUDIENCE,
        body={"listing_id": "listing-1", "nested": {"amount": 7}},
        request_id="request-1",
        created=1_000,
    )
    return build_authenticated_request(**(values | overrides))


@pytest.mark.parametrize("signer", _signers())
def test_both_signer_schemes_use_one_body_bound_contract(signer):
    body = {"listing_id": "listing-1", "nested": {"amount": 7}}
    request = _negotiate(signer, body=body)

    assert request.content == canonical_json(body)
    result = _verified(request)
    assert result.code == VerificationCode.VERIFIED
    verified = result.request
    assert verified.principal == signer.identity
    assert (verified.role, verified.method, verified.operation, verified.resource) == (
        "buyer", "POST", "negotiate_new", "listing-1",
    )
    assert verified.request_id == "request-1"
    assert verified.origin == 1_000
    assert verified.addressed_to(_PUBLISHER.identity)
    assert request.record == verified.record


def test_an_operation_with_no_target_states_no_resource():
    request = _negotiate(_signers()[0], operation="create_listing", resource=None, role="seller")

    assert "Market-Resource" not in request.headers
    assert _verified(request).request.resource is None


def test_the_query_is_signed_as_sent():
    request = build_authenticated_request(
        signer=_signers()[0],
        role="admin",
        method="GET",
        operation="admin_list_negotiations",
        resource="listing-1",
        audience=_AUDIENCE,
        query={"limit": 50, "terminal_state": None, "stream": False, "buyer": "a b&c"},
        created=1_000,
    )

    assert request.query == "?limit=50&stream=false&buyer=a%20b%26c"
    assert _verified(request).verified
    assert _verified(request, query="?limit=51&stream=false&buyer=a%20b%26c").code == (
        VerificationCode.INVALID_PROOF
    )


def test_an_exact_retry_repeats_its_origin_under_a_fresh_signature():
    signer = _signers()[0]
    first = _negotiate(signer, created=1_000)
    retry = _negotiate(signer, created=1_200, origin=first.origin)

    assert retry.origin == 1_000
    assert retry.record.timestamp == 1_200
    assert retry.headers["Signature"] != first.headers["Signature"]
    assert _verified(retry).verified


def test_signed_request_body_mutation_fails_closed():
    request = _negotiate(_signers()[0], body={"amount": 7, "nested": {"region": "us"}})

    result = _verified(request, body=canonical_json({"amount": 8, "nested": {"region": "us"}}))
    assert result.code == VerificationCode.BODY_HASH_MISMATCH


@pytest.mark.parametrize(
    ("header", "value"),
    [
        ("Market-Role", "seller"),
        ("Market-Operation", "negotiate_continue"),
        ("Market-Resource", "listing-2"),
        ("Market-Request-ID", "request-2"),
        ("Market-Request-Origin", "999"),
    ],
)
def test_signed_request_context_mutations_fail_closed(header, value):
    request = _negotiate(_signers()[0])
    headers = dict(request.headers) | {header: value}

    result = verify_market_request(
        method=request.method, headers=headers, body=request.content, query=request.query
    )
    assert not result.verified


def test_response_verification_pins_publisher_and_body():
    request = _negotiate(Ed25519Signer(bytes(range(32))))
    response_body = b'{"action":"accept","amount":7}'
    headers = _response_headers(signer=_PUBLISHER, request=request, body=response_body)

    record = verify_authenticated_response(
        headers=headers,
        expected_publishers=TrustedIdentitySet(
            identities=(Ed25519Signer(bytes(range(2, 34))).identity, _PUBLISHER.identity)
        ),
        request=request,
        status=200,
        body=response_body,
        now=1_000,
        max_skew=0,
    )
    assert record.identity == _PUBLISHER.identity
    assert record.request_id == "request-1"
    with pytest.raises(StorefrontAuthenticationError):
        verify_authenticated_response(
            headers=headers,
            expected_publishers=_AUDIENCE,
            request=request,
            status=200,
            body=b'{"action":"reject","amount":7}',
            now=1_000,
            max_skew=0,
        )
    with pytest.raises(StorefrontAuthenticationError, match="wrong_principal"):
        verify_authenticated_response(
            headers=headers,
            expected_publishers=TrustedIdentitySet(identities=(Ed25519Signer(bytes(range(2, 34))).identity,)),
            request=request,
            status=200,
            body=response_body,
            now=1_000,
            max_skew=0,
        )


def test_a_response_bound_to_another_request_or_status_fails_closed():
    signer = Ed25519Signer(bytes(range(32)))
    request = _negotiate(signer)
    other = _negotiate(signer, request_id="another-request")
    body = b'{"action":"accept"}'

    for headers, status in (
        (_response_headers(signer=_PUBLISHER, request=other, body=body), 200),
        (_response_headers(signer=_PUBLISHER, request=request, body=body), 201),
    ):
        with pytest.raises(StorefrontAuthenticationError):
            verify_authenticated_response(
                headers=headers, expected_publishers=_AUDIENCE, request=request,
                status=status, body=body, now=1_000, max_skew=10,
            )


def test_a_stale_response_fails_closed():
    request = _negotiate(Ed25519Signer(bytes(range(32))))
    body = b"{}"
    headers = _response_headers(signer=_PUBLISHER, request=request, body=body, created=1_000)

    with pytest.raises(StorefrontAuthenticationError, match="timestamp_skew"):
        verify_authenticated_response(
            headers=headers, expected_publishers=_AUDIENCE, request=request,
            status=200, body=body, now=1_400, max_skew=300,
        )


def test_a_response_captured_hands_both_records_to_the_sink():
    request = _negotiate(Ed25519Signer(bytes(range(32))))
    body = b'{"action":"accept"}'
    headers = _response_headers(signer=_PUBLISHER, request=request, body=body)
    captured = []

    verify_authenticated_response(
        headers=headers, expected_publishers=_AUDIENCE, request=request,
        status=200, body=body, now=1_000, max_skew=0, capture=captured.append,
    )

    response, sent = captured
    assert response.envelope.request_id == "request-1" and response.body == body
    assert sent.envelope == request.record and sent.body == request.content
    assert response.headers == {} and sent.headers == {}


def test_generic_client_has_no_private_key_or_identity_tag_configuration():
    parameters = inspect.signature(SyncStorefrontClient).parameters
    assert "private_key" not in parameters
    assert "identity_scheme" not in parameters
    assert "identity_identifier" not in parameters
    assert "expected_publisher" not in parameters


def test_client_rejects_missing_or_mismatched_signer_configuration():
    signer = Ed25519Signer(bytes(range(32)))
    with pytest.raises(ValueError, match="caller_role"):
        SyncStorefrontClient("http://test", signer=signer)
    with pytest.raises(ValueError, match="expected_publishers"):
        SyncStorefrontClient(
            "http://test",
            signer=signer,
            caller_role="buyer",
        )
    with pytest.raises(ValueError, match="requires signer"):
        SyncStorefrontClient(
            "http://test",
            expected_publishers=TrustedIdentitySet(
                identities=(signer.identity,)
            ),
        )
    with pytest.raises(TypeError, match="TrustedIdentitySet"):
        SyncStorefrontClient(
            "http://test",
            signer=signer,
            caller_role="buyer",
            expected_publishers=signer.identity,
        )
    with pytest.raises(ValueError, match="requires a configured signer"):
        with SyncStorefrontClient("http://test") as client:
            client.close_listing("listing-1")
    with pytest.raises(ValueError, match="requires caller_role='seller'"):
        with SyncStorefrontClient(
            "http://test",
            signer=signer,
            caller_role="buyer",
            expected_publishers=TrustedIdentitySet(
                identities=(signer.identity,)
            ),
        ) as client:
            client.close_listing("listing-1")


def test_seller_signer_and_publisher_pin_must_match():
    with pytest.raises(ValueError, match="in expected_publishers"):
        SyncStorefrontClient(
            "http://test",
            signer=Ed25519Signer(bytes(range(32))),
            caller_role="seller",
            expected_publishers=TrustedIdentitySet(
                identities=(
                    Ed25519Signer(bytes(range(1, 33))).identity,
                )
            ),
        )


def test_an_unsigned_answer_names_its_status() -> None:
    """An error answer and an unsigned acknowledgement are the same shape."""

    request = build_authenticated_request(
        signer=Ed25519Signer(b"\x22" * 32),
        role="buyer",
        method="GET",
        operation="settle_status",
        resource="esc-1",
        audience=_AUDIENCE,
    )

    with pytest.raises(StorefrontAuthenticationError) as refused:
        verify_authenticated_response(
            headers={},
            expected_publishers=_AUDIENCE,
            request=request,
            status=404,
            body=b"",
        )

    message = str(refused.value)
    assert "HTTP 404" in message
    assert "without response authentication" in message
