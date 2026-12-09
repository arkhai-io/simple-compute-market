"""The storefront's listings are derived from the credits service's routes and its offers.

Application integration: the real app and lifespan compose the storefront from
configuration, as ``test_alkahest_release_conditions`` does, and every request
goes through the canonical storefront client. The credits service is the
double the container's ``QUOTA_CAPACITY`` resolves, registering routes that
carry the API-credit route view; each derivation pass is the administrator's
step of ``listing-derivation``. Every key and address here is a deterministic
development value, never used on a public network.
"""

from __future__ import annotations

import pytest
from storefront_client.client import StorefrontClientError

import apicredits_storefront.container as container
from apicredits_storefront.startup_refusal import StorefrontStartupError
from tests.integration.credit_negotiation import SERVICE
from tests.integration.test_alkahest_release_conditions import (
    ESCROW,
    _replaced,
    _settlement,
    _started,
    derive,
    open_listings,
    storefront,  # noqa: F401 - a fixture this module's tests take
)

_SECOND = "Bravo Search"
_SECOND_OPENAPI = "https://api.bravo.example/openapi.json"


def _offer(service: str) -> dict:
    return {"service": service, "accepted_escrows": [dict(ESCROW)]}


async def test_two_routes_and_two_offers_publish_two_listings_stating_no_address(
    storefront, credits_authority
):
    """Each listing carries its route's service and interface description;
    neither states an address, which the credential carries at issuance."""
    credits_authority.route("svc-bravo", _SECOND, openapi_url=_SECOND_OPENAPI)
    with _replaced(offers=[_offer(SERVICE), _offer(_SECOND)]):
        async with _started(_settlement()) as (_seller, public, admin):
            await derive(admin)
            listings = [
                await public.get_listing(listing.listing_id)
                for listing in await open_listings(public)
            ]

    by_resource = {listing.listing_resource["resource_id"]: listing for listing in listings}
    assert sorted(by_resource) == ["svc-bravo", "svc-quota"]
    assert {
        resource_id: (
            listing.listing_resource["service_name"],
            listing.listing_resource["openapi_url"],
        )
        for resource_id, listing in by_resource.items()
    } == {
        "svc-quota": (SERVICE, "https://api.acme.example/openapi.json"),
        "svc-bravo": (_SECOND, _SECOND_OPENAPI),
    }
    for listing in listings:
        assert listing.listing_resource.get("base_url") is None


async def test_a_storefront_started_before_its_credits_service_publishes_once_it_answers(
    storefront, credits_authority
):
    """Spec scenario "A storefront starts before its site or service": the
    storefront starts and answers its health check while the credits service
    cannot be reached, a pass creates no listing, and the first pass after the
    service answers publishes, without a restart."""
    credits_authority.error = ConnectionError("credits service unreachable")
    async with _started(_settlement()) as (_seller, public, admin):
        health = await public.get_health()
        waiting = await derive(admin)
        before = await open_listings(public)

        credits_authority.error = None
        await derive(admin)
        after = await open_listings(public)

    assert health.checks["database"] == "ok"
    assert {item["action"] for item in waiting["actions"]} == {"hold"}
    assert before == []
    assert [listing.listing_resource["resource_id"] for listing in after] == ["svc-quota"]


async def test_the_publish_from_quota_route_answers_as_absent(storefront):
    """No route creates a listing."""
    async with _started(_settlement()) as (seller, public, _admin):
        # Raw: no typed client method names a route the storefront does not serve.
        with pytest.raises(StorefrontClientError) as refused:
            await seller.authenticated_request(
                "POST",
                "/api/v1/listings/publish-from-quota",
                role="seller",
                operation="create_listing",
                body={"resource_id": "svc-quota", "service_name": SERVICE},
            )
        listings = await open_listings(public)

    assert refused.value.status_code in (404, 405)
    assert listings == []


async def test_a_configuration_stating_a_seed_refuses_startup_naming_offers_and_routes(
    storefront,
):
    """``[seed]`` is refused before the storefront opens its database, naming
    the offers and the route-definitions document that replace it."""
    with _replaced(seed={"resource_id": "svc-quota", "service_name": SERVICE}):
        with pytest.raises(StorefrontStartupError) as refused:
            async with _started(_settlement(), migrated=False):
                pass

    assert "seed was removed" in str(refused.value)
    assert "[[offers]]" in str(refused.value)
    assert "route-definitions document" in str(refused.value)
    assert container._sqlite_client is None
    assert not storefront.exists()
