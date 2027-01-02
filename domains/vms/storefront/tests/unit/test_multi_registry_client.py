"""Unit tests for MultiRegistryClient.

Each registry's client is a fake the client factory supplies: these tests
verify the fan-in / fan-out semantics on top of those fakes (dedupe,
error swallowing, race for first hit) without booting any HTTP transport.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

import pytest

from core_storefront.multi_registry_client import (
    MultiRegistryClient,
    RegistryAuthorityTrust,
)
from market_identity import Ed25519Signer, TrustedIdentitySet
from registry_client import RefusalError
from registry_client.fixtures.listings import (
    build_listing,
    build_listing_detail,
    build_listing_page,
    build_listing_published,
    build_listing_updated,
)

_SIGNER = Ed25519Signer(b"\x71" * 32)
_REGISTRY = Ed25519Signer(b"\x72" * 32).identity
_REGISTRY_TRUST = RegistryAuthorityTrust(
    authority="registry-test",
    principals=TrustedIdentitySet(identities=(_REGISTRY,)),
)
_R1 = "http://r1"
_R2 = "http://r2"


class _FakeRegistry:
    """One registry's client, answering each operation as ``answers`` says: an
    exception is raised, a function is awaited with the call's arguments, and
    anything else is returned. An operation it is given no answer for fails."""

    def __init__(self, **answers: Any) -> None:
        self._answers = answers
        self.options: dict[str, Any] = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return None

    def __getattr__(self, operation: str) -> Callable[..., Any]:
        answer = self._answers[operation]

        async def call(*args: Any, **kwargs: Any) -> Any:
            if isinstance(answer, BaseException):
                raise answer
            return await answer(*args, **kwargs) if callable(answer) else answer

        return call


def _client(registries: dict[str, _FakeRegistry], **kwargs: Any) -> MultiRegistryClient:
    def factory(url: str, **options: Any) -> _FakeRegistry:
        registries[url].options = options
        return registries[url]

    return MultiRegistryClient(
        list(registries),
        signer=_SIGNER,
        caller_role="seller",
        expected_registries={url: _REGISTRY_TRUST for url in registries},
        client_factory=factory,
        **kwargs,
    )


def _page(*listing_ids: str) -> Any:
    return build_listing_page(map(build_listing, listing_ids))


def _missing() -> RefusalError:
    return RefusalError("answered HTTP 404", operation_id="get_listing", status=404)


def _payload(**resource: Any) -> dict[str, Any]:
    return {
        "listing_id": "x",
        "listing_resource": resource,
        "accepted_escrows": [],
        "max_duration_seconds": None,
    }


def _ids(listings: list[dict[str, Any]]) -> list[str]:
    return [listing["listing_id"] for listing in listings]


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

class TestListListings:
    @pytest.mark.asyncio
    async def test_merges_unique_listings_across_registries(self):
        async with _client({
            _R1: _FakeRegistry(list_listings=_page("a", "b")),
            _R2: _FakeRegistry(list_listings=_page("c")),
        }) as rc:
            listings = await rc.list_listings(status="open")
        assert _ids(listings) == ["a", "b", "c"]

    @pytest.mark.asyncio
    async def test_dedupes_collisions_on_listing_id(self):
        """Same listing_id appearing in two registries is one row in
        the merged output — first registry seen wins."""
        async with _client({
            url: _FakeRegistry(
                list_listings=build_listing_page([build_listing("dup", storefront_url=f"{url}-seller")])
            )
            for url in (_R1, _R2)
        }) as rc:
            listings = await rc.list_listings()
        assert [listing["storefront_url"] for listing in listings] == ["http://r1-seller"]

    @pytest.mark.asyncio
    async def test_swallows_per_registry_failure(self):
        """One registry returning an error doesn't gate the merge."""
        async with _client({
            _R1: _FakeRegistry(list_listings=RuntimeError("registry 1 down")),
            _R2: _FakeRegistry(list_listings=_page("only-from-r2")),
        }) as rc:
            assert _ids(await rc.list_listings()) == ["only-from-r2"]

    @pytest.mark.asyncio
    async def test_empty_url_list_returns_empty(self):
        async with _client({}) as rc:
            assert await rc.list_listings() == []


class TestGetListing:
    @pytest.mark.asyncio
    async def test_returns_first_hit(self):
        found = build_listing_detail(build_listing("found"))
        async with _client({url: _FakeRegistry(get_listing=found) for url in (_R1, _R2)}) as rc:
            assert (await rc.get_listing("found"))["listing_id"] == "found"

    @pytest.mark.asyncio
    async def test_falls_back_past_404(self):
        """404 from one registry doesn't kill the lookup — we use the
        other registry's hit."""
        async with _client({
            _R1: _FakeRegistry(get_listing=_missing()),
            _R2: _FakeRegistry(get_listing=build_listing_detail(build_listing("x"))),
        }) as rc:
            assert (await rc.get_listing("x"))["listing_id"] == "x"

    @pytest.mark.asyncio
    async def test_raises_404_when_every_registry_404s(self):
        async with _client({url: _FakeRegistry(get_listing=_missing()) for url in (_R1, _R2)}) as rc:
            with pytest.raises(RefusalError) as refused:
                await rc.get_listing("x")
        assert refused.value.status == 404

    @pytest.mark.asyncio
    async def test_a_registry_that_fails_is_not_reported_as_a_missing_listing(self):
        async with _client({
            _R1: _FakeRegistry(get_listing=RuntimeError("registry 1 down")),
            _R2: _FakeRegistry(get_listing=_missing()),
        }) as rc:
            with pytest.raises(RuntimeError, match="registry 1 down"):
                await rc.get_listing("x")


class TestDiscoveryTimeout:
    @pytest.mark.asyncio
    async def test_slow_registry_is_skipped_at_deadline(self):
        """A registry that takes longer than the configured timeout
        is logged and skipped — the merge still returns whoever beat
        the deadline."""

        async def never(**_search: Any) -> Any:
            await asyncio.Event().wait()

        async with _client({
            "http://slow": _FakeRegistry(list_listings=never),
            "http://fast": _FakeRegistry(list_listings=_page("fast")),
        }, timeout=0.05) as rc:
            assert _ids(await rc.list_listings()) == ["fast"]

    @pytest.mark.asyncio
    async def test_timeout_none_leaves_calls_unbounded(self):
        """``timeout=None`` means rely on the underlying client's
        timeouts — no asyncio.wait_for wrapping."""
        async with _client({_R1: _FakeRegistry(list_listings=_page("a"))}, timeout=None) as rc:
            assert _ids(await rc.list_listings()) == ["a"]


class TestRegistryTrustRequirements:
    def test_missing_registry_authority_is_rejected(self):
        with pytest.raises(ValueError, match="missing expected registry authority"):
            MultiRegistryClient(
                ["http://registry"],
                signer=_SIGNER,
                caller_role="seller",
                expected_registries={},
            )


class TestPerRegistryAuth:
    @pytest.mark.asyncio
    async def test_each_registry_is_reached_as_the_seller_with_its_own_key(self):
        """Each registry's client is given the API key configured for its URL,
        or none, and that registry's principals."""
        registries = {"http://public": _FakeRegistry(), "http://private": _FakeRegistry()}
        async with _client(registries, auth={"http://private": "secret123"}):
            pass
        assert {url: registry.options for url, registry in registries.items()} == {
            url: {
                "api_key": key,
                "signer": _SIGNER,
                "role": "seller",
                "trusted": _REGISTRY_TRUST.principals,
            }
            for url, key in (("http://public", None), ("http://private", "secret123"))
        }


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------

class TestPublishListing:
    @pytest.mark.asyncio
    async def test_returns_the_first_registry_that_accepted(self):
        async with _client({
            _R1: _FakeRegistry(publish_listing=RuntimeError("registry 1 down")),
            _R2: _FakeRegistry(publish_listing=build_listing_published("r2-id")),
        }) as rc:
            published = await rc.publish_listing(listing=_payload())
        assert published["listing_id"] == "r2-id"

    @pytest.mark.asyncio
    async def test_raises_when_all_registries_fail(self):
        async with _client({
            url: _FakeRegistry(publish_listing=RuntimeError("down")) for url in (_R1, _R2)
        }) as rc:
            with pytest.raises(RuntimeError, match="failed for all 2"):
                await rc.publish_listing(listing=_payload())


# ---------------------------------------------------------------------------
# Per-registry writes (publications-table feeders)
# ---------------------------------------------------------------------------

class TestPublishListingPerRegistry:
    """``publish_listing_per_registry`` returns one result per registry,
    including explicit failure outcomes that callers can persist.
    """

    @pytest.mark.asyncio
    async def test_returns_result_per_registry(self):
        payloads = {_R1: _payload(variant="r1"), _R2: _payload(variant="r2")}
        async with _client({
            _R1: _FakeRegistry(publish_listing=build_listing_published("r1-id")),
            _R2: _FakeRegistry(publish_listing=build_listing_published("r2-id")),
        }) as rc:
            results = await rc.publish_listing_per_registry(payloads=payloads)
        assert [r["registry_url"] for r in results] == [_R1, _R2]
        assert all(r["success"] for r in results)
        assert [r["registry_assigned_id"] for r in results] == ["r1-id", "r2-id"]
        # The per-registry payload is preserved on the result so the
        # caller can persist it without re-deriving.
        assert [r["payload"] for r in results] == list(payloads.values())

    @pytest.mark.asyncio
    async def test_failures_are_reported_not_swallowed(self):
        """Each rejected registry write remains visible in its result."""
        async with _client({
            _R1: _FakeRegistry(publish_listing=RuntimeError("r1 down")),
            _R2: _FakeRegistry(publish_listing=build_listing_published("r2-id")),
        }) as rc:
            results = await rc.publish_listing_per_registry(
                payloads={_R1: _payload(), _R2: _payload()},
            )
        assert results[0]["success"] is False
        assert "r1 down" in (results[0]["error"] or "")
        assert results[1]["success"] is True

    @pytest.mark.asyncio
    async def test_unknown_url_marked_failed_without_call(self):
        """Payload aimed at a URL the client wasn't constructed with —
        result is a synthetic failure, no network call is made."""
        async with _client({_R1: _FakeRegistry(publish_listing=build_listing_published("r1-id"))}) as rc:
            results = await rc.publish_listing_per_registry(
                payloads={_R1: _payload(), "http://stranger": _payload()},
            )
        assert [(r["registry_url"], r["success"], r["error"]) for r in results] == [
            (_R1, True, None),
            ("http://stranger", False, "registry not configured"),
        ]


class TestUpdateListingPerRegistry:
    @pytest.mark.asyncio
    async def test_distinct_updates_per_registry(self):
        """Each registry is sent the fields stated for it and no other."""
        sent: dict[str, tuple[str, dict[str, Any]]] = {}

        def updating(url: str) -> _FakeRegistry:
            async def update(listing_id: str, update: Any) -> Any:
                sent[url] = (listing_id, update.to_dict())
                return build_listing_updated(listing_id)

            return _FakeRegistry(update_listing=update)

        async with _client({url: updating(url) for url in (_R1, _R2)}) as rc:
            results = await rc.update_listing_per_registry(
                listing_id="x",
                payloads={_R1: {"status": "closed"}, _R2: {"status": "expired"}},
            )
        assert sent == {
            _R1: ("x", {"status": "closed"}),
            _R2: ("x", {"status": "expired"}),
        }
        assert all(r["success"] and r["response"]["listing_id"] == "x" for r in results)


class TestDeleteListingPerRegistry:
    @pytest.mark.asyncio
    async def test_targets_only_listed_urls(self):
        """The delete-per-registry variant takes a URL subset so callers
        consulting ``publications`` only delete from registries the
        listing actually went to."""
        async with _client({
            _R1: _FakeRegistry(delete_listing=None),
            _R2: _FakeRegistry(delete_listing=AssertionError("the second registry was called")),
        }) as rc:
            results = await rc.delete_listing_per_registry(listing_id="x", registry_urls=[_R1])
        assert [(r["registry_url"], r["success"]) for r in results] == [(_R1, True)]
