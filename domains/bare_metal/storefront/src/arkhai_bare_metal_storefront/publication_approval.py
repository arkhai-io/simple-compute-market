"""The bare-metal storefront's side of publication approval.

The capacity-publication kit decides whether a candidate or a changed term of
sale may be published; it reads no field of a bare-metal listing. This hook
supplies what only bare metal knows: the identity-and-terms document of a
candidate and of a stored listing's approved terms, built from the fields bare
metal's own listing comparison names (`arkhai_bare_metal.terms_fields`); each
approved option classified against the storefront's settlement composition;
whether a registry whose recommended dispute authorities the options carry is
unread; and the write of a listing's approved terms narrowed to the options the
storefront still admits. See openspec/specs/storefront-publication/spec.md, "An
approved listing keeps its approved terms while a change awaits approval".
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from arkhai_bare_metal import approval_resource, listing_terms, terms_fields
from market_alkahest import ALKAHEST_MECHANISM_ID
from market_contact_exchange_storefront import seller_contact_check
from market_capacity_publication import (
    DISPUTE_AUTHORITIES_UNREAD,
    SETTLEMENT_MECHANISM_UNKNOWN,
    ApprovedTerms,
    CandidateTerms,
    TermsDocument,
)
from market_core.schemas import settlement_option_schema
from market_settlement_runtime import MechanismReadiness, parse_settlement_publication_clause
from market_settlement_runtime.option_narrowing import (
    NarrowedOptions,
    narrow_listing_options,
    unknown_mechanisms,
    unread_authority_detail,
)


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
    """

    def __init__(
        self,
        *,
        composition: Callable[[], Any | None],
        sqlite_client: Any,
        republish: Callable[[str], Awaitable[Any]],
    ) -> None:
        """``republish`` publishes a listing's stored terms to the registries,
        reopening it where it is closed; it is the storefront's own."""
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

    # -- the narrowed write ------------------------------------------------

    async def write_narrowed(self, listing_id: str, terms: ApprovedTerms) -> Any:
        """Write the approved terms less the ruled-out options, then publish
        them, reopening a listing reconciliation had closed."""
        write: NarrowedOptions = terms.payload
        await self._db.update_listing(
            listing_id=listing_id,
            accepted_escrows=write.accepted_escrows,
            settlement_options=write.settlement_options,
            publication_clauses=write.publication_clauses,
            demands=write.demands,
        )
        return await self._republish(listing_id)


__all__ = ["BareMetalPublicationApproval", "stored_listing_resource"]
