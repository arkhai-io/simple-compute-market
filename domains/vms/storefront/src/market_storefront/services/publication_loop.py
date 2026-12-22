"""The storefront's publication loop: one cycle derives, publishes, and reconciles.

A cycle derives candidates from every configured site's projection, publishes new
ones, refreshes the terms of open ones, closes those whose source no longer
supports them, holds those whose source cannot be read, and reopens those
reconciliation closed when their source supports them again. It never touches a
listing its seller closed. It ends by converging each registry on the
storefront's listings and closing at each registry any open listing of the
storefront's that it does not hold open. See
openspec/specs/storefront-publication/spec.md, "Publication runs as a
controllable storefront lifecycle loop".

The capacity-publication kit's cycle driver runs the synchronous core
publication runner in a worker thread and returns each callback to the event
loop for the storefront's own async services. A dry run drives exactly the same
callbacks, which record what they would do instead of doing it, so a preview
and a run cannot disagree about what a cycle means.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any, TypeVar

from core_storefront.publication_runner import (
    NO_SETTLEMENT_OPTION,
    REOPEN_UNCHANGED,
    NoSettlementOption,
    PublicationPayload,
)
from arkhai_vms_listings.listing_comparison import (
    REFRESH_IN_PLACE,
    REFUSE,
    TERM_LISTING_FIELDS,
    UNCHANGED,
    compare_listing,
    refreshed_listing_resource,
)
from arkhai_vms_listings.reconciler import (
    ShapeFeasibility,
    available_compute_slices,
    open_listing_resource_keys,
    ReconciliationScope,
    site_derivation_entries,
    stale_open_listing_ids,
)
from market_capability_admissibility import Declaration
from market_capacity_publication import (
    APPROVAL_UNREADABLE,
    AWAITING_APPROVAL,
    SETTLEMENT_MECHANISM_UNKNOWN,
    PAYLOAD_UNBUILDABLE,
    BoundListing,
    DerivedKey,
    GateAction,
    PublicationApprovalMode,
    PublicationCycleDriver,
    PublicationCycleReport,
    PublicationGate,
    ReconciliationPlan,
    RefusedCandidates,
    SiteApprovalDerivation,
    SiteDerivationLog,
    SiteProjectionState,
    SQLitePublicationApprovalStore,
    converge_registries,
    retire_unheld_listings,
)
from market_resource_pools_contracts.backing import capacity_backing

import market_storefront.container as container
from market_storefront.services.shape_feasibility import vm_shape_feasibility
from market_storefront.lifecycle import enter_stage
from market_storefront.models.listing_models import VmCreateListingRequest
from market_storefront.publication_binding import vm_candidate_derivation_key
from market_storefront.publication_wiring import (
    VmPublicationSourceCallbacks,
    build_vm_storefront_publication_selection,
)
from market_storefront.services.capacity_client import (
    capacity_binding_for_listing,
    site_capacity_buckets,
    site_pool_projection,
)
from market_storefront.services.publication_approval import VmPublicationApproval
from market_storefront.services.publication_service import (
    _candidate,
    _make_registry_client,
    build_publication_runtime,
)
from market_storefront.services.listing_source_check import (
    stored_listing_resource,
)
from market_storefront.services.publication_terms import (
    compile_publication_clauses,
    compose_clause_rates,
    enabled_publication_clauses,
    listing_resource_for_candidate,
    normalize_max_duration_seconds,
    pool_hint_resolution_settings,
)
from market_storefront.utils.config import (
    BASE_URL_OVERRIDE,
    publication_approval_mode,
    publication_approval_retention_seconds,
    settings,
    settlement_publication_defaults,
    storefront_domain_registry,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")

_DEFAULT_INTERVAL_SECONDS = 30.0

# Why a site's derivation failed, as its hold names it: the storefront holds no
# projection for it.
_SITE_PROJECTION_UNKNOWN = "site_projection_unknown"

# Set when a site's resource-pool projection generation changes, so a change a
# site declares reaches the loop without waiting out its interval. A held loop
# stays held: the controller's timer reads its gate before any work either way.
_WAKE = asyncio.Event()


def wake_publication_loop() -> None:
    _WAKE.set()


def new_publication_wake() -> asyncio.Event:
    """A fresh wake for a publication timer about to be registered.

    An event is bound to the event loop that first waits on it, so each start
    of the loops registers its own; `wake_publication_loop` sets whichever is
    current. A wake raised before the timer starts is not carried over, which
    loses nothing: the timer's first cycle runs as soon as it starts.
    """
    global _WAKE
    _WAKE = asyncio.Event()
    return _WAKE


def _source_of(candidate: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "site_id": candidate.get("site_id"),
        "pool_id": candidate.get("pool_id"),
        "resource_id": candidate.get("resource_id"),
        "gpu_count": candidate.get("gpu_count"),
        "capacity_backing": candidate.get("capacity_backing"),
    }


def _derivation_source(candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Where a candidate's site derivation entry is recorded: its site, pool,
    Physical Resource where it has one, and shape, at the entry's top level."""
    return {
        "site_id": candidate.get("site_id"),
        "pool_id": candidate.get("pool_id"),
        "physical_resource_id": candidate.get("resource_id"),
        "shape_digest": candidate.get("shape_digest"),
    }


def _terms_of(record: Mapping[str, Any]) -> dict[str, Any]:
    return {name: record.get(name) for name in TERM_LISTING_FIELDS}


def _refusal_reason(refusal: Exception) -> str:
    """The reason code a refused candidate's payload is recorded under."""
    if not isinstance(refusal, NoSettlementOption):
        return PAYLOAD_UNBUILDABLE
    if refusal.ruled_out_by_configuration:
        return NO_SETTLEMENT_OPTION
    return SETTLEMENT_MECHANISM_UNKNOWN


@dataclass(frozen=True)
class _ApprovalKey:
    """One derivation key a cycle reached, as the approval routes read it."""

    #: Where its entry is recorded: its site, pool, and so on.
    source: Mapping[str, Any]
    terms_digest: str | None = None
    hold: str | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)


class VmPublicationCycle:
    """One publication cycle over the VM source."""

    def __init__(
        self,
        *,
        sqlite_client: Any,
        listing_service: Any,
        capacity_runtime: Any,
        site_projections: SiteProjectionState,
        registry: Any,
        storefront_url: str,
        dry_run: bool,
        admissibility_default: Declaration | None,
        shape_feasible: ShapeFeasibility | None = None,
        enter_stage: Callable[[str], None] | None = None,
        derivation: SiteDerivationLog | None = None,
        approval_mode: PublicationApprovalMode = PublicationApprovalMode.AUTOMATIC,
        approval_retention_seconds: int | None = None,
        collect_approval_keys: bool = False,
    ) -> None:
        """``enter_stage`` names each stage the cycle reaches -- ``compose``,
        ``run``, ``converge`` -- so a failure is recorded in the stage it
        happened in; the loop controller's, when a cycle runs under it.
        ``derivation`` receives each configured site's holds and reports once
        the cycle has derived them. In ``operator`` ``approval_mode`` a new
        listing is published, and a changed term of sale applied, only once
        the storefront's approval record holds an approval of its exact terms;
        the record's rows older than ``approval_retention_seconds`` past their withdrawal
        are pruned when the cycle ends. With ``collect_approval_keys`` the
        cycle also keeps each derivation key it reaches, with its current terms
        digest or why it has none, for ``derive_approvals``."""
        self._db = sqlite_client
        self._derivation = derivation
        self._enter_stage = enter_stage or (lambda _stage: None)
        self._admissibility_default = admissibility_default
        self._shape_feasible = shape_feasible or vm_shape_feasibility()
        self._listings = listing_service
        self._capacity = capacity_runtime
        self._site_projections = site_projections
        self._registry = registry
        self._storefront_url = storefront_url
        self.report = PublicationCycleReport(dry_run=dry_run)
        self._driver = PublicationCycleDriver()
        # The record is read only where a mode or a retention limit needs it:
        # automatic mode with no limit never touches it.
        needs_record = (
            approval_mode is PublicationApprovalMode.OPERATOR
            or approval_retention_seconds is not None
        )
        self._gate = PublicationGate(
            mode=approval_mode,
            store=(
                SQLitePublicationApprovalStore(sqlite_client.db_path)
                if needs_record
                else None
            ),
            report=self.report,
            retention_seconds=approval_retention_seconds,
        )
        self._approval = VmPublicationApproval(
            composition=lambda: self._listings.settlement_composition(),
            sqlite_client=sqlite_client,
            republish=self._publish_stored,
        )
        # The derivation keys the gate let through to a new listing's
        # persistence, so no listing is created that the gate did not decide.
        self._cleared: set[str] = set()
        self._refusals = RefusedCandidates(
            self.report,
            call=self._await,
            listings=sqlite_client,
            derivation_key=vm_candidate_derivation_key,
            derivation_source=_derivation_source,
            reconciliation_close=self._reconciliation_close,
            gate=self._gate,
            approval=self._approval,
            source_backing=lambda candidate: capacity_backing(
                candidate.get("capacity_backing")
            ).label,
        )
        self._projection: Mapping[str, list[dict[str, Any]]] = {}
        self._buckets: Mapping[str, list[dict[str, Any]]] | None = None
        self._availability: Mapping[tuple[str, str], int] | None = None
        self._sites: tuple[str, ...] = ()
        self._derived: dict[int, Any] = {}
        self._approval_keys: dict[str, _ApprovalKey] | None = (
            {} if collect_approval_keys else None
        )

    @property
    def dry_run(self) -> bool:
        return self.report.dry_run

    def _await(self, awaitable: Awaitable[T]) -> T:
        return self._driver.call(awaitable)

    # -- cycle -----------------------------------------------------------

    async def run(self) -> dict[str, Any]:
        self._enter_stage("compose")
        self._sites = tuple(self._capacity.site_ids)
        if not self._sites:
            self._enter_stage("converge")
            await self._converge_registries()
            return self._report()
        await self._derive_sources()
        if self._derivation is not None:
            self._derivation.record(
                self._registry.resolve_mode("vm").contribution_id,
                self.report,
                self._sites,
            )
        self._enter_stage("converge")
        await self._converge_registries()
        await self._gate.prune()
        return self._report()

    async def derive_approvals(self) -> list[SiteApprovalDerivation]:
        """Each configured site's derivation as the publication approval routes
        read it: a preview of this cycle, which reaches no registry and records
        nothing."""
        if not (self.dry_run and self._approval_keys is not None):
            raise RuntimeError("approvals are derived by a preview collecting their keys")
        self._sites = tuple(self._capacity.site_ids)
        if not self._sites:
            return []
        await self._derive_sources()
        return await self._approval_derivations()

    async def _derive_sources(self) -> None:
        """Derive every configured site's candidates and act on each."""
        self._projection = site_pool_projection(self._site_projections)
        self._buckets = site_capacity_buckets(self._site_projections)
        try:
            self._availability = dict(await self._capacity.availability())
        except Exception as exc:
            # Unknown availability is not zero: nothing is closed or reopened
            # on it. New unbacked supply, which no availability bounds, still
            # publishes, and backed candidates are ranged as fully available
            # with the reservation boundary deciding authoritatively.
            logger.warning("[PUBLICATION] capacity availability unavailable: %s", exc)
            self._availability = None
        selection = build_vm_storefront_publication_selection(
            self._registry,
            VmPublicationSourceCallbacks(
                open_keys=self._open_keys,
                close_stale=self._close_stale,
                available_candidates=self._available_candidates,
                listing_resource=listing_resource_for_candidate,
                record_published=self._record_published,
                reopen_existing=self._reopen_existing,
                close_candidate_listing=self._refusals.close_candidate_listing,
            ),
        )
        sources = selection.build_sources()
        self._enter_stage("run")
        await self._driver.run(
            sources,
            db_path=self._db.db_path,
            base_url=self._storefront_url,
            build_payload=self._build_payload,
            publish_listing=self._publish_listing,
            close_stale=self._availability is not None,
            skip_open=False,
        )

    async def _converge_registries(self) -> None:
        """Repair every registry that missed a publish, close, or reopen, then
        close at each registry the listings the storefront does not hold open.

        Runs after derivation so it sees this cycle's own outcomes; a dry run
        reports what it would resend and close without sending either.
        """
        runtime = self._runtime()
        await converge_registries(runtime, self.report)
        await retire_unheld_listings(runtime, self.report)

    def _report(self) -> dict[str, Any]:
        return {"loop": "publication", **self.report.as_dict()}

    # -- what the approval routes read ----------------------------------

    async def _note_approval_key(
        self,
        candidate: Mapping[str, Any],
        derived: Any,
        stored: Mapping[str, Any] | None,
        existing: Any,
    ) -> None:
        """Keep a derived key's current terms digest and hold, read as the gate
        reads them: for a bound listing, its identity refreshed with the fresh
        terms, held by either side's hold."""
        assert self._approval_keys is not None
        source = _derivation_source(candidate)
        key = derived.binding.derivation_key
        if stored is not None:
            source = {**source, "listing_id": existing.listing_id}
        # Held until its terms are read: a read that raises leaves the key
        # unavailable rather than unknown to the routes.
        self._approval_keys[key] = _ApprovalKey(source=source, hold=APPROVAL_UNREADABLE)
        if stored is None:
            fresh = await self._approval.candidate_terms(derived)
            approved = None
        else:
            fresh = await self._approval.candidate_terms(
                derived,
                stored=stored,
                binding_backing=capacity_backing(existing.capacity_backing),
            )
            approved = await self._approval.approved_terms(stored)
        held = fresh.hold or (approved.hold if approved is not None else None)
        detail = {
            **(dict(fresh.detail) if fresh.hold else {}),
            **(dict(approved.detail) if approved is not None and approved.hold else {}),
        }
        self._approval_keys[key] = _ApprovalKey(
            source=source,
            # A held candidate's digest moves with whether a dependency
            # answered, so none is named as its current one.
            terms_digest=None if held else fresh.terms.digest,
            hold=held,
            detail=detail,
        )

    def _note_underivable(self, candidate: Mapping[str, Any], reason: str) -> None:
        """Keep a candidate that has a key but no terms to approve."""
        if self._approval_keys is not None:
            self._approval_keys[vm_candidate_derivation_key(dict(candidate))] = _ApprovalKey(
                source=_derivation_source(candidate), hold=reason
            )

    async def _approval_derivations(self) -> list[SiteApprovalDerivation]:
        """The kept keys and the bound listings, by configured site.

        A listing whose key was not derived, because its pool or member is
        held, is held for that reason: its terms cannot be derived now.
        """
        assert self._approval_keys is not None
        keys = dict(self._approval_keys)
        awaiting: dict[str, dict[str, Any]] = {}
        failed: dict[str, str] = {}
        source_holds: list[dict[str, Any]] = []
        for item in self.report.actions:
            entry = {name: value for name, value in item.items() if name != "action"}
            if item["action"] == AWAITING_APPROVAL:
                awaiting[entry["derivation_key"]] = entry
            elif item["action"] == "hold" and "listing_id" not in entry:
                if entry.get("reason") == _SITE_PROJECTION_UNKNOWN:
                    failed[entry["site_id"]] = entry["reason"]
                elif "derivation_key" not in entry and entry.get("pool_id") is not None:
                    source_holds.append(entry)

        listing_keys: dict[str, set[str]] = {site_id: set() for site_id in self._sites}
        for listing_id, _envelope in await self._db.list_listing_source_envelopes(
            offering_mode="vm"
        ):
            binding = await self._db.load_listing_binding(listing_id=listing_id)
            if binding is None or binding.site_id not in listing_keys:
                continue
            listing_keys[binding.site_id].add(binding.derivation_key)
            if binding.derivation_key in keys:
                continue
            for hold in source_holds:
                if hold["site_id"] != binding.site_id:
                    continue
                member = hold.get("physical_resource_id")
                if (
                    member == binding.physical_resource_id
                    if member is not None
                    else hold["pool_id"] == binding.pool_id
                ):
                    keys[binding.derivation_key] = _ApprovalKey(
                        source={
                            "site_id": binding.site_id,
                            "pool_id": binding.pool_id,
                            "physical_resource_id": binding.physical_resource_id,
                            "listing_id": listing_id,
                        },
                        hold=hold["reason"],
                    )
                    break

        return [
            SiteApprovalDerivation(
                site_id=site_id,
                failure=failed.get(site_id),
                candidates=tuple(
                    DerivedKey(
                        derivation_key=key,
                        terms_digest=kept.terms_digest,
                        hold=kept.hold,
                        awaiting=key in awaiting,
                        entry=awaiting.get(key) or {**kept.source, **kept.detail},
                    )
                    for key, kept in keys.items()
                    if kept.source["site_id"] == site_id
                ),
                listing_keys=frozenset(listing_keys[site_id]),
            )
            for site_id in self._sites
        ]

    # -- source callbacks (worker thread) --------------------------------

    def _open_keys(self, db_path: str) -> set[str]:
        return open_listing_resource_keys(db_path)

    def _available_candidates(self, db_path: str) -> list[dict[str, Any]]:
        holds: set[tuple[str, str, str]] = set()
        reports: dict[str, dict[str, Any]] = {}
        candidates = available_compute_slices(
            db_path,
            member_availability=self._availability,
            site_pool_projection=self._projection,
            site_capacity_buckets=self._buckets,
            hint_resolution=pool_hint_resolution_settings(
                admissibility_default=self._admissibility_default
            ),
            holds=holds,
            shape_feasible=self._shape_feasible,
            configured_sites=self._sites,
            reports=reports,
        )
        for kind, site_id, _source_id in sorted(holds):
            if kind == "site":
                # Unknown, not empty: nothing of this site's is closed or refreshed.
                self.report.record("hold", site_id=site_id, reason=_SITE_PROJECTION_UNKNOWN)
        # Every pool or member hold has its reason in the site's report, which
        # is recorded whole: what a cycle holds, and what it reports holding
        # nothing. Every VM listing publishes a region, which only its pool
        # states. A pool stating none publishes and refreshes nothing; its
        # candidates still count as present, so source reconciliation does not
        # close the listings it already published. Its hold comes from the
        # report rather than from the candidates, because a pool with no
        # available slice yields no candidate and is held all the same.
        for site_id in sorted(reports):
            for action, entry in site_derivation_entries(reports[site_id]):
                self.report.record(action, site_id=site_id, **entry)
        published = []
        for candidate in candidates:
            if candidate.get("region") is not None:
                published.append(candidate)
            else:
                self._note_underivable(candidate, "pool_region_missing")
        return published

    def _close_stale(self, db_path: str, _base_url: str) -> list[str]:
        stale = stale_open_listing_ids(
            db_path,
            configured_sites=self._sites,
            member_availability=self._availability,
            site_pool_projection=self._projection,
            site_capacity_buckets=self._buckets,
            scope=ReconciliationScope.SOURCE,
            shape_feasible=self._shape_feasible,
            admissibility_default=self._admissibility_default,
        )
        for listing_id in stale:
            self.report.record("close", listing_id=listing_id, reason="source_gone")
        if self.dry_run or not stale:
            return stale
        result = self._await(self._reconciliation_close(stale))
        for listing_id in result["failed_closes"]:
            self.report.record(
                "fail", listing_id=listing_id, reason="local_close_failed"
            )
        return list(result["closed"])

    async def _reconciliation_close(
        self, listing_ids: list[str]
    ) -> dict[str, tuple[str, ...]]:
        bound = tuple(
            [
                BoundListing(
                    listing_id,
                    await capacity_binding_for_listing(self._db, listing_id),
                )
                for listing_id in listing_ids
            ]
        )
        return await self._runtime().reconcile(ReconciliationPlan(close=bound))

    def _build_payload(
        self,
        source: Any,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
    ) -> PublicationPayload | NoSettlementOption | str:
        """The candidate's payload, or its refusal recorded under its site.

        A candidate with no settlement option is refused where configuration
        rules out every mechanism it could publish, and held while any of them
        is unknown; the runner then closes or keeps its open listing. A
        mechanism whose clauses were dropped because the storefront does not
        enable it counts among those ruled out only where the candidate's
        backing would let it publish them.
        """
        try:
            request, rate_structure, ruled_out = self._create_request(
                source, candidate, listing_resource
            )
            try:
                derived = self._await(self._listings.derive_listing(
                    request, publication_diagnostic=lambda entry: self.report.record(
                        "report", site_id=candidate["site_id"], pool_id=candidate.get("pool_id"),
                        source=_source_of(candidate), reason=entry["code"],
                        **{key: value for key, value in entry.items() if key != "code"},
                    ),
                ))
                derived = replace(
                    derived,
                    listing=derived.listing.model_copy(update={"rate_structure": rate_structure}),
                    rate_structure=rate_structure,
                )
            except NoSettlementOption as exc:
                if not ruled_out:
                    raise
                raise NoSettlementOption(
                    str(exc), mechanisms=(*exc.mechanisms, *ruled_out), unknown=exc.unknown
                ) from exc
        except Exception as exc:
            self._note_underivable(candidate, _refusal_reason(exc))
            return self._refusals.refuse(candidate, exc)
        self._derived[id(listing_resource)] = derived
        listing = derived.listing.model_dump(mode="json")
        return PublicationPayload(
            accepted_escrows=tuple(listing.get("accepted_escrows") or ()),
            settlement_options=tuple(listing.get("settlement_options") or ()),
            publication_clauses=tuple(derived.publication_clauses()),
            demands=tuple(listing.get("demands") or ()),
            max_duration_seconds=listing.get("max_duration_seconds"),
        )

    def _create_request(
        self,
        source: Any,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
    ) -> tuple[VmCreateListingRequest, dict[str, Any] | None, tuple[str, ...]]:
        """The create request a candidate derives, its rate structure, and the
        mechanisms its configuration rules out.

        Clause rates are composed before compilation completes the request, so a
        shape-priced listing whose rates cannot price its shape is refused here,
        through the same path as any other underivable candidate. A clause
        naming a mechanism the storefront does not enable is dropped, and its
        mechanism is ruled out only if the candidate's backing admits it: one
        the candidate could never publish is not classified at all.
        """
        pricing = source.pricing_resource(candidate, listing_resource)
        raw_clauses = pricing.get("settlements")
        if raw_clauses is None:
            raw_clauses = [
                clause.model_dump(mode="json", exclude_defaults=True)
                for clause in settlement_publication_defaults()
            ]
        if not isinstance(raw_clauses, list) or not raw_clauses:
            # Nothing in configuration names a mechanism for this listing.
            raise NoSettlementOption(
                "no settlement clauses: set the pool's `settlements` pricing hint "
                "or configure [pricing].settlements"
            )
        raw_clauses, disabled = enabled_publication_clauses(raw_clauses)
        ruled_out = (
            self._listings.admissible_mechanisms(
                disabled, backing=capacity_backing(candidate.get("capacity_backing"))
            )
            if disabled
            else ()
        )
        if not raw_clauses:
            # Each disabled mechanism the candidate could publish is ruled out
            # by configuration, so none is unknown and its open listing closes.
            raise NoSettlementOption(
                "every settlement clause names a mechanism the storefront does not "
                f"enable: {', '.join(disabled)}",
                mechanisms=ruled_out,
            )
        composed = compose_clause_rates(
            compile_publication_clauses(raw_clauses),
            listing_shape=candidate["listing_shape"],
            family_rates=candidate.get("family_rates"),
        )
        clauses = composed.clauses
        request = VmCreateListingRequest(
            listing_resource=listing_resource,
            capacity_source={
                "site_id": candidate["site_id"],
                "pool_id": candidate.get("pool_id"),
                "resource_id": candidate.get("resource_id"),
                "listing_shape": candidate["listing_shape"],
            },
            settlements=list(clauses),
            max_duration_seconds=normalize_max_duration_seconds(
                pricing.get("max_duration_seconds")
            ),
            available_until_utc=pricing.get("available_until_utc"),
        )
        return request, composed.rate_structure, ruled_out

    def _publish_listing(
        self,
        listing_resource: dict[str, Any],
        *_args: Any,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        derived = self._derived[id(listing_resource)]
        if derived.binding.derivation_key not in self._cleared:
            raise RuntimeError(
                "a new listing reached persistence without the publication gate's decision"
            )
        source = {
            "derivation_key": derived.binding.derivation_key,
            "capacity_backing": derived.binding.capacity_backing,
        }
        self.report.record("publish", source=source)
        if self.dry_run:
            return {"status": "planned"}
        try:
            return self._await(self._persist_new(derived))
        except Exception as exc:
            self.report.record("fail", source=source, reason=str(exc))
            raise

    async def _persist_new(self, derived: Any) -> dict[str, Any]:
        response = await self._listings.persist_derived_listing(derived)
        return {"status": response.status, "listing_id": response.listing_id}

    def _record_published(
        self, _db_path: str, _candidate: dict[str, Any], _listing_id: str
    ) -> None:
        # Creating the listing already wrote its durable binding.
        return None

    def _reopen_existing(
        self,
        _db_path: str,
        _base_url: str,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
        *_args: Any,
        **_kwargs: Any,
    ) -> dict[str, Any] | None:
        derived = self._derived[id(listing_resource)]
        try:
            return self._await(self._reconcile_existing(candidate, derived))
        except Exception as exc:
            # The runner records this as a failed candidate; the report says
            # which source failed and why, so an operator does not have to
            # find it in a log.
            self.report.record("fail", source=_source_of(candidate), reason=str(exc))
            raise

    async def _gate_new_candidate(
        self, candidate: dict[str, Any], derived: Any
    ) -> dict[str, Any] | None:
        """Ask the gate about a candidate no listing holds: ``None`` lets the
        runner publish it, and a held candidate is skipped, never failed."""
        key = derived.binding.derivation_key
        if self._gate.gates:
            decision = await self._gate.candidate(
                key,
                await self._approval.candidate_terms(derived),
                source=_derivation_source(candidate),
            )
            if decision.action is GateAction.HOLD:
                return {"status": REOPEN_UNCHANGED}
        self._cleared.add(key)
        return None

    async def _held_locally(self, record: Mapping[str, Any]) -> bool:
        """Whether a listing is paused and no registry holds it: its seller
        withheld it, so only its seller's resume publishes it."""
        if not record.get("paused"):
            return False
        publications = await self._db.load_publications(listing_id=record["listing_id"])
        return not any(row.get("status") == "published" for row in publications)

    async def _publish_stored(self, listing_id: str) -> dict[str, Any]:
        """Publish, or reopen, a listing at the terms it stores, unless it is
        held locally."""
        stored = await self._db.load_listing(listing_id=listing_id)
        if await self._held_locally(stored):
            return {"status": REOPEN_UNCHANGED}
        publication = await _candidate(self._db, stored)
        runtime = self._runtime()
        if stored.get("status") == "open":
            return await runtime.publish(publication)
        return await runtime.reopen(publication, reopened_by="reconciliation")

    async def _reconcile_existing(
        self, candidate: dict[str, Any], derived: Any
    ) -> dict[str, Any] | None:
        key = derived.binding.derivation_key
        existing = await self._db.load_listing_binding_by_derivation(derivation_key=key)
        stored = (
            await self._db.load_listing(listing_id=existing.listing_id)
            if existing is not None
            else None
        )
        if self._approval_keys is not None:
            await self._note_approval_key(candidate, derived, stored, existing)
        if stored is None:
            return await self._gate_new_candidate(candidate, derived)
        listing_id = existing.listing_id
        if stored.get("closed_by") == "seller":
            self.report.record(
                "skip", listing_id=listing_id, reason="closed_by_seller"
            )
            return {"status": REOPEN_UNCHANGED}

        fresh = {
            **derived.listing.model_dump(mode="json"),
            "rate_structure": derived.rate_structure,
        }
        stored_resource = stored_listing_resource(stored)
        binding_backing = capacity_backing(existing.capacity_backing)
        comparison = compare_listing(
            stored_resource=stored_resource,
            stored_terms=_terms_of(stored),
            fresh_resource=fresh["listing_resource"],
            fresh_terms=_terms_of(fresh),
            binding_backing=binding_backing,
            source_backing=capacity_backing(candidate.get("capacity_backing")),
        )
        is_open = stored.get("status") == "open"
        if comparison.outcome in REFUSE:
            logger.warning(
                "[PUBLICATION] listing %s from %s no longer matches its source in "
                "%s; %s",
                listing_id,
                _source_of(candidate),
                list(comparison.differing_fields),
                "closing it" if is_open else "not reopening it",
            )
            if is_open:
                self.report.record(
                    "close",
                    listing_id=listing_id,
                    reason=comparison.outcome,
                    fields=list(comparison.differing_fields),
                )
            else:
                # A refusal, like every one a cycle makes, names its site and
                # pool, so it reaches the site's derivation.
                self.report.record(
                    "refuse",
                    **_derivation_source(candidate),
                    listing_id=listing_id,
                    reason=comparison.outcome,
                    fields=list(comparison.differing_fields),
                )
            if is_open and not self.dry_run:
                await self._reconciliation_close([listing_id])
            return {"status": REOPEN_UNCHANGED}
        if is_open and comparison.outcome == UNCHANGED:
            return {"status": REOPEN_UNCHANGED}

        if self._gate.gates:
            decided = await self._gated_listing(
                candidate, derived, stored, existing, is_open=is_open
            )
            if decided is not None:
                return decided

        action = "refresh" if is_open else "reopen"
        self.report.record(
            action,
            listing_id=listing_id,
            reason=comparison.outcome,
            fields=list(comparison.differing_fields),
        )
        if self.dry_run:
            return {"status": REOPEN_UNCHANGED}
        assert comparison.outcome in REFRESH_IN_PLACE or not is_open
        await self._db.update_listing(
            listing_id=listing_id,
            listing_resource=refreshed_listing_resource(
                stored_resource=stored_resource,
                fresh_resource=fresh["listing_resource"],
                binding_backing=binding_backing,
            ),
            accepted_escrows=fresh.get("accepted_escrows"),
            settlement_options=fresh.get("settlement_options"),
            publication_clauses=derived.publication_clauses(),
            demands=fresh.get("demands"),
            max_duration_seconds=fresh.get("max_duration_seconds"),
            available_until_utc=fresh.get("available_until_utc"),
            rate_structure=derived.rate_structure,
        )
        result = await self._publish_stored(listing_id)
        if not is_open and result.get("status") != REOPEN_UNCHANGED:
            await self._gate.reopened(key)
        return result

    async def _gated_listing(
        self,
        candidate: dict[str, Any],
        derived: Any,
        stored: dict[str, Any],
        existing: Any,
        *,
        is_open: bool,
    ) -> dict[str, Any] | None:
        """Act on the gate's decision for a listing whose terms the cycle would
        change: ``None`` applies the fresh terms, anything else is the result."""
        key = derived.binding.derivation_key
        listing_id = existing.listing_id
        approved = await self._approval.approved_terms(stored)
        fresh = await self._approval.candidate_terms(
            derived,
            stored=stored,
            binding_backing=capacity_backing(existing.capacity_backing),
        )
        decision = await self._gate.listing(
            key,
            listing_id=listing_id,
            is_open=is_open,
            approved=approved,
            fresh=fresh,
            source=_derivation_source(candidate),
        )
        unchanged = {"status": REOPEN_UNCHANGED}
        if decision.action is GateAction.APPLY:
            return None
        if decision.action is GateAction.HOLD:
            return unchanged
        if decision.action is GateAction.CLOSE:
            if is_open:
                self.report.record(
                    "close", listing_id=listing_id, reason=decision.reason
                )
                if not self.dry_run:
                    await self._reconciliation_close([listing_id])
            return unchanged
        if decision.action is GateAction.NARROW:
            assert decision.terms is not None
            self.report.record(
                "refresh" if is_open else "reopen",
                listing_id=listing_id,
                reason="settlement_option_withdrawn",
                options=list(decision.terms.ruled_out),
            )
            if self.dry_run:
                return unchanged
            result = await self._approval.write_narrowed(listing_id, decision.terms)
            if not is_open and result.get("status") != REOPEN_UNCHANGED:
                await self._gate.reopened(key)
            return result
        # KEEP: the approved terms stay; a listing reconciliation closed reopens at them.
        if is_open:
            return unchanged
        self.report.record("reopen", listing_id=listing_id, reason="approved_terms")
        if self.dry_run:
            return unchanged
        result = await self._publish_stored(listing_id)
        if result.get("status") != REOPEN_UNCHANGED:
            await self._gate.reopened(key)
        return result

    def _runtime(self) -> Any:
        return build_publication_runtime(
            self._db, registry_client_factory=_make_registry_client
        )


def _publication_cycle(
    *,
    dry_run: bool,
    site_projections: SiteProjectionState | None = None,
    collect_approval_keys: bool = False,
) -> VmPublicationCycle:
    """A cycle over the composition root's collaborators."""
    return VmPublicationCycle(
        sqlite_client=container.resolved_sqlite_client,
        listing_service=container.resolved_listing_service,
        capacity_runtime=container.resolved_capacity_runtime,
        site_projections=site_projections or container.site_projections(),
        registry=storefront_domain_registry(),
        storefront_url=BASE_URL_OVERRIDE,
        dry_run=dry_run,
        admissibility_default=container.resolved_admissibility_default,
        enter_stage=enter_stage,
        derivation=container.resolved_site_derivation_log,
        approval_mode=publication_approval_mode(),
        approval_retention_seconds=publication_approval_retention_seconds(),
        collect_approval_keys=collect_approval_keys,
    )


async def run_publication_cycle_once(
    *, dry_run: bool, site_projections: SiteProjectionState | None = None
) -> dict[str, Any]:
    """Run, or preview, exactly one publication cycle — the timer's cycle.

    ``site_projections`` is the storefront's state; without one, the cycle reads
    the state the composition root put in the container. Resolving the
    cycle's collaborators, the domain registry among them, is its ``compose``
    stage.
    """

    enter_stage("compose")
    composition = container.resolved_settlement_composition
    if not dry_run and composition is not None:
        # A registry whose recommendations could not be read is read again
        # before options are composed, so the authorities it recommends reach
        # this cycle's listings without a restart. A preview changes nothing,
        # so it reads nothing.
        await composition.disputes.reread()
    return await _publication_cycle(
        dry_run=dry_run, site_projections=site_projections
    ).run()


async def derive_publication_approvals() -> list[SiteApprovalDerivation]:
    """Every configured site's derivation now, as a preview of the publication
    cycle makes it, for the publication approval routes."""
    return await _publication_cycle(
        dry_run=True, collect_approval_keys=True
    ).derive_approvals()


def publication_interval_seconds() -> float:
    """``[capacity].publication_interval_seconds``, the timer's wait between cycles."""
    capacity = getattr(settings, "capacity", None)
    return float(
        getattr(capacity, "publication_interval_seconds", 0)
        or _DEFAULT_INTERVAL_SECONDS
    )


__all__ = [
    "VmPublicationCycle",
    "derive_publication_approvals",
    "new_publication_wake",
    "publication_interval_seconds",
    "run_publication_cycle_once",
    "wake_publication_loop",
]
