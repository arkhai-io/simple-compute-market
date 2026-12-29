"""The bare-metal storefront's side of publication approval.

The capacity-publication kit decides whether a candidate or a changed term of
sale may be published; it reads no field of a bare-metal listing. This hook
supplies what only bare metal knows: the identity-and-terms document of a
candidate and of a stored listing's approved terms, built from the fields bare
metal's own listing comparison names (`arkhai_bare_metal.terms_fields`); each
approved option classified against the storefront's settlement composition;
whether a registry whose recommended dispute authorities the options carry is
unread; what the sources of a listing's settlement clauses state of its
choices; and the write of a listing's approved terms narrowed to the options the
storefront still admits. See openspec/specs/storefront-publication/spec.md, "An
approved listing keeps its approved terms while a change awaits approval".
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any

from arkhai_bare_metal import approval_resource, listing_terms, terms_fields
from market_alkahest import ALKAHEST_MECHANISM_ID
from market_contact_exchange_storefront import seller_contact_check
from market_capacity_publication import (
    DISPUTE_AUTHORITIES_UNREAD,
    SETTLEMENT_MECHANISM_UNKNOWN,
    ApprovedTerms,
    CandidateTerms,
    SettlementChoices,
    TermsDocument,
)
from core_storefront.site_projections import ProjectionCacheView
from market_resource_pools_contracts import (
    SettlementChoices as SourceChoices,
)
from market_core.schemas import settlement_option_schema
from market_settlement_runtime import MechanismReadiness, parse_settlement_publication_clause
from market_settlement_runtime.option_narrowing import (
    NarrowedOptions,
    narrow_listing_options,
    unknown_mechanisms,
    unread_authority_detail,
)

from .pool_overrides import read_bare_metal_pool_overrides
from .publication_terms import ConfiguredTerms, stored_listing_choices

#: What the source's answer means to the gate.
_CHOICES = {
    SourceChoices.ABSENT: SettlementChoices.REMOVED,
    SourceChoices.STATED: SettlementChoices.STATED,
    SourceChoices.UNREADABLE: SettlementChoices.UNREADABLE,
}


def stored_listing_resource(listing: Mapping[str, Any]) -> dict[str, Any]:
    """A stored listing's resource as a mapping, however it was loaded."""
    raw = listing.get("listing_resource")
    value = json.loads(raw) if isinstance(raw, str) else raw
    return dict(value) if isinstance(value, Mapping) else {}


def _document(resource: Mapping[str, Any], terms: Mapping[str, Any]) -> TermsDocument:
    return TermsDocument.of(terms_fields(resource, terms))


class BareMetalPublicationApproval:
    """What the kit's gate asks of a bare-metal storefront.

    ``composition`` supplies the settlement composition: each mechanism's
    readiness, the rate servicing declaration, and the dispute policy.
    ``site_view`` supplies each site's held resource-pool generation and
    ``configured`` the storefront's configured tiers, which one stored listing's
    settlement choices are read with.
    """

    def __init__(
        self,
        *,
        composition: Callable[[], Any | None],
        sqlite_client: Any,
        republish: Callable[[str], Awaitable[Any]] | None,
        listing_state: Callable[[str], AbstractAsyncContextManager[None]],
        site_view: Callable[[str], ProjectionCacheView[Any] | None],
        configured: ConfiguredTerms,
    ) -> None:
        """``republish`` publishes a listing's stored terms to the registries,
        reopening it where it is closed; it is the storefront's own, and
        ``None`` for a hook that only judges and writes locally.
        ``listing_state`` holds a listing's state lock around its narrowed
        write."""
        self._listing_state = listing_state
        self._site_view = site_view
        self._configured = configured
        self._composition_provider = composition
        self._db = sqlite_client
        self._republish = republish

    # -- the composition ---------------------------------------------------

    def _composition(self) -> Any:
        composition = self._composition_provider()
        if composition is None:
            raise RuntimeError("settlement composition is not initialized")
        return composition

    async def _readiness(
        self, clauses: Sequence[Mapping[str, Any]]
    ) -> dict[str, MechanismReadiness]:
        """Each mechanism's readiness for ``clauses``, as publication reads it
        for a payload built from them."""
        composition = self._composition()
        parsed = tuple(
            parse_settlement_publication_clause(
                clause, registry=composition.registry, role="seller"
            )
            for clause in clauses
        )
        statuses = await composition.readiness(clauses=parsed)
        return {status.mechanism: status for status in statuses}

    # -- a fresh derivation ------------------------------------------------

    async def candidate_terms(
        self,
        *,
        resource: Mapping[str, Any],
        terms: Mapping[str, Any],
        clauses: Sequence[Mapping[str, Any]],
        stored: Mapping[str, Any] | None = None,
    ) -> CandidateTerms:
        """The terms document a fresh derivation would publish, held while any
        mechanism it could publish is unknown or an unread registry's
        recommendations its options would carry.

        With a ``stored`` listing, the document is that listing's identity with
        the fresh terms, so it differs from the listing's own document exactly
        where the comparison reports a term of sale differing.
        """
        if stored is not None:
            resource = approval_resource(
                stored_resource=stored_listing_resource(stored), fresh_resource=resource
            )
        document = _document(resource, terms)
        options = list(terms.get("settlement_options") or ())
        readiness = await self._readiness(clauses)
        mechanisms = {str(clause.get("mechanism")) for clause in clauses}
        mechanisms.update(str(settlement_option_schema(option)) for option in options)
        if terms.get("accepted_escrows"):
            mechanisms.add(ALKAHEST_MECHANISM_ID)
        unknown = unknown_mechanisms(mechanisms, readiness)
        if unknown:
            return CandidateTerms(
                document, SETTLEMENT_MECHANISM_UNKNOWN, {"mechanisms": unknown}
            )
        unread = unread_authority_detail(self._composition().disputes, options)
        if unread is not None:
            return CandidateTerms(document, DISPUTE_AUTHORITIES_UNREAD, unread)
        return CandidateTerms(document)

    # -- a stored listing's approved terms ---------------------------------

    async def approved_terms(self, listing: Mapping[str, Any]) -> ApprovedTerms:
        """A stored listing's approved terms, each option classified and the
        terms narrowed to those the storefront does not rule out."""
        composition = self._composition()
        resource = stored_listing_resource(listing)
        terms = listing_terms(listing)
        approved = _document(resource, terms)
        binding = await self._db.load_listing_binding(listing_id=listing["listing_id"])
        narrowed_options = narrow_listing_options(
            listing,
            readiness=await self._readiness(listing.get("publication_clauses") or ()),
            escrow_mechanism=ALKAHEST_MECHANISM_ID,
            checks=(
                composition.rate_servicing.require_option,
                seller_contact_check(
                    composition.config.mechanism_config("contact"),
                    binding.site_id if binding is not None else None,
                ),
            ),
        )
        hold: str | None = None
        detail: dict[str, Any] = {}
        if narrowed_options.unknown:
            hold = SETTLEMENT_MECHANISM_UNKNOWN
            detail = {"mechanisms": list(narrowed_options.unknown)}
        elif unread := unread_authority_detail(
            composition.disputes, narrowed_options.settlement_options
        ):
            hold, detail = DISPUTE_AUTHORITIES_UNREAD, unread
        narrowed = _document(resource, {
            **terms,
            "accepted_escrows": narrowed_options.accepted_escrows,
            "settlement_options": narrowed_options.settlement_options,
            "demands": narrowed_options.demands,
        })
        return ApprovedTerms(
            approved=approved,
            narrowed=narrowed if narrowed_options.ruled_out else approved,
            remaining_options=narrowed_options.remaining,
            ruled_out=narrowed_options.ruled_out,
            hold=hold,
            detail=detail,
            payload=narrowed_options,
        )

    # -- the seller's settlement choices ------------------------------------

    async def candidate_choices(
        self, candidate: Mapping[str, Any], refusal: Exception
    ) -> SettlementChoices:
        """What the tiers a refused candidate was derived from state. A
        candidate carrying no answer proves nothing."""
        read = candidate.get("settlement_choices")
        return SettlementChoices.STATED if read is None else _CHOICES[read]

    async def listing_choices(
        self, listing: Mapping[str, Any]
    ) -> SettlementChoices:
        """The same answer for one stored listing, from its binding's site, pool
        and machine as held: no site, registry or availability is read."""
        binding = await self._db.load_listing_binding(listing_id=listing["listing_id"])
        if binding is None or binding.pool_id is None:
            return SettlementChoices.UNREADABLE
        overrides = await asyncio.to_thread(
            read_bare_metal_pool_overrides,
            self._db.db_path,
            configured_max_duration_seconds=None,
        )
        return _CHOICES[
            stored_listing_choices(
                site_id=binding.site_id,
                pool_id=binding.pool_id,
                physical_resource_id=binding.physical_resource_id,
                gpu_model=stored_listing_resource(listing).get("gpu_model"),
                view=self._site_view(binding.site_id),
                overrides=overrides,
                configured=self._configured,
            )
        ]

    # -- the narrowed write ------------------------------------------------

    async def write_narrowed(self, listing_id: str, terms: ApprovedTerms) -> Any:
        """Write the approved terms less the ruled-out options, then publish
        them, reopening a listing reconciliation had closed."""
        if self._republish is None:
            raise RuntimeError("this hook writes narrowed terms only locally")
        async with self._listing_state(listing_id):
            await self.write_narrowed_locally(listing_id, terms)
        return await self._republish(listing_id)

    async def write_narrowed_locally(
        self, listing_id: str, terms: ApprovedTerms
    ) -> None:
        """The narrowed write alone, for a caller holding the listing's state
        lock. Nothing is sent."""
        write: NarrowedOptions = terms.payload
        await self._db.update_listing(
            listing_id=listing_id,
            accepted_escrows=write.accepted_escrows,
            settlement_options=write.settlement_options,
            publication_clauses=write.publication_clauses,
            demands=write.demands,
        )


__all__ = ["BareMetalPublicationApproval", "stored_listing_resource"]
