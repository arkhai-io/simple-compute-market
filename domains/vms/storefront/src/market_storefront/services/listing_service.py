"""ListingService — synchronous listing lifecycle orchestrator.

Each public method is a procedural sequence of steps directly against
SQLite + the registry client. Settlement prerequisites are observed per
mechanism during publication so one unready mechanism does not prevent a
ready peer from publishing.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from functools import partial
from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any

from core_storefront.domain_registry import (
    StorefrontDomainBinding,
    StorefrontDomainRegistry,
)
from core_storefront.models.listing_models import (
    ArbitrateRequest,
    ClaimRequest,
    CloseListingResponse,
    CreateListingRequest,
    CreateListingResponse,
    ReclaimRequest,
    RefundRequest,
)
from core_storefront.publication_runner import NoSettlementOption
from core_storefront.sqlite_client import store_timestamp
from core_storefront.stage_log import stage_event
from market_core.schemas import settlement_option_schema
from arkhai_vms_listings.models import Listing
from arkhai_vms_listings.resources import parse_resource_from_dict
from arkhai_vms_negotiation.policies import amount_from_proposal
from market_capacity_publication import (
    CapacityRuntime,
    PublicationBinding,
    SiteProjectionState,
)
from market_alkahest import escrow_release_conditions
from market_core import MarketDomainContract
from market_identity import Identity, Signer
from market_settlement_runtime import (
    MechanismReadiness,
    SettlementPublicationClause,
    compile_settlement_publication_clause,
)

from market_storefront.models.listing_models import VmCreateListingRequest
from market_storefront.publication_binding import prepare_vm_listing_binding
from market_storefront.services.publication_service import publish_order_to_registry
from market_storefront.services.publication_terms import (
    configured_alkahest_section,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils.config import (
    CHAINS,
    chain_address_book,
    get_evm_wallet_address,
    get_evm_wallet_private_key,
)
from arkhai_vms import DIMENSION_KEYS, flatten_vm_shape
from market_resource_pools_contracts.backing import CapacityBacking
from market_storefront.services.listing_sources import resolve_source_backing

logger = logging.getLogger(__name__)



def _clause_mechanism(clause: Any) -> str:
    """The mechanism a settlement clause names, compiled or serialized."""
    mechanism = (
        clause.get("mechanism")
        if isinstance(clause, Mapping)
        else getattr(clause, "mechanism", None)
    )
    return str(mechanism)


class ListingSourceAlreadyBound(Exception):
    """A listing's publication source is already bound to another listing.

    Raised instead of letting the database's own error surface. A publication
    source -- site, offering mode, contract, pool, resource, GPU count -- may
    back exactly one listing, so publishing a second listing against it is a
    conflicting request rather than a server fault, and the caller needs to
    know which of its listings already holds the source.
    """


@dataclass(frozen=True)
class DerivedVmListing:
    """A VM listing as a create request derives it, before anything is stored."""

    listing: Any
    clauses: tuple[SettlementPublicationClause, ...]
    binding: Any
    #: A shape-priced listing's resolved family rates, recorded beside the
    #: listing as a published term of sale; ``None`` for a
    #: flat-priced listing.
    rate_structure: Mapping[str, Any] | None = None
    publication_diagnostics: tuple[dict[str, Any], ...] = ()

    def publication_clauses(self) -> list[dict[str, Any]]:
        return [
            clause.model_dump(mode="json", exclude_defaults=True)
            for clause in self.clauses
        ]


class ListingService:
    def __init__(
        self,
        *,
        registry: StorefrontDomainRegistry,
        binding: StorefrontDomainBinding,
        domain: MarketDomainContract,
        capacity_runtime: CapacityRuntime,
        sqlite_client: Any,
        marketplace_signer: Signer,
        alkahest_clients: dict[str, Any],
        settlement_composition_provider: Callable[[], Any],
        site_projections: SiteProjectionState,
        source_backing_resolver: Callable[..., CapacityBacking] | None = None,
        registry_publisher: Callable[..., Awaitable[dict[str, Any]]] | None = None,
    ) -> None:
        if getattr(sqlite_client, "domain_registry", None) is not registry:
            raise RuntimeError(
                "listing service and SQLite repository must share the exact "
                "storefront domain registry object"
            )
        registration = registry.resolve_registration(binding)
        if binding.offering_mode != "vm" or registration.contract is not domain:
            raise RuntimeError(
                "listing service requires the exact VM registry binding and domain"
            )
        if not callable(getattr(capacity_runtime, "client", None)):
            raise TypeError("capacity_runtime must expose the kit client() contract")
        if not callable(settlement_composition_provider):
            raise TypeError("settlement_composition_provider must be callable")
        self._registry = registry
        self._binding = binding
        self._domain = domain
        self._capacity_runtime = capacity_runtime
        self._db = sqlite_client
        self._marketplace_signer = marketplace_signer
        # The live map the chain probe updates in place; read when needed, so a
        # client the probe builds is available without a restart.
        self._alkahest_clients = alkahest_clients
        self._settlement_composition_provider = settlement_composition_provider
        # What a source's site currently declares about it, read from the held
        # projection; replaceable so the create path can be exercised without
        # a loaded one.
        self._source_backing = source_backing_resolver or partial(
            resolve_source_backing, site_projections
        )
        # Publishes one listing to every configured registry; the storefront's
        # publication runtime unless a caller supplies its own.
        self._registry_publisher = registry_publisher

    async def _publish_to_registries(self, listing: Listing | dict) -> dict[str, Any]:
        if self._registry_publisher is not None:
            return await self._registry_publisher(listing, sqlite_client=self._db)
        return await publish_order_to_registry(listing, sqlite_client=self._db)

    @property
    def _token_transfers_available(self) -> bool:
        return bool(self._alkahest_clients and CHAINS and get_evm_wallet_private_key())

    @property
    def _alkahest_available(self) -> bool:
        return bool(self._alkahest_clients)

    @property
    def domain_registry(self) -> StorefrontDomainRegistry:
        """Return the frozen registry governing listing bindings."""
        return self._registry

    @property
    def domain_binding(self) -> StorefrontDomainBinding:
        """Return the exact VM binding governing new listings."""
        return self._binding

    @property
    def market_domain(self) -> MarketDomainContract:
        """Return the exact VM contract selected by the composition root."""
        return self._domain

    @property
    def capacity_runtime(self) -> CapacityRuntime:
        """Return the injected kit-owned capacity collaborator."""
        return self._capacity_runtime


    async def _resolve_chain_for_escrow(
        self, escrow_uid: str
    ) -> tuple[str | None, Any]:
        """Look up an escrow's chain_name + matching AlkahestClient.

        Returns ``(chain_name, alkahest_client)`` or ``(None, None)`` if the
        escrow row is missing, has no chain_name persisted, or the chain is
        not currently configured.
        """
        row = await self._db.load_escrow(escrow_uid=escrow_uid)
        if not row:
            return None, None
        chain_name = row.get("chain_name")
        if not chain_name:
            return None, None
        return chain_name, self._alkahest_clients.get(chain_name)

    async def _resolve_escrow_context(
        self,
        escrow_uid: str,
    ) -> tuple[dict[str, Any] | None, str | None, Any, Any]:
        """Return stored escrow row, chain name, client, and matching codec."""
        row = await self._db.load_escrow(escrow_uid=escrow_uid)
        if not row:
            return None, None, None, None
        chain_name = row.get("chain_name")
        escrow_address = row.get("escrow_address")
        if not chain_name or not escrow_address:
            return row, chain_name, None, None
        alkahest = self._alkahest_clients.get(chain_name)
        if alkahest is None:
            return row, chain_name, None, None
        from market_alkahest.alkahest import get_escrow_codec_for

        codec = get_escrow_codec_for(
            chain_name,
            escrow_address,
            config_path=chain_address_book(chain_name),
        )
        return row, chain_name, alkahest, codec

    @staticmethod
    def _resolve_chain_for_listing(listing: dict[str, Any]) -> str | None:
        """Pick the primary chain for a listing's payment operations.

        Walks the listing's ``accepted_escrows`` and returns the first
        chain_name. For refund (which doesn't bind to a specific escrow
        uid), this is the seller's "primary" chain on this listing.
        """
        accepted = listing.get("accepted_escrows") or []
        for entry in accepted:
            if isinstance(entry, dict):
                name = entry.get("chain_name")
                if isinstance(name, str) and name.strip():
                    return name.strip()
        return None

    @staticmethod
    def _normalize_token_resource(resource_payload: dict) -> dict:
        """Validate + enrich an inbound token payload — strict address-only.

        Wire format expectations:
          * ``token``: a 0x-prefixed contract address string, or a full
            metadata dict with ``contract_address`` (decimals optional;
            looked up locally if omitted).
          * ``amount``: an integer in base units, or ``None`` for a
            hidden-reserve listing.

        Bare symbol strings and human-decimal amounts are rejected —
        clients pass addresses + base-unit amounts. Symbol enrichment for
        display is best-effort via the chain-resolved cache.
        """
        from market_alkahest.token import resolve_token_cached

        if "token" not in resource_payload:
            return resource_payload
        token_value = resource_payload.get("token")
        if token_value is None:
            raise ValueError("Token must be a 0x address or metadata dict")

        if isinstance(token_value, dict):
            address = token_value.get("contract_address")
            if not isinstance(address, str) or not address.startswith("0x"):
                raise ValueError(
                    "Token dict must include 'contract_address' as a 0x address"
                )
            decimals = token_value.get("decimals")
            if decimals is None:
                looked_up = resolve_token_cached(address)
                if looked_up is None:
                    raise ValueError(
                        f"Token dict for {address} must include 'decimals' "
                        f"(no cached chain metadata for this address)"
                    )
                token_dump = looked_up.model_dump()
            else:
                token_dump = {
                    "symbol": str(token_value.get("symbol", "")),
                    "contract_address": address,
                    "decimals": int(decimals),
                }
        elif isinstance(token_value, str):
            if not token_value.startswith("0x"):
                raise ValueError(
                    f"Token string must be a 0x address, got {token_value!r}"
                )
            looked_up = resolve_token_cached(token_value)
            if looked_up is not None:
                token_dump = looked_up.model_dump()
            else:
                token_dump = {
                    "symbol": "",
                    "contract_address": token_value,
                    "decimals": 0,
                }
        else:
            raise ValueError(
                f"Unsupported token value type: {type(token_value).__name__}"
            )

        normalized = dict(resource_payload)
        normalized["token"] = token_dump

        amount_value = resource_payload.get("amount")
        if amount_value is None:
            normalized["amount"] = None
            return normalized
        # uint256-safe wire: amount is a non-negative decimal-digit string
        # (or int for in-process Python callers). No float, no scaling.
        # Stored as Python int internally; the TokenResource serializer
        # emits it back as a string on outbound JSON.
        if isinstance(amount_value, bool):
            raise ValueError("Amount must be a non-negative decimal, not bool")
        if isinstance(amount_value, int):
            if amount_value < 0:
                raise ValueError(f"Amount must be non-negative, got {amount_value}")
            normalized["amount"] = amount_value
            return normalized
        if isinstance(amount_value, str):
            s = amount_value.strip()
            if not s.isdigit():
                raise ValueError(
                    f"Amount must be a non-negative decimal-digit string "
                    f"in base units, got {amount_value!r} (scale "
                    f"human→base units client-side)"
                )
            normalized["amount"] = int(s)
            return normalized
        raise ValueError(
            f"Amount must be int, decimal string, or None — got "
            f"{type(amount_value).__name__}"
        )

    def _compile_publication_clauses(
        self,
        request: CreateListingRequest,
        *,
        composition: Any | None = None,
    ) -> tuple[SettlementPublicationClause, ...]:
        raw_clauses = list(getattr(request, "settlements", ()))
        if not raw_clauses:
            return ()
        active = composition or self._settlement_composition_provider()
        if active is None:
            raise RuntimeError("settlement composition is not initialized")
        return tuple(
            compile_settlement_publication_clause(
                clause,
                registry=active.configuration_registry,
                config=active.settlement_config,
                role="seller",
            )
            for clause in raw_clauses
        )

    async def _derive_settlement_artifacts(
        self,
        request: CreateListingRequest,
        *,
        clauses: tuple[SettlementPublicationClause, ...] | None = None,
        composition: Any | None = None,
        origin: str,
        publication_diagnostic: Callable[[dict[str, Any]], None] = lambda _entry: None,
    ) -> tuple[
        list[dict[str, Any]], list[dict[str, Any]], tuple[MechanismReadiness, ...]
    ]:
        if request.settlement_options:
            raise ValueError(
                "settlement_options are derived from installed mechanism registrations"
            )
        composition = composition or self._settlement_composition_provider()
        if composition is None:
            raise RuntimeError("settlement composition is not initialized")
        canonical_clauses = (
            clauses
            if clauses is not None
            else self._compile_publication_clauses(request, composition=composition)
        )
        resources: dict[str, Any] = {
            "accepted_escrows": list(request.accepted_escrows),
            "claimant_principal": self._marketplace_signer.identity,
            # The site the listing's binding records, so a mechanism resolving
            # anything per origin sees the value the negotiation will inherit.
            "origin": origin,
            "pool_id": request.capacity_source.pool_id,
            "max_duration_seconds": request.max_duration_seconds,
            "available_until_utc": request.available_until_utc,
            "publication_diagnostic": publication_diagnostic,
        }
        try:
            accepted, options, readiness = await composition.publication_artifacts(
                resources,
                clauses=list(canonical_clauses) or None,
            )
        except (RuntimeError, TypeError, ValueError) as exc:
            raise ValueError(str(exc)) from exc
        return accepted, options, readiness

    def _parse_listing_resource_and_escrows(
        self, request: VmCreateListingRequest
    ) -> tuple[
        Any,
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        from arkhai_vms_listings.models import ComputeResource

        try:
            normalized_listing_resource = self._normalize_token_resource(request.listing_resource)
            offering_mode = normalized_listing_resource.get("offering_mode")
            if offering_mode != self._binding.offering_mode:
                raise ValueError(
                    "listing_resource.offering_mode must match the "
                    f"selected offering mode {self._binding.offering_mode!r}"
                )
            self._domain.codecs.listing(normalized_listing_resource)
            listing_resource = parse_resource_from_dict(normalized_listing_resource)
        except Exception as exc:
            raise ValueError(f"Invalid listing_resource resource: {exc}") from exc
        if not isinstance(listing_resource, ComputeResource):
            raise ValueError(
                "Listing listing_resource must be a compute resource (the buyer-as-maker "
                "token-listing_resource shape was removed with the demand_resource cutover)."
            )
        if not request.accepted_escrows and not getattr(request, "settlements", ()):
            raise ValueError("at least one settlement input is required")
        if request.demands:
            raise ValueError(
                "demands are derived from the storefront's [Settlement.alkahest] "
                "configuration and are not accepted in a create request"
            )
        return (
            listing_resource,
            list(request.accepted_escrows),
            [],
        )


    async def _describe_source_conflict(
        self, binding: Any, exc: BaseException
    ) -> str | None:
        """A caller-facing description if `exc` is a source-uniqueness breach.

        Matched on the constraint the database names rather than on the
        exception type, because the driver reports every integrity breach the
        same way and only this one is the caller's to fix. Returns None for
        anything else, so an unrelated integrity error keeps its existing
        treatment instead of being reported as a conflict.
        """
        if "derivation_key" not in str(exc):
            return None
        holder = None
        try:
            holder = await self._db.listing_id_for_derivation_key(
                binding.derivation_key
            )
        except Exception:  # pragma: no cover - reporting must not raise
            logger.exception(
                "[LISTINGS] could not resolve the holder of a bound source"
            )
        source = getattr(binding, "source_envelope_json", None) or "unknown"
        held_by = (
            f"listing {holder!r}" if holder else "another listing"
        )
        return (
            "this publication source is already bound to "
            f"{held_by}: {source}. A source backs one listing at a time -- "
            "publish a distinct resource or pool, or close the listing that "
            "holds this one."
        )

    def admissible_mechanisms(
        self, mechanisms: Sequence[str], *, backing: CapacityBacking
    ) -> tuple[str, ...]:
        """Those of ``mechanisms`` a listing of ``backing`` could publish.

        Decided as the listing's own terms are kept, by each seller stage's
        declaration of whether it delivers through VM capacity, so a mechanism
        is classified -- ruled out by configuration, or unknown -- only where
        the listing could publish it. A mechanism this storefront composes no
        stage for is one it could never publish.
        """
        composition = self._settlement_composition_provider()
        composed = tuple(
            mechanism for mechanism in mechanisms if mechanism in composition.seller_stages
        )
        kept, _ = backing.admissible_settlement(
            composed,
            mechanism=str,
            fulfils_through_capacity=lambda mechanism: (
                composition.seller_stages[mechanism].fulfils_through_capacity
            ),
        )
        return tuple(kept)

    @staticmethod
    def _admissible_settlement_terms(
        *,
        backing: CapacityBacking,
        accepted_escrows: list[dict[str, Any]],
        settlement_options: list[dict[str, Any]],
        clauses: tuple[SettlementPublicationClause, ...],
        demands: list[dict[str, Any]],
        composition: Any,
        source: str,
        readiness: Sequence[MechanismReadiness] = (),
        escrows_supplied: bool = False,
    ) -> tuple[
        list[dict[str, Any]],
        list[dict[str, Any]],
        tuple[SettlementPublicationClause, ...],
        list[dict[str, Any]],
    ]:
        """Keep only the settlement terms this listing's backing lets it publish.

        Each seller stage declares whether settling through it delivers through
        VM capacity. Where nothing admits the listing against capacity, such a
        stage would take a buyer's funds and then reach a reservation that
        cannot be made, so its options are dropped, with a notice naming them.

        If nothing remains the listing is refused with ``NoSettlementOption``,
        naming the mechanisms it could have published -- its admissible
        clauses', and Alkahest's where the request supplied escrows its
        backing admits -- and those whose ``readiness`` is unknown.
        """
        def fulfils_through_capacity(mechanism: str) -> bool:
            stage = composition.seller_stages.get(mechanism)
            if stage is None:
                raise ValueError(
                    f"settlement mechanism {mechanism!r} is not composed by this "
                    "storefront"
                )
            return stage.fulfils_through_capacity

        kept_options, dropped_options = backing.admissible_settlement(
            settlement_options,
            mechanism=settlement_option_schema,
            fulfils_through_capacity=fulfils_through_capacity,
        )
        kept_clauses, _ = backing.admissible_settlement(
            clauses,
            mechanism=_clause_mechanism,
            fulfils_through_capacity=fulfils_through_capacity,
        )
        dropped = list(dropped_options)
        # Accepted escrows and their demands are the Alkahest publication form.
        escrow_mechanisms: tuple[str, ...] = ()
        if accepted_escrows or escrows_supplied:
            escrow_kept, escrow_dropped = backing.admissible_settlement(
                ("alkahest.v1",),
                mechanism=str,
                fulfils_through_capacity=fulfils_through_capacity,
            )
            escrow_mechanisms = tuple(escrow_kept)
            if escrow_dropped:
                accepted_escrows, demands = [], []
                dropped.extend(m for m in escrow_dropped if m not in dropped)
        if dropped:
            logger.warning(
                "[LISTINGS] %s source %s: dropped settlement mechanisms %s, which "
                "VM fulfils through capacity",
                backing.label,
                source,
                dropped,
            )
        if not kept_options and not accepted_escrows:
            mechanisms = tuple(
                dict.fromkeys(
                    [*(_clause_mechanism(clause) for clause in kept_clauses),
                     *escrow_mechanisms]
                )
            )
            # A ready mechanism that built nothing, as contact exchange does
            # for an origin with no contact, is ruled out like a misconfigured one.
            statuses = {status.mechanism: status for status in readiness}
            raise NoSettlementOption(
                f"{backing.label} source {source} has no settlement option it may "
                f"publish (dropped: {', '.join(dropped) or 'none'})",
                mechanisms=mechanisms,
                unknown=tuple(
                    mechanism
                    for mechanism in mechanisms
                    if mechanism in statuses and statuses[mechanism].unknown
                ),
            )
        return accepted_escrows, list(kept_options), tuple(kept_clauses), demands

    async def derive_listing(
        self, request: VmCreateListingRequest,
        *, publication_diagnostic: Callable[[dict[str, Any]], None] = lambda _entry: None,
    ) -> DerivedVmListing:
        """Derive everything a create request would persist, persisting nothing.

        The publication loop uses the same derivation to compare an existing
        listing's terms with what its source and configuration now yield, so a
        refreshed listing and a newly created one cannot disagree about terms.
        """
        composition = self._settlement_composition_provider()
        canonical_clauses = self._compile_publication_clauses(
            request,
            composition=composition,
        )
        listing_resource, _accepted_inputs, _settlement_inputs = (
            self._parse_listing_resource_and_escrows(request)
        )
        # Read first: the source's site becomes the listing binding's origin,
        # and options are built for exactly that origin.
        capacity_source = request.capacity_source.model_dump(mode="json")
        diagnostics: list[dict[str, Any]] = []

        def diagnose(entry: dict[str, Any]) -> None:
            diagnostics.append(entry)
            publication_diagnostic(entry)
            logger.warning("[PUBLICATION] %s: %s", entry["code"], entry["detail"])

        (
            accepted_escrows,
            settlement_options,
            readiness,
        ) = await self._derive_settlement_artifacts(
            request,
            clauses=canonical_clauses,
            composition=composition,
            origin=str(capacity_source["site_id"]),
            publication_diagnostic=diagnose,
        )
        # Derived after readiness, under the readiness the options were built
        # with, for every escrow published whether a clause compiled it or the
        # request supplied it, so an unready Alkahest advertises no condition
        # and refuses no candidate. A create request never supplies the
        # conditions, so a listing advertises only what the storefront's own
        # configuration can settle.
        demands = escrow_release_conditions(
            configured_alkahest_section(),
            accepted_escrows,
            readiness=readiness,
            chains=CHAINS,
            wallet_address=get_evm_wallet_address() or "",
        )

        if (
            capacity_source["pool_id"] != listing_resource.pool_id
            or capacity_source["resource_id"] != listing_resource.resource_id
        ):
            raise ValueError(
                "capacity source identity must match the listing_resource resource"
            )
        # A listing publishes exactly its shape: every quantity and attribute the
        # shape declares, and no quantity it omits.
        flat = flatten_vm_shape(capacity_source["listing_shape"])
        published_quantities = {
            dimension: getattr(listing_resource, dimension, None)
            for dimension in DIMENSION_KEYS
        }
        expected_quantities = {
            dimension: flat.quantities.get(dimension) for dimension in DIMENSION_KEYS
        }
        if (
            published_quantities != expected_quantities
            or listing_resource.gpu_model != flat.attributes.get("gpu_model")
        ):
            raise ValueError(
                "listing_resource must publish exactly the capacity source's listing shape"
            )
        source_id = capacity_source["pool_id"] or capacity_source["resource_id"]
        # Backing comes from what the source's site declares now, never from the
        # request, so a caller cannot publish supply under the wrong category.
        backing = self._source_backing(
            site_id=capacity_source["site_id"],
            pool_id=capacity_source["pool_id"],
            resource_id=capacity_source["resource_id"],
            offering_mode=self._binding.offering_mode,
        )
        capacity_source["capacity_backing"] = backing.label
        binding = PublicationBinding(
            site_id=capacity_source["site_id"],
            offering_mode=self._binding.offering_mode,
            source_id=source_id,
            backing=backing,
        )

        def site_admits() -> None:
            # Where availability bounds the listing, its site must be one this
            # storefront can reserve at; an unconfigured site raises.
            self._capacity_runtime.require_binding(binding)

        backing.judge(lambda: None, site_admits)
        try:
            (
                accepted_escrows,
                settlement_options,
                canonical_clauses,
                demands,
            ) = self._admissible_settlement_terms(
                backing=backing,
                accepted_escrows=accepted_escrows,
                settlement_options=settlement_options,
                clauses=canonical_clauses,
                demands=demands,
                composition=composition,
                source=f"{capacity_source['site_id']}/{source_id}",
                readiness=readiness,
                escrows_supplied=bool(request.accepted_escrows),
            )
        except NoSettlementOption as exc:
            # A refused listing names what publication refused of its clauses,
            # so its seller learns why, not only that nothing remained.
            if not diagnostics:
                raise
            raise NoSettlementOption(
                f"{exc}; publication refused: " + "; ".join(
                    f"{entry['code']}: {entry['detail']}" for entry in diagnostics
                ),
                mechanisms=exc.mechanisms,
                unknown=exc.unknown,
            ) from exc
        listing_resource.capacity_backing = backing.label

        listing = Listing(
            listing_id=str(uuid.uuid4()),
            storefront_url=storefront_config.BASE_URL_OVERRIDE,
            seller_principal=self._marketplace_signer.identity,
            listing_resource=listing_resource,
            accepted_escrows=accepted_escrows,
            settlement_options=settlement_options,
            demands=demands,
            max_duration_seconds=request.max_duration_seconds,
            available_until_utc=request.available_until_utc,
            oracle_address=None,
        )
        binding = prepare_vm_listing_binding(
            listing_id=listing.listing_id,
            candidate=capacity_source,
        )
        if binding.binding != self._binding:
            raise RuntimeError(
                "listing capacity source did not resolve to the startup-owned VM domain"
            )
        return DerivedVmListing(
            listing=listing,
            clauses=tuple(canonical_clauses),
            binding=binding,
            publication_diagnostics=tuple(diagnostics),
        )

    async def create_listing(
        self, request: VmCreateListingRequest
    ) -> CreateListingResponse:
        """Validate the seller's create request, mint a listing_id, write the
        local row, and (unless paused) publish to the registry.

        ``paused=True`` writes the local row with ``paused=1`` and skips the
        registry publish; the operator unblocks via
        ``POST /api/v1/listings/{id}/resume`` which clears the flag and runs
        the same ``publish_order_to_registry`` path.
        """
        derived = await self.derive_listing(request)
        return await self.persist_derived_listing(
            derived, paused=bool(request.paused)
        )

    async def persist_derived_listing(
        self, derived: DerivedVmListing, *, paused: bool = False
    ) -> CreateListingResponse:
        """Write a derived listing and its binding, then publish it unless paused."""
        listing = derived.listing
        listing_dict = listing.model_dump(mode="json")
        listing_id = listing.listing_id
        binding = derived.binding
        canonical_clauses = derived.clauses

        now_iso = store_timestamp()
        try:
            await self._db.upsert_listing_with_binding(
                binding=binding,
                status="open",
                created_at=now_iso,
                updated_at=now_iso,
                listing_resource=listing_dict.get("listing_resource"),
                accepted_escrows=listing_dict.get("accepted_escrows"),
                settlement_options=listing_dict.get("settlement_options"),
                publication_clauses=[
                    clause.model_dump(mode="json", exclude_defaults=True)
                    for clause in canonical_clauses
                ],
                demands=listing_dict.get("demands"),
                fulfillment_resource=None,
                max_duration_seconds=listing_dict.get("max_duration_seconds"),
                available_until_utc=listing_dict.get("available_until_utc"),
                storefront_url=listing.storefront_url,
                seller_principal=listing.seller_principal,
                oracle_address=listing_dict.get("oracle_address"),
                paused=paused,
                rate_structure=derived.rate_structure,
            )
        except Exception as exc:
            conflict = await self._describe_source_conflict(binding, exc)
            if conflict is not None:
                logger.warning(
                    "[LISTINGS] %s refused: %s", listing_id, conflict
                )
                raise ListingSourceAlreadyBound(conflict) from exc
            logger.error(
                "[LISTINGS] upsert_listing_with_binding %s failed: %s",
                listing_id,
                exc,
            )
            raise

        if paused:
            logger.info(
                "[LISTINGS] %s created locally with paused=True; skipping registry publish",
                listing_id,
            )
            return CreateListingResponse(status="created", listing_id=listing_id)

        listing_dict["rate_structure"] = derived.rate_structure
        publish_result = await self._publish_to_registries(listing_dict)
        return CreateListingResponse(
            status="created",
            listing_id=listing_id,
            root_agent_response=publish_result.get(
                "message", f"Listing {listing_id} ({publish_result.get('status')})"
            ),
        )

    async def reconcile_settlement_options(
        self,
        listing_id: str,
        *,
        resources: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Refresh one listing's ready options without touching accepted Terms."""
        stored = await self._db.load_listing(listing_id=listing_id)
        if stored is None:
            raise ValueError(f"listing {listing_id!r} does not exist")
        composition = self._settlement_composition_provider()
        if composition is None:
            raise RuntimeError("settlement composition is not initialized")
        binding = await self._db.load_listing_binding(listing_id=listing_id)
        option_resources: dict[str, Any] = {
            "accepted_escrows": list(stored.get("accepted_escrows") or ()),
            "claimant_principal": self._marketplace_signer.identity,
            # A listing with no durable binding has no origin to resolve
            # per-origin terms for, so it is offered none.
            "origin": binding.site_id if binding is not None else None,
            "pool_id": binding.pool_id if binding is not None else None,
            "max_duration_seconds": stored.get("max_duration_seconds"),
            "available_until_utc": stored.get("available_until_utc"),
            "publication_diagnostic": lambda entry: logger.warning(
                "[PUBLICATION] %s: %s", entry["code"], entry["detail"],
            ),
        }
        if resources:
            option_resources.update(resources)
        persisted_clauses = list(stored.get("publication_clauses") or ())
        (
            accepted_escrows,
            settlement_options,
            _readiness,
        ) = await composition.publication_artifacts(
            option_resources,
            clauses=persisted_clauses or None,
        )
        if not accepted_escrows and not settlement_options:
            raise RuntimeError("no enabled settlement mechanism is ready")
        await self._db.update_listing(
            listing_id=listing_id,
            accepted_escrows=accepted_escrows,
            settlement_options=settlement_options,
        )
        updated = {
            **stored,
            "accepted_escrows": accepted_escrows,
            "settlement_options": settlement_options,
        }
        listing = Listing.model_validate(updated)
        await self._publish_to_registries(listing)
        return listing.model_dump(mode="json")

    async def close_listing(self, listing_id: str) -> CloseListingResponse:
        """Close the listing as its seller, locally and then at every registry.

        The local close must succeed before any registry is told, and a failure
        there propagates. A registry-update failure after it logs and does not
        roll back the local close: the seller's local state is the source of
        truth for what's available to negotiate against.
        """
        from market_storefront.services.publication_service import close_order

        result = await close_order(
            {"listing_id": listing_id},
            sqlite_client=self._db,
        )
        return CloseListingResponse(
            status=result.get("status", "closed"),
            listing_id=listing_id,
        )

    async def refund(self, listing_id: str, payload: RefundRequest) -> tuple[int, dict]:
        if not self._token_transfers_available:
            return 503, {
                "error": "Token transfer not configured",
                "detail": "wallet.private_key and at least one [chains.<name>] entry must be set in storefront config.",
            }
        order = await self._db.load_listing(listing_id=listing_id)
        from market_alkahest.token import ERC20TokenMetadata, resolve_token_cached

        def _resolve_token(address: str) -> dict:
            """Resolve a 0x address to metadata for the refund transfer.

            Strict address-only — symbols rejected upstream by RefundRequest
            validation. Unknown addresses get an address-only stub so
            transfer_erc20 can still execute (it only needs the address).
            """
            if not isinstance(address, str) or not address.startswith("0x"):
                raise ValueError(f"token must be a 0x address, got {address!r}")
            meta = resolve_token_cached(address)
            if meta is None:
                meta = ERC20TokenMetadata(
                    symbol="",
                    contract_address=address,
                    decimals=0,
                )
            return meta.model_dump()

        from market_storefront.utils.refund import derive_refund_params

        outcome = derive_refund_params(
            order=order,
            payload={
                "listing_id": listing_id,
                "buyer_principal": payload.buyer_principal.model_dump(mode="json"),
                "buyer_evm_address": payload.buyer_evm_address,
                "amount": payload.amount,
                "token": payload.token,
            },
            resolve_token=_resolve_token,
        )
        if outcome[0] == "error":
            _, status, body = outcome
            return status, body
        params = outcome[1]
        from market_storefront.utils.config import (
            CHAINS,
            get_evm_wallet_private_key,
        )
        from market_storefront.utils.token_transfer import transfer_erc20

        chain_name = self._resolve_chain_for_listing(order or {})
        chain_cfg = CHAINS.get(chain_name) if chain_name else None
        if chain_cfg is None:
            return 503, {
                "error": "No chain configured for this listing",
                "detail": (
                    "Listing's accepted_escrows refer to a chain not present in "
                    "[chains.<name>] config; refund cannot pick an RPC."
                ),
            }
        try:
            result = await transfer_erc20(
                private_key=get_evm_wallet_private_key(),
                rpc_url=chain_cfg.rpc_url,
                token_address=params["token_address"],
                to_address=params["buyer_address"],
                amount_raw=params["amount_raw"],
            )
        except RuntimeError as exc:
            return 502, {"error": "Token transfer failed", "detail": str(exc)}
        await self._db.update_listing(
            listing_id=listing_id,
            status="refunded",
            updated_at=store_timestamp(),
        )
        stage_event(
            "post_settlement",
            "refund_transferred",
            listing_id=listing_id,
            tx_hash=result["tx_hash"],
        )
        return 200, {
            "status": "refunded",
            "listing_id": listing_id,
            "tx_hash": result["tx_hash"],
            "from_address": result["from_address"],
            "to_address": result["to_address"],
            "token": {
                "symbol": params["token_meta"].get("symbol"),
                "contract_address": params["token_meta"].get("contract_address"),
                "decimals": params.get("decimals"),
            },
            "amount_raw": params["amount_raw"],
            "block_number": result["block_number"],
        }

    async def claim(self, listing_id: str, payload: ClaimRequest) -> tuple[int, dict]:
        if not self._alkahest_available:
            return 503, {
                "error": "On-chain escrow operations not configured",
                "detail": "wallet.private_key and at least one [chains.<name>] entry must be set in storefront config.",
            }
        try:
            row, chain_name, alkahest, codec = await self._resolve_escrow_context(
                payload.escrow_uid,
            )
        except ValueError as exc:
            return 502, {
                "error": "Escrow codec resolution failed",
                "detail": str(exc),
                "listing_id": listing_id,
            }
        if row is None:
            return 404, {
                "error": "Escrow not found",
                "detail": f"Escrow {payload.escrow_uid} is not recorded in the storefront DB.",
                "listing_id": listing_id,
            }
        if alkahest is None or codec is None:
            return 503, {
                "error": "Chain not configured for this escrow",
                "detail": (
                    f"Escrow {payload.escrow_uid} is on chain "
                    f"{chain_name!r}, or lacks escrow_address metadata, "
                    "which is not currently configured."
                ),
            }
        composition = self._settlement_composition_provider()
        obligation_ref = row.get("obligation_ref")
        if composition is None or not obligation_ref:
            return 409, {
                "error": "Settlement obligation is not registered",
                "detail": (
                    f"Escrow {payload.escrow_uid} has no exact canonical obligation; "
                    "resubmit the accepted settlement before collection."
                ),
                "listing_id": listing_id,
            }
        worker_id = f"manual-claim:{listing_id}"
        try:
            await composition.runtime.bind_fulfillment(
                str(obligation_ref),
                payload.fulfillment_uid,
                local_principal=composition.local_principal,
                worker_id=worker_id,
            )
            checked = await composition.runtime.check(
                obligation_ref=str(obligation_ref),
                local_principal=composition.local_principal,
                worker_id=worker_id,
            )
            if checked.status != "succeeded":
                return 409, {
                    "error": "Settlement conditions are not collectable",
                    "detail": f"condition check status={checked.status}",
                    "listing_id": listing_id,
                }
            collected = await composition.runtime.collect(
                obligation_ref=str(obligation_ref),
                local_principal=composition.local_principal,
                worker_id=worker_id,
            )
        except Exception as exc:
            return 502, {
                "error": "Escrow collect failed on-chain",
                "detail": str(exc),
                "listing_id": listing_id,
            }
        # A listing closed because its escrow was collected is withdrawn by the
        # deal, not by its seller: capacity reconciliation reopens its slice when
        # the capacity is released, as it always has.
        await self._db.update_listing(
            listing_id=listing_id,
            status="closed",
            closed_by="reconciliation",
            updated_at=store_timestamp(),
        )
        stage_event(
            "post_settlement",
            "escrow_claimed",
            listing_id=listing_id,
            escrow_uid=payload.escrow_uid,
        )
        return 200, {
            "status": "claimed",
            "listing_id": listing_id,
            "escrow_uid": payload.escrow_uid,
            "fulfillment_uid": payload.fulfillment_uid,
            "escrow_kind": codec.kind,
            "collect_result": str(collected.receipt),
        }

    async def reclaim(
        self, listing_id: str, payload: ReclaimRequest
    ) -> tuple[int, dict]:
        if not self._alkahest_available:
            return 503, {
                "error": "On-chain escrow operations not configured",
                "detail": "wallet.private_key and at least one [chains.<name>] entry must be set in storefront config.",
            }
        try:
            row, chain_name, alkahest, codec = await self._resolve_escrow_context(
                payload.escrow_uid,
            )
        except ValueError as exc:
            return 502, {
                "error": "Escrow codec resolution failed",
                "detail": str(exc),
                "listing_id": listing_id,
            }
        if row is None:
            return 404, {
                "error": "Escrow not found",
                "detail": f"Escrow {payload.escrow_uid} is not recorded in the storefront DB.",
                "listing_id": listing_id,
            }
        if alkahest is None or codec is None:
            return 503, {
                "error": "Chain not configured for this escrow",
                "detail": (
                    f"Escrow {payload.escrow_uid} is on chain "
                    f"{chain_name!r}, or lacks escrow_address metadata, "
                    "which is not currently configured."
                ),
            }
        composition = self._settlement_composition_provider()
        obligation_ref = row.get("obligation_ref")
        if composition is None or not obligation_ref:
            return 409, {
                "error": "Settlement obligation is not registered",
                "detail": (
                    f"Escrow {payload.escrow_uid} has no exact canonical obligation; "
                    "resubmit the accepted settlement before reclaim."
                ),
                "listing_id": listing_id,
            }
        persisted_obligation = await composition.repository.load_settlement_obligation(
            str(obligation_ref)
        )
        if persisted_obligation is None:
            return 409, {
                "error": "Settlement obligation is not registered",
                "detail": (
                    f"Escrow {payload.escrow_uid} references an unknown canonical "
                    "settlement obligation."
                ),
                "listing_id": listing_id,
            }
        payer_principal = Identity.model_validate(
            persisted_obligation.get("payer_principal")
        )
        try:
            reclaimed = await composition.runtime.reclaim(
                obligation_ref=str(obligation_ref),
                local_principal=payer_principal,
                worker_id=f"manual-reclaim:{listing_id}",
            )
        except Exception as exc:
            return 502, {
                "error": "Escrow reclaim failed on-chain",
                "detail": str(exc),
                "listing_id": listing_id,
            }
        await self._db.update_listing(
            listing_id=listing_id,
            status="reclaimed",
            updated_at=store_timestamp(),
        )
        stage_event(
            "post_settlement",
            "escrow_reclaimed",
            listing_id=listing_id,
            escrow_uid=payload.escrow_uid,
        )
        return 200, {
            "status": "reclaimed",
            "listing_id": listing_id,
            "escrow_uid": payload.escrow_uid,
            "escrow_kind": codec.kind,
            "reclaim_result": str(reclaimed.receipt),
        }

    async def arbitrate(
        self, listing_id: str, payload: ArbitrateRequest
    ) -> tuple[int, dict]:
        if not self._alkahest_available:
            return 503, {
                "error": "On-chain escrow operations not configured",
                "detail": "wallet.private_key and at least one [chains.<name>] entry must be set in storefront config.",
            }
        # Arbitration acts against a fulfillment_uid, not an escrow_uid, so
        # we derive the chain from the listing's primary accepted_escrow
        # rather than from an escrows DB row.
        listing = await self._db.load_listing(listing_id=listing_id) or {}
        chain_name = self._resolve_chain_for_listing(listing)
        alkahest = self._alkahest_clients.get(chain_name) if chain_name else None
        if alkahest is None:
            return 503, {
                "error": "Chain not configured for this listing",
                "detail": (
                    f"Listing's primary chain {chain_name!r} is not currently "
                    "configured in [chains.<name>]."
                ),
            }
        try:
            from alkahest_py import ArbitrationMode

            async def decision_function(_a, _d):
                return bool(payload.decision)

            from market_alkahest.txlock import chain_tx_lock

            async with chain_tx_lock(None):
                decisions = await alkahest.oracle.arbitrate_many(
                    decision_function,
                    lambda _d: None,
                    ArbitrationMode.PastUnarbitrated,
                    timeout_seconds=5.0,
                )
        except Exception as exc:
            return 502, {
                "error": "Oracle arbitration failed on-chain",
                "detail": str(exc),
                "listing_id": listing_id,
            }
        stage_event(
            "post_settlement",
            "oracle_arbitrated",
            listing_id=listing_id,
            decision=payload.decision,
        )
        return 200, {
            "status": "arbitrated",
            "listing_id": listing_id,
            "fulfillment_uid": payload.fulfillment_uid,
            "decision": payload.decision,
            "decisions_count": len(decisions or []) if decisions is not None else 0,
            "note": "Under RecipientArbiter use /api/v1/listings/{listing_id}/claim to release funds.",
        }
