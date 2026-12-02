import asyncio
import json

from market_identity import Ed25519Signer, TrustedIdentitySet

from storefront_client.client import StorefrontClient, SyncStorefrontClient
from storefront_double import SIGNED_HEADERS, AsyncStorefront, SyncStorefront, verify

_SIGNER = Ed25519Signer(bytes(range(32)))
_PUBLISHER = Ed25519Signer(bytes(range(1, 33)))
_RESPONSE = {
    "capacity_reservation_id": "reservation-1",
    "state": "released",
}


def test_capacity_release_sync_async_contract_is_byte_equivalent(held_time):
    async_transport = AsyncStorefront(_PUBLISHER, _RESPONSE)
    sync_transport = SyncStorefront(_PUBLISHER, _RESPONSE)
    kwargs = {
        "site_id": "site-1",
        "resource_id": "resource-1",
        "provider_lease_id": None,
        "released_at": "2026-08-11T00:00:00Z",
        "request_id": "callback-1",
    }

    async def _run():
        async with StorefrontClient(
            "http://test",
            signer=_SIGNER,
            caller_role="service",
            expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
            transport=async_transport,
        ) as client:
            await client.notify_capacity_released("reservation-1", **kwargs)

    asyncio.run(_run())
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="service",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=sync_transport,
    ) as client:
        client.notify_capacity_released("reservation-1", **kwargs)

    async_request = async_transport.requests[0]
    sync_request = sync_transport.requests[0]
    body = json.loads(async_request.content)
    assert body == {
        "capacity_reservation_id": "reservation-1",
        "site_id": "site-1",
        "released_at": "2026-08-11T00:00:00Z",
        "resource_id": "resource-1",
    }
    assert async_request.content == sync_request.content
    for name in SIGNED_HEADERS:
        assert async_request.headers.get(name) == sync_request.headers.get(name)
    verified = verify(async_request)
    assert verified.principal == _SIGNER.identity
    assert (verified.role, verified.operation, verified.resource, verified.request_id) == (
        "service", "fulfillment_capacity_released", "reservation-1", "callback-1",
    )


def test_a_resent_capacity_release_carries_its_recorded_origin(held_time):
    transport = SyncStorefront(_PUBLISHER, _RESPONSE)
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="service",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=transport,
    ) as client:
        client.notify_capacity_released(
            "reservation-1", site_id="site-1", request_id="callback-1", origin=400,
        )

    verified = verify(transport.requests[0])
    assert verified.origin == 400
    assert verified.record.timestamp == 1_000


def test_create_listing_settlement_config_sync_async_contract_is_byte_equivalent(
    held_time,
):
    created = {"status": "created", "listing_id": "listing-1"}
    async_transport = AsyncStorefront(_PUBLISHER, created)
    sync_transport = SyncStorefront(_PUBLISHER, created)
    settlement_config = {"mechanism_payload": {"opaque": ["shape"]}}
    kwargs = {
        "listing_resource": {"gpu_model": "H200", "gpu_count": 1},
        "capacity_source": {
            "site_id": "site-1",
            "resource_id": "resource-1",
            "gpu_count": 1,
        },
        "settlement_config": settlement_config,
        "request_id": "create-1",
    }

    async def _run():
        async with StorefrontClient(
            "http://test",
            signer=_SIGNER,
            caller_role="seller",
            expected_publishers=TrustedIdentitySet(
                identities=(_SIGNER.identity, _PUBLISHER.identity)
            ),
            transport=async_transport,
        ) as client:
            await client.create_listing(**kwargs)

    asyncio.run(_run())
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="seller",
        expected_publishers=TrustedIdentitySet(
            identities=(_SIGNER.identity, _PUBLISHER.identity)
        ),
        transport=sync_transport,
    ) as client:
        client.create_listing(**kwargs)

    async_request = async_transport.requests[0]
    sync_request = sync_transport.requests[0]
    body = json.loads(async_request.content)
    assert body == {
        "accepted_escrows": [],
        "capacity_source": {
            "gpu_count": 1,
            "resource_id": "resource-1",
            "site_id": "site-1",
        },
        "demands": [],
        "max_duration_seconds": None,
        "listing_resource": {"gpu_count": 1, "gpu_model": "H200"},
        "paused": False,
        "settlement_config": settlement_config,
        "settlement_options": [],
        "settlements": [],
    }
    assert async_request.content == sync_request.content
    for name in SIGNED_HEADERS:
        assert async_request.headers.get(name) == sync_request.headers.get(name)
    verified = verify(async_request)
    assert (verified.role, verified.operation, verified.resource) == ("seller", "create_listing", None)
    assert "Market-Resource" not in async_request.headers


def test_lease_end_report_sync_async_contract_sends_the_report_as_signed(held_time):
    """The lease-ended callback carries the site's signed report exactly as
    given, under the reservation it names, as the service's ``lease_ended``
    operation on that reservation."""
    answer = {"status": "no_deal"}
    async_transport = AsyncStorefront(_PUBLISHER, answer)
    sync_transport = SyncStorefront(_PUBLISHER, answer)
    report = {
        "payload": '{"event_id":"end-1","capacity_reservation_id":"reservation-1"}',
        "signer": {"scheme": "ed25519", "identifier": "site-key"},
        "proof": {"scheme": "ed25519", "value": "c2lnbmF0dXJl"},
    }

    async def _run():
        async with StorefrontClient(
            "http://test",
            signer=_SIGNER,
            caller_role="service",
            expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
            transport=async_transport,
        ) as client:
            return await client.report_lease_ended(
                "reservation-1", report, request_id="lease-end-1", origin=400,
            )

    assert asyncio.run(_run()) == answer
    with SyncStorefrontClient(
        "http://test",
        signer=_SIGNER,
        caller_role="service",
        expected_publishers=TrustedIdentitySet(identities=(_PUBLISHER.identity,)),
        transport=sync_transport,
    ) as client:
        assert client.report_lease_ended(
            "reservation-1", report, request_id="lease-end-1", origin=400,
        ) == answer

    async_request = async_transport.requests[0]
    sync_request = sync_transport.requests[0]
    assert async_request.method == "POST"
    assert async_request.url.path == "/api/v1/capacity/reservations/reservation-1/lease-ended"
    assert json.loads(async_request.content) == report
    assert async_request.content == sync_request.content
    for name in SIGNED_HEADERS:
        assert async_request.headers.get(name) == sync_request.headers.get(name)
    verified = verify(async_request)
    assert verified.principal == _SIGNER.identity
    assert verified.origin == 400
    assert (verified.role, verified.operation, verified.resource, verified.request_id) == (
        "service", "lease_ended", "reservation-1", "lease-end-1",
    )
