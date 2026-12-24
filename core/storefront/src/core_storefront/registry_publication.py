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


def listing_publication_payload(
    listing: Any,
    *,
    listing_request_factory: ListingRequestFactory,
) -> dict[str, Any] | None:
    """The document a publication of ``listing`` sends, as a send records it.

    Built as :func:`publish_listing_to_registries` builds its request and
    serialized as a registry's accepted payload is kept, so a caller can compare
    what a registry last accepted with what would be sent now. Nothing is sent,
    and the document carries no signature, request identity or time: a registry
    client adds those as it sends.
    """
    listing_dict = _listing_to_dict(listing)
    return serialized_payload(
        _listing_request(
            listing_dict,
            listing_id=_listing_id(listing, listing_dict),
            terms=_listing_terms(listing_dict),
            storefront_url=listing_dict.get("storefront_url"),
            listing_request_factory=listing_request_factory,
        )
    )


def serialized_payload(payload: Any) -> dict[str, Any] | None:
    """A registry request's document in the dict form it is recorded in.

    Recognises Pydantic models (``model_dump``), dataclass-style request
    objects from ``registry_client`` (``to_dict``), and plain dicts.
    Returns ``None`` for anything else so the caller can decide whether
    to record a NULL payload or skip the row entirely.
    """
    if payload is None:
        return None
    if isinstance(payload, dict):
        return payload
    dump = getattr(payload, "model_dump", None)
    if callable(dump):
        try:
            return dump(mode="json")
        except Exception:
            try:
                return dump()
            except Exception:
                pass
    # UpdateListingRequest.to_dict() requires the listing_id it signs over;
    # for audit we keep the update fields, not the signed envelope.
    updates = getattr(payload, "updates", None)
    if isinstance(updates, dict):
        return dict(updates)
    to_dict = getattr(payload, "to_dict", None)
    if callable(to_dict):
        try:
            result = to_dict()
            return result if isinstance(result, dict) else None
        except Exception:
            return None
    return None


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

    terms = _listing_terms(listing_dict)

    try:
        listing_storefront_url = listing_dict.get("storefront_url")
        if not isinstance(listing_storefront_url, str) or not listing_storefront_url:
            raise ValueError("listing storefront_url is required for publication")
        if storefront_url is not None and listing_storefront_url != storefront_url:
            raise ValueError(
                "listing storefront_url differs from configured storefront URL"
            )
        async with registry_client_factory() as registry_client:
            request = _listing_request(
                listing_dict,
                listing_id=listing_id,
                terms=terms,
                storefront_url=listing_storefront_url,
                listing_request_factory=listing_request_factory,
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
                        **terms,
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


def _listing_terms(listing_dict: dict[str, Any]) -> dict[str, Any]:
    """A listing's published terms, its JSON columns decoded."""
    return {
        "listing_resource": ensure_json_obj(listing_dict.get("listing_resource"), {}),
        "accepted_escrows": ensure_json_obj(listing_dict.get("accepted_escrows"), []),
        "settlement_options": ensure_json_obj(
            listing_dict.get("settlement_options"), []
        ),
        "demands": ensure_json_obj(listing_dict.get("demands"), []),
        "max_duration_seconds": listing_dict.get("max_duration_seconds"),
    }


def _listing_request(
    listing_dict: dict[str, Any],
    *,
    listing_id: str,
    terms: dict[str, Any],
    storefront_url: Any,
    listing_request_factory: ListingRequestFactory,
) -> Any:
    extra_terms = ensure_json_obj(listing_dict.get("publication_terms"), {})
    return listing_request_factory(
        **({"extra": extra_terms} if extra_terms else {}),
        listing_id=listing_id,
        **terms,
        storefront_url=storefront_url,
    )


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
