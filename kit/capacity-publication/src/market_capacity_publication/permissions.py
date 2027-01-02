"""What the storefront permits of one stored listing now.

A cycle applies a withdrawal only when it next runs, and a negotiation opened
earlier carries terms from then. So in ``operator`` mode an acceptance, a
resume and a reopen ask for a judgement of the listing as now stored, from its
row, its key's mark, and what the domain holds: no network call is made. It
closes or withdraws on three grounds and no other -- no settlement option left,
a proven removal of every settlement choice, and a ruled-out option. A hold, an
unreadable source and a change awaiting approval refuse nothing, since the
approved terms stand. It only refuses or narrows: every other check applies as
before. See openspec/specs/storefront-publication/spec.md, "Acceptance and resume
respect current permissions".
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

from .approvals import ApprovalStore, ApprovedTerms, SettlementChoices
from .listing_locks import ListingLocks


class PermissionRefusal(str, Enum):
    """Why the judgement refuses a listing; a domain answers each with the
    reason its own check of the same thing gives."""

    #: The listing is absent or not open.
    NOT_OPEN = "not_open"
    #: Its key is marked closed for having no settlement option.
    MARKED_CLOSED = "marked_closed"
    #: No settlement option of its approved terms is left.
    NO_OPTION_LEFT = "no_option_left"
    #: Its seller removed every settlement choice.
    CHOICES_REMOVED = "choices_removed"
    #: What the acceptance would commit is ruled out.
    OPTION_RULED_OUT = "option_ruled_out"


@dataclass(frozen=True)
class AcceptanceJudgement:
    """The listing as stored, and why it cannot be accepted, or ``None``."""

    listing: Mapping[str, Any] | None
    refusal: PermissionRefusal | None = None


class ResumeDue(str, Enum):
    """What a resume or reopen applied before anything may be sent.

    - ``NOTHING`` -- the stored terms stand and may be sent.
    - ``NARROWED`` -- a ruled-out option was withdrawn; send what remains.
    - ``CLOSED`` -- the listing is closed, or was already marked closed; it is
      refused as one reconciliation closed, and only its close is owed.
    """

    NOTHING = "nothing"
    NARROWED = "narrowed"
    CLOSED = "closed"


class PermissionHook(Protocol):
    """What the judgement needs of a domain, from held state alone."""

    async def approved_terms(self, listing: Mapping[str, Any]) -> ApprovedTerms: ...

    async def listing_choices(
        self, listing: Mapping[str, Any]
    ) -> SettlementChoices: ...


class PermissionListings(Protocol):
    async def load_listing(self, *, listing_id: str) -> dict[str, Any] | None: ...

    async def load_listing_binding(self, *, listing_id: str) -> Any: ...


class PublicationPermissions:
    """The judgement a storefront's acceptance, resume and reopen paths ask for,
    each under the listing's state lock."""

    def __init__(
        self,
        *,
        store: ApprovalStore,
        locks: ListingLocks,
        listings: PermissionListings,
        hook: PermissionHook,
    ) -> None:
        self._store = store
        self._locks = locks
        self._listings = listings
        self._hook = hook

    async def _key(self, listing_id: str) -> str | None:
        binding = await self._listings.load_listing_binding(listing_id=listing_id)
        return None if binding is None else binding.derivation_key

    async def _marked(self, derivation_key: str | None) -> bool:
        if derivation_key is None:
            return False
        return (await self._store.withdrawal(derivation_key)).closed

    async def _judge(
        self, listing: Mapping[str, Any]
    ) -> tuple[PermissionRefusal | None, ApprovedTerms]:
        """The ground that would close ``listing``, if any, and its classified
        terms."""
        approved = await self._hook.approved_terms(listing)
        if await self._hook.listing_choices(listing) is SettlementChoices.REMOVED:
            return PermissionRefusal.CHOICES_REMOVED, approved
        if approved.withdraws and approved.remaining_options == 0:
            return PermissionRefusal.NO_OPTION_LEFT, approved
        return None, approved

    @asynccontextmanager
    async def accepting(
        self,
        listing_id: str,
        *,
        commits: Callable[[Mapping[str, Any]], str | None],
    ) -> AsyncIterator[AcceptanceJudgement]:
        """Judge an acceptance, holding the state lock until the context ends so
        that no withdrawal falls between the judgement and the caller's record
        of the agreed terms.

        ``commits`` answers what the acceptance would commit on the listing it
        is given, as the domain's classification names a ruled-out option, or
        None for nothing a ruling-out could name. It is asked of the listing as
        read under the lock, since a republished listing may call the same thing
        by another name than one fixed before the lock would; a listing refused as not open
        or marked closed is never given to it. It is a local reading that takes
        no lock and makes no request. The caller matches its proposal against
        the yielded listing, records inside the context only where nothing
        refused, and makes no request while inside.
        """
        async with self._locks.state(listing_id):
            listing = await self._listings.load_listing(listing_id=listing_id)
            if listing is None or listing.get("status") != "open":
                yield AcceptanceJudgement(listing, PermissionRefusal.NOT_OPEN)
                return
            if await self._marked(await self._key(listing_id)):
                yield AcceptanceJudgement(listing, PermissionRefusal.MARKED_CLOSED)
                return
            named = commits(listing)
            refusal, approved = await self._judge(listing)
            if refusal is None and named in approved.ruled_out:
                refusal = PermissionRefusal.OPTION_RULED_OUT
            yield AcceptanceJudgement(listing, refusal)

    async def apply_due(
        self,
        listing_id: str,
        *,
        close: Callable[[], Awaitable[Any]],
        narrow: Callable[[ApprovedTerms], Awaitable[Any]],
    ) -> ResumeDue:
        """Apply the close or narrowing a resume or reopen is due, before
        anything is sent.

        The key's epoch is raised, marked for a close, before ``close`` or
        ``narrow`` writes. Both are local writes, run under the state lock, that
        take no lock and send nothing; ``close`` is reconciliation's close. It
        runs for an open listing, and for one its seller closed, whose reopen
        is what asks: only reconciliation's close can be lifted again by a
        current approval, and a cycle never reopens a seller's close. Something
        due on a listing with no durable binding, which has no epoch to raise,
        raises ``ValueError``, as an unstored listing does.
        """
        async with self._locks.state(listing_id):
            listing = await self._listings.load_listing(listing_id=listing_id)
            key = await self._key(listing_id)
            if listing is None:
                raise ValueError(f"listing {listing_id!r} is not stored")
            is_open = listing.get("status") == "open"
            closes = is_open or listing.get("closed_by") == "seller"
            if await self._marked(key):
                if closes:
                    await close()
                return ResumeDue.CLOSED
            refusal, approved = await self._judge(listing)
            if refusal is None and not approved.withdraws:
                return ResumeDue.NOTHING
            if key is None:
                raise ValueError(f"listing {listing_id!r} has no durable binding")
            if refusal is not None:
                await self._store.raise_epoch(key, close=True)
                if closes:
                    await close()
                return ResumeDue.CLOSED
            await self._store.raise_epoch(key, close=False)
            await narrow(approved)
            return ResumeDue.NARROWED


__all__ = [
    "AcceptanceJudgement",
    "PermissionHook",
    "PermissionListings",
    "PermissionRefusal",
    "PublicationPermissions",
    "ResumeDue",
]
