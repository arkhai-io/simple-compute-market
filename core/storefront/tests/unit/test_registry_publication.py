from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet
from registry_client import ListingRequest as RegistryListing

from core_storefront.multi_registry_client import (
    MultiRegistryClient,
    RegistryAuthorityTrust,
)
from core_storefront.registry_publication import (
    close_listing_in_registries,
    ensure_json_obj,
    listing_publication_payload,
    publish_listing_to_registries,
)


@dataclass
class ListingRequest:
    listing_id: str
    listing_resource: dict[str, Any]
    accepted_escrows: list[dict[str, Any]]
    settlement_options: list[dict[str, Any]]
    demands: list[dict[str, Any]]
    max_duration_seconds: int | None
    storefront_url: str | None


@dataclass
class UpdateListingRequest:
    updates: dict[str, Any]


class FakeRegistryClient:
    urls = ["http://r1", "http://r2"]

    def __init__(self) -> None:
        self.published: dict[str, ListingRequest] | None = None
        self.updated: tuple[str, dict[str, UpdateListingRequest]] | None = None

    async def __aenter__(self) -> "FakeRegistryClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def publish_listing_per_registry(
        self,
        payloads: dict[str, ListingRequest],
    ) -> list[dict[str, Any]]:
        self.published = payloads
        return [
            {
                "registry_url": url,
                "success": True,
                "response": {"listing_id": request.listing_id},
                "error": None,
                "payload": {"listing_id": request.listing_id},
                "registry_assigned_id": request.listing_id,
            }
            for url, request in payloads.items()
        ]

    async def update_listing_per_registry(
        self,
        listing_id: str,
        payloads: dict[str, UpdateListingRequest],
    ) -> list[dict[str, Any]]:
        self.updated = (listing_id, payloads)
        return [
            {
                "registry_url": url,
                "success": True,
                "response": {"listing_id": listing_id},
                "error": None,
                "payload": request.updates,
                "registry_assigned_id": listing_id,
            }
            for url, request in payloads.items()
        ]


def test_ensure_json_obj_decodes_strings() -> None:
    assert ensure_json_obj('{"gpu_model": "H200"}', {}) == {"gpu_model": "H200"}
    assert ensure_json_obj("not-json", {}) == {}
    assert ensure_json_obj(None, []) == []


def test_publish_listing_to_registries_builds_payload_and_records_results() -> None:
    client = FakeRegistryClient()
    recorded: list[tuple[str, list[dict[str, Any]]]] = []
    events: list[dict[str, Any]] = []

    async def run() -> dict[str, Any]:
        return await publish_listing_to_registries(
            {
                "listing_id": "L1",
                "listing_resource": '{"gpu_model": "H200"}',
                "accepted_escrows": "[]",
                "demands": "[]",
                "max_duration_seconds": 3600,
                "storefront_url": "http://seller",
            },
            enabled=True,
            registry_client_factory=lambda: client,
            listing_request_factory=ListingRequest,
            storefront_url="http://seller",
            record_publications=lambda listing_id, results: _record(
                recorded,
                listing_id,
                results,
            ),
            on_published=lambda **kwargs: events.append(kwargs),
        )

    result = asyncio.run(run())

    assert result == {"status": "published", "listing_id": "L1"}
    assert client.published is not None
    assert client.published["http://r1"].listing_resource == {"gpu_model": "H200"}
    assert client.published["http://r1"].storefront_url == "http://seller"
    assert recorded[0][0] == "L1"
    assert events[0]["listing_resource"] == {"gpu_model": "H200"}


def test_publish_listing_rejects_legacy_seller_locator() -> None:
    client = FakeRegistryClient()

    async def run() -> dict[str, Any]:
        return await publish_listing_to_registries(
            {
                "listing_id": "L1",
                "seller": "http://seller",
                "listing_resource": {},
            },
            enabled=True,
            registry_client_factory=lambda: client,
            listing_request_factory=ListingRequest,
            storefront_url="http://seller",
        )

    result = asyncio.run(run())

    assert result["status"] == "error"
    assert "storefront_url is required" in result["message"]
    assert client.published is None


def test_close_listing_in_registries_updates_selected_targets() -> None:
    client = FakeRegistryClient()
    recorded: list[tuple[str, list[dict[str, Any]]]] = []

    async def run() -> dict[str, Any]:
        return await close_listing_in_registries(
            "L1",
            enabled=True,
            registry_client_factory=lambda: client,
            update_listing_request_factory=UpdateListingRequest,
            select_target_registries=lambda _listing_id, _fallback: _select(
                ["http://r2"]
            ),
            record_publications=lambda listing_id, results: _record(
                recorded,
                listing_id,
                results,
            ),
        )

    result = asyncio.run(run())

    assert result["status"] == "closed"
    assert client.updated is not None
    assert client.updated[0] == "L1"
    assert list(client.updated[1]) == ["http://r2"]
    assert client.updated[1]["http://r2"].updates == {"status": "closed"}
    assert recorded[0][0] == "L1"


async def _record(
    sink: list[tuple[str, list[dict[str, Any]]]],
    listing_id: str,
    results: list[dict[str, Any]],
) -> None:
    sink.append((listing_id, results))


async def _select(urls: list[str]) -> list[str]:
    return urls


class _AcceptingRegistry:
    """One registry behind the real cross-registry client, taking every publish."""

    def __init__(self, url: str, **_kwargs: Any) -> None:
        self.url = url

    async def __aenter__(self) -> "_AcceptingRegistry":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def publish_listing(self, *, listing: Any) -> dict[str, Any]:
        return {"listing_id": listing.listing_id}


def _multi_registry_client() -> MultiRegistryClient:
    # Deterministic development keys; never used on any network.
    trust = RegistryAuthorityTrust(
        authority="registry",
        principals=TrustedIdentitySet(
            identities=(Ed25519Signer(bytes(range(1, 33))).identity,)
        ),
    )
    return MultiRegistryClient(
        ["http://r1"],
        signer=Ed25519Signer(bytes(range(32))),
        caller_role="seller",
        expected_registries={"http://r1": trust},
        client_factory=_AcceptingRegistry,
    )


def _stored_listing(**changes: Any) -> dict[str, Any]:
    return {
        "listing_id": "L1",
        "listing_resource": {"gpu_model": "H200", "gpu_count": 1},
        "accepted_escrows": [{"chain_name": "anvil", "literal_fields": {"token": "t"}}],
        "settlement_options": [{"option_id": "o1", "rates": [{"amount": "2"}]}],
        "demands": [{"arbiter": "a", "demand_data": "d"}],
        "max_duration_seconds": 3600,
        "storefront_url": "http://seller",
        "publication_terms": {"pricing": {"asking_rate": {"amount": "2.10"}}},
        **changes,
    }


def _built(listing: dict[str, Any]) -> dict[str, Any]:
    return listing_publication_payload(listing, listing_request_factory=RegistryListing)


@pytest.mark.parametrize("columns_as_text", [False, True])
def test_the_built_payload_is_the_one_a_publication_records(
    columns_as_text: bool,
) -> None:
    listing = _stored_listing()
    if columns_as_text:
        for column in (
            "listing_resource",
            "accepted_escrows",
            "settlement_options",
            "demands",
            "publication_terms",
        ):
            listing[column] = json.dumps(listing[column])
    recorded: list[tuple[str, list[dict[str, Any]]]] = []

    asyncio.run(
        publish_listing_to_registries(
            listing,
            enabled=True,
            registry_client_factory=_multi_registry_client,
            listing_request_factory=RegistryListing,
            storefront_url="http://seller",
            record_publications=lambda listing_id, results: _record(
                recorded, listing_id, results
            ),
        )
    )

    sent = recorded[0][1][0]["payload"]
    assert json.loads(json.dumps(_built(listing))) == json.loads(json.dumps(sent))
    assert _built(listing) == _built(_stored_listing())
    # A signature, request identity or time is the client's to add as it sends.
    assert set(sent) == {
        "listing_id",
        "listing_resource",
        "accepted_escrows",
        "settlement_options",
        "demands",
        "max_duration_seconds",
        "storefront_url",
        "pricing",
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"publication_terms": {"pricing": {"asking_rate": {"amount": "2.40"}}}},
        {"settlement_options": [{"option_id": "o2", "rates": [{"amount": "3"}]}]},
        {"demands": [{"arbiter": "a", "demand_data": "e"}]},
        {"max_duration_seconds": 7200},
    ],
    ids=["rate", "option", "demand", "bound"],
)
def test_a_changed_term_builds_another_document(changes: dict[str, Any]) -> None:
    assert _built(_stored_listing(**changes)) != _built(_stored_listing())


def test_a_uniform_publication_answers_the_first_accepting_registry() -> None:
    async def run() -> dict[str, Any]:
        async with _multi_registry_client() as client:
            return await client.publish_listing(
                listing=RegistryListing(listing_id="L1", listing_resource={}, accepted_escrows=[])
            )

    assert asyncio.run(run()) == {"listing_id": "L1"}
