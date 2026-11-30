"""A refused signed response's verified JSON reaches the caller as the error's body.

Unit: each client's verified paths — the generic ``authenticated_request``, a
typed GET and a typed POST — over an in-process transport that signs as the
publisher would, for the async and sync clients alike.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from market_identity import (
    EMPTY_BODY,
    Ed25519Signer,
    ResponseEnvelope,
    TrustedIdentitySet,
    canonical_body_hash,
    sign_response,
)

from storefront_client import StorefrontAuthenticationError, StorefrontClientError
from storefront_client.auth import (
    IDENTITY_IDENTIFIER_HEADER,
    IDENTITY_SCHEME_HEADER,
    REQUEST_ID_HEADER,
    ROLE_HEADER,
    SIGNATURE_HEADER,
    SIGNATURE_VERSION_HEADER,
    TIMESTAMP_HEADER,
)
from storefront_client.client import StorefrontClient, SyncStorefrontClient

_SIGNER = Ed25519Signer(bytes(range(32)))
_PUBLISHER = Ed25519Signer(bytes(range(1, 33)))
_STRANGER = Ed25519Signer(bytes(range(3, 35)))

# A market-neutral route the generic transport reaches.
_EXAMPLE_PATH = "/api/v1/example/thing"
_EXAMPLE_OPERATION = "example_read"
_EXAMPLE_RESOURCE = "thing"

# What the publisher signs each path's response under: its operation and resource.
_CONTEXTS = {
    _EXAMPLE_PATH: (_EXAMPLE_OPERATION, _EXAMPLE_RESOURCE),
    "/api/v1/listings/listing-1/negotiations/neg-1": (
        "admin_get_negotiation",
        "listing-1/negotiations/neg-1",
    ),
    "/api/v1/listings/listing-1/pause": ("admin_pause_listing", "listing-1"),
}

_GONE = {"detail": {"code": "example_gone", "gone_at": "2026-10-01T12:00:00Z"}}
_CONFLICT = {"detail": {"code": "example_conflict", "message": "already done otherwise"}}

Answer = Callable[[httpx.Request], httpx.Response]


def _signed(
    status: int, body: Any, *, signer: Ed25519Signer = _PUBLISHER, signed_body: Any = None
) -> Answer:
    """An answer of ``status`` and ``body`` signed by ``signer`` over ``signed_body``."""

    def answer(request: httpx.Request) -> httpx.Response:
        operation, resource = _CONTEXTS[request.url.path]
        authenticated = sign_response(
            signer=signer,
            envelope=ResponseEnvelope(
                role="seller",
                principal=signer.identity,
                method=request.method,
                operation=operation,
                resource=resource,
                request_id=request.headers[REQUEST_ID_HEADER],
                timestamp=int(request.headers[TIMESTAMP_HEADER]),
                status=status,
                body_hash=canonical_body_hash(body if signed_body is None else signed_body),
            ),
        )
        headers = {
            SIGNATURE_VERSION_HEADER: authenticated.protocol,
            IDENTITY_SCHEME_HEADER: authenticated.principal.scheme.value,
            IDENTITY_IDENTIFIER_HEADER: authenticated.principal.identifier,
            ROLE_HEADER: authenticated.role,
            REQUEST_ID_HEADER: authenticated.request_id,
            TIMESTAMP_HEADER: str(authenticated.timestamp),
            SIGNATURE_HEADER: authenticated.proof.value,
        }
        return httpx.Response(status, json=body, headers=headers, request=request)

    return answer


def _unsigned(status: int, body: Any) -> Answer:
    return lambda request: httpx.Response(status, json=body, request=request)


def _text(status: int, text: str) -> Answer:
    return lambda request: httpx.Response(status, text=text, request=request)


class _AsyncTransport(httpx.AsyncBaseTransport):
    def __init__(self, answer: Answer) -> None:
        self._answer = answer

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return self._answer(request)


class _SyncTransport(httpx.BaseTransport):
    def __init__(self, answer: Answer) -> None:
        self._answer = answer

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        return self._answer(request)


_PUBLISHERS = TrustedIdentitySet(identities=(_PUBLISHER.identity,))


def _call_example(client: Any) -> Any:
    return client.authenticated_request(
        "GET", _EXAMPLE_PATH, role="admin", operation=_EXAMPLE_OPERATION,
        resource=_EXAMPLE_RESOURCE, body=EMPTY_BODY,
    )


def _call_get(client: Any) -> Any:
    return client.get_negotiation("listing-1", "neg-1")


def _call_post(client: Any) -> Any:
    return client.pause_listing("listing-1")


_CALLS = {"authenticated_request": _call_example, "typed GET": _call_get, "typed POST": _call_post}


def _refusal(variant: str, call: Callable[[Any], Any], answer: Answer) -> StorefrontClientError:
    """The error the ``variant`` client raises for ``call`` answered by ``answer``."""

    if variant == "async":
        async def run() -> None:
            async with StorefrontClient(
                "http://test", signer=_SIGNER, caller_role="admin",
                expected_publishers=_PUBLISHERS, transport=_AsyncTransport(answer),
            ) as client:
                await call(client)

        with pytest.raises(StorefrontClientError) as raised:
            asyncio.run(run())
    else:
        with SyncStorefrontClient(
            "http://test", signer=_SIGNER, caller_role="admin",
            expected_publishers=_PUBLISHERS, transport=_SyncTransport(answer),
        ) as client, pytest.raises(StorefrontClientError) as raised:
            call(client)
    return raised.value


@pytest.mark.parametrize("variant", ["async", "sync"])
@pytest.mark.parametrize("path", sorted(_CALLS))
@pytest.mark.parametrize(("status", "body"), [(410, _GONE), (409, _CONFLICT)])
def test_a_signed_refusal_carries_its_parsed_body(held_time, variant, path, status, body) -> None:
    error = _refusal(variant, _CALLS[path], _signed(status, body))

    assert error.status_code == status
    assert error.body == body


@pytest.mark.parametrize("variant", ["async", "sync"])
@pytest.mark.parametrize("path", sorted(_CALLS))
def test_an_unsigned_refusal_carries_no_body(held_time, variant, path) -> None:
    error = _refusal(variant, _CALLS[path], _unsigned(410, _GONE))

    assert isinstance(error.__cause__, StorefrontAuthenticationError)
    assert error.body is None


@pytest.mark.parametrize("variant", ["async", "sync"])
@pytest.mark.parametrize("path", sorted(_CALLS))
def test_a_non_json_refusal_carries_no_body(held_time, variant, path) -> None:
    error = _refusal(variant, _CALLS[path], _text(502, "bad gateway"))

    assert "non-JSON" in str(error)
    assert error.body is None


@pytest.mark.parametrize("variant", ["async", "sync"])
@pytest.mark.parametrize("path", sorted(_CALLS))
@pytest.mark.parametrize(
    "answer",
    [
        _signed(410, _GONE, signer=_STRANGER),
        _signed(410, _GONE, signed_body={"detail": {"code": "something_else"}}),
    ],
    ids=["another publisher", "body not the one signed"],
)
def test_an_unverifiable_refusal_raises_before_its_body_is_read(
    held_time, variant, path, answer
) -> None:
    error = _refusal(variant, _CALLS[path], answer)

    # The verification error, not the status refusal, and no body to trust.
    assert isinstance(error.__cause__, StorefrontAuthenticationError)
    assert error.body is None


@pytest.mark.parametrize("variant", ["async", "sync"])
def test_a_refusal_of_an_unauthenticated_request_carries_no_body(held_time, variant) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, content=json.dumps({"status": "down"}), request=request)

    error = _refusal(variant, lambda client: client.get_health(), answer)

    assert error.status_code == 503
    assert error.body is None
