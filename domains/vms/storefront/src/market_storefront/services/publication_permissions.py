"""What the VM storefront permits of a stored listing now, in ``operator`` mode.

The capacity-publication kit judges a listing from what the storefront holds;
this module supplies the VM side: the guard the negotiation runtime holds while
it records an acceptance, and the close or narrowing a seller's resume or reopen
applies before anything is sent. ``automatic`` mode composes neither and behaves
as without publication approval. See
openspec/specs/storefront-publication/spec.md, "Acceptance and resume respect
current permissions".
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

from arkhai_vms_listings.reconciler import ShapeFeasibility
from market_capacity_publication import (
    AcceptanceJudgement,
    BoundListing,
    PermissionRefusal,
    PublicationApprovalMode,
    PublicationPermissions,
    ResumeDue,
    SQLitePublicationApprovalStore,
)
from market_negotiation_runtime import Acceptance, AcceptanceGuardHook
from market_policy.scalar_policies import (
    is_escrow_proposal,
    match_escrow_shape,
    selected_settlement_artifact,
    settlement_option_counterpart,
)
from market_settlement_runtime.option_narrowing import ACCEPTED_ESCROWS

import market_storefront.container as container
from market_storefront.negotiation_runtime import PINNED_OPTION_WITHDRAWN
from market_storefront.services.capacity_client import (
    capacity_binding_for_listing,
    site_pool_projection,
)
from market_storefront.services.publication_approval import VmPublicationApproval
from market_storefront.services.publication_service import (
    _make_registry_client,
    build_publication_runtime,
    operator_listing_locks,
)
from market_storefront.services.publication_terms import (
    pool_hint_resolution_settings,
)
from market_storefront.services.shape_feasibility import vm_shape_feasibility
from market_storefront.utils.config import publication_approval_mode

def _permissions(
    sqlite_client: Any,
    *,
    composition: Callable[[], Any],
    site_projections: Any,
    admissibility_default: Any,
    shape_feasible: ShapeFeasibility | None = None,
) -> tuple[PublicationPermissions, VmPublicationApproval]:
    """One judgement and the hook it reads. Each is built per judgement, since
    the hook keeps the readiness it read."""
    locks = operator_listing_locks()
    if locks is None:
        raise RuntimeError("publication permissions are judged in operator mode alone")
    approval = VmPublicationApproval(
        composition=composition,
        sqlite_client=sqlite_client,
        republish=None,
        held_projection=lambda: site_pool_projection(site_projections),
        hint_resolution=partial(
            pool_hint_resolution_settings,
            admissibility_default=admissibility_default,
        ),
        shape_feasible=shape_feasible or vm_shape_feasibility(),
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


def _offered(
    listing: Mapping[str, Any],
    acceptance: Acceptance,
    opened: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    """The option of ``listing`` that accepting a selection would commit.

    An opening accepted outright names it by ID. A negotiation already open is
    priced at its opening's rates, so a repriced option still stands for the one
    it opened on; ``opened`` is that opening's record.
    """
    proposal = acceptance.pinned_proposal
    if acceptance.is_opening:
        return selected_settlement_artifact(listing, proposal)
    if opened is None:
        return None
    return settlement_option_counterpart(opened, listing, _selection(proposal))


def _committed(
    listing: Mapping[str, Any],
    acceptance: Acceptance,
    opened: Mapping[str, Any] | None,
) -> str | None:
    """What the acceptance commits on ``listing``, as the classification of its
    options names a ruled-out one."""
    proposal = acceptance.pinned_proposal
    if _selection(proposal) is None:
        return ACCEPTED_ESCROWS if is_escrow_proposal(proposal) else None
    option = _offered(listing, acceptance, opened)
    return None if option is None else str(option.get("option_id") or "")


def _refusal(
    judgement: AcceptanceJudgement,
    acceptance: Acceptance,
    opened: Mapping[str, Any] | None,
) -> str | None:
    """Why ``acceptance`` is refused, in the words of the check the storefront
    already makes of the same thing, or ``None``."""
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
    proposal = acceptance.pinned_proposal
    selection = _selection(proposal)
    escrow = is_escrow_proposal(proposal)
    if selection is None and not escrow:
        return None
    offered = (
        _offered(listing, acceptance, opened)
        if selection is not None
        else selected_settlement_artifact(listing, proposal)
    )
    if offered is None:
        return PINNED_OPTION_WITHDRAWN
    return match_escrow_shape(listing, proposal).refusal if escrow else None


def vm_acceptance_guard(
    *,
    composition: Callable[[], Any],
    site_projections: Any,
    admissibility_default: Any,
) -> AcceptanceGuardHook | None:
    """The guard the VM negotiation runtime holds while it records an
    acceptance, or ``None`` in ``automatic`` mode.

    The listing's state lock is held for as long as the guard is, so no
    withdrawal falls between the judgement and the record of the agreed terms.
    The guard reads held state alone and calls no service.
    """
    if publication_approval_mode() is not PublicationApprovalMode.OPERATOR:
        return None

    @asynccontextmanager
    async def guard(
        repository: Any, acceptance: Acceptance
    ) -> AsyncIterator[str | None]:
        permissions, _approval = _permissions(
            repository,
            composition=composition,
            site_projections=site_projections,
            admissibility_default=admissibility_default,
        )
        # Written once, as the negotiation opened, so it is read before the
        # state lock is taken.
        opened = await repository.load_vm_opening_listing(
            negotiation_id=acceptance.negotiation_id
        )
        async with permissions.accepting(
            acceptance.listing_id,
            commits=partial(_committed, acceptance=acceptance, opened=opened),
        ) as judgement:
            yield _refusal(judgement, acceptance, opened)

    return guard


# -- resume and reopen --------------------------------------------------------


async def apply_due_before_resume(
    listing_id: str, *, sqlite_client: Any
) -> ResumeDue:
    """Apply the close or narrowing a seller's resume or reopen is due, and
    answer what may then be sent. ``automatic`` mode applies nothing.

    A close is reconciliation's, one a seller's reopen asked for included, so a
    cycle can reopen the listing on a current approval; it is sent to the
    registries once the state lock is released.
    """
    if operator_listing_locks() is None:
        return ResumeDue.NOTHING
    listings = container.resolved_listing_service
    if listings is None or container.resolved_site_projections is None:
        raise RuntimeError("the listing service and site projections are not composed")
    permissions, approval = _permissions(
        sqlite_client,
        composition=listings.settlement_composition,
        site_projections=container.resolved_site_projections,
        admissibility_default=container.resolved_admissibility_default,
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
        binding = await capacity_binding_for_listing(sqlite_client, listing_id)
        await build_publication_runtime(
            sqlite_client, registry_client_factory=_make_registry_client
        ).close(BoundListing(listing_id, binding), closed_by="reconciliation")
    return due


__all__ = ["apply_due_before_resume", "vm_acceptance_guard"]
