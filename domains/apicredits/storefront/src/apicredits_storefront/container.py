"""The storefront's dependency container.

The selling bundle and the parts composed over it — the capacity runtime,
publication, the seller stage table, the loops, admission, and the route
services — are fixed for the process; the ``resolved_*`` services are set once
by the lifespan in ``server.py``, and each composed part reads them when a
request or cycle runs.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import TYPE_CHECKING, Any

from arkhai_api_selling.admission import StorefrontAdmission
from arkhai_api_selling.capacity import QuotaCapacity
from arkhai_api_selling.contributions import (
    ConsumptionRule,
    IssuanceSubject,
    RoutePublication,
    RouteSource,
    SellingContributions,
)
from arkhai_api_selling.derivation import ListingDerivation
from arkhai_api_selling.evidence_store import (
    IssuanceEvidenceService,
    PrivateResultRepository,
)
from arkhai_api_selling.lifecycle import ContributedLoop, StorefrontLoops
from arkhai_api_selling.listings import OfferSettlementTerms
from arkhai_api_selling.offers import Offers, read_offers
from arkhai_api_selling.persistence import StorefrontSQLiteClient
from arkhai_api_selling.publication import QuotaPublication, RegistryPublication
from arkhai_api_selling.route_services import (
    ListingRoutes,
    NegotiateRoutes,
    NegotiationRoutes,
    SettleRoutes,
    SystemRoutes,
)
from arkhai_api_selling.system import SystemService
from arkhai_api_selling_alkahest.publication import OFFER_ESCROW_SETTINGS
from arkhai_api_selling_alkahest.stage import AlkahestSellerStage
from arkhai_api_selling_arkhai_payments.stage import ArkhaiPaymentsSellerStage
from arkhai_apicredits.label import API_CREDITS_LABEL
from arkhai_apicredits.routes import API_CREDITS_ROUTE_KIND, ApiCreditsRouteResource
from arkhai_apicredits.schema import API_CREDITS_SCHEMA_KIND, ApiCreditsListing
from core_storefront.escrow_identity import backfill_escrow_obligation_records
from core_storefront.multi_registry_client import MultiRegistryClient
from core_storefront.stage_log import stage_event
from market_alkahest import RECIPIENT_RELEASE
from market_capacity_publication import SiteDerivationLog, SiteProjectionState
from market_core import SettlementStageTable
from market_identity import Identity
from market_storefront_kit import TradingPause

from apicredits_storefront.migrate import TABLE_PREFIX
from apicredits_storefront.utils import config

if TYPE_CHECKING:
    from arkhai_api_selling.settlement_composition import SellingSettlementComposition
    from core_storefront.services.negotiation_service import NegotiationService
    from market_alkahest import AlkahestChainProbe
    from market_core import MarketDomainContract
    from market_identity import Signer
    from market_negotiation_runtime import NegotiationRuntime
    from market_settlement_runtime import (
        FailurePolicy,
        SettlementJobCoordinator,
        SettlementRuntime,
        SettlementServicingWorker,
        SettlementSQLiteRepository,
    )
    from market_storefront_kit import StorefrontLoopController


def _issuance_subject(listing_resource: Mapping[str, Any]) -> IssuanceSubject:
    """A listing sells its named service, against the quota resource it was created over."""
    resource_id = listing_resource.get("resource_id")
    return IssuanceSubject(
        service=str(listing_resource.get("service_name") or ""),
        resource_id=str(resource_id) if resource_id else None,
    )


#: What an offer may state for its listing beside its service; the settings
#: its escrow is built from are the escrow mechanism's.
_OFFER_TERMS = frozenset({"description"})


def _route_listing_resource(
    view: Mapping[str, Any], terms: Mapping[str, Any], source: RouteSource
) -> dict[str, Any]:
    """The listing a route's view and its offer's terms yield, over the route's resource.

    The service and its interface description are the route's; the offer
    states a description. No address is stated: the credential carries the
    address the authority resolves at issuance.
    """
    route = ApiCreditsRouteResource.model_validate(dict(view))
    stated = set(terms) - _OFFER_TERMS - OFFER_ESCROW_SETTINGS
    if stated:
        raise ValueError(f"an offer states what its listing does not carry: {', '.join(sorted(stated))}")
    return {
        "service_name": route.service,
        "description": terms.get("description"),
        "openapi_url": route.openapi_url,
        "resource_id": source.resource_id,
        "capacity_site_id": source.site_id,
        "offering_mode": source.offering_mode,
    }


def _states_no_address(listing_resource: Mapping[str, Any]) -> str | None:
    """A listing stating an address is refused: the address is the route's."""
    if listing_resource.get("base_url") is not None:
        return "an API-credit listing states no base_url; its route's address is delivered at issuance"
    return None


SELLING_CONTRIBUTIONS = SellingContributions(
    label=API_CREDITS_LABEL,
    kind=API_CREDITS_SCHEMA_KIND,
    offering_mode="api_credits",
    contribution_id="apicredits",
    table_prefix=TABLE_PREFIX,
    listing_schema=ApiCreditsListing,
    issuance_projection=_issuance_subject,
    consumption_rule=ConsumptionRule.FIXED_PER_REQUEST,
    publication_guards=(_states_no_address,),
    refusal_noun="API-credit",
    route_publication=RoutePublication(
        view_kind=API_CREDITS_ROUTE_KIND,
        identity_field="service",
        served_facts=frozenset({"openapi_url"}),
        listing_resource=_route_listing_resource,
    ),
)


def storefront_sqlite_client(db_path: str) -> StorefrontSQLiteClient:
    """The storefront's persistence over ``db_path``, under the API-credits bundle."""
    return StorefrontSQLiteClient(db_path, SELLING_CONTRIBUTIONS)


_sqlite_client: StorefrontSQLiteClient | None = None


def get_sqlite_client() -> StorefrontSQLiteClient:
    """The process's one client over the configured database, composed on first use."""
    global _sqlite_client
    if _sqlite_client is None:
        _sqlite_client = storefront_sqlite_client(config.settings.db_path)
    return _sqlite_client


def registry_client() -> MultiRegistryClient:
    signer = resolved_marketplace_signer
    if signer is None:
        raise RuntimeError("storefront marketplace signer is not initialized")
    settings = config.settings
    return MultiRegistryClient(
        list(settings.registry.urls),
        caller_role="seller",
        expected_registries=config.resolve_registry_authorities(),
        timeout=settings.registry.discovery_timeout,
        auth=settings.registry.auth,
        signer=signer,
    )


def _registry_publisher() -> Identity:
    signer = resolved_marketplace_signer
    if signer is None:
        raise RuntimeError("storefront marketplace signer is not initialized")
    return signer.identity


def _registry_publication() -> RegistryPublication:
    return RegistryPublication(
        enabled=config.settings.enable_registry_discovery,
        registry_urls=tuple(config.settings.registry.urls),
        storefront_url=config.BASE_URL_OVERRIDE,
        client_factory=registry_client,
        publisher=_registry_publisher,
    )


QUOTA_CAPACITY = QuotaCapacity(
    sites=config.capacity_sites,
    signer=lambda: resolved_marketplace_signer,
    reconciler=lambda factory: LISTING_DERIVATION.reconciler(factory),
)
QUOTA_PUBLICATION = QuotaPublication(
    SELLING_CONTRIBUTIONS, capacity=QUOTA_CAPACITY, registry=_registry_publication
)


def alkahest_stage(**collaborators: Any) -> AlkahestSellerStage:
    """This storefront's Alkahest entry, with any of ``collaborators`` in place of its own."""
    defaults: dict[str, Any] = {
        # A credit grant releases to the seller once issued; nothing here
        # judges an oracle's verdict or splits a refund, so only the recipient
        # model is delivered.
        "fulfils_through_capacity": True,
        "release_models": frozenset({RECIPIENT_RELEASE}),
        "chains": lambda: config.CHAINS,
        "address_books": config.chain_address_books,
        "seller_wallet": config.seller_wallet_address,
        "seller_wallet_key": lambda: str(config.settings.get("wallet.private_key", "") or ""),
        "chain_probe": lambda: resolved_alkahest_chain_probe,
        "composition": lambda: resolved_settlement_composition,
        "sqlite_client": lambda: resolved_sqlite_client,
        "backfill_escrows": backfill_escrow_obligation_records,
        "stage_event": stage_event,
    }
    return AlkahestSellerStage(SELLING_CONTRIBUTIONS, **{**defaults, **collaborators})


def payments_stage(**collaborators: Any) -> ArkhaiPaymentsSellerStage:
    """This storefront's Arkhai payments entry, with any of ``collaborators`` in place of its own."""
    defaults: dict[str, Any] = {
        "fulfils_through_capacity": True,
        "capacity": QUOTA_CAPACITY,
        "hold_ttl_seconds": lambda: float(config.settings.get("capacity.hold_ttl_seconds", 0) or 0),
        "composition": lambda: resolved_settlement_composition,
        "sqlite_client": lambda: resolved_sqlite_client,
        "reconciliation_interval": lambda: config.seconds_setting("payment_reconciliation_interval", 30),
        "stage_event": stage_event,
    }
    return ArkhaiPaymentsSellerStage(SELLING_CONTRIBUTIONS, **{**defaults, **collaborators})


ALKAHEST_STAGE = alkahest_stage()
PAYMENTS_STAGE = payments_stage()
SELLER_STAGES = SettlementStageTable({
    ALKAHEST_STAGE.mechanism: ALKAHEST_STAGE,
    PAYMENTS_STAGE.mechanism: PAYMENTS_STAGE,
})


def _site_projections() -> SiteProjectionState:
    if resolved_site_projections is None:
        raise RuntimeError("the credits service's projections are not built")
    return resolved_site_projections


def _domain() -> "MarketDomainContract":
    if resolved_market_domain is None:
        raise RuntimeError("the market-domain contract is not bound")
    return resolved_market_domain


def _offers() -> Offers:
    assert SELLING_CONTRIBUTIONS.route_publication is not None
    return read_offers(config.offers_settings(), SELLING_CONTRIBUTIONS.route_publication)


#: Each site's latest derivation, logged once as each entry appears and served
#: by the status read.
SITE_DERIVATION_LOG = SiteDerivationLog()

#: The storefront's listings, derived from its authority's routes and the
#: offers its configuration states; the one path that publishes, closes, and
#: reopens them.
LISTING_DERIVATION = ListingDerivation(
    SELLING_CONTRIBUTIONS,
    domain=_domain,
    publication=QUOTA_PUBLICATION,
    projections=_site_projections,
    site_ids=QUOTA_CAPACITY.configured_site_ids,
    offers=_offers,
    settlement_terms=OfferSettlementTerms(
        composition=lambda: resolved_settlement_composition,
        seller_principal=lambda: config.resolve_identity_config().principal,
        settlement_defaults=config.settlement_publication_defaults,
        escrow_mechanism=ALKAHEST_STAGE.mechanism,
        offer_escrows=ALKAHEST_STAGE.offer_accepted_escrows,
        release_conditions=lambda escrows, *, readiness: ALKAHEST_STAGE.release_conditions(
            resolved_settlement_composition, escrows, readiness=readiness
        ),
    ),
    availability=lambda: QUOTA_CAPACITY.runtime(lambda: resolved_sqlite_client).availability(),
    seller_principal=lambda: config.resolve_identity_config().principal,
    storefront_url=lambda: config.BASE_URL_OVERRIDE,
    stage_event=stage_event,
    derivation_log=SITE_DERIVATION_LOG,
)


def mechanism_loops(stages: SettlementStageTable) -> tuple[ContributedLoop, ...]:
    """The loops the composed mechanisms contribute."""
    return tuple(loop for stage in stages.values() for loop in stage.contributed_loops())


def mechanism_startup_steps(
    stages: SettlementStageTable,
) -> tuple[Callable[[], Awaitable[None]], ...]:
    """The startup steps the composed mechanisms contribute."""
    return tuple(step for stage in stages.values() for step in stage.startup_steps())


def mechanism_health(stages: SettlementStageTable) -> dict[str, str]:
    """The health checks the composed mechanisms contribute."""
    checks: dict[str, str] = {}
    for stage in stages.values():
        checks.update(stage.health_checks())
    return checks


STOREFRONT_LOOPS = StorefrontLoops(
    sqlite_client=lambda: resolved_sqlite_client,
    settlement_worker=lambda: resolved_settlement_worker,
    capacity=QUOTA_CAPACITY,
    settings=config.LOOP_SETTINGS,
    stage_event=stage_event,
    contributed_loops=lambda: mechanism_loops(SELLER_STAGES),
    derivation=lambda: LISTING_DERIVATION,
)

def _database_path() -> str | None:
    db = resolved_sqlite_client
    return None if db is None else str(db.db_path)


ADMISSION = StorefrontAdmission(
    signer=lambda: resolved_marketplace_signer,
    database_path=_database_path,
    administrators=lambda: config.resolve_admin_identities(),
    seller_principal=lambda: config.resolve_identity_config().principal,
    settings=config.authenticated_requests(),
)

LISTING_ROUTES = ListingRoutes(
    repository=lambda: resolved_sqlite_client,
    publication=QUOTA_PUBLICATION,
)
NEGOTIATE_ROUTES = NegotiateRoutes(
    repository=lambda: resolved_sqlite_client,
    runtime=lambda: resolved_negotiation_runtime,
    signer=lambda: resolved_marketplace_signer,
    storefront_url=lambda: config.BASE_URL_OVERRIDE,
)
NEGOTIATION_ROUTES = NegotiationRoutes(
    repository=lambda: resolved_sqlite_client,
    negotiation_service=lambda: resolved_negotiation_service,
    runtime=lambda: resolved_negotiation_runtime,
    signer=lambda: resolved_marketplace_signer,
)
SETTLE_ROUTES = SettleRoutes(
    repository=lambda: resolved_sqlite_client,
    composition=lambda: resolved_settlement_composition,
    coordinator=lambda: resolved_settlement_coordinator,
    signer=lambda: resolved_marketplace_signer,
)

resolved_market_domain: "MarketDomainContract | None" = None
resolved_sqlite_client: "StorefrontSQLiteClient | None" = None
resolved_settlement_repository: "SettlementSQLiteRepository | None" = None
resolved_settlement_runtime: "SettlementRuntime | None" = None
resolved_settlement_worker: "SettlementServicingWorker | None" = None
resolved_settlement_coordinator: "SettlementJobCoordinator | None" = None
resolved_failure_policy: "FailurePolicy | None" = None
resolved_settlement_composition: "SellingSettlementComposition | None" = None
resolved_issuance_evidence_service: "IssuanceEvidenceService | None" = None
resolved_private_result_repository: "PrivateResultRepository | None" = None
#: The probe over each configured chain, owning the live chain-client map;
#: None while no Alkahest section is configured.
resolved_alkahest_chain_probe: "AlkahestChainProbe | None" = None
#: The credits service's projections the derivation reads; built by the lifespan.
resolved_site_projections: "SiteProjectionState | None" = None
resolved_negotiation_service: "NegotiationService | None" = None
resolved_negotiation_runtime: "NegotiationRuntime | None" = None
resolved_system_service: "SystemService | None" = None
resolved_marketplace_signer: "Signer | None" = None
resolved_loop_controller: "StorefrontLoopController | None" = None

#: Whether this process opens new negotiations. Process-local and kept across
#: lifespans: a restarted process trades again, and a lifespan does not reset it.
trading_pause = TradingPause()

SYSTEM_ROUTES = SystemRoutes(
    repository=lambda: resolved_sqlite_client,
    system_service=lambda: resolved_system_service,
    trading_pause=trading_pause,
    loops=lambda: resolved_loop_controller,
)


def clear_lifespan_state(*, domain: "MarketDomainContract") -> None:
    """Clear API-credit service state owned by one shared lifespan."""

    global resolved_market_domain
    global resolved_sqlite_client
    global resolved_settlement_repository
    global resolved_settlement_runtime
    global resolved_settlement_worker
    global resolved_settlement_coordinator
    global resolved_failure_policy
    global resolved_settlement_composition
    global resolved_issuance_evidence_service
    global resolved_private_result_repository
    global resolved_alkahest_chain_probe
    global resolved_site_projections
    global resolved_negotiation_service
    global resolved_system_service
    global resolved_marketplace_signer
    global resolved_loop_controller

    if resolved_market_domain is not None and resolved_market_domain is not domain:
        raise RuntimeError(
            "cannot clear a dependency container owned by a different "
            "market-domain contract"
        )
    resolved_market_domain = None
    resolved_sqlite_client = None
    resolved_settlement_repository = None
    resolved_settlement_runtime = None
    resolved_settlement_worker = None
    resolved_settlement_coordinator = None
    resolved_failure_policy = None
    resolved_settlement_composition = None
    resolved_issuance_evidence_service = None
    resolved_private_result_repository = None
    resolved_alkahest_chain_probe = None
    resolved_site_projections = None
    resolved_negotiation_service = None
    resolved_system_service = None
    resolved_marketplace_signer = None
    if resolved_loop_controller is not None:
        resolved_loop_controller.clear_loops()
    resolved_loop_controller = None
