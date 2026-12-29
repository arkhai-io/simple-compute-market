"""Listing discovery and principal-owned mutation integration tests."""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
import pytest
from market_identity import TrustedIdentitySet

from registry_client import RegistryClient, RegistryClientError
from registry_client.models import (
    ListingListResponse,
    ListingRequest,
    ListingSummary,
    UpdateListingRequest,
)
from core_registry.db.models import Listing, OrderStatusEnum
from tests.integration.conftest import served


def _listing_request(listing_id: str | None = None, **listing_resource_extras) -> ListingRequest:
    kwargs = {} if listing_id is None else {"listing_id": listing_id}
    return ListingRequest(
        listing_resource={"gpu_model": "A100", "region": "us-west", **listing_resource_extras},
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
        **kwargs,
    )


class TestListOrders:
    async def test_empty_db_returns_empty_list(self, registry_client):
        result = await registry_client.list_listings(status=None)
        assert isinstance(result, ListingListResponse)
        assert result.listings == []

    async def test_open_order_appears_in_default_listing(
        self,
        registry_client,
        open_order,
    ):
        result = await registry_client.list_listings()
        assert open_order.listing_id in [str(item.id) for item in result.listings]

    async def test_summary_carries_stable_publisher_and_principal(
        self,
        registry_client,
        open_order,
        maker_signer,
    ):
        result = await registry_client.list_listings()
        listing = next(
            item for item in result.listings if str(item.id) == open_order.listing_id
        )
        assert listing.status == "open"
        assert listing.publisher_id == open_order.publisher_id
        assert listing.publisher_principals == TrustedIdentitySet(
            identities=(maker_signer.identity,)
        )
        assert listing.storefront_url == "http://localhost:8001/"


class TestGetOrder:
    async def test_returns_typed_order_summary(self, registry_client, open_order):
        listing = await registry_client.get_listing(open_order.listing_id)
        assert isinstance(listing, ListingSummary)
        assert str(listing.id) == open_order.listing_id

    async def test_404_raises_registry_client_error(self, registry_client):
        with pytest.raises(RegistryClientError) as exc_info:
            await registry_client.get_listing("nonexistent-order-id")
        assert exc_info.value.status_code == 404


class TestPublishOrder:
    async def test_publish_lazily_creates_publisher(
        self,
        registry_client,
        maker_signer,
    ):
        result = await registry_client.publish_listing(_listing_request("pub-1"))
        publishers = await registry_client.list_publishers(
            principal=maker_signer.identity
        )
        assert result["listing_id"] == "pub-1"
        assert publishers.publishers[0].publisher_id == result["publisher_id"]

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
        request = ListingRequest(
            listing_id="pub-mechanism",
            listing_resource={"gpu_model": "A100", "region": "us-west"},
            accepted_escrows=[],
            settlement_options=[option],
            storefront_url="http://localhost:8001/",
        )
        await registry_client.publish_listing(request)
        listing = await registry_client.get_listing("pub-mechanism")
        assert listing.accepted_escrows == []
        assert listing.settlement_options == [option]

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
        request = ListingRequest(
            listing_id="pub-rate-option",
            listing_resource={"gpu_model": "A100", "region": "us-west"},
            accepted_escrows=[],
            settlement_options=[option],
            storefront_url="http://localhost:8001/",
        )
        await registry_client.publish_listing(request)
        listing = await registry_client.get_listing("pub-rate-option")
        assert listing.settlement_options == [option]

    async def test_republish_reuses_stable_publisher(self, registry_client):
        first = await registry_client.publish_listing(_listing_request("pub-a"))
        second = await registry_client.publish_listing(_listing_request("pub-b"))
        assert first["publisher_id"] == second["publisher_id"]

    async def test_unsigned_legacy_wire_is_rejected(self, registry_client):
        async with httpx.AsyncClient(
            base_url="http://test",
            transport=served(),
        ) as raw:
            response = await raw.post(
                "/listings",
                json={
                    **_listing_request("pub-unsigned").to_dict(),
                    "scheme": "eip191",
                    "identifier": "0x" + "11" * 20,
                    "signature": "0x" + "00" * 65,
                    "timestamp": 1,
                },
                headers={"X-Test-Unsigned": "1"},
            )
        assert response.status_code == 400
        assert response.json()["code"] == "unsupported_protocol"


class TestListPublisherListings:
    async def test_returns_exact_principal_listings(
        self,
        registry_client,
        open_order,
        maker_signer,
    ):
        result = await registry_client.list_listings_for_publisher(
            maker_signer.identity,
            status=None,
        )
        assert open_order.listing_id in [str(item.id) for item in result.listings]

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
            page = await registry_client.list_listings_for_publisher(
                maker_signer.identity, status="open", limit=2, offset=offset
            )
            pages.append([str(item.id) for item in page.listings])
            assert [item.listing_resource.get("offering_mode") for item in page.listings] == [
                "vm"
            ] * len(page.listings)
            if len(page.listings) < 2:
                break
            offset += len(page.listings)

        assert [len(page) for page in pages] == [2, 2, 1]
        assert sorted(sum(pages, [])) == [f"maker-open-{n}" for n in range(5)]

    async def test_different_scheme_principal_does_not_resolve(
        self,
        registry_client,
        ed25519_signer,
    ):
        principal = ed25519_signer.identity
        assert principal.scheme.value == "ed25519"
        result = await registry_client.list_listings_for_publisher(
            principal,
            status=None,
        )
        assert result.listings == []


class TestDeleteOrder:
    async def test_owner_signed_delete(self, registry_client, authenticated_open_order):
        await registry_client.delete_listing(authenticated_open_order.listing_id)
        with pytest.raises(RegistryClientError) as exc_info:
            await registry_client.get_listing(authenticated_open_order.listing_id)
        assert exc_info.value.status_code == 404

    async def test_non_owner_delete_rejected(
        self,
        registry_client,
        authenticated_open_order,
        taker_signer,
        registry_authority,
    ):
        async with RegistryClient(
            "http://test",
            transport=served(),
            signer=taker_signer,
            caller_role="seller",
            expected_registries=TrustedIdentitySet(
                identities=(registry_authority.identity,)
            ),
            registry_authority="test-registry",
        ) as other:
            with pytest.raises(RegistryClientError) as exc_info:
                await other.delete_listing(authenticated_open_order.listing_id)
        assert exc_info.value.status_code == 403

    async def test_nonexistent_raises_404(self, registry_client):
        with pytest.raises(RegistryClientError) as exc_info:
            await registry_client.delete_listing("nope")
        assert exc_info.value.status_code == 404


class TestUpdateOrderAuth:
    async def test_owner_signed_update_closed(
        self,
        registry_client,
        authenticated_open_order,
    ):
        result = await registry_client.update_listing(
            authenticated_open_order.listing_id,
            UpdateListingRequest(updates={"status": "closed"}),
        )
        assert result["status"] == "closed"

    @pytest.mark.parametrize("updates", [{"status": 7}, {"status": None}, {"oracle_address": 7}], ids=str)
    async def test_an_update_of_another_type_is_refused_and_changes_nothing(
        self, registry_client, authenticated_open_order, updates
    ):
        with pytest.raises(RegistryClientError) as exc_info:
            await registry_client.update_listing(
                authenticated_open_order.listing_id, UpdateListingRequest(updates=updates)
            )
        assert exc_info.value.status_code == 422
        assert (await registry_client.get_listing(authenticated_open_order.listing_id)).status == "open"

    async def test_non_owner_signature_rejected(
        self,
        registry_client,
        authenticated_open_order,
        taker_signer,
        registry_authority,
    ):
        async with RegistryClient(
            "http://test",
            transport=served(),
            signer=taker_signer,
            caller_role="seller",
            expected_registries=TrustedIdentitySet(
                identities=(registry_authority.identity,)
            ),
            registry_authority="test-registry",
        ) as other:
            with pytest.raises(RegistryClientError) as exc_info:
                await other.update_listing(
                    authenticated_open_order.listing_id,
                    UpdateListingRequest(updates={"status": "closed"}),
                )
        assert exc_info.value.status_code == 403


class TestOrderLifecycle:
    async def test_publish_list_get_update_delete(self, registry_client):
        published = await registry_client.publish_listing(_listing_request("life-1"))
        listing_id = published["listing_id"]
        assert any(
            str(item.id) == listing_id
            for item in (await registry_client.list_listings(status=None)).listings
        )
        assert (await registry_client.get_listing(listing_id)).status == "open"
        updated = await registry_client.update_listing(
            listing_id,
            UpdateListingRequest(updates={"status": "closed"}),
        )
        assert updated["status"] == "closed"
        await registry_client.delete_listing(listing_id)
        with pytest.raises(RegistryClientError):
            await registry_client.get_listing(listing_id)
