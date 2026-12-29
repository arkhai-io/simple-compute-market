"""Schema-agnostic registry publication helpers.

The core owns the invariant publication flow: normalize a listing payload,
construct registry protocol requests through injected factories, fan out
through an injected registry client, and report stable status dictionaries.
Storefront-specific configuration, client construction, persistence, and
event logging stay outside this module.
"""

from __future__ import annotations

import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Collection
from typing import Any

logger = logging.getLogger(__name__)

RegistryClientFactory = Callable[[], Any]
RecordPublications = Callable[[str, list[dict[str, Any]]], Awaitable[None]]
RegistryTargetSelector = Callable[[str, list[str]], Awaitable[list[str]]]
ListingRequestFactory = Callable[..., Any]
UpdateListingRequestFactory = Callable[..., Any]
PublishEvent = Callable[..., Any]


def ensure_json_obj(value: Any, default: Any) -> Any:
    """Coerce a maybe-stringified JSON blob into a Python object."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return default
    return default if value is None else value


def listing_body(
    *,
    listing_id: str,
    listing_resource: dict[str, Any],
    accepted_escrows: list[dict[str, Any]],
    settlement_options: list[dict[str, Any]],
    demands: list[dict[str, Any]],
    max_duration_seconds: int | None,
    storefront_url: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The body a listing is published with. ``extra`` is the terms a domain states at the
    listing's top level, none of which may be one of the common fields."""

    common = {
        "listing_id": listing_id,
        "listing_resource": listing_resource,
        "accepted_escrows": accepted_escrows,
        "settlement_options": settlement_options,
        "demands": demands,
        "max_duration_seconds": max_duration_seconds,
        "storefront_url": storefront_url,
    }
    collisions = set(common).intersection(extra or {})
    if collisions:
        raise ValueError(f"extra listing terms collide with common fields: {sorted(collisions)}")
    return {**common, **(extra or {})}


def listing_update(*, updates: dict[str, Any]) -> dict[str, Any]:
    """The body that changes a published listing's fields to ``updates``."""

    return dict(updates)


async def publish_listing_to_registries(
    listing: Any,
    *,
    enabled: bool,
    registry_client_factory: RegistryClientFactory,
    listing_request_factory: ListingRequestFactory,
    storefront_url: str | None,
    record_publications: RecordPublications | None = None,
    on_published: PublishEvent | None = None,
    registry_urls: Collection[str] | None = None,
) -> dict[str, Any]:
    """Publish a listing to every configured registry, or to ``registry_urls``.

    ``registry_urls`` narrows the fan-out to those configured registries, for a
    repair that resends only where a registry diverged; a URL the client is not
    configured for is refused.
    ``listing`` may be a plain dict or a model exposing ``model_dump``.
    Request construction and client behavior are injected so the helper
    stays independent of a concrete registry-client package.
    """
    listing_dict = _listing_to_dict(listing)
    listing_id = _listing_id(listing, listing_dict)

    if not enabled:
        return {"status": "disabled", "listing_id": listing_id}

    listing_resource = ensure_json_obj(listing_dict.get("listing_resource"), {})
    accepted_escrows = ensure_json_obj(listing_dict.get("accepted_escrows"), [])
    settlement_options = ensure_json_obj(listing_dict.get("settlement_options"), [])
    demands = ensure_json_obj(listing_dict.get("demands"), [])
    max_duration_seconds = listing_dict.get("max_duration_seconds")

    try:
        listing_storefront_url = listing_dict.get("storefront_url")
        if not isinstance(listing_storefront_url, str) or not listing_storefront_url:
            raise ValueError("listing storefront_url is required for publication")
        if storefront_url is not None and listing_storefront_url != storefront_url:
            raise ValueError(
                "listing storefront_url differs from configured storefront URL"
            )
        async with registry_client_factory() as registry_client:
            extra_terms = ensure_json_obj(listing_dict.get("publication_terms"), {})
            request = listing_request_factory(
                **({"extra": extra_terms} if extra_terms else {}),
                listing_id=listing_id,
                listing_resource=listing_resource,
                accepted_escrows=accepted_escrows,
                settlement_options=settlement_options,
                demands=demands,
                max_duration_seconds=max_duration_seconds,
                storefront_url=listing_storefront_url,
            )
            targets = list(registry_client.urls)
            if registry_urls is not None:
                unknown = set(registry_urls).difference(targets)
                if unknown:
                    raise ValueError(
                        "publication targets unconfigured registries: "
                        + ", ".join(sorted(unknown))
                    )
                targets = [url for url in targets if url in set(registry_urls)]
            payloads = {url: request for url in targets}
            results = await registry_client.publish_listing_per_registry(
                payloads=payloads,
            )
        if record_publications is not None:
            await record_publications(listing_id, results)
        if any(r["success"] for r in results):
            logger.info("[REGISTRY] Published listing %s", listing_id)
            if on_published is not None:
                await _maybe_await(
                    on_published(
                        listing_id=listing_id,
                        storefront_url=listing_storefront_url,
                        seller_principal=listing_dict.get("seller_principal"),
                        listing_resource=listing_resource,
                        accepted_escrows=accepted_escrows,
                        settlement_options=settlement_options,
                        demands=demands,
                        max_duration_seconds=max_duration_seconds,
                    )
                )
            return {"status": "published", "listing_id": listing_id}

        first_err = next((r["error"] for r in results if r["error"]), "unknown")
        logger.warning(
            "[REGISTRY] Failed to publish listing %s: %s",
            listing_id,
            first_err,
        )
        return {"status": "error", "listing_id": listing_id, "message": first_err}
    except Exception as exc:
        logger.warning("[REGISTRY] Failed to publish listing %s: %s", listing_id, exc)
        return {"status": "error", "listing_id": listing_id, "message": str(exc)}


async def close_listing_in_registries(
    listing_id: str,
    *,
    enabled: bool,
    registry_client_factory: RegistryClientFactory,
    update_listing_request_factory: UpdateListingRequestFactory,
    select_target_registries: RegistryTargetSelector,
    record_publications: RecordPublications | None = None,
) -> dict[str, Any]:
    """Mark a listing closed in the registries that should receive updates."""
    return await _set_listing_status_in_registries(
        listing_id,
        status="closed",
        enabled=enabled,
        registry_client_factory=registry_client_factory,
        update_listing_request_factory=update_listing_request_factory,
        select_target_registries=select_target_registries,
        record_publications=record_publications,
    )


async def reopen_listing_in_registries(
    listing_id: str,
    *,
    enabled: bool,
    registry_client_factory: RegistryClientFactory,
    update_listing_request_factory: UpdateListingRequestFactory,
    select_target_registries: RegistryTargetSelector,
    record_publications: RecordPublications | None = None,
) -> dict[str, Any]:
    """Mark a listing open again in the registries that should receive updates.

    Republishing a listing a registry already holds updates its payload and
    leaves its status alone, so a listing closed at a registry stays closed
    there until its status is set explicitly.
    """
    return await _set_listing_status_in_registries(
        listing_id,
        status="open",
        enabled=enabled,
        registry_client_factory=registry_client_factory,
        update_listing_request_factory=update_listing_request_factory,
        select_target_registries=select_target_registries,
        record_publications=record_publications,
    )


async def _set_listing_status_in_registries(
    listing_id: str,
    *,
    status: str,
    enabled: bool,
    registry_client_factory: RegistryClientFactory,
    update_listing_request_factory: UpdateListingRequestFactory,
    select_target_registries: RegistryTargetSelector,
    record_publications: RecordPublications | None = None,
) -> dict[str, Any]:
    if not enabled:
        return {
            "status": "skipped",
            "message": "Registry discovery is disabled; order not updated in registry",
            "listing_id": listing_id,
        }

    try:
        async with registry_client_factory() as registry_client:
            target_urls = await select_target_registries(
                listing_id,
                registry_client.urls,
            )
            request = update_listing_request_factory(updates={"status": status})
            payloads = {url: request for url in target_urls}
            results = await registry_client.update_listing_per_registry(
                listing_id=listing_id,
                payloads=payloads,
            )
        if record_publications is not None:
            await record_publications(listing_id, results)
        first_ok = next(
            (r["response"] for r in results if r["success"] and r["response"]),
            None,
        )
        if first_ok:
            return {
                "status": status,
                "message": f"Order {listing_id} marked {status} in registry",
                "listing_id": listing_id,
                "registry_result": first_ok,
            }
        return {
            "status": "error",
            "message": f"Failed to update order {listing_id} in registry",
            "listing_id": listing_id,
        }
    except Exception as exc:
        logger.warning(
            "[REGISTRY] Failed to mark listing %s %s: %s", listing_id, status, exc
        )
        return {
            "status": "error",
            "message": f"Registry update failed for order {listing_id}: {exc}",
            "listing_id": listing_id,
        }


def _listing_to_dict(listing: Any) -> dict[str, Any]:
    if isinstance(listing, dict):
        return listing
    model_dump = getattr(listing, "model_dump", None)
    if callable(model_dump):
        return model_dump(mode="json")
    raise TypeError(f"unsupported listing payload: {type(listing).__name__}")


def _listing_id(listing: Any, listing_dict: dict[str, Any]) -> str:
    direct = getattr(listing, "listing_id", None)
    if isinstance(direct, str) and direct:
        return direct
    value = listing_dict.get("listing_id")
    return value if isinstance(value, str) and value else "unknown"


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value
