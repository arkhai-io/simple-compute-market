"""Listing assets and the SLA lower bound, through the canonical `RegistryClient`.

The real registry app and its database, with `RegistryClient` over
`ASGITransport` signing as the maker. A listing's asking-rate asset is a code --
a currency code, a ticker or a `0x` address -- so a publication naming free text
there is refused by the registry's own schema, naming the field, while a listing
stored before the bound is served as stored. Rate-structure and settlement
option price assets are their settlement mechanism's, such as the scaled code
`USD/6`, and keep any non-empty string. The typed client does not check assets
itself, so each refusal is the registry's.
"""

from __future__ import annotations

import pytest

from registry_client import ListingRequest, RegistryClientError
from core_registry.db.models import Listing, OrderStatusEnum

pytestmark = pytest.mark.asyncio

_OPTION = {"option_id": "a" * 64, "settlement": {"schema": "example.payment.v1"}}
# A development fixture address; never used on a public network.
_TOKEN = "0x" + "22" * 20


def _listing(listing_id: str, *, sla: float | None = None, pricing=None, options=None) -> ListingRequest:
    resource: dict = {"region": "example", "offering_mode": "vm"}
    if sla is not None:
        resource["sla"] = sla
    return ListingRequest(
        listing_id=listing_id,
        listing_resource=resource,
        accepted_escrows=[],
        settlement_options=options or [_OPTION],
        storefront_url="http://localhost:8001/",
        extra={} if pricing is None else {"pricing": pricing},
    )


def _rate(asset: str) -> dict:
    return {"asking_rate": {"amount": "2.00", "asset": asset, "period": "hour"}}


def _priced_option(asset: str) -> dict:
    return {
        "option_id": "b" * 64,
        "price": {"asset": asset, "rates": [{"field": "amount", "per": "hour", "value": "200"}]},
        "settlement": {"schema": "example.payment.v1"},
    }


async def _refusal(registry_client, request: ListingRequest) -> str:
    with pytest.raises(RegistryClientError) as caught:
        await registry_client.publish_listing(request)
    assert caught.value.status_code == 422
    return caught.value.body


async def test_free_text_in_an_asking_rate_asset_is_refused_naming_the_field(registry_client):
    body = await _refusal(registry_client, _listing("prose-rate", pricing=_rate("US dollars, negotiable")))

    assert "pricing.asking_rate.asset" in body
    page = await registry_client.list_listings(limit=100)
    assert "prose-rate" not in {str(row.id) for row in page.listings}


@pytest.mark.parametrize("asset", ["USD", _TOKEN])
async def test_a_code_or_an_address_is_accepted_as_an_asking_rate_asset(registry_client, asset):
    await registry_client.publish_listing(_listing("coded", pricing=_rate(asset)))

    fetched = await registry_client.get_listing("coded")
    assert fetched.extra["pricing"]["asking_rate"]["asset"] == asset


async def test_mechanism_assets_in_a_scaled_code_are_accepted_and_served_unchanged(registry_client):
    """A shape-priced listing settled through a mechanism whose assets are
    scaled codes publishes its family rates and option price in that form."""
    structure = {"gpu": [{"asset": "USD/6", "rate": "2000000", "per": "hour"}]}
    request = _listing(
        "scaled", pricing={**_rate("USD"), "rate_structure": structure}, options=[_priced_option("USD/6")]
    )

    await registry_client.publish_listing(request)

    fetched = await registry_client.get_listing("scaled")
    assert fetched.extra["pricing"]["rate_structure"] == structure
    assert fetched.settlement_options[0]["price"]["asset"] == "USD/6"
    page = await registry_client.list_listings(limit=100)
    (searched,) = [row for row in page.listings if str(row.id) == "scaled"]
    assert searched.extra["pricing"]["rate_structure"] == structure
    assert searched.settlement_options[0]["price"]["asset"] == "USD/6"


async def test_sla_min_returns_listings_at_or_above_the_bound(registry_client):
    await registry_client.publish_listing(_listing("sla-high", sla=99.9))
    await registry_client.publish_listing(_listing("sla-at", sla=99.5))
    await registry_client.publish_listing(_listing("sla-low", sla=99.0))
    await registry_client.publish_listing(_listing("sla-unstated"))
    spec = await registry_client.get_filter_spec()

    page = await registry_client.list_listings(limit=100, etag=spec.etag, sla_min="99.5")

    assert {str(row.id) for row in page.listings} == {"sla-high", "sla-at"}


async def test_a_listing_stored_before_the_asset_bound_is_still_served(
    registry_client, db_session, maker_publisher
):
    """A listing the registry accepted while assets were open text keeps being
    served by read and search as stored; only its next publication must fit."""
    stored = _listing("kept-prose", pricing=_rate("US dollars, negotiable")).to_dict()
    db_session.add(
        Listing(
            listing_id="kept-prose",
            publisher_id=maker_publisher.publisher_id,
            published_document=stored,
            listing_resource=stored["listing_resource"],
            settlement_options=stored["settlement_options"],
            status=OrderStatusEnum.open,
        )
    )
    db_session.commit()

    detail = await registry_client.get_listing("kept-prose")
    page = await registry_client.list_listings(limit=100)

    (searched,) = [row for row in page.listings if str(row.id) == "kept-prose"]
    for listing in (detail, searched):
        assert listing.extra["pricing"]["asking_rate"]["asset"] == "US dollars, negotiable"
