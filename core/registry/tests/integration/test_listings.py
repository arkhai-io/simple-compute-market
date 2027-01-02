"""Listing discovery and principal-owned mutation integration tests."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from market_identity import Identity
from market_signed_http.fixtures.answer_check import rejection_test

from registry_client import RefusalError
from registry_client.generated.models.listing_update import ListingUpdate
from core_registry.db.models import Listing, OrderStatusEnum
from tests.integration.conftest import client_of, publication, read_listing, search_listings


def _published_by(principal: Identity) -> dict[str, str]:
    return {"publisher_scheme": principal.scheme.value, "publisher_identifier": principal.identifier}


def _listing_request(listing_id: str) -> dict[str, Any]:
    return publication(
        listing_id,
        listing_resource={"gpu_model": "A100", "region": "us-west"},
        accepted_escrows=[
            {
                "chain_name": "anvil",
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "USDC"},
                "rates": [{"field": "amount", "per": "hour", "value": "100"}],
            }
        ],
        max_duration_seconds=3600,
        storefront_url="http://localhost:8001/",
    )


class TestListOrders:
    async def test_empty_db_returns_empty_list(self, registry_client):
        assert await search_listings(registry_client) == []

    async def test_open_order_appears_in_default_listing(
        self,
        registry_client,
        open_order,
    ):
        found = await search_listings(registry_client)
        assert open_order.listing_id in [listing["listing_id"] for listing in found]

    async def test_summary_carries_stable_publisher_and_principal(
        self,
        registry_client,
        open_order,
        maker_signer,
    ):
        found = await search_listings(registry_client)
        listing = next(item for item in found if item["listing_id"] == open_order.listing_id)
        assert listing["status"] == "open"
        assert listing["publisher_id"] == open_order.publisher_id
        assert listing["publisher_principals"] == {
            "identities": [maker_signer.identity.model_dump(mode="json")]
        }
        assert listing["storefront_url"] == "http://localhost:8001/"


class TestGetOrder:
    async def test_returns_the_listing(self, registry_client, open_order):
        listing = await read_listing(registry_client, open_order.listing_id)
        assert listing["listing_id"] == open_order.listing_id

    async def test_a_missing_listing_is_refused_404(self, registry_client):
        with pytest.raises(RefusalError) as exc_info:
            await registry_client.get_listing("nonexistent-order-id")
        assert exc_info.value.status == 404


class TestPublishOrder:
    async def test_publish_lazily_creates_publisher(
        self,
        registry_client,
        maker_signer,
    ):
        result = await registry_client.publish_listing(_listing_request("pub-1"))
        publishers = await registry_client.list_publishers(
            scheme=maker_signer.identity.scheme.value,
            identifier=maker_signer.identity.identifier,
        )
        assert result.listing_id == "pub-1"
        assert publishers.items[0].publisher_id == result.publisher_id

    async def test_mechanism_options_round_trip(self, registry_client):
        option = {
            "option_id": "a" * 64,
            "price": {
                "asset": "usd",
                "rates": [{"field": "amount", "per": "hour", "value": "125"}],
            },
            "settlement": {
                "schema": "example.payment.v1",
                **({"account_ref": "acct-seller"} or {}),
            },
        }
        request = publication(
            "pub-mechanism",
            listing_resource={"gpu_model": "A100", "region": "us-west"},
            accepted_escrows=[],
            settlement_options=[option],
            storefront_url="http://localhost:8001/",
        )
        await registry_client.publish_listing(request)
        listing = await read_listing(registry_client, "pub-mechanism")
        assert listing["accepted_escrows"] == []
        assert listing["settlement_options"] == [option]

    async def test_rate_option_naming_approval_window_round_trips(self, registry_client):
        # A rate option names approval expiry `approval_window` where a once
        # option names it `window`. The registry holds mechanism parameters
        # opaquely, so it accepts and returns either name unchanged.
        option = {
            "option_id": "b" * 64,
            "price": {"asset": "USD/6", "rates": [{"field": "amount", "per": "hour", "value": "1000000"}]},
            "settlement": {
                "schema": "arkhai.payments.v1",
                "payee_account": "22222222-2222-4222-8222-222222222222",
                "approval_window": "PT10M", "deposit_agreement": False,
                "period": "PT1H", "reserve_ahead_seconds": 3600, "setup_amount": "500000",
            },
        }
        request = publication(
            "pub-rate-option",
            listing_resource={"gpu_model": "A100", "region": "us-west"},
            accepted_escrows=[],
            settlement_options=[option],
            storefront_url="http://localhost:8001/",
        )
        await registry_client.publish_listing(request)
        listing = await read_listing(registry_client, "pub-rate-option")
        assert listing["settlement_options"] == [option]

    async def test_republish_reuses_stable_publisher(self, registry_client):
        first = await registry_client.publish_listing(_listing_request("pub-a"))
        second = await registry_client.publish_listing(_listing_request("pub-b"))
        assert first.publisher_id == second.publisher_id

    async def test_a_signature_in_the_body_is_no_request_signature(self, raw):
        """Rejection test: the client signs every request in its headers."""
        answer = await raw.unsigned(
            "POST",
            "/listings",
            json={
                **_listing_request("pub-unsigned"),
                "scheme": "eip191",
                "identifier": "0x" + "11" * 20,
                "signature": "0x" + "00" * 65,
                "timestamp": 1,
            },
            extensions=rejection_test(400, "unsupported_protocol"),
        )
        assert answer.status_code == 400


class TestListPublisherListings:
    async def test_returns_exact_principal_listings(
        self,
        registry_client,
        open_order,
        maker_signer,
    ):
        found = await search_listings(registry_client, **_published_by(maker_signer.identity))
        assert open_order.listing_id in [listing["listing_id"] for listing in found]

    async def test_open_listings_page_by_offset_to_the_end(
        self,
        registry_client,
        db_session,
        maker_publisher,
        taker_publisher,
        maker_signer,
    ):
        """A publisher's open listings, read a page at a time, are every open
        listing of that publisher once: none closed, none of another publisher.
        Each carries its resource's offering mode, by which a storefront's sweep
        tells its own listings from another storefront's under a shared principal
        and leaves a listing stating none open."""
        created = iter(range(100))

        def add(listing_id, publisher, status):
            # Distinct creation times, so the newest-first order every page is
            # cut from is the same order on each read.
            db_session.add(
                Listing(
                    listing_id=listing_id,
                    publisher_id=publisher.publisher_id,
                    listing_resource={"offering_mode": "vm"},
                    accepted_escrows=[],
                    max_duration_seconds=3600,
                    status=status,
                    created_at=datetime(2026, 11, 1) + timedelta(minutes=next(created)),
                )
            )

        for n in range(5):
            add(f"maker-open-{n}", maker_publisher, OrderStatusEnum.open)
        add("maker-closed", maker_publisher, OrderStatusEnum.closed)
        add("taker-open", taker_publisher, OrderStatusEnum.open)
        db_session.commit()

        pages = []
        offset = 0
        while True:
            page = await search_listings(
                registry_client, status="open", limit=2, offset=offset, **_published_by(maker_signer.identity)
            )
            pages.append([listing["listing_id"] for listing in page])
            assert [listing["listing_resource"].get("offering_mode") for listing in page] == ["vm"] * len(page)
            if len(page) < 2:
                break
            offset += len(page)

        assert [len(page) for page in pages] == [2, 2, 1]
        assert sorted(sum(pages, [])) == [f"maker-open-{n}" for n in range(5)]

    async def test_different_scheme_principal_does_not_resolve(
        self,
        registry_client,
        ed25519_signer,
    ):
        principal = ed25519_signer.identity
        assert principal.scheme.value == "ed25519"
        assert await search_listings(registry_client, **_published_by(principal)) == []


class TestDeleteOrder:
    async def test_owner_signed_delete(self, registry_client, authenticated_open_order):
        await registry_client.delete_listing(authenticated_open_order.listing_id)
        with pytest.raises(RefusalError) as exc_info:
            await registry_client.get_listing(authenticated_open_order.listing_id)
        assert exc_info.value.status == 404

    async def test_non_owner_delete_rejected(
        self,
        registry_client,
        authenticated_open_order,
        taker_signer,
        registry_authority,
    ):
        async with client_of(taker_signer, registry_authority) as other:
            with pytest.raises(RefusalError) as exc_info:
                await other.delete_listing(authenticated_open_order.listing_id)
        assert exc_info.value.status == 403

    async def test_nonexistent_raises_404(self, registry_client):
        with pytest.raises(RefusalError) as exc_info:
            await registry_client.delete_listing("nope")
        assert exc_info.value.status == 404


class TestUpdateOrderAuth:
    async def test_owner_signed_update_closed(
        self,
        registry_client,
        authenticated_open_order,
    ):
        result = await registry_client.update_listing(
            authenticated_open_order.listing_id,
            ListingUpdate(status="closed"),
        )
        assert result.status == "closed"

    async def test_an_update_leaving_out_the_status_changes_the_oracle_address_alone(self, registry_client):
        await registry_client.publish_listing(_listing_request("address-alone"))
        await registry_client.update_listing("address-alone", ListingUpdate(status="closed"))
        before = await read_listing(registry_client, "address-alone")

        await registry_client.update_listing("address-alone", ListingUpdate(oracle_address="0x" + "22" * 20))

        after = await read_listing(registry_client, "address-alone")
        assert (after["status"], after["oracle_address"]) == ("closed", "0x" + "22" * 20)
        assert after["updates"]["status"] == before["updates"]["status"]
        assert {name for name in after if after[name] != before.get(name)} <= {
            "oracle_address", "updates", "updated_at"
        }

    async def test_an_update_with_a_null_status_is_refused_naming_it(self, registry_client):
        await registry_client.publish_listing(_listing_request("null-status"))
        before = await read_listing(registry_client, "null-status")
        # The client leaves out a status of None, and sends a further member as it is given.
        update = ListingUpdate(oracle_address="0x" + "22" * 20, additional_properties={"status": None})

        with pytest.raises(RefusalError) as refused:
            await registry_client.update_listing("null-status", update)

        assert refused.value.status == 422
        assert [problem["loc"] for problem in refused.value.body["detail"]] == [["body", "status"]]
        assert await read_listing(registry_client, "null-status") == before

    @pytest.mark.parametrize("updates", [{"status": 7}, {"status": None}, {"oracle_address": 7}], ids=str)
    async def test_an_update_of_another_type_is_refused_and_changes_nothing(
        self, raw, registry_authority, ed25519_signer, updates
    ):
        """Rejection test: the client refuses a value of another type and sends
        no null status. The raw request's signer owns the listing."""
        async with client_of(ed25519_signer, registry_authority) as owner:
            await owner.publish_listing(_listing_request("typed-update"))
            before = await read_listing(owner, "typed-update")
            answer = await raw.request("PUT", "/listings/typed-update", json=updates, extensions=rejection_test(422))
            assert answer.status_code == 422
            assert await read_listing(owner, "typed-update") == before

    async def test_non_owner_signature_rejected(
        self,
        registry_client,
        authenticated_open_order,
        taker_signer,
        registry_authority,
    ):
        async with client_of(taker_signer, registry_authority) as other:
            with pytest.raises(RefusalError) as exc_info:
                await other.update_listing(
                    authenticated_open_order.listing_id,
                    ListingUpdate(status="closed"),
                )
        assert exc_info.value.status == 403


class TestOrderLifecycle:
    async def test_publish_list_get_update_delete(self, registry_client):
        published = await registry_client.publish_listing(_listing_request("life-1"))
        listing_id = published.listing_id
        assert any(
            listing["listing_id"] == listing_id
            for listing in await search_listings(registry_client)
        )
        assert (await read_listing(registry_client, listing_id))["status"] == "open"
        updated = await registry_client.update_listing(
            listing_id,
            ListingUpdate(status="closed"),
        )
        assert updated.status == "closed"
        await registry_client.delete_listing(listing_id)
        with pytest.raises(RefusalError):
            await registry_client.get_listing(listing_id)
