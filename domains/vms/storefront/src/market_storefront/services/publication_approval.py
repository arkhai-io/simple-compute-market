"""The VM storefront's side of publication approval.

The capacity-publication kit decides whether a candidate or a changed term of
sale may be published; it reads no field of a VM listing. This hook supplies
what only VM knows: the identity-and-terms document of a candidate and of a
stored listing's approved terms, built from the fields VM's own listing
comparison names (`arkhai_vms_listings.listing_comparison.terms_fields`); each
approved option classified against the storefront's settlement composition;
whether a registry whose recommended dispute authorities the options carry is
unread; and the write of a listing's approved terms narrowed to the options the
storefront still admits.

A VM listing's options take two forms: Alkahest's `accepted_escrows`, with
their `demands`, whose mechanism is `alkahest.v1`, and `settlement_options`,
each naming its own mechanism. The narrowed write drops a ruled-out option from
whichever it is in, and from `publication_clauses`. See
openspec/specs/storefront-publication/spec.md, "An approved listing keeps its
approved terms while a change awaits approval".
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from arkhai_vms_listings.listing_comparison import (
    TERM_LISTING_FIELDS,
    refreshed_listing_resource,
    terms_fields,
)
from market_alkahest import ALKAHEST_MECHANISM_ID
from market_capacity_publication import (
    DISPUTE_AUTHORITIES_UNREAD,
    SETTLEMENT_MECHANISM_UNKNOWN,
    ApprovedTerms,
    CandidateTerms,
    TermsDocument,
)
from market_core.schemas import settlement_option_schema
from market_resource_pools_contracts.backing import capacity_backing
from market_settlement_runtime import MechanismReadiness
from market_settlement_runtime.option_classification import (
    OptionStanding,
    classify_options,
    mechanism_standing,
)

from market_storefront.services.listing_source_check import stored_listing_resource

def _terms_of(record: Mapping[str, Any], names: Iterable[str]) -> dict[str, Any]:
    return {name: record.get(name) for name in names}


def _carries_dispute_authority(option: Any) -> bool:
    """Whether a settlement option names a dispute authority anywhere in its
    terms: a member `dispute` holding an object, as a compute option's
    lifecycle terms carry the authority adjudicating it."""
    if isinstance(option, Mapping):
        return any(
            (key == "dispute" and isinstance(value, Mapping))
            or _carries_dispute_authority(value)
            for key, value in option.items()
        )
    if isinstance(option, (list, tuple)):
        return any(_carries_dispute_authority(item) for item in option)
    return False


def _rate_marked(option: Mapping[str, Any]) -> bool:
    settlement = option.get("settlement")
    return isinstance(settlement, Mapping) and (
        "period" in settlement or "reserve_ahead_seconds" in settlement
    )


@dataclass(frozen=True)
class NarrowedWrite:
    """What a narrowed write stores: a stored listing's options less those the
    storefront rules out, in the columns the listing keeps them in."""

    accepted_escrows: list[dict[str, Any]]
    settlement_options: list[dict[str, Any]]
    publication_clauses: list[dict[str, Any]]
    demands: list[dict[str, Any]]


class VmPublicationApproval:
    """What the kit's gate asks of a VM storefront.

    ``composition`` supplies the settlement composition, read once per hook:
    each mechanism's readiness, the rate servicing declaration, and the
    dispute policy. A hook is built for one publication cycle.
    """

    def __init__(
        self,
        *,
        composition: Callable[[], Any | None],
        sqlite_client: Any,
        republish: Callable[[str], Any],
    ) -> None:
        """``republish`` publishes a listing's stored terms to the registries,
        where a registry holds it or it is open and unpaused; it is the
        storefront's own."""
        self._composition_provider = composition
        self._db = sqlite_client
        self._republish = republish
        self._readiness: dict[str, MechanismReadiness] | None = None

    # -- the composition ---------------------------------------------------

    def _composition(self) -> Any:
        composition = self._composition_provider()
        if composition is None:
            raise RuntimeError("settlement composition is not initialized")
        return composition

    async def _readiness_of(self) -> dict[str, MechanismReadiness]:
        if self._readiness is None:
            statuses = await self._composition().readiness()
            self._readiness = {status.mechanism: status for status in statuses}
        return self._readiness

    def _unread_registries(self) -> bool:
        disputes = self._composition().disputes
        return bool(disputes.config.use_registry_dispute_authorities) and bool(
            disputes.unread_registries()
        )

    # -- the document ------------------------------------------------------

    @staticmethod
    def document(resource: Mapping[str, Any], terms: Mapping[str, Any]) -> TermsDocument:
        return TermsDocument.of(terms_fields(resource, terms))

    # -- a fresh derivation ------------------------------------------------

    async def candidate_terms(
        self,
        derived: Any,
        *,
        stored: Mapping[str, Any] | None = None,
        binding_backing: Any = None,
    ) -> CandidateTerms:
        """The terms document a fresh derivation would publish, held while any
        mechanism it could publish is unknown or an unread registry's
        recommendations its options would carry.

        With a ``stored`` listing, the document is that listing's identity
        refreshed with the fresh terms, as a refresh writes it, so it differs
        from the listing's own document exactly where the comparison reports
        a term of sale differing.
        """
        listing = derived.listing.model_dump(mode="json")
        fresh_resource = listing["listing_resource"]
        fresh_terms = {**listing, "rate_structure": derived.rate_structure}
        if stored is None:
            resource = fresh_resource
        else:
            resource = refreshed_listing_resource(
                stored_resource=stored_listing_resource(stored),
                fresh_resource=fresh_resource,
                binding_backing=binding_backing or capacity_backing(None),
            )
        document = self.document(resource, fresh_terms)
        readiness = await self._readiness_of()
        mechanisms = {
            str(getattr(clause, "mechanism", None)) for clause in derived.clauses
        }
        mechanisms.update(
            str(settlement_option_schema(option))
            for option in listing.get("settlement_options") or ()
        )
        if listing.get("accepted_escrows"):
            mechanisms.add(ALKAHEST_MECHANISM_ID)
        unknown = sorted(
            mechanism
            for mechanism in mechanisms
            if mechanism_standing(readiness.get(mechanism)) is OptionStanding.UNKNOWN
        )
        if unknown:
            return CandidateTerms(
                document, SETTLEMENT_MECHANISM_UNKNOWN, {"mechanisms": unknown}
            )
        if self._unread_registries() and any(
            _carries_dispute_authority(option)
            for option in listing.get("settlement_options") or ()
        ):
            return CandidateTerms(document, DISPUTE_AUTHORITIES_UNREAD, self._unread_detail())
        return CandidateTerms(document)

    def _unread_detail(self) -> dict[str, Any]:
        return {
            "registries": [
                registry.public()
                for registry in self._composition().disputes.unread_registries()
            ]
        }

    # -- a stored listing's approved terms ---------------------------------

    async def approved_terms(self, listing: Mapping[str, Any]) -> ApprovedTerms:
        """A stored listing's approved terms, each option classified and the
        terms narrowed to those the storefront does not rule out."""
        readiness = await self._readiness_of()
        rate_servicing = self._composition().rate_servicing
        resource = stored_listing_resource(listing)
        terms = _terms_of(listing, TERM_LISTING_FIELDS)
        approved = self.document(resource, terms)

        escrows = list(listing.get("accepted_escrows") or ())
        demands = list(listing.get("demands") or ())
        options = list(listing.get("settlement_options") or ())
        classified = classify_options(
            options, readiness=readiness, checks=(rate_servicing.require_option,)
        )
        ruled_out_ids = {
            item.option_id
            for item in classified
            if item.standing is OptionStanding.RULED_OUT
        }
        escrow_standing = (
            mechanism_standing(readiness.get(ALKAHEST_MECHANISM_ID))
            if escrows
            else OptionStanding.KEPT
        )
        keep_escrows = escrow_standing is not OptionStanding.RULED_OUT
        kept_options = [
            option
            for option, item in zip(options, classified, strict=True)
            if item.standing is not OptionStanding.RULED_OUT
        ]
        ruled_out = tuple(
            (["accepted_escrows"] if escrows and not keep_escrows else [])
            + sorted(ruled_out_ids)
        )
        unknown = sorted(
            {item.mechanism for item in classified if item.standing is OptionStanding.UNKNOWN}
            | ({ALKAHEST_MECHANISM_ID} if escrows and escrow_standing is OptionStanding.UNKNOWN else set())
        )
        hold: str | None = None
        detail: dict[str, Any] = {}
        if unknown:
            hold, detail = SETTLEMENT_MECHANISM_UNKNOWN, {"mechanisms": unknown}
        elif self._unread_registries() and any(
            _carries_dispute_authority(option) for option in kept_options
        ):
            hold, detail = DISPUTE_AUTHORITIES_UNREAD, self._unread_detail()

        narrowed_escrows = escrows if keep_escrows else []
        narrowed_demands = demands if keep_escrows else []
        clauses = [
            clause
            for clause in listing.get("publication_clauses") or ()
            if self._clause_kept(clause, readiness, kept_options)
        ]
        narrowed_terms = {
            **terms,
            "accepted_escrows": narrowed_escrows,
            "settlement_options": kept_options,
            "demands": narrowed_demands,
        }
        narrowed = self.document(resource, narrowed_terms)
        write = NarrowedWrite(narrowed_escrows, kept_options, clauses, narrowed_demands)
        return ApprovedTerms(
            approved=approved,
            narrowed=narrowed if ruled_out else approved,
            remaining_options=len(narrowed_escrows) + len(kept_options),
            ruled_out=ruled_out,
            hold=hold,
            detail=detail,
            payload=write,
        )

    @staticmethod
    def _clause_kept(
        clause: Mapping[str, Any],
        readiness: Mapping[str, MechanismReadiness],
        kept_options: list[dict[str, Any]],
    ) -> bool:
        """A clause survives while its mechanism does and, for a rate clause,
        while a rate option of that mechanism does: a clause stored with no
        option left to derive from it would be republished as a ghost."""
        mechanism = str(clause.get("mechanism"))
        if mechanism_standing(readiness.get(mechanism)) is OptionStanding.RULED_OUT:
            return False
        if clause.get("recurring"):
            return any(
                settlement_option_schema(option) == mechanism and _rate_marked(option)
                for option in kept_options
            )
        return True

    # -- the narrowed write ------------------------------------------------

    async def write_narrowed(self, listing_id: str, terms: ApprovedTerms) -> Any:
        """Write the approved terms less the ruled-out options, then publish
        them where the listing is open and a registry may be told."""
        write: NarrowedWrite = terms.payload
        await self._db.update_listing(
            listing_id=listing_id,
            accepted_escrows=write.accepted_escrows,
            settlement_options=write.settlement_options,
            publication_clauses=write.publication_clauses,
            demands=write.demands,
        )
        return await self._republish(listing_id)


__all__ = ["NarrowedWrite", "VmPublicationApproval"]
