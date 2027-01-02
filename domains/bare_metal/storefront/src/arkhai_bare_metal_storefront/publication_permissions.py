"""What the bare-metal storefront permits of a stored listing now, in ``operator``
mode.

The capacity-publication kit judges a listing from what the storefront holds;
this module supplies the bare-metal side: the guard the negotiation runtime
holds while it records an acceptance, and the close or narrowing a seller's
resume applies before anything is sent. ``automatic`` mode composes neither and
behaves as without publication approval. See
openspec/specs/storefront-publication/spec.md, "Acceptance and resume respect
current permissions".
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager, nullcontext
from functools import partial
from typing import Any

from market_capacity_publication import (
    AcceptanceJudgement,
    ListingLocks,
    PermissionRefusal,
    PublicationPermissions,
    ResumeDue,
    SiteProjectionState,
    SQLitePublicationApprovalStore,
)
from market_negotiation_runtime import Acceptance, AcceptanceGuardHook
from market_policy.scalar_policies import (
    is_escrow_proposal,
    match_escrow_shape,
    selected_settlement_artifact,
)
from market_settlement_runtime.option_narrowing import ACCEPTED_ESCROWS

from .publication_approval import BareMetalPublicationApproval
from .publication_terms import ConfiguredTerms, held_pool_view

#: The reason a round gives for a proposal selecting nothing the listing now
#: offers (``arkhai_vms_negotiation.storefront_round``'s wording, which both
#: compute storefronts answer with).
PINNED_OPTION_WITHDRAWN = (
    "pinned_option_withdrawn: the listing no longer offers the option the "
    "opening selected"
)


def _no_state_lock(_listing_id: str) -> AbstractAsyncContextManager[None]:
    # The permissions hold the listing's state lock around every judgement and
    # local write they ask of the hook, so the hook takes none of its own.
    return nullcontext()


def _permissions(
    sqlite_client: Any,
    *,
    locks: ListingLocks,
    composition: Callable[[], Any],
    site_projections: SiteProjectionState | None,
    configured: ConfiguredTerms,
) -> tuple[PublicationPermissions, BareMetalPublicationApproval]:
    """One judgement and the hook it reads."""
    approval = BareMetalPublicationApproval(
        composition=composition,
        sqlite_client=sqlite_client,
        republish=None,
        listing_state=_no_state_lock,
        site_view=partial(held_pool_view, site_projections),
        configured=configured,
    )
    permissions = PublicationPermissions(
        store=SQLitePublicationApprovalStore(sqlite_client.db_path),
        locks=locks,
        listings=sqlite_client,
        hook=approval,
    )
    return permissions, approval


# -- acceptance ---------------------------------------------------------------


def _selection(proposal: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    selection = proposal.get("settlement_selection") if proposal else None
    return selection if isinstance(selection, Mapping) else None


def _committed(proposal: Mapping[str, Any] | None) -> str:
    """What accepting ``proposal`` commits, as the classification of a
    listing's options names a ruled-out one."""
    selection = _selection(proposal)
    if selection is not None:
        return str(selection.get("option_id") or "")
    return ACCEPTED_ESCROWS if is_escrow_proposal(proposal) else ""


def _refusal(
    judgement: AcceptanceJudgement, proposal: Mapping[str, Any] | None
) -> str | None:
    """Why the acceptance of ``proposal`` is refused, in the words of the check
    the storefront already makes of the same thing, or ``None``."""
    listing = judgement.listing
    refused = judgement.refusal
    if refused is PermissionRefusal.NOT_OPEN:
        status = None if listing is None else listing.get("status")
        return f"listing_not_open (status={status!r})"
    if refused is PermissionRefusal.OPTION_RULED_OUT:
        return PINNED_OPTION_WITHDRAWN
    if refused is not None:
        # Marked closed, or due to close: what a cycle would have left.
        return "listing_not_open (status='closed')"
    escrow = is_escrow_proposal(proposal)
    if _selection(proposal) is None and not escrow:
        return None
    if selected_settlement_artifact(listing, proposal) is None:
        return PINNED_OPTION_WITHDRAWN
    return match_escrow_shape(listing, proposal).refusal if escrow else None


def bare_metal_acceptance_guard(
    *,
    locks: ListingLocks,
    composition: Callable[[], Any],
    site_projections: SiteProjectionState | None,
    configured: ConfiguredTerms,
) -> AcceptanceGuardHook:
    """The guard an ``operator`` storefront's negotiation runtime holds while it
    records an acceptance.

    It judges the listing as now stored, not the record a continued negotiation
    was opened on. The listing's state lock is held for as long as the guard
    is, so no withdrawal falls between the judgement and the record of the
    agreed terms. The guard reads held state alone and calls no service.
    """

    @asynccontextmanager
    async def guard(
        repository: Any, acceptance: Acceptance
    ) -> AsyncIterator[str | None]:
        permissions, _approval = _permissions(
            repository,
            locks=locks,
            composition=composition,
            site_projections=site_projections,
            configured=configured,
        )
        proposal = acceptance.pinned_proposal
        async with permissions.accepting(
            acceptance.listing_id, commits=lambda _listing: _committed(proposal)
        ) as judgement:
            yield _refusal(judgement, proposal)

    return guard


# -- resume -------------------------------------------------------------------


async def apply_due_before_resume(
    listing_id: str,
    *,
    sqlite_client: Any,
    locks: ListingLocks,
    composition: Callable[[], Any],
    site_projections: SiteProjectionState | None,
    configured: ConfiguredTerms,
    send_close: Callable[[], Awaitable[Any]],
) -> ResumeDue:
    """Apply the close or narrowing a seller's resume is due, and answer what
    may then be sent.

    A close is reconciliation's, one a seller's reopen asked for included, so a
    cycle can reopen the listing on a current approval; ``send_close`` sends it
    to the registries once the state lock is released.
    """
    permissions, approval = _permissions(
        sqlite_client,
        locks=locks,
        composition=composition,
        site_projections=site_projections,
        configured=configured,
    )

    async def close() -> None:
        stored = await sqlite_client.load_listing(listing_id=listing_id)
        if stored.get("closed_by") == "seller":
            # A seller's close is kept by every other close, so the reopen the
            # seller asked for lifts it first.
            await sqlite_client.update_listing(
                listing_id=listing_id, status="open", reopened_by="seller"
            )
        await sqlite_client.update_listing(
            listing_id=listing_id, status="closed", closed_by="reconciliation"
        )

    due = await permissions.apply_due(
        listing_id,
        close=close,
        narrow=partial(approval.write_narrowed_locally, listing_id),
    )
    if due is ResumeDue.CLOSED:
        await send_close()
    return due


__all__ = ["apply_due_before_resume", "bare_metal_acceptance_guard"]
