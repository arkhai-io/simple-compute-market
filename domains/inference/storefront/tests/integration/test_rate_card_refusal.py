"""A per-token rate card is refused at derivation, naming the field, and nothing is published."""

from __future__ import annotations

from tests.cards import ASSET
from tests.integration.conftest import derive, offer, running, set_offers


async def test_a_per_token_rate_card_is_refused_naming_the_field(
    storefront, quota_site, registries, monkeypatch
):
    set_offers(
        offer(
            rate_card={
                "asset": ASSET,
                "prompt_credits_per_million": 5,
                "completion_credits_per_million": 0,
                "request_credits": 1,
            }
        )
    )
    async with running(monkeypatch) as clients:
        report = await derive(clients.admin)
        listings = await clients.public.list_listings()

    (refused,) = report["actions"]
    assert refused["reason"] == "listing_unbuildable"
    assert "rate_card.prompt_credits_per_million" in refused["error"]
    assert listings.listings == []
    assert registries.published == []
