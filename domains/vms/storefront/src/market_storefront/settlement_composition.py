"""VM composition over the shared commercial-settlement runtime."""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from typing import Any

import injected_time
from arkhai_compute.end_classification import classify_terminal_settlement
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_core.schemas import settlement_option_schema
from market_settlement_runtime.rate_servicing import RateServicing
from market_arkhai_payments.presets import payments_rate_wiring
from market_settlement_runtime.horizon import RateTermProjections
from market_settlement_runtime.rate_publication import (
    DEFAULT_PREMATURE_STOP_PENALTY_PERIODS, ClausePublication, RatePresetHelper,
)
from arkhai_vms import VmProvisionTerms, normalize_vm_provision_terms
from core_storefront.domain_lifecycle import (
    StorefrontFulfillmentContext,
    StorefrontFulfillmentPorts,
    StorefrontSettlementFulfillmentInput,
    fulfill_domain,
)
from core_storefront.stage_log import stage_event
from market_alkahest import (
    ALKAHEST_CONFIG_KEY,
    ALKAHEST_MECHANISM_ID,
    AlkahestChainProbe,
    RELEASE_MODELS,
    require_deliverable_release_models,
)
from market_arkhai_payments import (
    ClientForOwner,
    PaymentSellerStage,
    servicing_stage,
)
from market_core import MarketDomainContract, SettlementStageTable
from market_core.schemas import (
    EscrowProposal,
)
from market_identity import Identity, Signer
from market_settlement_runtime import (
    FulfillmentOutcome,
    MechanismReadiness,
    PreparedSettlement,
    SettlementConfig,
    SettlementConfigurationRegistry,
    SettlementJobCoordinator,
    SettlementPublicationClause,
    SettlementRuntime,
    SettlementServicingWorker,
    SettlementSQLiteRepository,
    compile_settlement_publication_clause,
    derive_obligation_ref,
)

from market_storefront.deal_lifecycle import VmDealLifecycle
from market_storefront.services.vm_job_spec_service import settlement_vm_order
from market_storefront.delivery_lifecycle import VmPhysicalEnd
from market_storefront.delivery_records import register_delivery
from market_deal_servicing import PoolBoundReader, TerminalSettlement, UntrustedListing
from market_deal_servicing.end import EndService
from market_storefront.payment_settlement import VmPaymentsCoordinator
from market_storefront.settlement_registry import build_storefront_settlement_registry
from market_storefront.settlement_stages import resolve_proposal_stage
from market_storefront.utils import config as storefront_config
from market_storefront.utils import escrow_verification

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VmProjectionContext:
    sqlite_client: Any
    escrow_uid: str
    negotiation_id: str
    chain_name: str
    escrow_address: str | None
    obligation_ref: str
    obligation_index: int
    convergence_owner: str = field(default_factory=lambda: f"alkahest:{uuid.uuid4()}")


@dataclass(frozen=True)
class VmSettlementComposition:
    domain: MarketDomainContract
    repository: SettlementSQLiteRepository
    runtime: SettlementRuntime
    coordinator: SettlementJobCoordinator
    worker: SettlementServicingWorker
    local_principal: Identity
    mechanism_clients: Mapping[str, Any]
    evidence_clients: Mapping[str, Any]
    settlement_config: SettlementConfig
    configuration_registry: SettlementConfigurationRegistry
    # Carries the seller wallet's key, so it is never part of the repr.
    mechanism_resources: Mapping[str, Any] = field(repr=False)
    payments_coordinator: VmPaymentsCoordinator | None = None
    lifecycle: VmDealLifecycle | None = None
    disputes: RegistryDisputePolicy = field(default_factory=lambda: RegistryDisputePolicy.from_document({}), repr=False)

    # The payments stage is built with this same declaration, so materialization
    # admits exactly what publication and acceptance admit.
    rate_servicing: RateServicing = field(default_factory=RateServicing, repr=False)
    # The payments service's client for an owner account; ``None`` builds one
    # from the payments section.
    payments_client_for_owner: ClientForOwner | None = field(default=None, repr=False)
    arkhai_payments_stage: PaymentSellerStage | None = field(default=None, init=False, repr=False)
    # ``None`` installs the payments kit's helper and projection; an explicit
    # mapping, empty included, replaces them.
    rate_preset_helpers: Mapping[str, RatePresetHelper] | None = field(default=None, repr=False)
    rate_term_projections: RateTermProjections | None = field(default=None, repr=False)
    # The delivery deadline a site projects for a pool, which caps the deadline
    # every compute option of that pool's listings publishes. The storefront's
    # runtime supplies its site projection state's reader; a composition built
    # without one publishes each clause's own.
    delivery_deadline_for_pool: Callable[[str, str | None], int | None] = field(
        default=lambda _site, _pool: None, repr=False,
    )
    default_penalty_periods: int = DEFAULT_PREMATURE_STOP_PENALTY_PERIODS

    def __post_init__(self) -> None:
        # Accepted payment deals are serviced whether or not new payment options
        # are published, so the stage follows the servicing fields, not `enabled`.
        object.__setattr__(self, "arkhai_payments_stage", servicing_stage(
            self.settlement_config.mechanism_config("arkhai_payments"),
            client_for_owner=self.payments_client_for_owner,
            rate_servicing=self.rate_servicing,
        ))
        helpers, projections = payments_rate_wiring(self.disputes.for_publication)
        if self.rate_preset_helpers is None:
            object.__setattr__(self, "rate_preset_helpers", helpers)
        if self.rate_term_projections is None:
            object.__setattr__(self, "rate_term_projections", projections)

    @property
    def seller_stages(self) -> SettlementStageTable[Any]:
        return _seller_stages(self.domain)

    async def readiness(
        self, *, chains: Sequence[str] = ()
    ) -> tuple[MechanismReadiness, ...]:
        """Each composed mechanism's readiness. With ``chains``, Alkahest is
        judged over those alone, as publishing escrows on them judges it;
        without, over every configured chain, as servicing needs."""
        selection = (
            {"accepted_escrows": [{"chain_name": chain} for chain in chains]}
            if chains
            else {}
        )
        statuses = await self.configuration_registry.ordered_readiness(
            self.settlement_config,
            role="seller",
            resources={
                **self.mechanism_resources,
                **self.disputes.readiness_resources(),
                **selection,
            },
        )
        return tuple(
            status for status in statuses if status.mechanism in self.seller_stages
        )

    def accepted_obligation_dispatch(
        self,
    ) -> dict[str, Callable[[Mapping[str, Any], Mapping[str, Any]], Any] | None]:
        """Curried registry dispatch for every enabled obligation-building mechanism."""

        dispatch: dict[
            str, Callable[[Mapping[str, Any], Mapping[str, Any]], Any] | None
        ] = {}
        for mechanism_id in self.settlement_config.priority:
            if mechanism_id not in self.seller_stages:
                continue
            registration = self.configuration_registry.registration(mechanism_id)
            if registration.accepted_obligation_builder is None:
                dispatch[mechanism_id] = None
                continue

            def build(
                option: Mapping[str, Any],
                context: Mapping[str, Any],
                *,
                _mechanism_id: str = mechanism_id,
            ) -> Any:
                return self.configuration_registry.build_accepted_obligation(
                    _mechanism_id,
                    option,
                    self.settlement_config,
                    role="seller",
                    context=context,
                )

            dispatch[mechanism_id] = build
        return dispatch

    async def publication_artifacts(
        self,
        resources: Mapping[str, Any],
        clauses: list[SettlementPublicationClause] | None = None,
    ) -> tuple[
        list[dict[str, Any]], list[dict[str, Any]], tuple[MechanismReadiness, ...]
    ]:
        diagnose = resources.get("publication_diagnostic", lambda _entry: None)
        merged_resources = {**self.mechanism_resources, **resources}
        compiled = (
            [
                compile_settlement_publication_clause(
                    clause,
                    registry=self.configuration_registry,
                    config=self.settlement_config,
                    role="seller",
                )
                for clause in clauses
            ]
            if clauses is not None
            else None
        )

        # Each registry whose recommendations could not be read is reported
        # in the mechanisms' readiness, and blocks none of them.
        readiness_resources = {**merged_resources, **self.disputes.readiness_resources()}
        if compiled is not None:
            for clause in compiled:
                if clause.mechanism not in self.seller_stages:
                    raise ValueError(
                        f"settlement publication mechanism {clause.mechanism!r} is unsupported"
                    )
            for mechanism, stage in self.seller_stages.items():
                readiness_resources = {
                    **readiness_resources,
                    **stage.readiness_inputs(
                        [clause for clause in compiled if clause.mechanism == mechanism]
                    ),
                }

        readiness = await self.configuration_registry.ordered_readiness(
            self.settlement_config,
            role="seller",
            resources=readiness_resources,
        )
        readiness = tuple(
            status for status in readiness if status.mechanism in self.seller_stages
        )
        accepted_escrows: list[dict[str, Any]] = []
        settlement_options: list[dict[str, Any]] = []
        statuses = {status.mechanism: status for status in readiness}
        work: list[tuple[MechanismReadiness | None, SettlementPublicationClause | None]] = (
            [(statuses.get(clause.mechanism), clause) for clause in compiled]
            if compiled is not None
            else [(status, None) for status in readiness]
        )
        step = ClausePublication(
            registry=self.configuration_registry,
            config=self.settlement_config,
            servicing=self.rate_servicing,
            helpers=self.rate_preset_helpers or {},
            authorities=self.disputes.for_publication(),
            dispute_interfaces=frozenset({MEDIATION_INTERFACE}),
            compute=True,
            default_penalty_periods=self.default_penalty_periods,
        )
        for status, clause in work:
            if status is None:
                raise RuntimeError(
                    "publication clause mechanism has no readiness status"
                )
            if not status.enabled:
                if compiled is not None:
                    raise ValueError(
                        f"settlement publication mechanism {status.mechanism!r} is disabled"
                    )
                continue
            if not status.ready:
                logger.warning(
                    "[SETTLEMENT] option suppressed mechanism=%s blockers=%s",
                    status.mechanism,
                    ",".join(blocker.code for blocker in status.blockers),
                )
                continue
            artifacts = step.publish(
                status, clause,
                resources=merged_resources,
                delivery_deadline=lambda: self.delivery_deadline_for_pool(
                    str(resources.get("origin", "")), resources.get("pool_id"),
                ),
                max_duration_seconds=resources.get("max_duration_seconds"),
                available_until_utc=resources.get("available_until_utc"),
                diagnose=diagnose,
            )
            accepted_escrows.extend(artifacts.accepted_escrows)
            settlement_options.extend(artifacts.settlement_options)
        # Nothing published is returned as such, with the readiness that
        # explains it: whether that refuses a listing, and how, is the caller's.
        return accepted_escrows, settlement_options, readiness


async def prepare_vm_settlement(
    *,
    domain: MarketDomainContract,
    escrow_uid: str,
    negotiation_id: str,
    local_principal: Identity,
    mechanism_client: Any,
    chain_name: str,
    request: Any = None,
    sqlite_client: Any,
) -> PreparedSettlement:
    """Reload, verify, and pin accepted VM terms before provisioning."""
    del request
    thread_binding = await sqlite_client.load_thread_binding(
        negotiation_id=negotiation_id
    )
    selected_domain = sqlite_client.domain_registry.resolve(thread_binding.binding)
    if selected_domain is not domain:
        raise RuntimeError(
            "settlement preparation contract disagrees with accepted binding"
        )

    thread = await sqlite_client.load_negotiation_thread_row(
        negotiation_id=negotiation_id
    )
    if not thread:
        raise ValueError(f"Unknown negotiation {negotiation_id}")
    if thread.get("terminal_state") != "success":
        raise ValueError(
            f"Negotiation {negotiation_id} is not terminal-success "
            f"(terminal_state={thread.get('terminal_state')!r})"
        )
    if thread.get("negotiated_scalar") is None:
        raise ValueError(f"Negotiation {negotiation_id} has no negotiated_scalar committed")

    listing_id = thread.get("our_listing_id")
    order = (
        await sqlite_client.load_listing(listing_id=listing_id) if listing_id else None
    )
    if not order:
        raise ValueError(
            f"Seller's order {listing_id!r} (from negotiation {negotiation_id}) "
            "is gone from the local DB"
        )

    provision = normalize_vm_provision_terms(thread.get("provision_terms"))
    proposal_raw = thread.get("buyer_escrow_proposal")
    raw = thread.get("agreement_bytes")
    if not isinstance(raw, bytes):
        raise ValueError("accepted Agreement bytes are unavailable")
    agreement = json.loads(raw)
    order = settlement_vm_order(thread, dict(order), agreement["provision_terms"])
    stage = resolve_proposal_stage(
        domain.settlement.seller_stages, proposal_raw, agreement=agreement,
    )
    proposal = EscrowProposal.model_validate(stage.accepted_proposal(thread))
    accepted_chain = proposal.chain_name
    if chain_name != accepted_chain:
        raise ValueError("settlement chain does not match accepted terms")
    chain = storefront_config.CHAINS.get(accepted_chain)
    if chain is None:
        raise ValueError(
            f"chain {accepted_chain!r} is not configured on this storefront"
        )
    # The deal settles under the plan committed when it was accepted, which
    # is what the buyer funded; a listing changed since cannot change it.
    plan = thread.get("settlement_plan")
    raw_obligations = plan.get("obligations") if isinstance(plan, Mapping) else None
    if not isinstance(raw_obligations, list) or not raw_obligations:
        raise ValueError(
            f"Negotiation {negotiation_id} has no committed settlement plan"
        )
    obligations = tuple(dict(item) for item in raw_obligations)
    # Escrow verification reads the attestation off the chain through the
    # alkahest client's escrow codecs, so it takes the chain client the
    # mechanism adapter resolves rather than the adapter itself — the same
    # object the admin dry-run and the resume sweep pass.
    obligation_index = await escrow_verification.verify_escrow_against_plan(
        escrow_uid=escrow_uid,
        settlement_plan=plan,
        alkahest_client=mechanism_client.chain_client(accepted_chain),
        chain_name=accepted_chain,
        escrow_address=proposal.escrow_address,
        address_book=storefront_config.chain_address_book(accepted_chain),
    )
    if not isinstance(obligation_index, int):
        raise ValueError("escrow verification did not identify an exact obligation")

    buyer_principal = Identity.model_validate(thread.get("buyer_principal"))
    if obligation_index < 0 or obligation_index >= len(obligations):
        raise ValueError(
            f"verified obligation index {obligation_index} is outside the accepted plan"
        )
    obligation_ref = derive_obligation_ref(
        negotiation_id, obligation_index, obligations[obligation_index]
    )

    proposal_chain = accepted_chain
    evidence = stage.verified_evidence(
        raw=raw,
        order=dict(order),
        chain_config_paths=storefront_config.chain_address_books(),
        source={
            "escrow_uid": escrow_uid,
            "chain_name": accepted_chain,
            "escrow_address": proposal.escrow_address,
            "obligation_ref": obligation_ref,
            "obligation_index": obligation_index,
            "expiration_unix": proposal.expiration_unix,
        },
    )
    await sqlite_client.save_vm_settlement_evidence(evidence)

    return PreparedSettlement(
        agreement_ref=negotiation_id,
        obligations=obligations,
        selected_obligation_index=obligation_index,
        mechanism_ref=escrow_uid,
        local_principal=local_principal,
        mechanism_receipt={"verified": True},
        fulfillment_input=StorefrontSettlementFulfillmentInput(
            buyer_principal=buyer_principal,
            thread_binding=thread_binding,
            settlement_evidence=evidence,
            domain_input={
                "provision": provision,
                "listing_id": str(listing_id),
                "order": dict(order),
            },
        ),
        projection_context=VmProjectionContext(
            sqlite_client=sqlite_client,
            escrow_uid=escrow_uid,
            negotiation_id=negotiation_id,
            chain_name=proposal_chain,
            escrow_address=proposal.escrow_address,
            obligation_ref=obligation_ref,
            obligation_index=obligation_index,
        ),
    )


async def reserve_vm_settlement_start(
    prepared: PreparedSettlement,
    escrow_uid: str,
    negotiation_id: str,
) -> dict[str, Any] | None:
    context = prepared.projection_context
    if not isinstance(context, VmProjectionContext):
        raise TypeError("VM settlement projection context is missing")
    inserted = await context.sqlite_client.insert_escrow(
        escrow_uid=escrow_uid,
        negotiation_id=negotiation_id,
        chain_name=context.chain_name,
        escrow_address=context.escrow_address,
        is_primary=True,
        status="provisioning",
    )
    row = await context.sqlite_client.bind_escrow_obligation(
        escrow_uid=escrow_uid,
        obligation_ref=context.obligation_ref,
        obligation_index=context.obligation_index,
    )
    evidence = prepared.fulfillment_input.settlement_evidence
    if evidence is None or evidence.status != "verified":
        raise ValueError("VM delivery requires verified settlement evidence")
    await context.sqlite_client.save_vm_settlement_evidence(evidence)
    await context.sqlite_client.insert_vm_delivery(negotiation_id=negotiation_id)
    if inserted:
        start_utc = evidence.evidence["delivery"]["payload"]["start_utc"]
        start = datetime.fromisoformat(start_utc.replace("Z", "+00:00"))
        claimed = await context.sqlite_client.claim_vm_delivery(
            negotiation_id=negotiation_id,
            owner=context.convergence_owner,
            lease_until=(
                max(start, injected_time.now_datetime())
                + timedelta(
                    seconds=float(storefront_config.settings.provisioning.timeout) + 60,
                )
            ).isoformat(),
        )
        if not claimed:
            return row
    if not inserted:
        logger.info(
            "[SETTLE_JOB] Job already exists for escrow %s: status=%s",
            escrow_uid,
            row.get("status"),
        )
        return row
    return None


async def fulfill_vm_settlement(
    domain: MarketDomainContract,
    prepared: PreparedSettlement,
    *,
    sqlite_client: Any,
    mechanism_client: Any = None,
) -> FulfillmentOutcome:
    """Deliver a prepared Alkahest settlement through the VM fulfillment hook.

    ``mechanism_client`` is the coordinator's; the delivery path's Alkahest
    continuation reaches the chain through the settlement composition's
    evidence clients instead, as the resume pass does.
    """
    del mechanism_client
    fulfillment_input = prepared.fulfillment_input
    if not isinstance(fulfillment_input, StorefrontSettlementFulfillmentInput):
        raise TypeError("storefront settlement fulfillment input is missing")
    domain_input = fulfillment_input.domain_input
    provision = domain_input.get("provision")
    listing_id = domain_input.get("listing_id")
    order = domain_input.get("order")
    if not isinstance(provision, VmProvisionTerms):
        raise TypeError("VM settlement provision input is missing")
    if not isinstance(listing_id, str) or not isinstance(order, dict):
        raise TypeError("VM settlement listing input is missing")
    delivery_anchor = prepared.mechanism_ref
    if not delivery_anchor:
        raise ValueError("settlement fulfillment anchor is unavailable")
    if (
        fulfillment_input.settlement_evidence is None
        or fulfillment_input.settlement_evidence.status != "verified"
    ):
        raise ValueError("VM fulfillment requires verified settlement evidence")
    evidence = fulfillment_input.settlement_evidence
    thread = await sqlite_client.load_negotiation_thread_row(
        negotiation_id=evidence.negotiation_id
    )
    agreement = json.loads(thread["agreement_bytes"])
    mechanism = settlement_option_schema(agreement["settlement"])
    if mechanism is None:
        raise ValueError("accepted VM Agreement has no settlement mechanism")
    stage = _seller_stages(domain)[mechanism]
    lifecycle = await fulfill_domain(
        domain,
        StorefrontFulfillmentContext(
            thread_binding=fulfillment_input.thread_binding,
            settlement_evidence=fulfillment_input.settlement_evidence,
            buyer_principal=fulfillment_input.buyer_principal,
            ports=StorefrontFulfillmentPorts(
                repository=sqlite_client,
                capacity_client=None,
                fulfillment_client=None,
            ),
            domain_input={
                "failure_policy": partial(
                    stage.delivery_failed, evidence=evidence, db=sqlite_client
                )
            },
        ),
    )
    result = (
        dict(lifecycle.domain_result)
        if isinstance(lifecycle.domain_result, Mapping)
        else {}
    )
    # The delivery path runs the stage's continuation once the deal is
    # available, publishing the fulfillment evidence and binding the claim. An
    # available deal whose continuation is pending has a running VM and no
    # claim yet, so it is deferred to the resume pass, never failed.
    if lifecycle.state == "deferred" or result.get("outcome") == "available":
        return FulfillmentOutcome(
            status="deferred",
            public_result={"status": "provisioning", "message": result.get("message")},
            private_result=result,
            reason=result.get("message") or "fulfillment deferred after provisioning",
        )
    if lifecycle.state != "fulfilled":
        return FulfillmentOutcome(
            status="failed",
            public_result={
                "status": "error",
                "message": result.get("message"),
            },
            private_result=result,
            reason=result.get("message") or "delivery ended",
        )
    fulfillment_uid = result.get("fulfillment_uid")
    if not isinstance(fulfillment_uid, str) or not fulfillment_uid.strip():
        return FulfillmentOutcome(
            status="failed",
            public_result={"status": "error", "message": "missing fulfillment UID"},
            private_result=result,
            reason="fulfilled VM did not produce an immutable fulfillment UID",
        )
    fulfillment_ref = fulfillment_uid
    public_result: dict[str, Any] = {
        "status": "fulfilled",
        "fulfillment_uid": fulfillment_uid,
    }
    public_result.update(
        {
            "message": result.get("message"),
            "escrow_uid": prepared.mechanism_ref,
        }
    )
    return FulfillmentOutcome(
        status="fulfilled",
        fulfillment_ref=fulfillment_ref,
        public_result=public_result,
        private_result=result,
    )


async def persist_vm_settlement_outcome(
    prepared: PreparedSettlement,
    outcome: FulfillmentOutcome,
) -> None:
    context = prepared.projection_context
    if not isinstance(context, VmProjectionContext):
        raise TypeError("VM settlement projection context is missing")
    fulfillment_input = prepared.fulfillment_input
    if not isinstance(fulfillment_input, StorefrontSettlementFulfillmentInput):
        raise TypeError("storefront settlement fulfillment input is missing")
    listing_id = fulfillment_input.domain_input.get("listing_id")
    if not isinstance(listing_id, str):
        raise TypeError("VM settlement listing input is missing")
    private = outcome.private_result if isinstance(outcome.private_result, dict) else {}
    # A deferred delivery stays open for the delivery-recovery loop, which
    # owns finishing it, so only a fulfilled or failed outcome is terminal; the
    # delivery path already recorded its own, which this leaves in place.
    if outcome.status != "deferred":
        await context.sqlite_client.record_vm_delivery_outcome(
            negotiation_id=context.negotiation_id,
            status="ready" if outcome.status == "fulfilled" else "failed",
            reason=outcome.reason,
        )
    await context.sqlite_client.release_vm_delivery(
        negotiation_id=context.negotiation_id, owner=context.convergence_owner
    )
    if outcome.status == "fulfilled":
        await context.sqlite_client.update_escrow(
            escrow_uid=context.escrow_uid,
            status="ready",
            fulfillment_uid=outcome.fulfillment_ref,
            connection_details=private.get("connection_details"),
        )
        stage_event(
            "claims",
            "claim_submitted",
            claim_ref=context.obligation_ref,
            obligation_ref=context.obligation_ref,
            escrow_uid=context.escrow_uid,
            mechanism=prepared.obligations[context.obligation_index].get("mechanism"),
            negotiation_id=context.negotiation_id,
            listing_id=listing_id,
            obligation_index=context.obligation_index,
        )
        logger.info("[SETTLE_JOB] Escrow %s provisioning complete", context.escrow_uid)
        return
    if outcome.status == "deferred":
        # The VM exists and a step after it is pending: the escrow stays open
        # for the delivery-recovery loop, which owns finishing it.
        logger.info(
            "[SETTLE_JOB] Escrow %s left open for the delivery-recovery loop: %s",
            context.escrow_uid,
            outcome.reason,
        )
        return
    reason = outcome.reason or private.get("message") or "provisioning failed"
    await context.sqlite_client.update_escrow(
        escrow_uid=context.escrow_uid,
        status="failed",
        reason=str(reason),
    )
    logger.warning(
        "[SETTLE_JOB] Escrow %s provisioning did not succeed: %s",
        context.escrow_uid,
        reason,
    )


def serialize_settlement_job(row: Mapping[str, Any]) -> dict[str, Any]:
    """The settle routes' projection of a settlement job.

    It carries no credential: a settle route reads its access part live
    through the delivery path's access check.
    """
    out: dict[str, Any] = {
        "escrow_uid": row.get("escrow_uid"),
        "negotiation_id": row.get("negotiation_id"),
        "status": row.get("status"),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }
    for key in (
        "obligation_ref",
        "fulfillment_uid",
        "fulfillment_id",
        "chain_name",
        "escrow_address",
        "provisioning_job_id",
        "connection_details",
        "reason",
    ):
        value = row.get(key)
        if value is not None:
            out[key] = value
    if row.get("is_primary") is not None:
        out["is_primary"] = bool(row["is_primary"])
    return out


def vm_terminal_settlement(
    sqlite_client: Any,
    *,
    pool_bound: PoolBoundReader | None = None,
    physical: VmPhysicalEnd | None = None,
) -> TerminalSettlement:
    """The VM settlement worker's terminal callback: the kit's one
    terminal-settlement step, composed with the compute family's classifier of
    terminal outcomes and the VM physical end.

    VM registers delivery lazily, so the step registers the deal in its
    recording transaction before reading its delivery record, reading the
    pool's bound through ``pool_bound``. A deal whose listing has no trusted
    binding stays unregistered, and the step logs it as a deal with no delivery
    record rather than raising for the worker to retry. ``physical`` is the VM
    physical end the step drives, by default over the storefront's own clients.
    """

    def prepare(conn, negotiation_id: str) -> None:
        try:
            register_delivery(conn, negotiation_id, pool_bound=pool_bound)
        except UntrustedListing as exc:
            logger.warning("terminal settlement of %s registers nothing: %s", negotiation_id, exc)

    return TerminalSettlement(
        sqlite_client.db_path,
        classify=classify_terminal_settlement,
        drive_physical=EndService(
            sqlite_client.db_path, physical or VmPhysicalEnd(sqlite_client), clock=injected_time.now,
        ).drive_physical,
        clock=injected_time.now,
        prepare=prepare,
    )


def _plain_mapping(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    elif hasattr(value, "to_dict"):
        value = value.to_dict()
    return dict(value) if isinstance(value, Mapping) else {}


_CURRENCY_CODE = re.compile(r"^[a-z]{3}$")
_COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")
_CONTRACT_FINGERPRINT = re.compile(r"^sha256:[0-9a-f]{64}$")


async def preflight_settlement_mechanisms(
    composition: VmSettlementComposition,
) -> tuple[MechanismReadiness, ...]:
    """Observe every enabled registration and log only sanitized status."""
    readiness = await composition.readiness()
    for status in readiness:
        logger.log(
            logging.INFO if status.ready or not status.enabled else logging.WARNING,
            "[SETTLEMENT] mechanism=%s configured=%s enabled=%s ready=%s blockers=%s",
            status.mechanism,
            status.configured,
            status.enabled,
            status.ready,
            ",".join(blocker.code for blocker in status.blockers),
        )
    return readiness


def require_coherent_release_model(
    settlement_config: SettlementConfig | None = None,
) -> None:
    """Validate Alkahest release models before constructing runtime services."""
    if settlement_config is None:
        settlement_config = build_storefront_settlement_registry().resolve(
            storefront_config.settlement_config_mapping(), role="seller"
        )
    require_deliverable_release_models(
        settlement_config.mechanism_config(ALKAHEST_CONFIG_KEY), RELEASE_MODELS
    )


def _seller_stages(domain: MarketDomainContract) -> SettlementStageTable[Any]:
    if domain.settlement is None or domain.settlement.seller_stages is None:
        raise ValueError("VM settlement requires a domain seller-stage table")
    return domain.settlement.seller_stages


def _alkahest_release_models(domain: MarketDomainContract) -> frozenset[str]:
    stage = _seller_stages(domain).get(ALKAHEST_MECHANISM_ID)
    return frozenset(getattr(stage, "release_models", ()) or ())


def build_vm_settlement_composition(
    *,
    domain: MarketDomainContract,
    sqlite_client: Any,
    alkahest_clients: Mapping[str, Any],
    marketplace_signer: Signer,
    chain_probe: AlkahestChainProbe | None = None,
    delivery_deadline_for_pool: Callable[[str, str | None], int | None] | None = None,
    pool_bound: PoolBoundReader | None = None,
) -> VmSettlementComposition:
    """Construct the VM runtime from explicit settlement mechanisms.

    ``alkahest_clients`` is the live map the chain probe updates in place, so
    every consumer here holds it rather than a copy and reaches a client the
    probe builds; ``chain_probe`` is the probe whose results Alkahest
    readiness reads. ``delivery_deadline_for_pool`` is the composition's port
    for the delivery deadline a site projects for a pool, ``None`` for none.
    ``pool_bound`` is its port for a pool's unconfirmed-funding bound, which
    deal registration and the servicing cycle read.
    """
    registry_owner = getattr(sqlite_client, "domain_registry", None)
    if registry_owner is None:
        raise RuntimeError(
            "settlement composition requires a repository-owned domain registry"
        )
    registry_owner.registration_for_contract(domain)

    repository = SettlementSQLiteRepository(sqlite_client.db_path)
    registry = build_storefront_settlement_registry()
    settlement_config = registry.resolve(
        storefront_config.settlement_config_mapping(),
        role="seller",
    )
    require_deliverable_release_models(
        settlement_config.mechanism_config(ALKAHEST_CONFIG_KEY),
        _alkahest_release_models(domain),
    )
    alkahest_section = settlement_config.mechanism_config(ALKAHEST_CONFIG_KEY)
    disputes = RegistryDisputePolicy.from_document(storefront_config.settings.as_dict())
    mechanism_resources: dict[str, Any] = {
        "disputes": disputes,
        "marketplace_signer": marketplace_signer,
        "clients": alkahest_clients,
        "get_client": lambda chain: alkahest_clients.get(chain or ""),
        "chains": storefront_config.CHAINS,
        "default_chain": getattr(storefront_config.settings, "chain_name", None),
        # Readiness reports a configured model VM's Alkahest entry cannot
        # deliver, and a missing key or chain, since VM signs its settlement
        # transactions with the seller wallet.
        "deliverable_release_models": _alkahest_release_models(domain),
        "signs_transactions": True,
    }
    if chain_probe is not None:
        mechanism_resources["chain_probe"] = chain_probe
    if alkahest_section is not None:
        # Whenever a section is configured, enabled or not: readiness reads the
        # wallet, and a disabled section still services its accepted deals.
        mechanism_resources["wallet"] = {
            "address": storefront_config.get_evm_wallet_address(),
            "private_key": storefront_config.get_evm_wallet_private_key(),
        }

    mechanism_clients: dict[str, Any] = {}
    for registration in registry.ordered_registrations(
        settlement_config,
        role="seller",
    ):
        section = settlement_config.mechanism_config(registration.config_key)
        if registration.client_factory is None:
            continue
        if section is None:
            continue
        try:
            mechanism_clients[registration.mechanism_id] = registry.create_client(
                registration.mechanism_id,
                settlement_config,
                role="seller",
                resources=mechanism_resources,
            )
        except (TypeError, ValueError):
            if getattr(section, "enabled", False):
                raise
            logger.debug(
                "[SETTLEMENT] disabled mechanism has no recoverable client: %s",
                registration.mechanism_id,
            )
    evidence_clients = alkahest_clients
    # A fulfillment attempt provisions a VM, and the storefront gives that its
    # own bound. The operation lease has to outlive it, or the deal is handed to
    # a second worker while the first is still provisioning.
    runtime = SettlementRuntime(
        repository,
        mechanism_clients,
        fulfillment_lease_seconds=max(
            30.0, float(storefront_config.settings.provisioning.timeout)
        ),
    )

    def on_event(event: str, fields: dict[str, Any]) -> None:
        stage_event("claims", event, **fields)

    worker = SettlementServicingWorker(
        runtime,
        repository,
        worker_id=f"vm-storefront:{storefront_config.AGENT_ID}",
        interval_seconds=storefront_config.settlement_servicing_interval(),
        on_event=on_event,
        on_terminal=vm_terminal_settlement(sqlite_client, pool_bound=pool_bound),
    )

    async def wake_servicing(obligation_ref: str) -> None:
        await worker.wake(obligation_ref)

    async def reserve_start(
        prepared: PreparedSettlement,
        escrow_uid: str,
        negotiation_id: str,
    ) -> dict[str, Any] | None:
        existing = await reserve_vm_settlement_start(
            prepared,
            escrow_uid,
            negotiation_id,
        )
        if (
            existing is not None
            and existing.get("status") == "ready"
            and existing.get("fulfillment_uid")
        ):
            context = prepared.projection_context
            assert isinstance(context, VmProjectionContext)
            await runtime.bind_fulfillment(
                context.obligation_ref,
                str(existing["fulfillment_uid"]),
                local_principal=prepared.local_principal,
            )
            await worker.wake(context.obligation_ref)
        return existing

    coordinator = SettlementJobCoordinator(
        runtime,
        prepare=partial(
            prepare_vm_settlement,
            domain=domain,
            sqlite_client=sqlite_client,
            local_principal=marketplace_signer.identity,
        ),
        reserve_start=reserve_start,
        fulfill=partial(
            fulfill_vm_settlement,
            domain,
            sqlite_client=sqlite_client,
        ),
        persist_outcome=persist_vm_settlement_outcome,
        wake_servicing=wake_servicing,
    )
    composition = VmSettlementComposition(
        domain=domain,
        repository=repository,
        runtime=runtime,
        coordinator=coordinator,
        worker=worker,
        mechanism_clients=mechanism_clients,
        evidence_clients=evidence_clients,
        local_principal=marketplace_signer.identity,
        settlement_config=settlement_config,
        configuration_registry=registry,
        mechanism_resources=mechanism_resources,
        disputes=disputes,
        rate_servicing=settlement_config.rate_servicing,
        default_penalty_periods=storefront_config.default_premature_stop_penalty_periods(),
        **({"delivery_deadline_for_pool": delivery_deadline_for_pool}
           if delivery_deadline_for_pool is not None else {}),
    )
    stage = composition.arkhai_payments_stage
    coordinator = (
        VmPaymentsCoordinator(domain=domain, db=sqlite_client, stage=stage) if stage is not None else None
    )
    lifecycle = VmDealLifecycle(sqlite_client, marketplace_signer, coordinator, disputes, pool_bound=pool_bound)
    if coordinator is not None:
        coordinator.lifecycle = lifecycle
    # Replacing a composition builds its stage again, an equal one over the
    # same section and declaration; the coordinator keeps the first.
    return replace(composition, payments_coordinator=coordinator, lifecycle=lifecycle)
