"""Asking rates through the registry's client and the real app.

The compute spec publishes a seller's asking rate in the listing's top-level
`pricing`, as exact decimal text with the asset and period it is quoted in. A
rate bound compares exactly, matches only listings quoted in the named asset and
period, and is refused by the registry itself when supplied without them.
"""

from __future__ import annotations

from typing import Any

import pytest
from market_core.schemas import derive_settlement_option_id

from registry_client import RefusalError, compile_resource_query
from core_registry.db.models import Listing
from tests.integration.conftest import publication, read_listing, search_listings

pytestmark = pytest.mark.asyncio


def _listing(
    listing_id: str,
    amount: str | None,
    *,
    asset: str = "usd",
    period: str = "hour",
) -> dict[str, Any]:
    pricing = (
        {}
        if amount is None
        else {"pricing": {"asking_rate": {"amount": amount, "asset": asset, "period": period}}}
    )
    return publication(
        listing_id,
        listing_resource={"gpu_model": "H200", "region": "us-west", "offering_mode": "vm"},
        accepted_escrows=[
            {
                "chain_name": "anvil",
                # Development fixture addresses; never used on a public network.
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "0x" + "22" * 20},
            }
        ],
        storefront_url="http://seller",
        **pricing,
    )


async def _ids(registry_client, source: str) -> set[str]:
    spec = await registry_client.get_filter_spec()
    compiled = compile_resource_query(
        source, filter_spec=spec, registry_url="http://test"
    )
    found = await search_listings(
        registry_client, limit=100, filter_spec_etag=compiled.etag, filters=compiled.as_params()
    )
    return {listing["listing_id"] for listing in found}


async def test_a_rate_bound_compares_exact_decimal_text(registry_client):
    # Differ only past the 17th significant digit, where a double cannot.
    await registry_client.publish_listing(_listing("at", "16.00000000000000000"))
    await registry_client.publish_listing(_listing("above", "16.00000000000000001"))

    under = await _ids(
        registry_client,
        "asking_rate<=16 asking_rate_asset=usd asking_rate_period=hour",
    )

    assert under == {"at"}


async def test_a_lower_bound_reads_the_same_amount(registry_client):
    await registry_client.publish_listing(_listing("cheap", "0.10"))
    await registry_client.publish_listing(_listing("dear", "9.50"))

    over = await _ids(
        registry_client,
        "asking_rate_min>=1 asking_rate_asset=usd asking_rate_period=hour",
    )

    assert over == {"dear"}


async def test_another_asset_or_a_missing_rate_is_excluded(registry_client):
    await registry_client.publish_listing(_listing("usd-1", "2.10"))
    await registry_client.publish_listing(_listing("eur-1", "1.00", asset="eur"))
    await registry_client.publish_listing(_listing("rateless-1", None))

    matched = await _ids(
        registry_client,
        "asking_rate<=100 asking_rate_asset=usd asking_rate_period=hour",
    )

    assert matched == {"usd-1"}
    # Unbounded, every listing stays discoverable.
    found = await search_listings(registry_client, limit=100)
    assert {"usd-1", "eur-1", "rateless-1"} <= {listing["listing_id"] for listing in found}


async def test_the_registry_refuses_a_bound_without_its_asset_and_period(
    registry_client,
):
    """The client's `list_listings` does not compile its filters, so this is
    the registry's own refusal, not the buyer compiler's."""
    with pytest.raises(RefusalError) as caught:
        await registry_client.list_listings(filters={"asking_rate_max": "16"})

    assert caught.value.status == 400
    assert "asking_rate_asset" in str(caught.value.body)


async def test_the_published_rate_round_trips(registry_client):
    await registry_client.publish_listing(_listing("round-1", "16.00"))

    fetched = await read_listing(registry_client, "round-1")

    assert fetched["pricing"] == {
        "asking_rate": {"amount": "16.00", "asset": "usd", "period": "hour"},
    }
    assert "asking_rate" not in fetched["listing_resource"]


async def test_a_rate_structure_travels_beside_the_asking_rate(registry_client):
    """A shape-priced listing states its resolved family rates in the same
    `pricing` object; the registry stores and serves them without reading them."""
    structure = {
        "gpu": [{"asset": "usd", "rate": "80", "per": "hour"}],
        "memory": [{"asset": "usd", "rate": "1", "per": "hour"}],
    }
    request = _listing("structured-1", "96.00")
    request["pricing"]["rate_structure"] = structure
    await registry_client.publish_listing(request)

    fetched = await read_listing(registry_client, "structured-1")

    assert fetched["pricing"]["rate_structure"] == structure
    assert await _ids(
        registry_client, "asking_rate<=96 asking_rate_asset=usd asking_rate_period=hour"
    ) == {"structured-1"}


async def test_a_rate_in_the_listing_resource_is_refused(registry_client):
    """The capacity description is not where a price is read: a rate left
    there would publish and match no rate bound, so publication is refused,
    naming its replacement, and nothing is stored."""
    request = _listing("misplaced-1", None)
    request["listing_resource"]["asking_rate"] = {"amount": "1.00", "asset": "usd", "period": "hour"}

    with pytest.raises(RefusalError) as caught:
        await registry_client.publish_listing(request)

    assert caught.value.status == 422
    assert "listing_resource.asking_rate" in str(caught.value.body)
    assert "pricing.asking_rate" in str(caught.value.body)
    found = await search_listings(registry_client, limit=100)
    assert "misplaced-1" not in {listing["listing_id"] for listing in found}


def _introduction_listing(listing_id: str, amount: str) -> dict[str, Any]:
    """A listing whose only settlement option is a rateless introduction.

    The option is built as contact exchange publishes it: no price, and an
    identity derived from the settlement envelope. The mechanism's name is
    stated here rather than imported because the registry depends on no
    settlement mechanism.
    """
    params = {"profile": "default", "channel": "email", "terms": "introduction only"}
    option = {
        "option_id": derive_settlement_option_id(
            settlement={"schema": "contact-exchange.v1", **(params or {})}
        ),
        "settlement": {"schema": "contact-exchange.v1", **(params or {})},
    }
    return publication(
        listing_id,
        listing_resource={
            "gpu_model": "H200",
            "region": "us-west",
            "offering_mode": "bare_metal",
            "capacity_backing": "unbacked",
        },
        accepted_escrows=[],
        settlement_options=[option],
        storefront_url="http://seller",
        pricing={"asking_rate": {"amount": amount, "asset": "usd", "period": "hour"}},
    )


async def test_a_rateless_introduction_listing_is_found_by_its_asking_rate(
    registry_client, db_session,
):
    """Supply that settles by introduction carries no settlement rate, so its
    asking rate is the only price a buyer can compare it on."""
    await registry_client.publish_listing(_introduction_listing("intro-1", "4.00"))

    matched = await _ids(
        registry_client,
        "asking_rate<=5 asking_rate_asset=usd asking_rate_period=hour",
    )
    fetched = await read_listing(registry_client, "intro-1")

    assert matched == {"intro-1"}
    (option,) = fetched["settlement_options"]
    assert option.get("price", {}).get("rates", []) == []
    assert fetched["pricing"]["asking_rate"]["amount"] == "4.00"
    # An option without lifecycle terms grants no stop. A rateless option has
    # no asset, so no asset-correlated penalty comparison can match it.
    assert await _ids(registry_client, "early_termination.payer=false") == {"intro-1"}
    assert await _ids(
        registry_client, "early_termination.payer=true",
    ) == set()
    assert await _ids(
        registry_client, "asset=USD/2 early_termination.premature_stop_penalty<=0",
    ) == set()
    with pytest.raises(RefusalError):
        await registry_client.list_listings(
            filters={"early_termination.premature_stop_penalty": "range:[0,1]"}
        )

    # Seed the query boundary directly: publication's option wire is a separate
    # contract, while the registry query consumes retained opaque options.
    lifecycle = {
        "adjudication": {
            "version": 1,
            "dispute": {
                "interface": "example.dispute.v1", "origin": "https://dispute.example",
                "account": "acct_example", "record_key": "example-public-key", "params": {},
            },
            "dispute_window_seconds": 60, "case_hold_max_seconds": None,
        },
        "early_termination": {
            "version": 1,
            "entitlements": {"payer": {"notice_seconds": 0, "settles_through": "started_period"}},
            "settles_through": "last_boundary", "premature_stop_penalty": "100",
        },
        "delivery_deadline_seconds": 30,
    }
    row = db_session.query(Listing).filter_by(listing_id="intro-1").one()
    def priced(asset: str) -> dict:
        return {
            "option_id": f"priced-{asset}",
            "price": {"asset": asset, "rates": []},
            "settlement": {"schema": "arkhai.payments.v1"},
        }

    row.published_document = {
        **row.published_document,
        "settlement_options": [
            priced("USD/2"),
            priced("USD/6") | {"lifecycle": lifecycle},
        ],
    }
    db_session.commit()
    assert await _ids(registry_client, "early_termination.payer=true") == {"intro-1"}
    assert await _ids(
        registry_client, "adjudication.dispute.account=acct_example delivery_deadline_seconds<=30",
    ) == {"intro-1"}
    assert await _ids(
        registry_client,
        "asset=USD/6 early_termination.premature_stop_penalty>=100",
    ) == {"intro-1"}
    assert await _ids(
        registry_client, "asset=USD/2 early_termination.premature_stop_penalty<=0",
    ) == {"intro-1"}
    assert await _ids(
        registry_client,
        "asset=USD/2 early_termination.premature_stop_penalty>=100",
    ) == set()
