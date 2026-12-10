"""The storefront derives its model-card listings from its authority's routes and its offers.

Application integration: the storefront through its lifespan, each derivation
pass run through the administrator's lifecycle route and each listing read
through the typed client, with the inference authority's site clients and the
registries doubled.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from arkhai_api_selling.migrations import migrate_storefront_database
from arkhai_api_selling.quota_listing import QuotaPool, prepare_listing_binding
from market_resource_pools_contracts import ResolvedPool
from market_resource_pools_contracts.backing import BACKED
from storefront_client import StorefrontClientError

from inference_storefront import container
from inference_storefront.domain_runtime import get_market_domain_contract
from inference_storefront.migrate import CHAIN
from tests.cards import bound_card, route_view
from tests.integration.conftest import (
    SELLER_SIGNER,
    SITE,
    derive,
    offer,
    open_listing,
    running,
    set_offers,
)

#: The card fields the route serves; every other field is the offer's or the binding's.
SERVED = (
    "model_id",
    "artifact_ref",
    "provenance",
    "served_model_name",
    "context_length",
    "quantization",
    "architecture",
    "supported_parameters",
    "api_style",
)


def _served(card: dict) -> dict:
    return {key: card[key] for key in SERVED}


def _routed(view: dict) -> dict:
    return {key: value for key, value in view.items() if key != "kind"}


async def test_two_routes_and_two_offers_publish_two_listings_each_serving_its_route(
    storefront, quota_site, registries, monkeypatch
):
    architecture = {"modality": "text->text", "instruct_type": None, "tokenizer": None}
    instruct = route_view("stub-instruct", architecture=architecture)
    coder = route_view(
        "stub-coder",
        architecture=architecture,
        model_id="arkhai/stub-coder",
        artifact_ref="dev://arkhai/stub-coder",
        context_length=32768,
        supported_parameters=["max_tokens"],
    )
    quota_site.route("svc-quota", instruct)
    quota_site.route("svc-coder", coder, units=7)
    set_offers(offer("stub-instruct", request_credits=3), offer("stub-coder", request_credits=5))
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        listings = {
            name: await open_listing(clients.public, name) for name in ("stub-instruct", "stub-coder")
        }

    first, second = listings["stub-instruct"].listing_resource, listings["stub-coder"].listing_resource
    assert _served(first) == _routed(instruct)
    assert _served(second) == _routed(coder)
    assert (first["resource_id"], second["resource_id"]) == ("svc-quota", "svc-coder")
    assert {first["capacity_site_id"], second["capacity_site_id"]} == {SITE}
    assert (first["rate_card"]["request_credits"], second["rate_card"]["request_credits"]) == ("3", "5")
    assert first["display_name"] == "stub-instruct (development)"
    for card in (first, second):
        assert "endpoint" not in card and "base_url" not in card
    assert sorted(published.listing_id for published in registries.published) == sorted(
        listing.listing_id for listing in listings.values()
    )


async def test_the_registry_publication_carries_the_derived_card(
    storefront, quota_site, registries, monkeypatch
):
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        listing = await open_listing(clients.public)

    (published,) = registries.published
    assert published.listing_id == listing.listing_id
    assert published.listing_resource == listing.listing_resource


async def test_the_storefront_starts_before_its_authority_and_publishes_once_it_answers(
    storefront, quota_site, registries, monkeypatch
):
    quota_site.error = ConnectionError("inference authority unreachable")
    async with running(monkeypatch) as clients:
        health = await clients.public.get_health()
        waiting = await derive(clients.admin)
        before = await clients.public.list_listings()
        status = await clients.admin.get_system_status()

        quota_site.error = None
        await derive(clients.admin)
        listing = await open_listing(clients.public)

    assert health.checks["database"] == "ok"
    assert {(action["action"], action["reason"]) for action in waiting["actions"]} == {
        ("hold", "site_projection_unknown"),
        ("hold", "availability_unknown"),
    }
    assert before.listings == []
    assert {hold["reason"] for hold in status.publication_derivation[SITE]["holds"]} == {
        "site_projection_unknown",
        "availability_unknown",
    }
    assert listing.listing_resource["resource_id"] == "svc-quota"
    assert [published.listing_id for published in registries.published] == [listing.listing_id]


async def _earlier_listing(db_path, listing_id: str) -> None:
    """A paused listing as a storefront bound it before routes, its derivation identity the listing itself."""
    migrate_storefront_database(CHAIN, str(db_path))
    db = container.storefront_sqlite_client(str(db_path))
    card = bound_card()
    now = datetime.now(UTC).isoformat()
    binding = prepare_listing_binding(
        container.SELLING_CONTRIBUTIONS,
        listing_id=listing_id,
        site_id=SITE,
        listing_resource=card,
        pool=QuotaPool("default", ResolvedPool(BACKED, frozenset({"inference"}), True)),
        domain=get_market_domain_contract(),
    )
    await db.upsert_listing_with_binding(
        binding=binding, status="open", paused=True, created_at=now, updated_at=now,
        listing_resource=card, fulfillment_resource=None, max_duration_seconds=None,
        storefront_url="http://seller.test", seller_principal=SELLER_SIGNER.identity,
    )


async def test_the_status_names_an_earlier_listing_awaiting_its_successor_until_it_is_carried(
    storefront, quota_site, registries, monkeypatch
):
    """An earlier listing is held while its offer cannot be read, and the status
    reports it; once the offer reads, its successor is bound and the entry clears."""
    await _earlier_listing(storefront, "L-earlier")
    set_offers(offer(context_length=8192))
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        held = await clients.admin.get_system_status()
        set_offers(offer())
        await derive(clients.admin)
        carried = await clients.admin.get_system_status()

    assert [
        (entry["listing_id"], entry["reason"], entry["detail"], entry["closed_by"], entry["paused"])
        for entry in held.publication_derivation[SITE]["reports"]
    ] == [("L-earlier", "successor_unknown", "offer_unreadable", None, True)]
    assert carried.publication_derivation[SITE]["reports"] == []


async def test_a_route_with_no_units_publishes_nothing(storefront, quota_site, registries, monkeypatch):
    quota_site.units["svc-quota"] = 0
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        listings = await clients.public.list_listings()

    assert listings.listings == []
    assert registries.published == []


async def test_a_route_no_offer_names_publishes_nothing(storefront, quota_site, registries, monkeypatch):
    set_offers(offer("another-model"))
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        listings = await clients.public.list_listings()

    assert listings.listings == []
    assert registries.published == []


async def test_a_sold_out_listing_closes_and_reopens_when_its_route_is_replenished(
    storefront, quota_site, registries, monkeypatch
):
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        created = await open_listing(clients.public)

        quota_site.units["svc-quota"] = 0
        await derive(clients.admin)
        sold_out = await clients.public.get_listing(created.listing_id)
        quota_site.units["svc-quota"] = 42
        await derive(clients.admin)
        replenished = await clients.public.get_listing(created.listing_id)

    assert sold_out.status == "closed"
    assert replenished.status == "open"
    # The reopen's last word to the registry reopens the listing.
    assert registries.published[-1].updates == {"status": "open"}


async def test_a_derivation_pass_closes_an_unheld_inference_listing_and_leaves_an_api_credit_one(
    storefront, quota_site, registries, monkeypatch
):
    """The registry is read under the storefront's own identity, which another
    storefront may publish under too: only this one's offering mode is swept."""
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        created = await open_listing(clients.public)
        registries.plant(created.listing_id, "inference")
        registries.plant("inference-unheld", "inference")
        registries.plant("credits-1", "api_credits")

        await derive(clients.admin)
        held = await clients.public.get_listing(created.listing_id)

    assert [item.id for item in registries.open] == [created.listing_id, "credits-1"]
    assert SELLER_SIGNER.identity in registries.publisher_reads
    assert held.status == "open"


async def test_no_route_creates_a_listing_from_quota(storefront, quota_site, registries, monkeypatch):
    async with running(monkeypatch) as clients:
        # Raw: no typed client method names a route the storefront does not serve.
        with pytest.raises(StorefrontClientError) as absent:
            await clients.seller.authenticated_request(
                "POST",
                "/api/v1/listings/publish-from-quota",
                role="seller",
                operation="create_listing",
                resource=None,
                body={"resource_id": "svc-quota"},
            )
        listings = await clients.public.list_listings()

    assert absent.value.status_code in (404, 405)
    assert listings.listings == []
    assert registries.published == []
