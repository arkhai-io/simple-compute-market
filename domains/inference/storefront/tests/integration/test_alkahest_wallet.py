"""The seller is one account: the wallet's address, else the one its key signs as."""

from __future__ import annotations

from tests.integration.conftest import (
    SELLER_WALLET,
    SELLER_WALLET_KEY,
    derive,
    open_listing,
    replaced,
    running,
)


async def test_a_seller_stating_only_a_key_publishes_the_keys_account_as_recipient(
    storefront, quota_site, registries, monkeypatch
):
    with replaced(wallet={"private_key": SELLER_WALLET_KEY}):
        async with running(monkeypatch) as clients:
            await derive(clients.admin)
            listing = await open_listing(clients.public)

    assert [demand["demand_data"] for demand in listing.extra["demands"]] == [
        {"recipient": SELLER_WALLET.lower()}
    ]


async def test_an_address_naming_another_account_starts_and_publishes_no_alkahest_option(
    storefront, quota_site, registries, monkeypatch
):
    # A development address that is not the key's account.
    with replaced(wallet={"address": "0x" + "33" * 20, "private_key": SELLER_WALLET_KEY}):
        async with running(monkeypatch) as clients:
            report = await derive(clients.admin)
            listings = await clients.public.list_listings()
            status = await clients.admin.get_system_status()

    (alkahest,) = [item for item in status.settlement if item["mechanism"] == "alkahest.v1"]
    assert [blocker["code"] for blocker in alkahest["blockers"]] == ["alkahest.wallet_address_mismatch"]
    assert [action["reason"] for action in report["actions"]] == ["no_settlement_option"]
    assert listings.listings == []
    assert registries.published == []
