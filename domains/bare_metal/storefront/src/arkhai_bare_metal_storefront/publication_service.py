"""Bare-metal hooks and configuration composed onto kit-owned publication.

The kit runtime persists nothing a registry has not first been given a local
record for: a listing and its binding are written before any registry is told,
closes and reopens change the local listing first, and every registry outcome
is recorded so a later pass converges a registry that missed one. See
openspec/specs/storefront-publication/spec.md, "Registries converge on each
listing's local status".
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from arkhai_bare_metal import BARE_METAL_OFFERING_MODE, published_listing_resource
from core_storefront.multi_registry_client import (
    MultiRegistryClient,
    RegistryAuthorityTrust,
)
from market_capacity_publication import (
    CapacityBindingError,
    ListingLocks,
    PublicationBinding,
    PublicationCandidate,
    PublicationRuntime,
)
from market_config.registry_url import lookup_registry_auth
from market_identity import Identity, Signer
from registry_client import (
    ListingRequest,
    RegistryClient,
    RegistryClientError,
    UpdateListingRequest,
)

from .listing_binding import bare_metal_listing_binding
from .sqlite_client import SQLiteClient

RegistryClientFactory = Callable[[], Any]


def _listing_resource(listing: Mapping[str, Any]) -> Mapping[str, Any]:
    raw = listing.get("listing_resource")
    value = json.loads(raw) if isinstance(raw, str) else raw
    return value if isinstance(value, Mapping) else {}


class BareMetalPublicationHooks:
    """Bare-metal candidate check, durable binding lookup, and the publisher
    and offering mode the kit runtime's registry sweep reads."""

    def __init__(self, sqlite_client: SQLiteClient, *, publisher: Identity) -> None:
        self._db = sqlite_client
        self._publisher = publisher

    def registry_publisher(self) -> Identity:
        return self._publisher

    def served_offering_modes(self) -> Collection[str]:
        """The dedicated bare-metal storefront publishes bare-metal listings
        alone, so a listing of another mode under its principal is left open."""
        return (BARE_METAL_OFFERING_MODE,)

    def validate_candidate(
        self, candidate: PublicationCandidate[dict[str, Any]]
    ) -> None:
        offering_mode = _listing_resource(candidate.payload).get("offering_mode")
        if offering_mode != candidate.binding.offering_mode:
            raise CapacityBindingError(
                "bare-metal listing_resource offering_mode does not match its "
                "capacity binding"
            )

    async def binding_for_listing(self, listing_id: str) -> PublicationBinding | None:
        return await bare_metal_listing_binding(self._db, listing_id)

    async def publication_candidate(
        self, listing: dict[str, Any]
    ) -> PublicationCandidate[dict[str, Any]]:
        return await bare_metal_publication_candidate(self._db, str(listing["listing_id"]))


async def bare_metal_publication_candidate(
    sqlite_client: SQLiteClient,
    listing_id: str,
) -> PublicationCandidate[dict[str, Any]]:
    """The persisted listing, as the kit runtime publishes it, with its binding.

    Every path that publishes -- first publication, refresh, reopen, and
    registry repair -- builds its payload here, so each sends the same document.
    """
    binding = await bare_metal_listing_binding(sqlite_client, listing_id)
    listing = await sqlite_client.load_listing(listing_id=listing_id)
    if binding is None or listing is None:
        raise CapacityBindingError(
            f"listing {listing_id!r} has no complete durable capacity binding"
        )
    resource, pricing = published_listing_resource({
        name: value for name, value in _listing_resource(listing).items()
        if name not in ("max_duration_seconds", "available_until_utc")
    })
    terms: dict[str, Any] = {"pricing": pricing} if pricing is not None else {}
    if listing.get("available_until_utc") is not None:
        terms["available_until_utc"] = listing["available_until_utc"]
    payload = {
        **listing,
        "listing_resource": resource,
        # Carried opaquely by core publication as top-level terms beside the
        # common fields, so no registry or core code names a price or a bound.
        "publication_terms": terms,
    }
    return PublicationCandidate(listing_id, binding, payload)


def build_publication_runtime(
    sqlite_client: SQLiteClient,
    registry_client_factory: RegistryClientFactory,
    *,
    registry_urls: Sequence[str],
    storefront_url: str,
    publisher: Identity,
    operator_sends: ListingLocks | None = None,
) -> PublicationRuntime[dict[str, Any]]:
    """Compose the bare-metal hooks with the injected registry transport.

    ``publisher`` is the principal the storefront signs its publications with.
    ``operator_sends`` is the storefront's listing locks in ``operator``
    approval mode, under which each listing's sends take turns. A bare-metal
    listing is never withheld from the registries.
    """
    return PublicationRuntime(
        repository=sqlite_client,
        hooks=BareMetalPublicationHooks(sqlite_client, publisher=publisher),
        enabled=True,
        registry_urls=tuple(registry_urls),
        registry_client_factory=registry_client_factory,
        listing_request_factory=ListingRequest,
        update_listing_request_factory=UpdateListingRequest,
        storefront_url=storefront_url,
        operator_sends=operator_sends,
    )


@dataclass(frozen=True)
class BareMetalRegistryConfiguration:
    """Every registry a bare-metal storefront publishes to, each with its pin.

    ``authorities`` maps each configured registry URL, normalized and in
    configured order, to the authority and principals its responses must carry.
    ``auth`` maps a URL to the bearer token that registry requires, sent beside
    the signature; a registry without one gets no ``Authorization`` header.
    Publication and status both look a token up by normalized URL, so they agree
    however its key is spelled. Tokens are kept out of the repr.
    """

    authorities: Mapping[str, RegistryAuthorityTrust]
    auth: Mapping[str, str] = field(default_factory=dict, repr=False)

    @property
    def urls(self) -> tuple[str, ...]:
        return tuple(self.authorities)

    def client_factory(self, signer: Signer) -> RegistryClientFactory:
        """A fan-out over every configured registry, opened per operation."""

        def factory() -> MultiRegistryClient:
            return MultiRegistryClient(
                list(self.urls),
                signer=signer,
                caller_role="seller",
                expected_registries=dict(self.authorities),
                auth=dict(self.auth),
            )

        return factory

    async def reachability(
        self,
        signer: Signer,
        *,
        timeout: float = 2.0,
        transport: Any | None = None,
    ) -> str:
        """``ok`` when every registry answers a signed health read, else why the
        first that does not.

        Read for the administrator's status, never the ``/health`` probe: it
        makes a network call per registry, and the timeout keeps the status
        route fast while one is down.
        """
        for url, trust in self.authorities.items():
            try:
                async with RegistryClient(
                    url,
                    signer=signer,
                    caller_role="seller",
                    expected_registries=trust.principals,
                    registry_authority=trust.authority,
                    timeout=timeout,
                    transport=transport,
                    api_key=lookup_registry_auth(self.auth, url),
                ) as client:
                    await client.get_health()
            except RegistryClientError as exc:
                return f"http_{exc.status_code}"
            except Exception as exc:
                return f"error: {type(exc).__name__}"
        return "ok"


__all__ = [
    "BareMetalPublicationHooks",
    "BareMetalRegistryConfiguration",
    "bare_metal_publication_candidate",
    "build_publication_runtime",
]
