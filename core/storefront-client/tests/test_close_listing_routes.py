import asyncio

import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet

from storefront_client.client import StorefrontClient, SyncStorefrontClient
from storefront_double import SIGNED_HEADERS, AsyncStorefront, SyncStorefront, verify

_SIGNER = Ed25519Signer(bytes(range(32)))
_RESPONSE = {"status": "closed", "listing_id": "listing-abc"}


def test_async_close_listing_posts_empty_body_to_versioned_route():
    async def _run() -> None:
        transport = AsyncStorefront(_SIGNER, _RESPONSE)
        async with StorefrontClient(
            "http://test",
            signer=_SIGNER,
            caller_role="seller",
            expected_publishers=TrustedIdentitySet(
                identities=(_SIGNER.identity,)
            ),
            transport=transport,
        ) as client:
            resp = await client.close_listing("listing-abc", request_id="request-1")

        assert resp.status == "closed"
        assert resp.listing_id == "listing-abc"
        request = transport.requests[0]
        assert request.method == "POST"
        assert str(request.url) == "http://test/api/v1/listings/listing-abc/close"
        assert request.content == b""
        verified = verify(request)
        assert (verified.role, verified.operation, verified.resource, verified.request_id) == (
            "seller", "close_listing", "listing-abc", "request-1",
        )

    asyncio.run(_run())


def test_sync_close_listing_resigns_an_exact_retry_with_its_origin(held_time):
    transport = SyncStorefront(_SIGNER, _RESPONSE)
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="seller",
        expected_publishers=TrustedIdentitySet(
            identities=(_SIGNER.identity,)
        ),
        transport=transport,
    ) as client:
        resp = client.close_listing("listing-abc", request_id="request-1")
        held_time.set(1_001)
        client.close_listing("listing-abc", request_id="request-1")
        with pytest.raises(ValueError, match="changed request content"):
            client.close_listing("listing-other", request_id="request-1")

    assert resp.status == "closed"
    first, retry = transport.requests
    assert str(first.url) == "http://test/api/v1/listings/listing-abc/close"
    for name in set(SIGNED_HEADERS) - {"Signature-Input", "Signature"}:
        assert first.headers.get(name) == retry.headers.get(name)
    assert first.headers["Market-Request-Origin"] == retry.headers["Market-Request-Origin"] == "1000"
    assert verify(first).record.timestamp == 1_000
    assert verify(retry).record.timestamp == 1_001
    assert first.headers["Signature"] != retry.headers["Signature"]
