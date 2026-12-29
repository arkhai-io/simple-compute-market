"""One bare-metal publication cycle: derive, publish, reconcile, and converge.

A cycle reads every configured site's resource-pool projection from the
storefront's held projection state and fetches no site: the state's poller
keeps it current. It accepts each held generation's bare-metal views as this
domain reads them, reads each pool's declarations and region (see
``site_reading``), and classifies every bare-metal resource (see
``arkhai_bare_metal.storefront_publication``). Candidates are published,
refreshed, or reopened; listings whose resource is unavailable or withdrawn
close; listings at a site whose projection is not held or whose generation this
domain refuses, or in a pool whose declarations do not resolve, are held. A pool
that resolves no positive maximum lease duration publishes with no relative
limit: a reserved deal still carries the buyer's explicit duration, checked at
acceptance against the listing's bounds. A candidate that can
publish no settlement option is refused: its open listing closes when the
storefront's configuration rules out every mechanism its clauses name, and is
held while any of them is unknown. Every cycle then converges each registry the
storefront publishes to on its listings' local status, and closes at each
registry any open bare-metal listing under its principal that it does not hold
open.

A held generation may be stale -- its site's latest poll failed -- and the
cycle derives from it all the same, because holding a site's listings through
an outage is publication's job. A site holding no generation is unknown, not
empty, and holds its listings rather than delisting them. See
openspec/specs/storefront-publication/spec.md, "A site whose projection is not
held holds its listings".

Where ``[capacity].publication_approval`` is ``operator``, the kit's gate is
asked before a new listing is persisted and before a comparison's change is
written or a listing reopened, and the refusal path carries the same hook, so
no new listing or changed term of sale reaches a registry without an approval
of its exact terms (see ``publication_approval``).

The capacity-publication kit's cycle driver runs the synchronous core
publication runner in a worker thread and returns each callback to the event
loop for the storefront's own async persistence and the kit publication runtime.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import replace
from functools import partial
from typing import Any, TypeVar

import injected_time
from arkhai_bare_metal import (
    BACKING_CHANGED,
    BARE_METAL_OFFERING_MODE,
    CANDIDATE,
    HELD,
    IDENTITY_CHANGED,
    POOL_ADMITTED,
    UNAVAILABLE,
    UNCHANGED,
    BareMetalListing,
    BareMetalSiteClassification,
    approval_resource,
    compare_bare_metal_listing,
    listing_terms,
)
from core_storefront.domain_registry import StorefrontDomainRegistry
from core_storefront.publication_composition import (
    build_storefront_publication_selection,
)
from core_storefront.publication_runner import (
    REOPEN_UNCHANGED,
    NoSettlementOption,
    PublicationPayload,
    PublicationSourceSelection,
)
from core_storefront.sqlite_client import SellerClosedListingError
from core_storefront.site_projections import ProjectionCacheView
from market_capacity_publication import (
    RESOURCE_POOL,
    ApprovalKeys,
    BoundListing,
    GateAction,
    ListingLocks,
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
    backing_changed,
    converge_registries,
    payload_refusal_reason,
    retire_unheld_listings,
)
from market_identity import Identity
from market_storefront_kit import LifecycleRouteError
from market_resource_pools_contracts.backing import capacity_backing

from .listing_binding import bare_metal_listing_binding
from .publication_approval import BareMetalPublicationApproval, stored_listing_resource
from .publication_terms import (
    ConfiguredTerms,
    held_pool_view,
    policy_tags,
    read_site,
)
from .publication_service import (
    BareMetalPublicationHooks,
    RegistryClientFactory,
    bare_metal_publication_candidate,
    build_publication_runtime,
)
from .pool_overrides import (
    BareMetalPoolOverride,
    read_bare_metal_pool_overrides,
)
from .site_reading import SitePoolReading
from .sqlite_client import SQLiteClient

logger = logging.getLogger(__name__)

T = TypeVar("T")

PayloadBuilder = Callable[[dict[str, Any]], Awaitable[PublicationPayload]]

# Why reconciliation closes a listing, as the report names it.
CLOSE_SOURCE_GONE = "source_gone"
CLOSE_UNAVAILABLE = "unavailable"

#: The report naming a resource whose view the site could not build: its
#: declaration cannot be read, so its listing is held.
VIEW_UNBUILDABLE = "publication_view_unbuildable"


class BareMetalPublicationError(LifecycleRouteError):
    """A publication cycle the storefront cannot compose, and why.

    Its text names what is missing -- the site projection state, a registry,
    the settlement configuration -- and never a configured value, so a recorded
    cycle outcome carries it. A step answers it as 503: the storefront cannot
    publish until it is composed with what it names.
    """

    def __init__(self, detail: str) -> None:
        super().__init__(503, detail)


def _no_stage(_stage: str) -> None:
    return None


def build_bare_metal_publication_selection(
    registry: StorefrontDomainRegistry,
    *,
    open_keys: Callable[[str], set[str]],
    close_stale: Callable[[str, str], list[str]],
    available_candidates: Callable[[str], list[dict[str, Any]]],
    record_published: Callable[[str, dict[str, Any], str], None],
    reopen_existing: Callable[..., dict[str, Any] | None],
    close_candidate_listing: Callable[[str, str, dict[str, Any], str], None],
) -> PublicationSourceSelection:
    """Select the exact registered bare-metal publication capability."""
    registration = registry.resolve_mode(BARE_METAL_OFFERING_MODE)
    selection = build_storefront_publication_selection(
        registry,
        contributions=(registration.contribution_id,),
        source_kwargs_by_contribution={
            registration.contribution_id: {
                "open_keys": open_keys,
                "close_stale": close_stale,
                "available_candidates": available_candidates,
                "record_published": record_published,
                "reopen_existing": reopen_existing,
                "close_candidate_listing": close_candidate_listing,
            },
        },
    )
    (source,) = selection.sources
    if source.name != registration.contribution_id:
        raise ValueError(
            "bare-metal publication source must match its registered contribution"
        )

    def listing_resource(candidate: dict[str, Any]) -> dict[str, Any]:
        listing_resource = source.listing_resource(candidate)
        listing_resource["offering_mode"] = registration.binding.offering_mode
        return listing_resource

    return PublicationSourceSelection(
        sources=(replace(source, listing_resource=listing_resource),),
    )


def _source_of(candidate: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "site_id": candidate.get("site_id"),
        "pool_id": candidate.get("pool_id"),
        "physical_resource_id": candidate.get("physical_resource_id"),
    }


class BareMetalPublicationCycle:
    """One cycle of bare-metal publication over every configured site.

    ``site_projections`` is the storefront's one held projection state and
    ``site_ids`` its configured sites. ``default_max_duration_seconds`` is the
    configured lease bound a pool's override or hint replaces.
    ``default_publication_clauses`` and ``publication_clauses_by_model`` are the
    configured tiers of each listing's clauses: a listing takes its pool's
    override, else the pool's hint for its GPU model, else the pool's hint for
    the whole pool, else its model's configured clauses, else the flat ones
    (`market_resource_pools_contracts.listing_terms`). ``enter_stage`` names each stage the
    cycle reaches -- ``compose``, ``run``, ``converge`` -- for the loop
    controller's record of a failed cycle, and ``derivation`` receives each
    site's holds, refusals, and reports once the cycle has derived them.

    In ``operator`` ``approval_mode`` a new listing is published, and a changed
    term of sale applied, only once the storefront's approval record holds an
    approval of its exact terms, judged with ``settlement_composition``; the
    record's rows older than ``approval_retention_seconds`` past their
    withdrawal are pruned when a cycle that is not a preview ends. That mode
    needs ``locks``, the storefront's own listing locks, under which its
    sends take turns and each local write of status or terms is made.
    """

    def __init__(
        self,
        *,
        sqlite_client: SQLiteClient,
        registry: StorefrontDomainRegistry,
        site_projections: SiteProjectionState,
        site_ids: Sequence[str],
        registry_client_factory: RegistryClientFactory,
        registry_urls: Sequence[str],
        storefront_url: str,
        seller_principal: Identity,
        build_payload: PayloadBuilder,
        default_max_duration_seconds: int | None = None,
        default_available_until_utc: str | None = None,
        default_publication_clauses: Sequence[Any] | None = None,
        publication_clauses_by_model: Mapping[str, Sequence[Any]] | None = None,
        enter_stage: Callable[[str], None] = _no_stage,
        derivation: SiteDerivationLog | None = None,
        approval_mode: PublicationApprovalMode = PublicationApprovalMode.AUTOMATIC,
        approval_retention_seconds: int | None = None,
        settlement_composition: Callable[[], Any | None] = lambda: None,
        locks: ListingLocks | None = None,
    ) -> None:
        self._db = sqlite_client
        self._registry = registry
        self._configured_terms = ConfiguredTerms.of(
            default_clauses=default_publication_clauses,
            clauses_by_model=publication_clauses_by_model,
            max_duration_seconds=default_max_duration_seconds,
            available_until_utc=default_available_until_utc,
        )
        operator = approval_mode is PublicationApprovalMode.OPERATOR
        if operator and locks is None:
            raise ValueError("operator mode needs the storefront's listing locks")
        self._locks = locks if operator else None
        self._site_projections = site_projections
        self._site_ids = tuple(site_ids)
        self._enter_stage = enter_stage
        self._derivation = derivation
        self._storefront_url = storefront_url
        self._seller_principal = seller_principal
        self._payload_builder = build_payload
        self._runtime = build_publication_runtime(
            sqlite_client,
            registry_client_factory,
            registry_urls=registry_urls,
            storefront_url=storefront_url,
            publisher=seller_principal,
            operator_sends=self._locks,
        )
        self._hooks = BareMetalPublicationHooks(sqlite_client, publisher=seller_principal)
        self.report = PublicationCycleReport()
        self._driver = PublicationCycleDriver()
        self._classifications: dict[str, BareMetalSiteClassification] = {}
        self._held_pools: set[tuple[str, str]] = set()
        # The keys a preview collects for the approval routes, else ``None``.
        self._approval_keys: ApprovalKeys | None = None
        self._candidates: list[dict[str, Any]] = []
        self._pending: dict[int, dict[str, Any]] = {}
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
            locks=self._locks,
        )
        self._approval = BareMetalPublicationApproval(
            composition=settlement_composition,
            sqlite_client=sqlite_client,
            republish=self._publish_stored,
            listing_state=self._listing_state,
            site_view=partial(held_pool_view, site_projections),
            configured=self._configured_terms,
        )
        # The derivation keys the gate let through to a new listing's
        # persistence, so no listing is created that the gate did not decide.
        self._cleared: set[str] = set()
        self._refusals = RefusedCandidates(
            self.report,
            call=self._await,
            listings=sqlite_client,
            derivation_key=lambda candidate: str(candidate["derivation_key"]),
            derivation_source=_source_of,
            reconciliation_close=self._reconciliation_close,
            gate=self._gate,
            approval=self._approval,
            source_backing=lambda candidate: str(
                candidate["listing_resource"]["capacity_backing"]
            ),
        )
        self._overrides: dict[tuple[str, str], BareMetalPoolOverride] = {}
        self._dry_run = False

    def _await(self, awaitable: Awaitable[T]) -> T:
        return self._driver.call(awaitable)

    def _listing_state(self, listing_id: str) -> AbstractAsyncContextManager[None]:
        """The listing's state lock around one local write, in ``operator``
        mode; ``automatic`` mode takes none."""
        return nullcontext() if self._locks is None else self._locks.state(listing_id)

    # -- run -------------------------------------------------------------

    async def run(self, *, dry_run: bool = False) -> dict[str, Any]:
        """Run one cycle; with ``dry_run``, report what it would do and do none of it.

        A dry run reads the held projections, the stored listings, and the
        registries as a cycle would, and writes nothing: no listing, binding,
        close, publication, or registry repair. Its report names each open,
        close, refresh, reopen, and hold the cycle would make.
        """
        self._dry_run = dry_run
        self.report.dry_run = dry_run
        await self._derive()
        if self._derivation is not None:
            self._derivation.record(
                self._registry.resolve_mode(BARE_METAL_OFFERING_MODE).contribution_id,
                self.report,
                self._site_ids,
            )
        self._enter_stage("converge")
        await converge_registries(self._runtime, self.report)
        await retire_unheld_listings(self._runtime, self.report)
        await self._gate.prune()
        return self.report.as_dict()

    async def derive_approvals(self) -> list[SiteApprovalDerivation]:
        """Each configured site's derivation as the publication approval routes
        read it: a preview of this cycle, which reaches no registry and records
        nothing."""
        self._dry_run = True
        self.report.dry_run = True
        self._approval_keys = ApprovalKeys()
        await self._derive()
        listings = [
            (binding.listing_id, binding)
            for binding in await self._db.list_bare_metal_listing_bindings(
                site_ids=self._site_ids
            )
        ]
        return self._approval_keys.site_derivations(
            self.report.actions,
            listings=listings,
            site_ids=self._site_ids,
            holding_reports={VIEW_UNBUILDABLE},
        )

    async def _derive(self) -> None:
        """Derive every configured site's candidates and act on each."""
        self._enter_stage("compose")
        await self._gate.read_epochs()
        await self._complete_interrupted_closes()
        # Read once, before any site, so every site in a cycle sees one view.
        self._overrides = await asyncio.to_thread(
            read_bare_metal_pool_overrides,
            self._db.db_path,
            configured_max_duration_seconds=None,
        )
        # Every site's held generation is read together, with nothing awaited
        # between, so one cycle reads one generation of each site.
        held = {
            site_id: self._site_projections.view(site_id, RESOURCE_POOL)
            for site_id in self._site_ids
        }
        for site_id in sorted(held):
            self._classify_site(site_id, held[site_id])
        selection = build_bare_metal_publication_selection(
            self._registry,
            open_keys=self._open_keys,
            close_stale=self._close_stale,
            available_candidates=lambda _db_path: list(self._candidates),
            record_published=self._record_published,
            reopen_existing=self._reopen_existing,
            close_candidate_listing=self._refusals.close_candidate_listing,
        )
        self._enter_stage("run")
        result = await self._driver.run(
            selection.build_sources(),
            db_path=self._db.db_path,
            base_url=self._storefront_url,
            build_payload=self._build_payload,
            publish_listing=self._publish_listing,
            close_stale=True,
            skip_open=False,
        )
        for candidate, reason in result.failed:
            # A candidate whose payload was refused is in the site derivation,
            # whose log records it once when it appears, not every cycle.
            if self._refusals.refused(candidate):
                continue
            logger.warning(
                "bare-metal candidate %s failed: %s", _source_of(candidate), reason
            )

    async def _complete_interrupted_closes(self) -> None:
        """Close each open listing whose key is marked ``closed``, whatever its
        source now states: a stop fell between the mark and the close. An
        unchanged listing, or one whose pool or machine is held, reaches the
        gate on no other path."""
        if not self._gate.gates:
            return
        bindings = await self._db.list_open_bare_metal_listing_bindings(
            site_ids=self._site_ids
        )
        for binding in bindings:
            decision = await self._gate.closing(
                binding.derivation_key, listing_id=binding.listing_id
            )
            if decision is None:
                continue
            if not self._dry_run:
                result = await self._reconciliation_close([binding.listing_id])
                if binding.listing_id not in result["closed"]:
                    self.report.record(
                        "fail",
                        listing_id=binding.listing_id,
                        reason="local_close_failed",
                    )
                    continue
            self.report.record(
                "close", listing_id=binding.listing_id, reason=decision.reason
            )

    def _classify_site(self, site_id: str, view: ProjectionCacheView[Any]) -> None:
        """Accept and classify one site's held generation, or hold the site.

        Every hold, refusal, and report goes to the cycle's report, which the
        site-derivation log records and logs as each entry appears and clears.
        """
        if view.value is None or view.identity is None:
            self.report.record(
                "hold",
                site_id=site_id,
                reason="site_projection_unknown",
                **({"error": view.last_error} if view.last_error else {}),
            )
            return
        try:
            site = read_site(
                site_id,
                view,
                self._overrides,
                self._configured_terms.default_bounds,
            )
        except ValueError as exc:
            self.report.record(
                "hold", site_id=site_id, reason="site_projection_refused", error=str(exc)
            )
            return
        pools, reading, generation = site.pools, site.reading, site.generation
        site_overrides, classification = site.overrides, site.classification
        held_pools = self._report_pools(site_id, reading, site_overrides)
        self._classifications[site_id] = classification
        for item in classification.resources:
            # A machine held, alone or with its pool, yields no candidate, but
            # one whose shape reads still has a key, which no terms can be
            # read for.
            if item.shape_digest is not None and (
                item.classification == HELD or item.pool_id in held_pools
            ):
                self._note_underivable(
                    self._key(
                        site_id, item.pool_id, item.physical_resource_id, item.shape_digest
                    ),
                    {
                        "site_id": site_id,
                        "pool_id": item.pool_id,
                        "physical_resource_id": item.physical_resource_id,
                    },
                    held_pools.get(item.pool_id, "pool_unresolvable"),
                )
        for item in classification.of(HELD):
            # A pool held whole is reported once, with its reasons, above; a
            # machine in it is reported too only for its own declaration. One
            # the site built no view for is reported as unbuildable below.
            if item.view_unbuildable or (item.pool_id in held_pools and not item.problems):
                continue
            self.report.record(
                "hold",
                site_id=site_id,
                pool_id=item.pool_id,
                physical_resource_id=item.physical_resource_id,
                reason="declaration_unresolvable" if item.problems else "pool_unresolvable",
                **({"problems": list(item.problems)} if item.problems else {}),
            )
        for unbuildable in generation.view_problems:
            # The site built no view for this resource, so it yields no
            # listing; an open one is held, as an unreadable declaration is,
            # and closes only as a withdrawn source: its declaration disabled,
            # or its pool no longer admitting bare metal. The reasons are its
            # declaration's, named for the seller.
            self.report.record(
                "report",
                site_id=site_id,
                pool_id=unbuildable.pool_id,
                physical_resource_id=unbuildable.physical_resource_id,
                reason=VIEW_UNBUILDABLE,
                problems=list(unbuildable.problems),
            )
        for item in classification.resources:
            if item.publication_capabilities_ignored:
                self.report.record(
                    "report",
                    site_id=site_id,
                    pool_id=item.pool_id,
                    physical_resource_id=item.physical_resource_id,
                    reason="publication_capabilities_ignored",
                )
        self._report_unpublished_rates(site_id, reading, classification)
        tags_by_pool = {
            str(pool.get("pool_id", "")): policy_tags(pool) for pool in pools
        }
        for candidate in classification.candidates:
            if candidate["pool_id"] in held_pools:
                continue
            override = site_overrides.get(candidate["pool_id"])
            tags = tags_by_pool.get(candidate["pool_id"], {})
            gpu_model = candidate["listing"].gpu_model
            clauses = self._configured_terms.resolve(
                tags, gpu_model=gpu_model, override=override
            )
            candidate["settlement_choices"] = self._configured_terms.choices(
                tags, gpu_model=gpu_model, override=override
            )
            if clauses is not None:
                candidate["resolved_clauses"] = clauses
            if override is not None:
                _apply_override(candidate, override)
            bounds = reading.capacity_bounds[candidate["pool_id"]]
            candidate["max_duration_seconds"] = bounds.positive_max_duration_seconds
            candidate["available_until_utc"] = bounds.available_until_utc
            candidate["derivation_key"] = self._key(
                site_id,
                candidate["pool_id"],
                candidate["physical_resource_id"],
                candidate["shape_digest"],
            )
            self._candidates.append(candidate)

    def _report_pools(
        self,
        site_id: str,
        reading: SitePoolReading,
        site_overrides: Mapping[str, BareMetalPoolOverride],
    ) -> dict[str, str]:
        """Hold every pool a site's declarations leave unpublishable, each once
        per reason with what makes it so, and record each pool-level refusal and
        report. Returns the pools held, whether or not they have members, each
        with its first reason: a held pool's open listings are neither refreshed
        nor closed."""
        held: dict[str, str] = {}

        def hold(pool_id: str, reason: str, problems: Sequence[str] = ()) -> None:
            held.setdefault(pool_id, reason)
            self._held_pools.add((site_id, pool_id))
            self.report.record(
                "hold",
                site_id=site_id,
                pool_id=pool_id,
                reason=reason,
                **({"problems": list(problems)} if problems else {}),
            )

        for pool_id, problems in sorted(reading.unresolvable.items()):
            hold(pool_id, "pool_unresolvable", problems)
        # Held, not withdrawn: a missing region is a declaration to repair, and
        # the listings it already published stay as they are.
        for pool_id in sorted(reading.regionless):
            hold(pool_id, "pool_region_missing")
        for pool_id, problems in sorted(reading.unreadable_overrides.items()):
            override = site_overrides.get(pool_id)
            hold(
                pool_id,
                "pool_override_terms_conflict"
                if override is not None and override.term_conflicts
                else "pool_override_unreadable",
                problems,
            )
        for pool_id, problems in sorted(reading.unreadable_asking_rates.items()):
            hold(pool_id, "asking_rates_unreadable", problems)
        for pool_id, problems in sorted(reading.duration_conflicts.items()):
            hold(pool_id, "pool_override_terms_conflict", problems)
        for pool_id, problems in sorted(reading.unreadable_capacity_bounds.items()):
            hold(pool_id, "capacity_bounds_unreadable", problems)
        for pool_id in reading.listing_shapes_stated:
            self.report.record(
                "report",
                site_id=site_id,
                pool_id=pool_id,
                reason="listing_shapes_not_applicable",
            )
        return held

    def _report_unpublished_rates(
        self, site_id: str, reading: SitePoolReading, classification: Any
    ) -> None:
        """Report each priced shape no machine in its pool publishes: such a
        price reaches no buyer, which the seller should be able to see."""
        published: dict[str, set[str]] = {}
        for candidate in classification.candidates:
            published.setdefault(candidate["pool_id"], set()).add(candidate["shape_digest"])
        for pool_id, resolution in sorted(reading.asking_rates.items()):
            if reading.admission.get(pool_id) != POOL_ADMITTED:
                continue
            unpublished = resolution.unpublished(published.get(pool_id, ()))
            if unpublished:
                self.report.record(
                    "report",
                    site_id=site_id,
                    pool_id=pool_id,
                    reason="asking_rate_shape_unpublished",
                    shapes=[unpublished[digest] for digest in sorted(unpublished)],
                )

    def _key(
        self, site_id: str, pool_id: str, physical_resource_id: str, shape_digest: str
    ) -> str:
        return self._db.bare_metal_derivation_key(
            site_id=site_id,
            pool_id=pool_id,
            physical_resource_id=physical_resource_id,
            shape_digest=shape_digest,
        )

    # -- reconciliation (worker thread) ----------------------------------

    def _open_keys(self, _db_path: str) -> set[str]:
        bindings = self._await(
            self._db.list_open_bare_metal_listing_bindings(site_ids=self._site_ids)
        )
        return {binding.derivation_key for binding in bindings}

    def _close_stale(self, _db_path: str, _base_url: str) -> list[str]:
        """Close from the disjoint classes, only at sites whose generation was accepted.

        Each open binding is matched to its resource by the site, pool, and
        Physical Resource it records, before its key: a resource held for an
        unreadable declaration has no shape and so no key to match on. Then:

        - a held resource, or one in a held pool, leaves the listing as it is;
        - a candidate under the binding's own key is left to publication;
        - an unavailable resource under the binding's own key closes for
          availability;
        - anything else closes as a withdrawn source: a withdrawn or absent
          resource, or one whose key differs because its declared shape changed
          or because the binding predates shape-bearing keys. A changed shape's
          successor is published under its new key in the same run.

        Each listing is in at most one class, so the plan never names one twice.
        """
        if not self._classifications:
            return []
        bindings = self._await(
            self._db.list_open_bare_metal_listing_bindings(
                site_ids=tuple(self._classifications)
            )
        )
        resources = {
            (site_id, item.pool_id, item.physical_resource_id): item
            for site_id, classification in self._classifications.items()
            for item in classification.resources
        }
        plan: list[str] = []
        reasons: dict[str, str] = {}
        for binding in bindings:
            if (binding.site_id, binding.pool_id) in self._held_pools:
                continue
            item = resources.get(
                (binding.site_id, binding.pool_id, binding.physical_resource_id)
            )
            if item is not None and item.classification == HELD:
                continue
            same_key = (
                item is not None
                and item.shape_digest is not None
                and binding.derivation_key
                == self._key(
                    binding.site_id,
                    item.pool_id,
                    item.physical_resource_id,
                    item.shape_digest,
                )
            )
            if same_key and item.classification == CANDIDATE:
                continue
            reason = (
                CLOSE_UNAVAILABLE
                if same_key and item.classification == UNAVAILABLE
                else CLOSE_SOURCE_GONE
            )
            plan.append(binding.listing_id)
            reasons[binding.listing_id] = reason
        if not plan:
            return []
        if self._dry_run:
            for listing_id in plan:
                self.report.record("close", listing_id=listing_id, reason=reasons[listing_id])
            return plan
        result = self._await(self._reconciliation_close(plan))
        for listing_id in result["closed"]:
            self.report.record("close", listing_id=listing_id, reason=reasons[listing_id])
        for listing_id in result["failed_closes"]:
            self.report.record("fail", listing_id=listing_id, reason="local_close_failed")
        return list(result["closed"])

    async def _reconciliation_close(
        self, listing_ids: list[str]
    ) -> dict[str, tuple[str, ...]]:
        bound: list[BoundListing] = []
        for listing_id in listing_ids:
            binding = await self._hooks.binding_for_listing(listing_id)
            if binding is None:
                raise RuntimeError(f"open listing {listing_id!r} has no binding")
            bound.append(BoundListing(listing_id, binding))
        return await self._runtime.reconcile(ReconciliationPlan(close=tuple(bound)))

    # -- publication (worker thread) -------------------------------------

    def _build_payload(
        self,
        _source: Any,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
    ) -> PublicationPayload | NoSettlementOption | str:
        """The candidate's payload, or its refusal recorded under its site.

        A candidate with no settlement option is refused where configuration
        rules out every mechanism its clauses name, and held while any of them
        is unknown; the runner then closes or keeps its open listing.
        """
        try:
            payload = self._await(self._payload_builder(candidate))
        except Exception as exc:
            self._note_underivable(
                str(candidate["derivation_key"]),
                _source_of(candidate),
                payload_refusal_reason(exc),
            )
            return self._refusals.refuse(candidate, exc)
        self._pending[id(listing_resource)] = candidate
        return payload

    def _record_published(
        self, _db_path: str, _candidate: dict[str, Any], _listing_id: str
    ) -> None:
        # The listing and its binding were written before any registry was told.
        return None

    def _publish_listing(
        self,
        listing_resource: dict[str, Any],
        accepted_escrows: list[dict[str, Any]],
        demands: list[dict[str, Any]],
        max_duration_seconds: int | None,
        *,
        settlement_options: list[dict[str, Any]] | None = None,
        publication_clauses: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        candidate = self._pending.pop(id(listing_resource))
        try:
            response = self._await(
                self._publish_new(
                    candidate,
                    listing_resource,
                    accepted_escrows=accepted_escrows,
                    settlement_options=settlement_options or [],
                    publication_clauses=publication_clauses or [],
                    demands=demands,
                    max_duration_seconds=max_duration_seconds,
                )
            )
        except Exception as exc:
            self.report.record("fail", source=_source_of(candidate), reason=str(exc))
            raise
        self.report.record(
            "publish",
            listing_id=response.get("listing_id"),
            source=_source_of(candidate),
            status=response.get("status"),
        )
        return response

    async def _publish_new(
        self,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
        *,
        accepted_escrows: list[dict[str, Any]],
        settlement_options: list[dict[str, Any]],
        publication_clauses: list[dict[str, Any]],
        demands: list[dict[str, Any]],
        max_duration_seconds: int | None,
    ) -> dict[str, Any]:
        if str(candidate["derivation_key"]) not in self._cleared:
            raise RuntimeError(
                "a new listing reached persistence without the publication gate's decision"
            )
        if self._dry_run:
            # Nothing is recorded or published, so the listing has no identity.
            return {"listing_id": None, "status": "dry_run"}
        listing_id = uuid.uuid4().hex
        now = injected_time.now_datetime().isoformat()
        # Recorded locally, with its binding, before any registry is told: a
        # registry must never hold a listing the storefront has no record of.
        await self._db.upsert_bare_metal_listing(
            listing_id=listing_id,
            status="open",
            created_at=now,
            updated_at=now,
            seller_principal=self._seller_principal,
            storefront_url=self._storefront_url,
            listing=_listing(
                listing_resource, max_duration_seconds, candidate.get("available_until_utc")
            ),
            accepted_escrows=accepted_escrows,
            settlement_options=settlement_options,
            publication_clauses=publication_clauses,
            demands=demands,
            site_id=str(candidate["site_id"]),
            pool_id=str(candidate["pool_id"]),
            physical_resource_id=str(candidate["physical_resource_id"]),
        )
        published = await self._runtime.publish(
            await bare_metal_publication_candidate(self._db, listing_id)
        )
        return {**published, "listing_id": listing_id}

    def _reopen_existing(
        self,
        _db_path: str,
        _base_url: str,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
        accepted_escrows: list[dict[str, Any]],
        demands: list[dict[str, Any]],
        max_duration_seconds: int | None,
        *,
        settlement_options: list[dict[str, Any]] | None = None,
        publication_clauses: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        try:
            result = self._await(
                self._reconcile_existing(
                    candidate,
                    listing_resource,
                    accepted_escrows=accepted_escrows,
                    settlement_options=settlement_options or [],
                    publication_clauses=publication_clauses or [],
                    demands=demands,
                    max_duration_seconds=max_duration_seconds,
                )
            )
        except Exception as exc:
            self.report.record("fail", source=_source_of(candidate), reason=str(exc))
            raise
        if result is None:
            return None
        # A new listing is created only when nothing is bound under the key.
        self._pending.pop(id(listing_resource), None)
        return result

    async def _reconcile_existing(
        self,
        candidate: dict[str, Any],
        listing_resource: dict[str, Any],
        *,
        accepted_escrows: list[dict[str, Any]],
        settlement_options: list[dict[str, Any]],
        publication_clauses: list[dict[str, Any]],
        demands: list[dict[str, Any]],
        max_duration_seconds: int | None,
    ) -> dict[str, Any] | None:
        key = str(candidate["derivation_key"])
        fresh_resource = _persisted_resource(listing_resource, max_duration_seconds)
        fresh_terms = {
            "accepted_escrows": accepted_escrows,
            "settlement_options": settlement_options,
            "demands": demands,
            "max_duration_seconds": max_duration_seconds,
            "available_until_utc": candidate.get("available_until_utc"),
        }
        existing = await self._db.load_listing_binding_by_derivation(derivation_key=key)
        stored = (
            await self._db.load_listing(listing_id=existing.listing_id)
            if existing is not None
            else None
        )
        if existing is not None and stored is None:
            raise RuntimeError(f"listing {existing.listing_id!r} has a binding and no listing")
        if self._approval_keys is not None:
            await self._note_approval_key(
                candidate,
                fresh_resource,
                fresh_terms,
                publication_clauses,
                stored,
                existing.listing_id if existing is not None else None,
            )
        if existing is None:
            return await self._gate_new_candidate(
                candidate, fresh_resource, fresh_terms, publication_clauses
            )
        listing_id = existing.listing_id
        if stored.get("closed_by") == "seller":
            self.report.record("skip", listing_id=listing_id, reason="closed_by_seller")
            return {"status": REOPEN_UNCHANGED}

        binding = await bare_metal_listing_binding(self._db, listing_id)
        if binding is None:
            raise RuntimeError(f"listing {listing_id!r} has no complete binding")
        comparison = compare_bare_metal_listing(
            backing_changed=backing_changed(
                binding, capacity_backing(listing_resource["capacity_backing"])
            ),
            stored_resource=stored_listing_resource(stored),
            stored_terms=listing_terms(stored),
            fresh_resource=fresh_resource,
            fresh_terms=fresh_terms,
        )
        is_open = stored.get("status") == "open"
        if comparison.outcome in (IDENTITY_CHANGED, BACKING_CHANGED):
            logger.warning(
                "bare-metal listing %s no longer matches its Physical Resource in %s; %s",
                listing_id,
                list(comparison.differing_fields),
                "closing it" if is_open else "not reopening it",
            )
            if is_open and self._dry_run:
                self.report.record(
                    "close",
                    listing_id=listing_id,
                    reason=comparison.outcome,
                    fields=list(comparison.differing_fields),
                )
            elif is_open:
                result = await self._reconciliation_close([listing_id])
                if listing_id in result["closed"]:
                    self.report.record(
                        "close",
                        listing_id=listing_id,
                        reason=comparison.outcome,
                        fields=list(comparison.differing_fields),
                    )
                else:
                    self.report.record(
                        "fail", listing_id=listing_id, reason="local_close_failed"
                    )
            else:
                # A refusal, like every one a cycle makes, names its site, pool,
                # and Physical Resource, so it reaches the site's derivation.
                self.report.record(
                    "refuse",
                    **_source_of(candidate),
                    listing_id=listing_id,
                    reason=comparison.outcome,
                    fields=list(comparison.differing_fields),
                )
            return {"status": REOPEN_UNCHANGED}
        if is_open and comparison.outcome == UNCHANGED:
            return {"status": REOPEN_UNCHANGED}
        if self._gate.gates:
            decided = await self._gated_listing(
                candidate,
                listing_id,
                stored,
                fresh_resource,
                fresh_terms,
                publication_clauses,
                is_open=is_open,
            )
            if decided is not None:
                return decided
        if self._dry_run:
            action = "refresh" if is_open else "reopen"
            self.report.record(
                action,
                listing_id=listing_id,
                fields=list(comparison.differing_fields),
                status="dry_run",
            )
            logger.info(
                "bare-metal listing %s would be %s (dry run): %s",
                listing_id,
                "refreshed" if is_open else "reopened",
                list(comparison.differing_fields),
            )
            # The preview changes nothing, so the driver is told the listing is
            # unchanged, which it skips; it counts `published` and `disabled` as
            # published and any other status as a failed candidate.
            return {"status": REOPEN_UNCHANGED}

        # The stored identity with the fresh terms of sale: a field the listing
        # never published is not added by a rate change, so what is written is
        # the shape a publication approval binds.
        written = approval_resource(
            stored_resource=stored_listing_resource(stored),
            fresh_resource=fresh_resource,
        )
        async with self._listing_state(listing_id):
            await self._db.update_listing(
                listing_id=listing_id,
                listing_resource=written,
                accepted_escrows=accepted_escrows,
                settlement_options=settlement_options,
                publication_clauses=publication_clauses,
                demands=demands,
                max_duration_seconds=max_duration_seconds,
                available_until_utc=candidate.get("available_until_utc"),
            )
        result = await self._publish_stored(listing_id)
        if result.get("status") == REOPEN_UNCHANGED:
            return result
        self.report.record(
            "refresh" if is_open else "reopen",
            listing_id=listing_id,
            fields=list(comparison.differing_fields),
            status=result.get("status"),
        )
        return result

    async def _publish_stored(self, listing_id: str) -> dict[str, Any]:
        """Publish, or reopen, a listing at the terms it stores; a listing its
        seller closed meanwhile is left closed."""
        stored = await self._db.load_listing(listing_id=listing_id)
        publication = await bare_metal_publication_candidate(self._db, listing_id)
        if stored is not None and stored.get("status") == "open":
            return await self._runtime.publish(publication)
        binding = await self._db.load_listing_binding(listing_id=listing_id)
        try:
            # A reopened listing's mark clears with the write that reopens it.
            result = await self._runtime.reopen(
                publication,
                reopened_by="reconciliation",
                admitted=partial(self._gate.unwithdrawn, binding.derivation_key),
                written=partial(self._gate.reopened, binding.derivation_key),
            )
        except SellerClosedListingError:
            self.report.record("skip", listing_id=listing_id, reason="closed_by_seller")
            return {"status": REOPEN_UNCHANGED}
        if result.get("status") == "withdrawn":
            self._hold_withdrawn(listing_id)
            return {"status": REOPEN_UNCHANGED}
        return result

    def _hold_withdrawn(self, listing_id: str) -> None:
        """Report a reopen given up because its key was withdrawn after the
        cycle decided it, in place of the reopen already reported. The next
        cycle judges the listing again."""
        self.report.actions[:] = [
            item
            for item in self.report.actions
            if (item["action"], item.get("listing_id")) != ("reopen", listing_id)
        ]
        self.report.record(
            "hold", listing_id=listing_id, reason="withdrawn_during_cycle"
        )

    # -- publication approval --------------------------------------------

    async def _gate_new_candidate(
        self,
        candidate: dict[str, Any],
        fresh_resource: Mapping[str, Any],
        fresh_terms: Mapping[str, Any],
        publication_clauses: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any] | None:
        """Ask the gate about a candidate no listing holds: ``None`` lets the
        runner publish it, and a held candidate is skipped, never failed."""
        key = str(candidate["derivation_key"])
        if self._gate.gates:
            decision = await self._gate.candidate(
                key,
                await self._approval.candidate_terms(
                    resource=fresh_resource,
                    terms=fresh_terms,
                    clauses=publication_clauses,
                ),
                source=_source_of(candidate),
            )
            if decision.action is GateAction.HOLD:
                return {"status": REOPEN_UNCHANGED}
        self._cleared.add(key)
        return None

    async def _note_approval_key(
        self,
        candidate: Mapping[str, Any],
        fresh_resource: Mapping[str, Any],
        fresh_terms: Mapping[str, Any],
        publication_clauses: Sequence[Mapping[str, Any]],
        stored: Mapping[str, Any] | None,
        listing_id: str | None,
    ) -> None:
        """Keep a derived key's current terms, read as the gate reads them: for
        a bound listing, its identity with the fresh terms."""
        assert self._approval_keys is not None
        key = str(candidate["derivation_key"])
        source = _source_of(candidate)
        if listing_id is not None:
            source = {**source, "listing_id": listing_id}
        self._approval_keys.unreadable(key, source)
        fresh = await self._approval.candidate_terms(
            resource=fresh_resource,
            terms=fresh_terms,
            clauses=publication_clauses,
            stored=stored,
        )
        approved = (
            await self._approval.approved_terms(stored) if stored is not None else None
        )
        self._approval_keys.note(key, source, fresh, approved)

    def _note_underivable(
        self, key: str, source: Mapping[str, Any], reason: str
    ) -> None:
        """Keep a candidate that has a key but no terms to approve."""
        if self._approval_keys is not None:
            self._approval_keys.underivable(key, source, reason)

    async def _gated_listing(
        self,
        candidate: dict[str, Any],
        listing_id: str,
        stored: Mapping[str, Any],
        fresh_resource: Mapping[str, Any],
        fresh_terms: Mapping[str, Any],
        publication_clauses: Sequence[Mapping[str, Any]],
        *,
        is_open: bool,
    ) -> dict[str, Any] | None:
        """Act on the gate's decision for a listing whose terms the cycle would
        change: ``None`` applies the fresh terms, anything else is the result."""
        key = str(candidate["derivation_key"])
        decision = await self._gate.listing(
            key,
            listing_id=listing_id,
            is_open=is_open,
            approved=await self._approval.approved_terms(stored),
            fresh=await self._approval.candidate_terms(
                resource=fresh_resource,
                terms=fresh_terms,
                clauses=publication_clauses,
                stored=stored,
            ),
            source=_source_of(candidate),
        )
        unchanged = {"status": REOPEN_UNCHANGED}
        if decision.action is GateAction.APPLY:
            return None
        if decision.action is GateAction.HOLD:
            return unchanged
        if decision.action is GateAction.CLOSE:
            if not is_open:
                return unchanged
            if self._dry_run:
                self.report.record("close", listing_id=listing_id, reason=decision.reason)
                return unchanged
            result = await self._reconciliation_close([listing_id])
            if listing_id in result["closed"]:
                self.report.record("close", listing_id=listing_id, reason=decision.reason)
            else:
                self.report.record("fail", listing_id=listing_id, reason="local_close_failed")
            return unchanged
        if decision.action is GateAction.NARROW:
            assert decision.terms is not None
            self.report.record(
                "refresh" if is_open else "reopen",
                listing_id=listing_id,
                reason="settlement_option_withdrawn",
                options=list(decision.terms.ruled_out),
            )
            if self._dry_run:
                return unchanged
            return await self._approval.write_narrowed(listing_id, decision.terms)
        # KEEP: the approved terms stay; a listing reconciliation closed reopens
        # at them.
        if is_open:
            return unchanged
        self.report.record("reopen", listing_id=listing_id, reason="approved_terms")
        if self._dry_run:
            return unchanged
        return await self._publish_stored(listing_id)


def _apply_override(candidate: dict[str, Any], override: BareMetalPoolOverride) -> None:
    """Carry a pool's override to its candidate as plain values.

    The candidate is handed to mechanism option builders, so it holds clause
    data and bounds rather than the override itself. A clause list replaces the
    configured clauses as a whole; each bound replaces the configured bound.
    """
    if override.clauses is not None:
        candidate["override_clauses"] = [
            clause.model_dump(mode="json") for clause in override.clauses
        ]
    if override.max_duration_seconds is not None:
        candidate["override_max_duration_seconds"] = override.max_duration_seconds
    if override.min_duration_seconds is not None:
        candidate["listing_resource"]["min_duration_seconds"] = (
            override.min_duration_seconds
        )


def _listing(
    listing_resource: Mapping[str, Any], max_duration_seconds: int | None,
    available_until_utc: str | None = None,
) -> BareMetalListing:
    raw = dict(listing_resource)
    raw.pop("offering_mode", None)
    raw["max_duration_seconds"] = max_duration_seconds
    raw["available_until_utc"] = available_until_utc
    return BareMetalListing.model_validate(raw)


def _persisted_resource(
    listing_resource: Mapping[str, Any], max_duration_seconds: int | None
) -> dict[str, Any]:
    """The listing resource exactly as the storefront persists it."""
    resource = _listing(listing_resource, max_duration_seconds).model_dump(
        mode="json", exclude_none=True
    )
    resource.pop("max_duration_seconds", None)
    resource.pop("available_until_utc", None)
    resource["offering_mode"] = BARE_METAL_OFFERING_MODE
    return resource


__all__ = [
    "BareMetalPublicationCycle",
    "BareMetalPublicationError",
    "build_bare_metal_publication_selection",
]
