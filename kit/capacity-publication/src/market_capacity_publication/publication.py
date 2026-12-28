"""Schema-opaque listing publication and capacity reconciliation mechanics.

A runtime given a storefront's :class:`~.listing_locks.ListingLocks` publishes
as an ``operator``-approval storefront does: each listing's sends take turns,
a send carries the listing as stored once its turn comes, every publication is
recorded failed before its first request, and convergence also resends a
listing to a registry whose last accepted document differs from what the
listing would publish now. Without them it compares recorded outcomes alone.
"""

from __future__ import annotations
import json
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

from core_storefront.registry_publication import (
    close_listing_in_registries,
    listing_publication_payload,
    publish_listing_to_registries,
    reopen_listing_in_registries,
)
from core_storefront.sqlite_client import SellerClosedListingError

from .capacity import CapacityBindingError, PublicationBinding
from .listing_locks import ListingLocks

logger = logging.getLogger(__name__)

PayloadT = TypeVar("PayloadT")

_CLOSED_BY_VALUES = frozenset({"seller", "reconciliation"})


@dataclass(frozen=True, slots=True)
class PublicationCandidate(Generic[PayloadT]):
    """One domain-derived listing with its exact durable binding.

    The binding may be capacity-backed or unbacked; publication treats it as an
    identity token and never asks it an availability question.
    """

    listing_id: str
    binding: PublicationBinding
    payload: PayloadT

    def __post_init__(self) -> None:
        if not isinstance(self.listing_id, str) or not self.listing_id.strip():
            raise ValueError("publication listing_id must be non-empty")
        object.__setattr__(self, "listing_id", self.listing_id.strip())


@dataclass(frozen=True, slots=True)
class BoundListing:
    listing_id: str
    binding: PublicationBinding

    def __post_init__(self) -> None:
        if not isinstance(self.listing_id, str) or not self.listing_id.strip():
            raise ValueError("bound listing_id must be non-empty")
        object.__setattr__(self, "listing_id", self.listing_id.strip())


@dataclass(frozen=True, slots=True)
class ReconciliationPlan(Generic[PayloadT]):
    """Domain decisions executed by the kit-owned close/reopen lifecycle.

    Every close in a plan is a reconciliation close.
    """

    close: tuple[BoundListing, ...] = ()
    reopen: tuple[PublicationCandidate[PayloadT], ...] = ()


class PublicationRepository(Protocol):
    async def update_listing(
        self,
        *,
        listing_id: str,
        status: str,
        closed_by: str | None = None,
        reopened_by: str | None = None,
    ) -> Any: ...
    async def load_publications(self, *, listing_id: str) -> list[dict[str, Any]]: ...
    async def load_listing(self, *, listing_id: str) -> dict[str, Any] | None: ...
    async def list_publication_divergence(
        self, *, registry_urls: Sequence[str]
    ) -> list[dict[str, Any]]: ...
    async def upsert_publication(
        self,
        *,
        listing_id: str,
        registry_url: str,
        payload: Any,
        status: str,
        registry_assigned_id: str | None,
        last_error: str | None,
        published_payload: Any = None,
    ) -> Any: ...
    async def open_listing_ids(self) -> Collection[str]: ...
    async def load_published_payloads(
        self, *, listing_id: str
    ) -> dict[str, dict[str, Any]]:
        """Each registry's last accepted listing document, read by a runtime
        holding listing locks."""
        ...


class PublicationDomainHooks(Protocol[PayloadT]):
    """Schema and persistence hooks retained by a composing domain."""

    def validate_candidate(self, candidate: PublicationCandidate[PayloadT]) -> None: ...

    async def binding_for_listing(
        self, listing_id: str
    ) -> PublicationBinding | None: ...

    async def publication_candidate(
        self, listing: dict[str, Any]
    ) -> PublicationCandidate[PayloadT]:
        """The stored ``listing`` as the domain publishes it, with its binding.

        Registry repair republishes this rather than the stored row: a stored
        view may hold local-only fields or lack derived listing terms, and
        republication replaces a registry's whole document, so a repair built
        any other way would publish different terms from the listing's first
        publication.
        """
        ...

    def registry_publisher(self) -> Any:
        """The principal the storefront publishes under at every registry."""
        ...

    def served_offering_modes(self) -> Collection[str]:
        """Every offering mode the storefront publishes listings of."""
        ...


@dataclass(frozen=True, slots=True)
class RegistryDivergence:
    """A listing whose local status some configured registries do not hold."""

    listing_id: str
    listing_status: str
    registry_urls: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class UnheldListingClose:
    """One registry listing the storefront does not hold open, and its close.

    ``status`` is ``planned`` in a preview, ``closed`` once the registry took
    the close, and ``failed`` when it did not, with the registry's ``error``.
    """

    listing_id: str
    registry_url: str
    status: str
    error: str | None = None


@dataclass(frozen=True, slots=True)
class RegistrySweep:
    """What one sweep closed, or would close, and which registries it could not read."""

    closes: tuple[UnheldListingClose, ...] = ()
    unreachable: tuple[str, ...] = ()


RegistryClientFactory = Callable[[], Any]
RequestFactory = Callable[..., Any]
PublishedEvent = Callable[..., Any]
#: Whether a stored listing is withheld from registries, by its domain's
#: judgement. Convergence sends a withheld listing no publication or reopen, and
#: neither does any send of a runtime holding listing locks.
WithheldListing = Callable[[Mapping[str, Any]], Awaitable[bool]]


def _document(payload: Mapping[str, Any]) -> str:
    """A listing document as JSON values: member order aside, numbers exactly."""
    return json.dumps(payload, sort_keys=True)


class PublicationRuntime(Generic[PayloadT]):
    """Registry fan-out, durable result recording, and close/reopen execution."""

    def __init__(
        self,
        *,
        repository: PublicationRepository,
        hooks: PublicationDomainHooks[PayloadT],
        enabled: bool,
        registry_urls: Sequence[str],
        registry_client_factory: RegistryClientFactory,
        listing_request_factory: RequestFactory,
        update_listing_request_factory: RequestFactory,
        storefront_url: str,
        on_published: PublishedEvent | None = None,
        operator_sends: ListingLocks | None = None,
        withheld: WithheldListing | None = None,
    ) -> None:
        self._repository = repository
        self._hooks = hooks
        self._enabled = bool(enabled)
        self._registry_urls = tuple(registry_urls)
        self._registry_client_factory = registry_client_factory
        self._listing_request_factory = listing_request_factory
        self._update_listing_request_factory = update_listing_request_factory
        self._storefront_url = storefront_url
        self._on_published = on_published
        self._locks = operator_sends
        self._withheld = withheld
        if self._enabled and not self._registry_urls:
            raise ValueError("enabled publication requires at least one registry URL")
        if not isinstance(storefront_url, str) or not storefront_url.strip():
            raise ValueError("publication storefront_url must be non-empty")

    async def publish(
        self,
        candidate: PublicationCandidate[PayloadT],
        *,
        open_status: bool = False,
    ) -> dict[str, Any]:
        """Publish only a candidate whose durable binding matches exactly.

        A runtime holding listing locks sends the listing as stored once its
        turn comes, not ``candidate``'s payload: its close if it has closed,
        and nothing if it is withheld.

        ``open_status`` also sends each registry that accepts the publication
        the listing's open status, which republishing alone does not change.
        """
        await self._require_persisted_binding(candidate.listing_id, candidate.binding)
        self._hooks.validate_candidate(candidate)
        if self._takes_turns:
            return await self._send_stored(
                candidate.listing_id, open_status=open_status
            )
        accepted: set[str] = set()

        async def record(listing_id: str, results: list[dict[str, Any]]) -> None:
            accepted.update(
                result["registry_url"] for result in results if result.get("success")
            )
            await self._record_publications(listing_id, results)

        published = await publish_listing_to_registries(
            candidate.payload,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            listing_request_factory=self._listing_request_factory,
            storefront_url=self._storefront_url,
            record_publications=record,
            on_published=self._on_published,
        )
        if not open_status or published.get("status") != "published":
            return published

        # A registry that refused the publication keeps its failed record, so
        # convergence resends it both.
        async def select(_listing: str, urls: list[str]) -> list[str]:
            return [url for url in urls if url in accepted]

        reopened = await reopen_listing_in_registries(
            candidate.listing_id,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            update_listing_request_factory=self._update_listing_request_factory,
            select_target_registries=select,
            record_publications=self._record_reopens,
        )
        if reopened.get("status") == "error":
            return reopened
        return published

    async def close(
        self, listing: BoundListing, *, closed_by: str
    ) -> dict[str, Any]:
        """Close locally, then at every registry that still records publication.

        ``closed_by`` names who closed the listing, ``seller`` or
        ``reconciliation``. Reconciliation reopens only what reconciliation
        closed, so there is no default: a close that did not say would either
        let a capacity event undo a seller's decision or stop reconciliation
        restoring a listing it withdrew.

        The local close is the durable decision, so a failure there propagates
        before any registry is told: a registry saying closed while the
        storefront still says open is a state neither side can reconcile from.
        A registry that misses the close is recorded as failed and repaired by
        :meth:`converge`, which every publication pass runs.
        """
        if closed_by not in _CLOSED_BY_VALUES:
            raise ValueError(
                f"closed_by must be one of {sorted(_CLOSED_BY_VALUES)}, "
                f"not {closed_by!r}"
            )
        async with self._state(listing.listing_id):
            await self._require_persisted_binding(listing.listing_id, listing.binding)
            await self._repository.update_listing(
                listing_id=listing.listing_id,
                status="closed",
                closed_by=closed_by,
            )
        # The local close has committed, so it never waited for a registry; only
        # telling the registries waits its turn.
        if self._takes_turns:
            return await self._send_stored(listing.listing_id)
        return await close_listing_in_registries(
            listing.listing_id,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            update_listing_request_factory=self._update_listing_request_factory,
            select_target_registries=self._registries_to_target,
            record_publications=self._record_closures,
        )

    async def reopen(
        self,
        candidate: PublicationCandidate[PayloadT],
        *,
        reopened_by: str,
        admitted: Callable[[], Awaitable[bool]] | None = None,
        written: Callable[[], Awaitable[Any]] | None = None,
    ) -> dict[str, Any]:
        """Reopen the exact persisted candidate, then republish it.

        ``reopened_by`` names who is reopening, ``seller`` or
        ``reconciliation``. The repository refuses a reconciliation reopen of a
        listing its seller closed with ``SellerClosedListingError``, before any
        registry is told. ``admitted`` is asked before the local reopen and
        ``written`` runs once it is written, both in one hold of the state lock
        and before any send; where ``admitted`` answers ``False`` nothing is
        written or sent and the status is ``withdrawn``.
        """
        if reopened_by not in _CLOSED_BY_VALUES:
            raise ValueError(
                f"reopened_by must be one of {sorted(_CLOSED_BY_VALUES)}, "
                f"not {reopened_by!r}"
            )
        async with self._state(candidate.listing_id):
            await self._require_persisted_binding(
                candidate.listing_id, candidate.binding
            )
            self._hooks.validate_candidate(candidate)
            if admitted is not None and not await admitted():
                return {"status": "withdrawn"}
            await self._repository.update_listing(
                listing_id=candidate.listing_id,
                status="open",
                reopened_by=reopened_by,
            )
            if written is not None:
                await written()
        if self._takes_turns:
            return await self._send_stored(candidate.listing_id, open_status=True)
        published = await self.publish(candidate)
        if published.get("status") != "published":
            return published
        # Publishing refreshes the payload a registry holds but not its status,
        # so a listing a registry recorded as closed is reopened explicitly. The
        # result is recorded so a registry that stays closed is seen as diverged.
        reopened = await reopen_listing_in_registries(
            candidate.listing_id,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            update_listing_request_factory=self._update_listing_request_factory,
            select_target_registries=self._registries_to_target,
            record_publications=self._record_reopens,
        )
        if reopened.get("status") == "error":
            return reopened
        return published

    async def reconcile(
        self, plan: ReconciliationPlan[PayloadT]
    ) -> dict[str, tuple[str, ...]]:
        """Execute a domain-produced plan with deterministic close-before-reopen order.

        Every close is a reconciliation close and every reopen a reconciliation
        reopen. A listing whose local close fails is reported under
        ``failed_closes`` and the rest of the plan continues; a candidate its
        seller closed is reported under ``seller_closed`` and left closed, so a
        plan built from a stale view cannot undo a seller's close.
        """
        closed: list[str] = []
        failed_closes: list[str] = []
        reopened: list[str] = []
        seller_closed: list[str] = []
        seen: set[str] = set()
        for listing in plan.close:
            if listing.listing_id in seen:
                raise ValueError(
                    f"duplicate listing {listing.listing_id!r} in reconciliation plan"
                )
            seen.add(listing.listing_id)
            try:
                result = await self.close(listing, closed_by="reconciliation")
            except CapacityBindingError:
                # A binding that disagrees with durable state is a defect in
                # the plan, not a close that failed; it stops the plan.
                raise
            except Exception as exc:
                logger.warning(
                    "[LOCAL DB] reconciliation could not close listing %s: %s",
                    listing.listing_id,
                    exc,
                )
                failed_closes.append(listing.listing_id)
                continue
            if str(result.get("status", "?")) in {"closed", "skipped", "queued"}:
                closed.append(listing.listing_id)
        for candidate in plan.reopen:
            if candidate.listing_id in seen:
                raise ValueError(
                    f"listing {candidate.listing_id!r} cannot close and reopen in one plan"
                )
            seen.add(candidate.listing_id)
            try:
                result = await self.reopen(candidate, reopened_by="reconciliation")
            except SellerClosedListingError:
                logger.info(
                    "[RECONCILE] listing %s was closed by its seller; not reopening it",
                    candidate.listing_id,
                )
                seller_closed.append(candidate.listing_id)
                continue
            if str(result.get("status", "?")) in {
                "published",
                "disabled",
                "skipped",
                "queued",
            }:
                reopened.append(candidate.listing_id)
        return {
            "closed": tuple(closed),
            "failed_closes": tuple(failed_closes),
            "reopened": tuple(reopened),
            "seller_closed": tuple(seller_closed),
        }

    async def _require_persisted_binding(
        self, listing_id: str, supplied: PublicationBinding
    ) -> None:
        persisted = await self._hooks.binding_for_listing(listing_id)
        if persisted is None:
            raise CapacityBindingError(
                f"listing {listing_id!r} has no durable capacity binding"
            )
        if persisted != supplied:
            raise CapacityBindingError(
                f"listing {listing_id!r} capacity binding does not match durable state"
            )

    @asynccontextmanager
    async def _open_registry_client(self):
        async with self._registry_client_factory() as client:
            active_urls = tuple(client.urls)
            if active_urls != self._registry_urls:
                raise ValueError(
                    "registry publication client URLs do not match the exact "
                    "configured fanout"
                )
            yield client

    async def _registries_to_target(
        self, listing_id: str, fallback_urls: list[str]
    ) -> list[str]:
        try:
            publications = await self._repository.load_publications(
                listing_id=listing_id
            )
        except Exception:
            return list(fallback_urls)
        active = [
            row["registry_url"]
            for row in publications
            if row.get("status") != "unpublished"
        ]
        return active if active else list(fallback_urls)

    async def _record_closures(
        self, listing_id: str, results: list[dict[str, Any]]
    ) -> None:
        await self._record_results(
            listing_id,
            results,
            success_status="unpublished",
        )

    async def publication_divergence(self) -> tuple[RegistryDivergence, ...]:
        """Listings some configured registry has not converged on.

        Read from the durable per-registry records: a registry that missed a
        publish, close, or reopen recorded it as failed, and disagrees with the
        listing's local status until repaired. A runtime holding listing locks
        also reports an open listing at each configured registry whose last
        accepted document is not what the listing would publish now, or that
        accepted none. A withheld listing owes no registry a publication or
        reopen, so only its close is reported.
        """
        if not self._enabled:
            return ()
        rows = await self._repository.list_publication_divergence(
            registry_urls=self._registry_urls
        )
        grouped: dict[tuple[str, str], list[str]] = {}
        for row in rows:
            key = (str(row["listing_id"]), str(row["listing_status"]))
            grouped.setdefault(key, []).append(str(row["registry_url"]))
        if self._withheld is not None:
            for listing_id, status in list(grouped):
                if status != "open":
                    continue
                listing = await self._repository.load_listing(listing_id=listing_id)
                if listing is not None and await self._is_withheld(listing):
                    del grouped[(listing_id, status)]
        if self._locks is not None:
            for listing_id in sorted(await self._repository.open_listing_ids()):
                behind = await self._behind(listing_id)
                if not behind:
                    continue
                urls = grouped.setdefault((listing_id, "open"), [])
                urls.extend(url for url in behind if url not in urls)
        return tuple(
            RegistryDivergence(listing_id, status, tuple(urls))
            for (listing_id, status), urls in grouped.items()
        )

    async def converge(
        self, divergences: Sequence[RegistryDivergence] | None = None
    ) -> dict[str, tuple[str, ...]]:
        """Bring each diverged registry to its listing's local status.

        The local listing is the durable decision, so the repair resends only
        what it implies, and only to the registries that diverged: a close for a
        closed listing; for an open one, the domain's publication candidate for
        the stored listing republished and then reopened. Results are recorded as every publication records them, so a
        registry still unreachable stays diverged for the next pass. Returns the
        listings ``repaired`` and those still ``unrepaired``.
        """
        if divergences is None:
            divergences = await self.publication_divergence()
        for divergence in divergences:
            try:
                await self._converge_one(divergence)
            except Exception as exc:
                logger.warning(
                    "[REGISTRY] could not converge listing %s at %s: %s",
                    divergence.listing_id,
                    ", ".join(divergence.registry_urls),
                    exc,
                )
        remaining = {
            divergence.listing_id for divergence in await self.publication_divergence()
        }
        return {
            "repaired": tuple(
                d.listing_id for d in divergences if d.listing_id not in remaining
            ),
            "unrepaired": tuple(
                d.listing_id for d in divergences if d.listing_id in remaining
            ),
        }

    async def retire_unheld(self, *, dry_run: bool = False) -> RegistrySweep:
        """Close at each registry the listings this storefront does not hold open.

        Convergence repairs only listings with a publication record at a
        registry, so a listing open at a registry with none -- its record lost,
        published before records were kept, or recorded against another URL for
        the registry -- stays open there however the storefront closed it, or
        though it never knew it. This sweep reads, at every configured registry,
        the open listings published under the storefront's principal and closes
        each of an offering mode it serves that it does not hold open. A listing
        of another offering mode is left alone, so two storefronts of different
        modes may share a principal.

        A registry is read to its last page before anything there is closed,
        since closing while paging by offset would shift the pages still to be
        read; one that cannot be read to the end is reported unreachable and
        nothing is closed there until a later sweep reads it. Closes go through
        the per-registry update and are not recorded as publications, so a close
        that fails is simply found again by the next sweep. A ``dry_run``
        reports each close it would make and makes none.
        """
        if not self._enabled:
            return RegistrySweep()
        publisher = self._hooks.registry_publisher()
        modes = frozenset(self._hooks.served_offering_modes())
        async with self._open_registry_client() as client:
            reads = await client.list_publisher_listings_per_registry(publisher)
            # Read after the registries, never before: a listing is recorded open
            # locally before any registry is told of it, so a listing this
            # storefront published that a read found is already in this set.
            held = frozenset(await self._repository.open_listing_ids())
            unreachable: list[str] = []
            targets: dict[str, list[str]] = {}
            for read in reads:
                if read.listings is None:
                    unreachable.append(read.registry_url)
                    continue
                for listing in read.listings:
                    listing_id = "" if listing.id is None else str(listing.id)
                    if not listing_id or listing_id in held:
                        continue
                    resource = listing.listing_resource or {}
                    if resource.get("offering_mode") not in modes:
                        continue
                    urls = targets.setdefault(listing_id, [])
                    if read.registry_url not in urls:
                        urls.append(read.registry_url)
            closes: list[UnheldListingClose] = []
            for listing_id, urls in targets.items():
                if dry_run:
                    closes.extend(
                        UnheldListingClose(listing_id, url, "planned") for url in urls
                    )
                    continue
                async with self._turn(listing_id):
                    # A listing opened while this close waited for its turn
                    # stays open: the close is of what the turn finds stored.
                    if self._locks is not None and await self._is_open(listing_id):
                        continue
                    request = self._update_listing_request_factory(
                        updates={"status": "closed"}
                    )
                    results = await client.update_listing_per_registry(
                        listing_id=listing_id,
                        payloads={url: request for url in urls},
                    )
                for result in results:
                    closes.append(
                        UnheldListingClose(
                            listing_id,
                            result["registry_url"],
                            "closed" if result.get("success") else "failed",
                            None if result.get("success") else result.get("error"),
                        )
                    )
        return RegistrySweep(closes=tuple(closes), unreachable=tuple(unreachable))

    async def _converge_one(self, divergence: RegistryDivergence) -> None:
        targets = frozenset(divergence.registry_urls)

        async def diverged(_listing_id: str, urls: list[str]) -> list[str]:
            return [url for url in urls if url in targets]

        if self._takes_turns:
            await self._send_stored(
                divergence.listing_id,
                open_status=True,
                registry_urls=divergence.registry_urls,
            )
            return
        if divergence.listing_status == "closed":
            await self._send_close(divergence.listing_id, divergence.registry_urls)
            return
        listing = await self._repository.load_listing(listing_id=divergence.listing_id)
        if listing is None or await self._is_withheld(listing):
            return
        candidate = await self._hooks.publication_candidate(listing)
        await self._require_persisted_binding(candidate.listing_id, candidate.binding)
        self._hooks.validate_candidate(candidate)
        published = await publish_listing_to_registries(
            candidate.payload,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            listing_request_factory=self._listing_request_factory,
            storefront_url=self._storefront_url,
            record_publications=self._record_publications,
            registry_urls=divergence.registry_urls,
        )
        if published.get("status") != "published":
            return
        await reopen_listing_in_registries(
            divergence.listing_id,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            update_listing_request_factory=self._update_listing_request_factory,
            select_target_registries=diverged,
            record_publications=self._record_reopens,
        )

    # -- turns --------------------------------------------------------------

    @property
    def _takes_turns(self) -> bool:
        return self._locks is not None and self._enabled

    def _turn(self, listing_id: str):
        if self._locks is None:
            return nullcontext()
        return self._locks.send_turn(listing_id)

    def _state(self, listing_id: str):
        if self._locks is None:
            return nullcontext()
        return self._locks.state(listing_id)

    async def _is_withheld(self, listing: Mapping[str, Any]) -> bool:
        return self._withheld is not None and await self._withheld(listing)

    async def _is_open(self, listing_id: str) -> bool:
        async with self._state(listing_id):
            listing = await self._repository.load_listing(listing_id=listing_id)
        return listing is not None and listing.get("status") == "open"

    async def _stored_candidate(
        self, listing: dict[str, Any]
    ) -> PublicationCandidate[PayloadT]:
        """``listing`` as its domain publishes it, checked as a publication is."""
        candidate = await self._hooks.publication_candidate(listing)
        await self._require_persisted_binding(candidate.listing_id, candidate.binding)
        self._hooks.validate_candidate(candidate)
        return candidate

    async def _behind(self, listing_id: str) -> list[str]:
        """The configured registries whose last accepted document of an open,
        unwithheld listing is not what it would publish now.

        A listing whose document cannot be built is behind everywhere, so the
        repair attempts it and reports why it stays unrepaired.
        """
        try:
            async with self._state(listing_id):
                listing = await self._repository.load_listing(listing_id=listing_id)
                if listing is None or listing.get("status") != "open":
                    return []
                if await self._is_withheld(listing):
                    return []
                accepted = await self._repository.load_published_payloads(
                    listing_id=listing_id
                )
                candidate = await self._stored_candidate(listing)
            built = listing_publication_payload(
                candidate.payload,
                listing_request_factory=self._listing_request_factory,
            )
            current = _document(built)
        except Exception as exc:
            logger.warning(
                "[REGISTRY] could not build listing %s to compare it: %s",
                listing_id,
                exc,
            )
            return list(self._registry_urls)
        return [
            url
            for url in self._registry_urls
            if url not in accepted or _document(accepted[url]) != current
        ]

    async def _send_stored(
        self,
        listing_id: str,
        *,
        open_status: bool = False,
        registry_urls: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        """One turn: send the listing as then stored, and record each outcome.

        A closed listing is sent its close, an open withheld one nothing, and
        any other its terms, then its open status where ``open_status`` asks or
        a registry's existing record does not read ``published``. A failure is
        answered as an ``error`` result, as an unlocked send answers one, so a
        close that committed locally is never reported as failed to close.
        """
        assert self._locks is not None
        async with self._locks.send_turn(listing_id):
            try:
                async with self._locks.state(listing_id):
                    listing = await self._repository.load_listing(
                        listing_id=listing_id
                    )
                    if listing is None or (
                        listing.get("status") != "closed"
                        and await self._is_withheld(listing)
                    ):
                        return {"status": "skipped", "listing_id": listing_id}
                    candidate = (
                        None
                        if listing.get("status") == "closed"
                        else await self._stored_candidate(listing)
                    )
                if candidate is None:
                    return await self._send_close(listing_id, registry_urls)
                return await self._send_terms(
                    candidate,
                    open_status=open_status,
                    registry_urls=registry_urls or self._registry_urls,
                )
            except CapacityBindingError:
                raise
            except Exception as exc:
                logger.warning(
                    "[REGISTRY] could not send listing %s: %s", listing_id, exc
                )
                return {
                    "status": "error",
                    "listing_id": listing_id,
                    "message": str(exc),
                }

    async def _send_close(
        self, listing_id: str, registry_urls: Sequence[str] | None = None
    ) -> dict[str, Any]:
        """Close at ``registry_urls``, or at every registry that may hold the
        listing open."""

        async def select(listing: str, urls: list[str]) -> list[str]:
            if registry_urls is None:
                return await self._registries_to_target(listing, urls)
            return [url for url in urls if url in set(registry_urls)]

        return await close_listing_in_registries(
            listing_id,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            update_listing_request_factory=self._update_listing_request_factory,
            select_target_registries=select,
            record_publications=self._record_closures,
        )

    async def _send_terms(
        self,
        candidate: PublicationCandidate[PayloadT],
        *,
        open_status: bool,
        registry_urls: Sequence[str],
    ) -> dict[str, Any]:
        """Publish ``candidate`` at ``registry_urls``, each target's record
        written ``failed`` first, so a stop at any later point leaves a record
        convergence resends."""
        listing_id = candidate.listing_id
        payload = listing_publication_payload(
            candidate.payload,
            listing_request_factory=self._listing_request_factory,
        )
        records = {
            row["registry_url"]: row
            for row in await self._repository.load_publications(listing_id=listing_id)
        }
        targets: list[str] = []
        for url in registry_urls:
            try:
                await self._repository.upsert_publication(
                    listing_id=listing_id,
                    registry_url=url,
                    payload=payload or {},
                    status="failed",
                    registry_assigned_id=records.get(url, {}).get(
                        "registry_assigned_id"
                    ),
                    last_error="the registry's answer has not been recorded",
                    published_payload=None,
                )
            except Exception as exc:
                logger.warning(
                    "[PUBLICATIONS] Not sending %s to %s, whose record could not "
                    "be written first: %s",
                    listing_id,
                    url,
                    exc,
                )
                continue
            targets.append(url)
        if not targets:
            return {
                "status": "error",
                "listing_id": listing_id,
                "message": "no registry's record could be written before sending",
            }
        # A registry whose record did not read published may hold the listing
        # closed, which republishing alone leaves as it is.
        opening = {
            url
            for url in targets
            if open_status
            or (url in records and records[url].get("status") != "published")
        }
        accepted: list[str] = []

        async def record(listing: str, results: list[dict[str, Any]]) -> None:
            then_opened = [
                result
                for result in results
                if result["registry_url"] in opening and result.get("success")
            ]
            accepted.extend(result["registry_url"] for result in then_opened)
            # Accepted terms are kept at once; the record reads published only
            # once the registry has taken the open status too.
            await self._record_results(
                listing,
                then_opened,
                success_status="failed",
                publishes_payload=True,
            )
            await self._record_publications(
                listing,
                [result for result in results if result not in then_opened],
            )

        published = await publish_listing_to_registries(
            candidate.payload,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            listing_request_factory=self._listing_request_factory,
            storefront_url=self._storefront_url,
            record_publications=record,
            on_published=self._on_published,
            registry_urls=targets,
        )
        if published.get("status") != "published" or not accepted:
            return published

        async def select(_listing: str, urls: list[str]) -> list[str]:
            return [url for url in urls if url in set(accepted)]

        reopened = await reopen_listing_in_registries(
            listing_id,
            enabled=self._enabled,
            registry_client_factory=self._open_registry_client,
            update_listing_request_factory=self._update_listing_request_factory,
            select_target_registries=select,
            record_publications=self._record_reopens,
        )
        return reopened if reopened.get("status") == "error" else published

    async def _record_publications(
        self, listing_id: str, results: list[dict[str, Any]]
    ) -> None:
        await self._record_results(
            listing_id,
            results,
            success_status="published",
            publishes_payload=True,
        )

    async def _record_reopens(
        self, listing_id: str, results: list[dict[str, Any]]
    ) -> None:
        await self._record_results(
            listing_id,
            results,
            success_status="published",
        )

    async def _record_results(
        self,
        listing_id: str,
        results: list[dict[str, Any]],
        *,
        success_status: str,
        publishes_payload: bool = False,
    ) -> None:
        """Record each registry's outcome of one fan-out.

        Only a publish the registry accepted replaces the payload it last
        accepted: the seller prices and pins negotiations from that payload, so
        a failed attempt, or a status update carrying no listing document, must
        leave it as it was.
        """
        for result in results:
            succeeded = bool(result.get("success"))
            payload = result.get("payload") or {}
            try:
                await self._repository.upsert_publication(
                    listing_id=listing_id,
                    registry_url=result["registry_url"],
                    payload=payload,
                    status=success_status if succeeded else "failed",
                    registry_assigned_id=result.get("registry_assigned_id"),
                    last_error=result.get("error"),
                    published_payload=(
                        payload if succeeded and publishes_payload else None
                    ),
                )
            except Exception as exc:
                logger.warning(
                    "[PUBLICATIONS] Failed to record registry result for %s @ %s: %s",
                    listing_id,
                    result.get("registry_url"),
                    exc,
                )
