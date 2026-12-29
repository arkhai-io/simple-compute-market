"""How one bare-metal publication cycle is composed from a running storefront.

The publication loop's timer and its step, which the publication command runs
through the administrator API, compose their cycle here, so neither can run a
different cycle. The held site projections
and every configured registry come from the storefront runtime; terms of sale
come from its configuration, replaced for one site's pool by the storefront's
stored override. A cycle that cannot be composed raises
``BareMetalPublicationError`` naming what is missing.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from core_storefront.publication_runner import NoSettlementOption, PublicationPayload
from market_capacity_publication import SiteApprovalDerivation
from market_resource_pools_contracts.backing import capacity_backing
from market_settlement_runtime import parse_settlement_publication_clause

from .publication import BareMetalPublicationCycle, BareMetalPublicationError
from .publication_service import BareMetalRegistryConfiguration
from .runtime import BareMetalStorefrontRuntime
from .storefront_registry import build_bare_metal_storefront_registry

logger = logging.getLogger(__name__)


def publication_payload_builder(
    runtime: BareMetalStorefrontRuntime,
    *, publication_diagnostic: Callable[[dict[str, Any], dict[str, Any]], None] = lambda _candidate, _entry: None,
) -> Callable[[dict[str, Any]], Any]:
    """Build each candidate's payload from its resolved publication terms.

    A candidate's clauses are those the cycle resolved for it, else the
    configured ones. Recurring candidates judge the listing's finite horizon
    independently, allowing an absolute bound alone; a reserved option needs no
    relative bound. A candidate left
    with no clause its backing admits, including one whose pool resolves no
    clause at all, is refused with ``NoSettlementOption`` naming no mechanism:
    the storefront's configuration rules every one out.

    A resolved clause list, whichever tier supplied it, is read in full
    before anything is decided by its mechanisms, so one that cannot be read
    raises as a defect that leaves the candidate's listing as it is, whatever
    mechanism it names, rather than standing for a mechanism the configuration
    rules out, which would close it.
    """
    composition = runtime.settlement_composition
    if composition is None:
        raise BareMetalPublicationError(
            "shared settlement configuration is required for publication"
        )
    clauses = runtime.publication_clauses
    default_max_duration = runtime.default_max_duration_seconds

    def fulfils_through_capacity(mechanism: str) -> bool:
        return composition.seller_stages[mechanism].fulfils_through_capacity

    async def build(candidate: dict[str, Any]) -> PublicationPayload:
        # The clauses the cycle resolved for this candidate, from the highest
        # tier stating them; none resolved leaves the flat configured ones.
        override_clauses = candidate.get("resolved_clauses", candidate.get("override_clauses"))
        configured = (
            tuple(
                parse_settlement_publication_clause(
                    clause, registry=composition.registry, role="seller"
                )
                for clause in override_clauses
            )
            if override_clauses is not None
            else clauses
        )
        # The candidate's backing decides which clauses it may publish: a
        # mechanism that delivers through capacity reaches a reservation only
        # an admission authority can make.
        backing = capacity_backing(candidate["listing_resource"]["capacity_backing"])
        admissible, dropped = backing.admissible_settlement(
            configured,
            mechanism=lambda clause: clause.mechanism,
            fulfils_through_capacity=fulfils_through_capacity,
        )
        if dropped:
            logger.warning(
                "bare-metal pool %s: dropped settlement mechanisms %s, which bare "
                "metal fulfils through capacity",
                candidate.get("pool_id"),
                list(dropped),
            )
        if not admissible:
            raise NoSettlementOption(
                f"pool {candidate.get('pool_id')!r} has no settlement option its "
                f"{backing.label} listings may publish"
                + (f" (dropped: {', '.join(dropped)})" if dropped else "")
            )
        return await composition.publication_payload(
            candidate=candidate,
            clauses=admissible,
            publication_diagnostic=lambda entry: publication_diagnostic(candidate, entry),
            max_duration_seconds=candidate.get(
                "max_duration_seconds", candidate.get("override_max_duration_seconds", default_max_duration)
            ),
        )

    return build


def build_publication_cycle(
    runtime: BareMetalStorefrontRuntime,
    *,
    registry_configuration: BareMetalRegistryConfiguration,
    cycle_factory: Callable[..., BareMetalPublicationCycle] = BareMetalPublicationCycle,
) -> BareMetalPublicationCycle:
    """Compose one cycle over the runtime's held projection of every configured site."""
    if runtime.site_projections is None:
        raise BareMetalPublicationError("site projection state is unavailable")
    cycle = cycle_factory(
        sqlite_client=runtime.db,
        registry=build_bare_metal_storefront_registry(domain=runtime.domain),
        site_projections=runtime.site_projections,
        site_ids=[binding.site_id for binding in runtime.site_bindings],
        registry_client_factory=registry_configuration.client_factory(
            runtime.marketplace_signer
        ),
        registry_urls=registry_configuration.urls,
        storefront_url=runtime.storefront_url,
        seller_principal=runtime.seller_principal,
        build_payload=publication_payload_builder(runtime, publication_diagnostic=lambda candidate, entry: cycle.report.record(
            "report", site_id=candidate["site_id"], pool_id=candidate.get("pool_id"),
            source={"physical_resource_id": candidate.get("physical_resource_id")},
            reason=entry["code"], **{key: value for key, value in entry.items() if key != "code"},
        )),
        default_max_duration_seconds=runtime.default_max_duration_seconds,
        default_available_until_utc=runtime.default_available_until_utc,
        default_publication_clauses=runtime.publication_clauses,
        publication_clauses_by_model=runtime.publication_clauses_by_model,
        enter_stage=runtime.loops.enter_stage,
        derivation=runtime.publication_derivation,
        approval_mode=runtime.publication_approval_mode,
        approval_retention_seconds=runtime.publication_approval_retention_seconds,
        settlement_composition=lambda: runtime.settlement_composition,
        locks=runtime.operator_listing_locks,
    )
    return cycle


def compose_publication_cycle(
    runtime: BareMetalStorefrontRuntime,
    *,
    cycle_factory: Callable[..., BareMetalPublicationCycle] = BareMetalPublicationCycle,
) -> BareMetalPublicationCycle:
    """Compose one cycle from the runtime and every registry it configures."""
    if runtime.registry_configuration is None:
        raise BareMetalPublicationError("no registry is configured for publication")
    return build_publication_cycle(
        runtime,
        registry_configuration=runtime.registry_configuration,
        cycle_factory=cycle_factory,
    )


async def derive_publication_approvals(
    runtime: BareMetalStorefrontRuntime,
) -> list[SiteApprovalDerivation]:
    """Every configured site's derivation now, as a preview of the publication
    loop's cycle makes it, for the publication approval routes."""
    factory = runtime.publication_cycle_factory or compose_publication_cycle
    return await factory(runtime).derive_approvals()


__all__ = [
    "build_publication_cycle",
    "compose_publication_cycle",
    "derive_publication_approvals",
    "publication_payload_builder",
]
