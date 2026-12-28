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

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from arkhai_vms_listings.listing_comparison import (
    TERM_LISTING_FIELDS,
    refreshed_listing_resource,
    terms_fields,
)
from arkhai_vms_listings.reconciler import (
    PoolHintResolutionSettings,
    ShapeFeasibility,
    stored_listing_settlement_choices,
)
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
from market_core.schemas import (
    settlement_option_params,
    settlement_option_schema,
)
from market_resource_pools_contracts import (
    SettlementChoices as SourceChoices,
)
from market_resource_pools_contracts.backing import capacity_backing
from market_settlement_runtime import MechanismReadiness, ReadinessBlocker
from market_settlement_runtime.option_narrowing import (
    NarrowedOptions,
    narrow_listing_options,
    unknown_mechanisms,
    unread_authority_detail,
)

from market_storefront.services.listing_source_check import stored_listing_resource
from market_storefront.services.publication_service import listing_state
from market_storefront.settlement_stages import clause_chain


#: What the source's answer means to the gate.
_CHOICES = {
    SourceChoices.ABSENT: SettlementChoices.REMOVED,
    SourceChoices.STATED: SettlementChoices.STATED,
    SourceChoices.UNREADABLE: SettlementChoices.UNREADABLE,
}

# A selection of chains nobody can name is never taken for ready and rules
# nothing out: only a reachability blocker leaves a mechanism unknown.
_UNDETERMINED_CHAINS = ReadinessBlocker(
    code="alkahest.chain_selection_undetermined",
    message="the chains this listing settles on cannot be determined",
    kind="reachability",
)


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _member(value: Any, name: str) -> Any:
    return value.get(name) if isinstance(value, Mapping) else None


def _clause_chains(clauses: Iterable[Any]) -> list[str | None]:
    """The chain each Alkahest clause names, ``None`` where one names none."""
    chains: list[str | None] = []
    for clause in clauses:
        if not isinstance(clause, Mapping):
            clause = clause.model_dump(mode="json")
        if clause.get("mechanism") == ALKAHEST_MECHANISM_ID:
            chains.append(clause_chain(clause.get("mechanism_input")))
    return chains


def _offered_chains(listing: Mapping[str, Any]) -> list[str | None]:
    """The chain each of a listing's Alkahest escrows and options names."""
    entries = list(listing.get("accepted_escrows") or ())
    for option in listing.get("settlement_options") or ():
        if str(settlement_option_schema(option)) == ALKAHEST_MECHANISM_ID:
            entries.append(
                _member(settlement_option_params(option), "accepted_escrow")
            )
    return [_text(_member(entry, "chain_name")) for entry in entries]


def selected_chains(
    clauses: Sequence[Any], listing: Mapping[str, Any]
) -> tuple[str, ...] | None:
    """The chains publication judges Alkahest over for a listing: those its
    clauses name, or, storing none, those its escrows and options name.

    Empty where the listing settles on no chain, and ``None`` where the
    selection cannot be determined or contradicts what the listing offers.
    """
    offered = _offered_chains(listing)
    if clauses:
        named = _clause_chains(clauses)
        if None in named or not set(offered) <= set(named):
            return None
    else:
        named = offered
        if None in named:
            return None
    return tuple(dict.fromkeys(name for name in named if name is not None))


def _terms_of(record: Mapping[str, Any], names: Iterable[str]) -> dict[str, Any]:
    return {name: record.get(name) for name in names}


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
        republish: Callable[[str], Any] | None,
        held_projection: Callable[[], Mapping[str, list[dict[str, Any]]]],
        hint_resolution: Callable[[], PoolHintResolutionSettings],
        shape_feasible: ShapeFeasibility,
    ) -> None:
        """``republish`` publishes a listing's stored terms to the registries,
        where a registry holds it or it is open and unpaused; it is the
        storefront's own, and ``None`` for a hook that only judges and writes
        locally. ``held_projection``, ``hint_resolution`` and
        ``shape_feasible`` are what one stored listing's settlement choices
        are read with."""
        self._held_projection = held_projection
        self._hint_resolution = hint_resolution
        self._shape_feasible = shape_feasible
        self._composition_provider = composition
        self._db = sqlite_client
        self._republish = republish
        self._readiness: dict[
            tuple[str, ...] | None, dict[str, MechanismReadiness]
        ] = {}

    # -- the composition ---------------------------------------------------

    def _composition(self) -> Any:
        composition = self._composition_provider()
        if composition is None:
            raise RuntimeError("settlement composition is not initialized")
        return composition

    async def _readiness_of(
        self, chains: tuple[str, ...] | None
    ) -> dict[str, MechanismReadiness]:
        """Each mechanism's readiness, Alkahest's judged over ``chains`` alone."""
        if chains not in self._readiness:
            statuses = await self._composition().readiness(chains=chains or ())
            readiness = {status.mechanism: status for status in statuses}
            alkahest = readiness.get(ALKAHEST_MECHANISM_ID)
            if (
                chains is None
                and alkahest is not None
                and alkahest.configured
                and alkahest.enabled
            ):
                readiness[ALKAHEST_MECHANISM_ID] = MechanismReadiness(
                    mechanism=ALKAHEST_MECHANISM_ID,
                    configured=True,
                    enabled=True,
                    ready=False,
                    blockers=(_UNDETERMINED_CHAINS,),
                )
            self._readiness[chains] = readiness
        return self._readiness[chains]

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
        readiness = await self._readiness_of(
            selected_chains(derived.clauses, listing)
        )
        mechanisms = {
            str(getattr(clause, "mechanism", None)) for clause in derived.clauses
        }
        mechanisms.update(
            str(settlement_option_schema(option))
            for option in listing.get("settlement_options") or ()
        )
        if listing.get("accepted_escrows"):
            mechanisms.add(ALKAHEST_MECHANISM_ID)
        unknown = unknown_mechanisms(mechanisms, readiness)
        if unknown:
            return CandidateTerms(
                document, SETTLEMENT_MECHANISM_UNKNOWN, {"mechanisms": unknown}
            )
        unread = unread_authority_detail(
            self._composition().disputes, list(listing.get("settlement_options") or ())
        )
        if unread is not None:
            return CandidateTerms(document, DISPUTE_AUTHORITIES_UNREAD, unread)
        return CandidateTerms(document)

    # -- a stored listing's approved terms ---------------------------------

    async def approved_terms(self, listing: Mapping[str, Any]) -> ApprovedTerms:
        """A stored listing's approved terms, each option classified and the
        terms narrowed to those the storefront does not rule out."""
        readiness = await self._readiness_of(
            selected_chains(
                list(listing.get("publication_clauses") or ()), listing
            )
        )
        rate_servicing = self._composition().rate_servicing
        resource = stored_listing_resource(listing)
        terms = _terms_of(listing, TERM_LISTING_FIELDS)
        approved = self.document(resource, terms)

        binding = await self._db.load_listing_binding(listing_id=listing["listing_id"])
        narrowed_options = narrow_listing_options(
            listing,
            readiness=readiness,
            escrow_mechanism=ALKAHEST_MECHANISM_ID,
            checks=(
                rate_servicing.require_option,
                seller_contact_check(
                    self._composition().settlement_config.mechanism_config("contact"),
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
            self._composition().disputes, narrowed_options.settlement_options
        ):
            hold, detail = DISPUTE_AUTHORITIES_UNREAD, unread
        narrowed = self.document(resource, {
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
        """The same answer for one stored listing, from its binding's site and
        pool as held: no site, registry or availability is read."""
        binding = await self._db.load_listing_binding(listing_id=listing["listing_id"])
        if binding is None or binding.pool_id is None:
            return SettlementChoices.UNREADABLE
        resource = stored_listing_resource(listing)
        return _CHOICES[
            stored_listing_settlement_choices(
                self._db.db_path,
                self._held_projection().get(binding.site_id),
                site_id=binding.site_id,
                pool_id=binding.pool_id,
                resource_id=resource.get("resource_id"),
                gpu_model=resource.get("gpu_model"),
                hint_resolution=self._hint_resolution(),
                shape_feasible=self._shape_feasible,
            )
        ]

    # -- the narrowed write ------------------------------------------------

    async def write_narrowed(self, listing_id: str, terms: ApprovedTerms) -> Any:
        """Write the approved terms less the ruled-out options, then publish
        them where the listing is open and a registry may be told."""
        if self._republish is None:
            raise RuntimeError("this hook writes narrowed terms only locally")
        async with listing_state(listing_id):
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


__all__ = ["VmPublicationApproval"]
