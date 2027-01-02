"""Fan-in/fan-out wrapper over N RegistryClients.

The marketplace treats "registry" as a role rather than a canonical
service: providers may run private registries for their own listings,
public registries may exist alongside them, and a buyer's discovery
is the *union* of every registry it's configured to consult. The
seller side is symmetric — a published listing should appear in every
registry the seller decided to broadcast to, so the union seen by
buyers stays complete even if one registry is offline.

This module exposes ``MultiRegistryClient``, an async context manager over the
listing operations of ``registry_client.RegistryClient``. It takes and returns
listings as the JSON objects the registries do:

  * **Reads** (``list_listings``, ``get_listing``) fan in across every
    configured registry concurrently. Per-registry failures are swallowed
    with a warning so one dead registry doesn't gate the whole discovery
    pass. ``list_publisher_listings_per_registry`` and ``get_descriptors``
    instead keep each registry's answer apart, a failure included.

  * **Writes** (``publish_listing``, ``update_listing``,
    ``delete_listing``) fan out concurrently. The call succeeds when
    *at least one* registry accepts the write — partial failures are
    logged. Callers that need stricter convergence should layer a
    reconcile loop on top.

Every underlying client receives the storefront signer, the exact ``seller``
caller role, and the separately configured public authority pin for that URL.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any, TypedDict

from market_core import RegistryDescriptor
from market_identity import Identity, Signer, TrustedIdentitySet
from registry_client import RefusalError, RegistryClient, signed_client
from registry_client.generated.models.listing_update import ListingUpdate

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RegistryAuthorityTrust:
    """Stable registry authority name and its bounded rotation trust set."""

    authority: str
    principals: TrustedIdentitySet

    def __post_init__(self) -> None:
        if not isinstance(self.authority, str) or not self.authority.strip():
            raise ValueError("registry authority name must be non-empty text")
        if not isinstance(self.principals, TrustedIdentitySet):
            raise TypeError("registry authority principals must be a TrustedIdentitySet")


class PublishResult(TypedDict):
    """Per-registry outcome of a fan-out write.

    Returned by the per-registry write methods so callers can persist
    a ``publications`` row reflecting the actual shape of the payload
    sent to each registry: ``payload`` is that payload.
    """
    registry_url: str
    success: bool
    response: dict | None
    error: str | None
    payload: dict | None
    registry_assigned_id: str | None


@dataclass(frozen=True, slots=True)
class RegistryListings:
    """One registry's answer to a per-registry listing read.

    ``listings`` holds every listing the registry returned, across every page,
    or is ``None`` when the registry could not be read to the end: a failure on
    any page leaves an incomplete set, from which nothing about the listings
    the registry does not hold may be concluded.
    """

    registry_url: str
    listings: tuple[dict[str, Any], ...] | None
    error: str | None = None

    @property
    def reachable(self) -> bool:
        return self.listings is not None


#: The largest page the registry's listing query serves.
REGISTRY_PAGE_LIMIT = 200


class MultiRegistryClient:
    """Async context manager that fans calls out over N RegistryClients."""

    def __init__(
        self,
        urls: list[str],
        *,
        signer: Signer,
        caller_role: str,
        expected_registries: Mapping[str, RegistryAuthorityTrust],
        timeout: float | None = None,
        auth: dict[str, str] | None = None,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        """``client_factory`` builds each registry's client, called as
        :func:`registry_client.signed_client` is, with the registry's URL and the
        keyword arguments this wrapper resolves for it; unset, it is that function.
        A test supplies another to stand in for the registries."""
        # Preserve order for log readability and deterministic dedupe
        # tiebreaks (first-seen wins).
        self._urls: list[str] = list(urls)
        self._clients: list[RegistryClient] = []
        # Per-call deadline; ``None`` means no deadline (rely on the
        # underlying httpx client's own timeouts). When set, every
        # fan-in / fan-out call is wrapped in ``asyncio.wait_for`` so
        # one slow registry can't extend the wall time.
        self._timeout = timeout
        # Per-URL bearer tokens. URLs without an entry get no
        # Authorization header on their underlying RegistryClient.
        # Look up via the URL-normalizing helper so trailing-slash and
        # case mismatches between [registry] urls and [registry.auth]
        # keys don't silently drop the token.
        self._auth: dict[str, str] = dict(auth or {})
        self._signer = signer
        if caller_role != "seller":
            raise ValueError("storefront registry caller_role must be 'seller'")
        from market_config.registry_url import normalize_registry_url
        if any(not isinstance(url, str) or not url.strip() for url in self._urls):
            raise ValueError("configured registry URLs must be non-empty text")
        normalized_urls = [normalize_registry_url(url) for url in self._urls]
        if len(set(normalized_urls)) != len(normalized_urls):
            raise ValueError("configured registry URLs must be unique after normalization")

        normalized_expected: dict[str, RegistryAuthorityTrust] = {}
        for raw_url, trust in expected_registries.items():
            if not isinstance(raw_url, str) or not raw_url.strip():
                raise ValueError("registry authority URL must be non-empty text")
            if not isinstance(trust, RegistryAuthorityTrust):
                raise TypeError(
                    "expected registry authority must be a RegistryAuthorityTrust"
                )
            normalized_url = normalize_registry_url(raw_url)
            if normalized_url in normalized_expected:
                raise ValueError(
                    f"duplicate expected registry authority for {normalized_url!r}"
                )
            normalized_expected[normalized_url] = trust
        missing = [
            url
            for url in self._urls
            if normalize_registry_url(url) not in normalized_expected
        ]
        if missing:
            raise ValueError(
                f"missing expected registry authority for {missing!r}"
            )
        self._caller_role = caller_role
        self._expected_registries = normalized_expected
        self._client_factory = client_factory

    @property
    def urls(self) -> list[str]:
        return list(self._urls)

    async def __aenter__(self) -> "MultiRegistryClient":
        from market_config.registry_url import (
            lookup_registry_auth,
            normalize_registry_url,
        )
        for url in self._urls:
            trust = self._expected_registries[normalize_registry_url(url)]
            client = (self._client_factory or signed_client)(
                url,
                api_key=lookup_registry_auth(self._auth, url),
                signer=self._signer,
                role=self._caller_role,
                trusted=trust.principals,
            )
            await client.__aenter__()
            self._clients.append(client)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        # Close every client even if one fails on close.
        errors: list[BaseException] = []
        for c in self._clients:
            try:
                await c.__aexit__(exc_type, exc, tb)
            except BaseException as e:
                errors.append(e)
        self._clients = []
        if errors and exc is None:
            raise errors[0]

    def _bound(self, coro):
        """Wrap a coroutine with the configured per-call deadline.

        Falls through unchanged when no timeout is set; otherwise
        ``asyncio.TimeoutError`` is raised by the wrapped task at the
        deadline and gets caught + logged like any other per-registry
        failure.
        """
        if self._timeout is None:
            return coro
        return asyncio.wait_for(coro, timeout=self._timeout)

    # ------------------------------------------------------------------
    # Reads — fan-in
    # ------------------------------------------------------------------

    async def get_descriptors(
        self, registries: Collection[str] | None = None
    ) -> dict[str, RegistryDescriptor | None]:
        """Read signed descriptors independently under each registry's pin.

        ``registries`` selects the registries to read, named as :attr:`urls`
        names them; only those are read and returned, in configured order.
        Absent, every configured registry is, and an empty selection reads
        none.

        A selection naming a registry that is not configured, or a string
        given in place of a collection, is refused with :class:`ValueError`
        before anything is read. Membership is exact, so an unknown name would
        otherwise match nothing and be silently skipped, and a string would
        select every configured URL contained in it; either answer would read
        as a complete read of the registries the caller meant.
        """
        if registries is not None:
            if isinstance(registries, str):
                raise ValueError(
                    "registries must be a collection of registry URLs, not a string"
                )
            unknown = [url for url in registries if url not in self._urls]
            if unknown:
                raise ValueError(
                    f"registries names registries that are not configured: {unknown!r}"
                )
        selected = [
            (url, client)
            for url, client in zip(self._urls, self._clients)
            if registries is None or url in registries
        ]
        results = await asyncio.gather(
            *(self._bound(client.read_descriptor()) for _url, client in selected),
            return_exceptions=True,
        )
        descriptors: dict[str, RegistryDescriptor | None] = {}
        for (url, _client), result in zip(selected, results):
            if isinstance(result, BaseException):
                logger.warning(
                    "registry descriptor unavailable for %s (%s)", url, type(result).__name__
                )
                descriptors[url] = None
            else:
                descriptors[url] = result
        return descriptors

    async def list_publisher_listings_per_registry(
        self,
        principal: Identity,
        *,
        status: str = "open",
        page_size: int = REGISTRY_PAGE_LIMIT,
    ) -> list[RegistryListings]:
        """Every listing each registry holds under ``principal``, per registry.

        One :class:`RegistryListings` per configured registry, in configured
        order. Each registry is paged to completion, so its result is the whole
        set it held when read; a registry that fails on any page, the first or a
        later one, is returned unreachable rather than as the pages it answered.
        Registries are read concurrently, and the configured per-call deadline
        bounds each registry's whole read.
        """
        if page_size < 1:
            raise ValueError("page_size must be at least 1")
        results = await asyncio.gather(
            *(
                self._bound(
                    _read_every_page(
                        client, principal, status=status, page_size=page_size
                    )
                )
                for client in self._clients
            ),
            return_exceptions=True,
        )
        per_registry: list[RegistryListings] = []
        for url, result in zip(self._urls, results):
            if isinstance(result, BaseException):
                logger.warning(
                    "[MULTI_REGISTRY] %s publisher listing read failed: %s", url, result
                )
                per_registry.append(
                    RegistryListings(
                        registry_url=url,
                        listings=None,
                        error=str(result) or type(result).__name__,
                    )
                )
            else:
                per_registry.append(RegistryListings(registry_url=url, listings=result))
        return per_registry

    async def list_listings(self, **search: Any) -> list[dict[str, Any]]:
        """Concurrent ``list_listings`` over every registry; merged and
        deduped by ``listing_id``.

        ``search`` is what :meth:`RegistryClient.list_listings` takes. A registry
        that errors out is logged and skipped — the merge proceeds with whatever
        remaining registries returned.
        """
        results = await asyncio.gather(
            *[self._bound(c.list_listings(**search)) for c in self._clients],
            return_exceptions=True,
        )
        merged: dict[str, dict[str, Any]] = {}
        for url, result in zip(self._urls, results):
            if isinstance(result, BaseException):
                logger.warning(
                    "[MULTI_REGISTRY] %s list_listings failed: %s", url, result,
                )
                continue
            for listing in result.items:
                # First-seen wins; registries are queried in config
                # order so the operator's preferred registry can take
                # precedence implicitly.
                merged.setdefault(listing.listing_id, listing.to_dict())
        return list(merged.values())

    async def get_listing(self, listing_id: str) -> dict[str, Any]:
        """Race every registry; return the first hit. Raises 404 only
        when *every* registry returned 404; other transport errors
        bubble up if no registry produced a hit."""
        if not self._clients:
            raise RefusalError("no registries configured", operation_id="get_listing", status=404)
        tasks = [
            asyncio.create_task(self._bound(c.get_listing(listing_id)))
            for c in self._clients
        ]
        not_found: RefusalError | None = None
        last_other: BaseException | None = None
        try:
            for completed in asyncio.as_completed(tasks):
                try:
                    return (await completed).listing.to_dict()
                except RefusalError as exc:
                    if exc.status == 404 and exc.unverified is None:
                        not_found = exc
                    else:
                        last_other = exc
                except BaseException as exc:
                    last_other = exc
        finally:
            for t in tasks:
                if not t.done():
                    t.cancel()
        failure = last_other or not_found
        assert failure is not None
        raise failure

    # ------------------------------------------------------------------
    # Writes — fan-out, best-effort
    # ------------------------------------------------------------------

    async def publish_listing(self, *, listing: dict[str, Any]) -> dict:
        """Fan out the same signed-principal listing to every registry."""
        payloads = {url: listing for url in self._urls}
        results = await self.publish_listing_per_registry(payloads=payloads)
        return _first_ok_response(results, op="publish_listing")

    async def update_listing(
        self,
        *,
        listing_id: str,
        request: dict[str, Any],
    ) -> dict:
        """Fan out the same ``request`` to every configured registry."""
        payloads = {url: request for url in self._urls}
        results = await self.update_listing_per_registry(
            listing_id=listing_id,
            payloads=payloads,
        )
        return _first_ok_response(results, op="update_listing")

    async def delete_listing(self, *, listing_id: str) -> None:
        """Fan out a delete under the injected signer."""
        results = await self.delete_listing_per_registry(
            listing_id=listing_id,
            registry_urls=self._urls,
        )
        if not any(r["success"] for r in results):
            raise RuntimeError(
                f"delete_listing failed for all {len(results)} registries"
            )

    async def publish_listing_per_registry(
        self,
        *,
        payloads: dict[str, dict[str, Any]],
    ) -> list[PublishResult]:
        """Publish a (possibly distinct) listing payload to each
        registry independently. Returns one :class:`PublishResult` per entry
        in ``payloads`` — including failures, so the caller can record a
        ``publications`` row for every attempt.

        Only registries present in this client's configured URLs are
        contacted; entries in ``payloads`` for unknown URLs are returned
        as failures with ``error="registry not configured"``.
        """
        return await self._fanout_per_registry(
            "publish_listing",
            payloads,
            lambda client, payload: client.publish_listing(payload),
        )

    async def update_listing_per_registry(
        self,
        *,
        listing_id: str,
        payloads: dict[str, dict[str, Any]],
    ) -> list[PublishResult]:
        """Update a listing with per-registry request payloads. Same
        semantics as :meth:`publish_listing_per_registry`."""
        return await self._fanout_per_registry(
            "update_listing",
            payloads,
            lambda client, payload: client.update_listing(listing_id, ListingUpdate(**payload)),
        )

    async def delete_listing_per_registry(
        self,
        *,
        listing_id: str,
        registry_urls: list[str],
    ) -> list[PublishResult]:
        """Delete a listing from a specific subset of registries (typically
        the ones recorded in the ``publications`` table for this listing).
        Returns one :class:`PublishResult` per requested URL."""
        # delete has no payload, but the per-registry contract carries one
        # placeholder per URL so callers see the same result shape.
        synthetic: dict[str, dict[str, Any]] = {url: {} for url in registry_urls}
        return await self._fanout_per_registry(
            "delete_listing",
            synthetic,
            lambda client, _payload: client.delete_listing(listing_id),
        )

    async def _fanout_per_registry(
        self,
        op_name: str,
        payloads: dict[str, dict[str, Any]],
        call,
    ) -> list[PublishResult]:
        """Shared fan-out machinery for the per-registry write methods.

        Builds an ordered :class:`PublishResult` list — one per entry in
        ``payloads`` — preserving the input dict's iteration order so
        callers can match results to inputs positionally. URLs that
        aren't configured on this client are recorded as failures
        without making a network call.
        """
        url_to_client = dict(zip(self._urls, self._clients))
        results: list[PublishResult] = []
        coro_indices: list[int] = []
        coros: list[Any] = []

        for url, payload in payloads.items():
            client = url_to_client.get(url)
            if client is None:
                results.append(PublishResult(
                    registry_url=url,
                    success=False,
                    response=None,
                    error="registry not configured",
                    payload=payload,
                    registry_assigned_id=None,
                ))
                continue
            results.append(PublishResult(
                registry_url=url,
                success=False,
                response=None,
                error=None,
                payload=payload,
                registry_assigned_id=None,
            ))
            coro_indices.append(len(results) - 1)
            coros.append(self._bound(call(client, payload)))

        if coros:
            outcomes = await asyncio.gather(*coros, return_exceptions=True)
            for idx, outcome in zip(coro_indices, outcomes):
                url = results[idx]["registry_url"]
                if isinstance(outcome, BaseException):
                    logger.warning(
                        "[MULTI_REGISTRY] %s %s failed: %s", url, op_name, outcome,
                    )
                    results[idx] = PublishResult(
                        registry_url=url,
                        success=False,
                        response=None,
                        error=str(outcome),
                        payload=results[idx]["payload"],
                        registry_assigned_id=None,
                    )
                else:
                    # A deletion is answered with nothing.
                    response = None if outcome is None else outcome.to_dict()
                    results[idx] = PublishResult(
                        registry_url=url,
                        success=True,
                        response=response,
                        error=None,
                        payload=results[idx]["payload"],
                        registry_assigned_id=None if outcome is None else outcome.listing_id,
                    )

        return results


async def _read_every_page(
    client: RegistryClient,
    principal: Identity,
    *,
    status: str,
    page_size: int,
) -> tuple[dict[str, Any], ...]:
    """Every listing one registry returns under ``principal``, page by page.

    A page shorter than ``page_size`` is the last. A failure on any page
    propagates, so a caller never mistakes the pages before it for the whole.
    """
    listings: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = await client.list_listings(
            status=status,
            publisher_scheme=principal.scheme.value,
            publisher_identifier=principal.identifier,
            limit=page_size,
            offset=offset,
        )
        listings.extend(listing.to_dict() for listing in page.items)
        if len(page.items) < page_size:
            return tuple(listings)
        offset += len(page.items)


def _first_ok_response(results: list[PublishResult], *, op: str) -> dict:
    """Return the first successful response dict or raise if all failed.

    Uniform fan-out writes expose the same response shape as one registry;
    callers needing the complete outcome set use the per-registry methods.
    """
    for r in results:
        if r["success"] and r["response"] is not None:
            return r["response"]
    raise RuntimeError(f"{op} failed for all {len(results)} registries")
