from __future__ import annotations

import asyncio
from typing import Any

import pytest

from core_storefront.registry_publication import (
    close_listing_in_registries,
    ensure_json_obj,
    listing_body,
    listing_update,
    publish_listing_to_registries,
)


class FakeRegistryClient:
    urls = ["http://r1", "http://r2"]

    def __init__(self) -> None:
        self.published: dict[str, dict[str, Any]] | None = None
        self.updated: tuple[str, dict[str, dict[str, Any]]] | None = None

    async def __aenter__(self) -> "FakeRegistryClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def publish_listing_per_registry(
        self,
        payloads: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        self.published = payloads
        return [
            {
                "registry_url": url,
                "success": True,
                "response": {"listing_id": request["listing_id"]},
                "error": None,
                "payload": {"listing_id": request["listing_id"]},
                "registry_assigned_id": request["listing_id"],
            }
            for url, request in payloads.items()
        ]

    async def update_listing_per_registry(
        self,
        listing_id: str,
        payloads: dict[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        self.updated = (listing_id, payloads)
        return [
            {
                "registry_url": url,
                "success": True,
                "response": {"listing_id": listing_id},
                "error": None,
                "payload": request,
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
            listing_request_factory=listing_body,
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
    assert client.published["http://r1"]["listing_resource"] == {"gpu_model": "H200"}
    assert client.published["http://r1"]["storefront_url"] == "http://seller"
    assert recorded[0][0] == "L1"
    assert events[0]["listing_resource"] == {"gpu_model": "H200"}


def test_a_domains_terms_may_not_replace_a_common_field() -> None:
    common: dict[str, Any] = {
        "listing_id": "L1", "listing_resource": {}, "accepted_escrows": [], "settlement_options": [], "demands": [],
        "max_duration_seconds": None, "storefront_url": "http://seller",
    }

    assert listing_body(**common, extra={"pricing": {"rate": "1"}}) == {**common, "pricing": {"rate": "1"}}
    with pytest.raises(ValueError, match="storefront_url"):
        listing_body(**common, extra={"storefront_url": "http://another"})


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
            listing_request_factory=listing_body,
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
            update_listing_request_factory=listing_update,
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
    assert client.updated[1]["http://r2"] == {"status": "closed"}
    assert recorded[0][0] == "L1"


async def _record(
    sink: list[tuple[str, list[dict[str, Any]]]],
    listing_id: str,
    results: list[dict[str, Any]],
) -> None:
    sink.append((listing_id, results))


async def _select(urls: list[str]) -> list[str]:
    return urls
