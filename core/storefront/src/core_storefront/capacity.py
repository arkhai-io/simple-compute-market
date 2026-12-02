"""Site-authority capacity client contract.

In the target topology
(docs/development/ARCHITECTURE.md, "Site authority")
the storefront does not own capacity: a per-site *site authority* keeps
the authoritative resource ledger (hosts, reservations, lease timing) and
the storefront reaches it only through this client interface —

- an advisory availability ``snapshot`` at negotiation-round start,
- an authoritative check-and-``reserve`` at fulfillment time (with an
  optional TTL for two-phase reserve),
- ``commit``/``activate_lease``/``release``/``truncate_lease`` for the
  reservation lifecycle, and
- anonymous, versioned capacity-change events that drive each
  storefront's derived-listing reconciliation (a *different*
  storefront's sale must also invalidate your listings, so closure
  cannot stay inline-after-own-reservation).

Core owns only the contract: the method shapes, the event carrier, and
the in-process subscription mechanics. Every payload is a
resource-domain dict whose vocabulary the implementation defines — core
stays schema-free. The first implementation is an embedded adapter over
the storefront's own tables (single-storefront deployments); the
boundary becomes a real service the moment two storefronts sell from
the same pool.
"""

from __future__ import annotations

import itertools
import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Mapping, Protocol, runtime_checkable

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CapacityDelta:
    """Anonymous capacity-change notification.

    Carries *that* availability changed and where — never whose deal
    caused it (deal context is point-to-point, not pub/sub; broadcasting
    it would leak one buyer's activity to every subscribed storefront).
    ``version`` increases monotonically per event source so subscribers
    can detect gaps and fall back to a full snapshot resync; with
    multiple sites aggregated, ``(site, version)`` is the unique key —
    versions from different sites are unrelated sequences.
    """

    kind: str  # "reserved" | "committed" | "released" | "lease_truncated" | "capacity_changed"
    version: int
    resource_id: str | None = None
    pool_id: str | None = None
    site: str | None = None  # which site authority's ledger moved


CapacitySubscriber = Callable[[CapacityDelta], Awaitable[None]]


@dataclass
class CapacityEventBus:
    """In-process fan-out for capacity deltas.

    Subscriber failures are logged and swallowed: a listing-reconcile
    error must not roll back or fail the reservation that triggered it
    (same stance as today's inline closure, which is best-effort).
    """

    _subscribers: list[CapacitySubscriber] = field(default_factory=list)
    _versions: "itertools.count[int]" = field(
        default_factory=lambda: itertools.count(1),
    )

    def subscribe(self, subscriber: CapacitySubscriber) -> Callable[[], None]:
        self._subscribers.append(subscriber)

        def _unsubscribe() -> None:
            try:
                self._subscribers.remove(subscriber)
            except ValueError:
                pass

        return _unsubscribe

    def next_version(self) -> int:
        return next(self._versions)

    async def emit(self, delta: CapacityDelta) -> None:
        for subscriber in list(self._subscribers):
            try:
                await subscriber(delta)
            except Exception as exc:
                logger.warning(
                    "[CAPACITY] subscriber %r failed on %s delta (resource=%s): %s",
                    getattr(subscriber, "__name__", subscriber),
                    delta.kind,
                    delta.resource_id,
                    exc,
                )


@runtime_checkable
class SiteCapacityAuthority(Protocol):
    """What a storefront may ask of one site authority, over its own
    per-site HTTP client (``kit/site-client``'s ``SiteCapacityClient``).

    Deliberately excludes ``subscribe()``: a per-site authority client
    has no local event bus of its own to subscribe against -- capacity
    deltas reach a storefront only through the event-feed poller into
    the aggregate's own bus (``CapacityClient``, below). ``claim`` and
    ``deal_ref`` are opaque mappings: the claim speaks the site's
    resource-domain vocabulary (e.g. required attributes), the deal ref
    carries the storefront's bookkeeping keys, recorded on the
    reservation at reserve time so deal-scoped events can be routed back
    to the owning storefront.
    """

    async def snapshot(self) -> list[dict[str, Any]]:
        """Advisory availability view for negotiation-time policy input."""
        ...

    async def probe(
        self,
        *,
        claim: Mapping[str, Any] | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Dry-run match for ``claim`` — consumes nothing."""
        ...

    async def reserve(
        self,
        *,
        placement_key: str,
        claim: Mapping[str, Any] | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        ttl_seconds: float | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Atomically check-and-reserve capacity matching ``claim``.

        ``placement_key`` names the one placement this reserve makes: a repeat
        under it returns the reservation the authority recorded for it, in its
        current state. Returns the reservation payload, or None when nothing
        matches.
        ``ttl_seconds`` requests a soft hold that auto-expires unless
        committed (two-phase reserve). ``lease_start_utc`` omitted means
        "now"; when ``lease_duration_seconds`` is supplied, matching is
        against that requested lease window instead of current availability.
        """
        ...

    async def commit(
        self,
        *,
        resource_id: str | None = None,
        capacity_reservation_id: str | None = None,
        lease_start_utc: str | None = None,
        lease_end_utc: str | None = None,
        idempotency_ref: str | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        delivery_deadline_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Confirm a reservation into an active lease; the reservation as recorded.

        The returned reservation carries the window the authority recorded,
        which is not always the one named: a repeat commit leaves the window
        the first one recorded. ``deal_ref`` correlates the reservation with
        its deal; an escrow it names is recorded where the reservation has
        none. ``delivery_deadline_seconds`` is the deal's accepted delivery
        deadline, omitted where it accepted none; the authority may refuse a
        first commit whose deadline exceeds what it allows.

        ``resource_id`` is optional: the opaque capacity-reservation
        boundary does not guarantee a caller has one (``reserve()``'s
        response does not carry it), and ``capacity_reservation_id`` alone
        is sufficient to identify which reservation to commit.
        """
        ...

    async def release(
        self,
        *,
        capacity_reservation_id: str,
    ) -> dict[str, Any] | None:
        """Return a held/leased reservation's capacity to the pool."""
        ...

    async def truncate_lease(
        self,
        *,
        capacity_reservation_id: str,
        lease_end_utc: str,
    ) -> dict[str, Any] | None:
        """End a lease early (settlement lifecycle decided the deal is over)."""
        ...

    async def activate_lease(
        self,
        *,
        capacity_reservation_id: str,
    ) -> dict[str, Any] | None:
        """Record that a lease began running; the reservation as the site recorded it.

        Named by the reservation alone: the instant is the authority's, and a
        retry returns the instant first recorded. A reservation the authority
        does not hold, or one it refuses to activate, is an error.
        """
        ...


@runtime_checkable
class CapacityClient(SiteCapacityAuthority, Protocol):
    """What a storefront's aggregate capacity client exposes: every
    ``SiteCapacityAuthority`` operation, plus a local subscription point
    for capacity deltas. Only ``AggregateCapacityClient`` implements this
    full protocol today -- a per-site client has no bus of its own to
    subscribe against (see ``SiteCapacityAuthority``).
    """

    def subscribe(self, subscriber: CapacitySubscriber) -> Callable[[], None]:
        """Register for capacity deltas; returns an unsubscribe handle."""
        ...
