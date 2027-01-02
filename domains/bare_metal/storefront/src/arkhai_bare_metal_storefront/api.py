"""The handlers of the storefront's own operations, each named by its ``operationId`` in the
storefront's specification, which says everything else about its route."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Annotated, Any

import injected_time
from arkhai_bare_metal import CanonicalPrincipal
from arkhai_bare_metal.evidence_routes import (
    BareMetalEvidenceContractError,
    BareMetalEvidenceRouteError,
    BareMetalEvidenceRouteService,
    BareMetalSignedLeaseReadyEvidence,
    evidence_resource,
)
from compute_provisioning_contracts.lease_ends import LeaseEndedEvent, SignedLeaseEndedReport
from core_storefront import identity_lifecycle
from core_storefront.admission import SERVICE_ROLE
from core_storefront.auth import AuthError
from core_storefront.identity_authority import (
    IdentityAuthorityError,
    StorefrontIdentityAuthority,
)
from core_storefront.models.listing_models import (
    CloseListingResponse,
    EvaluateNegotiateRequest,
    EvaluateNegotiateResponse,
    ListingListResponse,
    ListingResponse,
    PauseListingResponse,
)
from core_storefront.models.negotiation_models import (
    ForceAcceptRequest,
    ForceAcceptResponse,
    NegotiateContinueRequest,
    NegotiateContinueResponse,
    NegotiateNewRequest,
    NegotiateNewResponse,
    NegotiationDetailResponse,
    NegotiationListResponse,
)
from core_storefront.models.system_models import (
    IdentityRetirementRequest,
    IdentityStatusResponse,
)
from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM
from market_authenticated_requests import Admitted, answer, body_as
from market_capacity_publication import CapacityAdminRouteError
from market_identity import CapturedEnvelope, Identity, RotationRequest, TrustedIdentitySet
from market_negotiation_runtime import (
    NegotiationStateError,
    NegotiationUnavailableError,
    OfferUnfulfillableError,
    StorefrontPausedError,
)
from market_settlement_runtime import MAX_WAIT_SECONDS, SettlementAdminRouteError
from market_storefront_kit import (
    DealControlRouteError,
    LifecycleRouteError,
    NegotiationControlRouteService,
    StorefrontTimeRouteService,
    get_storefront_container,
    opening_proposal,
    refuse_introduction_fulfillment,
    refuse_introduction_settle,
)

from . import listing_controls
from .deal_controls import capacity_admin_routes, settlement_admin_routes
from .fulfillment_service import BareMetalFulfillmentError
from .generated import models as generated
from .lifecycle_records import acceptance_envelope
from .models import (
    BareMetalAccessDeliveryResponse,
    BareMetalCapacityEventResponse,
    BareMetalCapacityReleasedEvent,
    BareMetalEvaluateSettleRequest,
    BareMetalEvaluateSettleResponse,
    BareMetalFulfillmentResponse,
    BareMetalFulfillmentResultResponse,
    BareMetalInterruptDealRequest,
    BareMetalInterruptDealResponse,
    BareMetalReserveCapacityRequest,
    BareMetalSettleRequest,
    BareMetalSettleStatusResponse,
    BareMetalSettleWaitResponse,
    BareMetalVerifyEscrowRequest,
    BareMetalVerifyEscrowResponse,
)
from .negotiation_runtime import BareMetalNegotiationRefusal, exact_selection
from .runtime import BareMetalStorefrontRuntime
from .settlement_composition import ALKAHEST_MECHANISM
from .settlement_service import (
    PaymentSettleResult,
    SettlementRequestError,
    accepted_seller_stage,
)


def _runtime(request: Request) -> BareMetalStorefrontRuntime:
    try:
        runtime = get_storefront_container(request)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail="storefront runtime unavailable",
        ) from exc
    if not isinstance(runtime, BareMetalStorefrontRuntime):
        raise HTTPException(status_code=503, detail="storefront runtime unavailable")
    return runtime


def _admitted(request: Request) -> Admitted:
    """The request the admission core admitted for this route.

    Its record and exact body are also what an acceptance it causes keeps as
    the signed message that caused it: they are set as the request's acceptance
    evidence, which follows the request into the threads its route runs on.
    """
    admitted: Admitted = request.state.authenticated_request
    acceptance_envelope.set(
        CapturedEnvelope(
            envelope=admitted.record,
            body=admitted.body,
            verified_at=injected_time.now(),
            expected_principals=TrustedIdentitySet(identities=(admitted.request.principal,)),
        )
    )
    return admitted


def _buyer(request: Request, expected: Identity) -> Identity:
    """The admitted buyer, refused unless it is the principal the route acts for.

    A storefront admits any buyer whose signature verifies; each buyer route
    names the one principal it serves -- the body's buyer, or the deal's.
    """
    principal = _admitted(request).request.principal
    if principal != expected:
        raise HTTPException(status_code=403, detail="Marketplace principal is not this deal's buyer")
    return principal


def _site_peer(request: Request, runtime: BareMetalStorefrontRuntime, site_id: str) -> None:
    """Refuse a callback unless its signer is the named site's own service peer.

    The core admits any configured site's peer; a callback about one site's
    reservation is that site's alone to send.
    """
    principal = _admitted(request).request.principal
    trust = runtime.service_peer_trust
    if trust is None:
        raise HTTPException(status_code=503, detail="service-peer trust is not composed")
    try:
        principals = trust.site_active_principals(site_id, now=injected_time.now())
    except AuthError as exc:
        # The trust's own reason: a site it holds no peer for, say.
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    if principal not in principals:
        raise HTTPException(status_code=403, detail="Service principal is not the named site's peer")


def _listing_response(
    runtime: BareMetalStorefrontRuntime, row: dict[str, Any]
) -> dict[str, Any]:
    raw = row.get("listing_resource")
    if isinstance(raw, str):
        raw = json.loads(raw)
    runtime.domain.codecs.listing(row)
    normalized = dict(row)
    normalized["listing_resource"] = {
        name: value for name, value in raw.items()
        if name not in ("max_duration_seconds", "available_until_utc")
    }
    return normalized


async def list_listings(
    request: Request,
    status: str | None = None,
    paused: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ListingListResponse:
    runtime = _runtime(request)
    rows = await runtime.db.list_listings(
        status=status,
        paused=paused,
        limit=limit,
        offset=offset,
    )
    listings = [_listing_response(runtime, row) for row in rows]
    return ListingListResponse(
        listings=listings,
        count=len(listings),
        limit=limit,
        offset=offset,
        total_after_filter=len(listings),
    )


async def get_listing(listing_id: str, request: Request) -> ListingResponse:
    runtime = _runtime(request)
    row = await runtime.db.load_listing(listing_id=listing_id)
    if row is None:
        raise HTTPException(status_code=404, detail="listing not found")
    return ListingResponse.model_validate(_listing_response(runtime, row))


async def close_listing(listing_id: str, request: Request) -> CloseListingResponse:
    """Close a listing as its seller: durably, so no reconciliation reopens it."""
    runtime = _runtime(request)
    try:
        return CloseListingResponse.model_validate(
            await listing_controls.close_listing_as_seller(runtime, listing_id)
        )
    except listing_controls.ListingControlError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def pause_listing(listing_id: str, request: Request) -> PauseListingResponse:
    """Pause a listing, an administrator's operation: it stays published, and new
    negotiations on it are refused until it is resumed."""
    runtime = _runtime(request)
    try:
        return PauseListingResponse.model_validate(await listing_controls.pause_listing(runtime, listing_id))
    except listing_controls.ListingControlError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def resume_listing(listing_id: str, request: Request) -> PauseListingResponse:
    """Clear a listing's pause and re-list it; an administrator's operation.

    A listing its seller closed is reopened; one reconciliation closed is
    refused with a conflict naming why, since its source does not support it.
    """
    runtime = _runtime(request)
    try:
        return PauseListingResponse.model_validate(await listing_controls.resume_listing(runtime, listing_id))
    except listing_controls.ListingControlError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def _negotiation_error(exc: Exception) -> HTTPException:
    """The HTTP answer to a negotiation the runtime or the domain refused."""
    if isinstance(exc, BareMetalNegotiationRefusal):
        return HTTPException(status_code=exc.status_code, detail=exc.detail)
    if isinstance(exc, StorefrontPausedError):
        return HTTPException(
            status_code=503, detail={"error": "paused", "reason": exc.reason}
        )
    if isinstance(exc, NegotiationUnavailableError):
        # The listing's source could not be confirmed; a retry may succeed.
        return HTTPException(
            status_code=503,
            detail={"error": "listing_source_unavailable", "reason": exc.reason},
        )
    if isinstance(exc, OfferUnfulfillableError):
        return HTTPException(
            status_code=409,
            detail={"error": "offer_unfulfillable", "reason": exc.reason},
        )
    if isinstance(exc, NegotiationStateError):
        message = str(exc)
        status = 404 if message.startswith("Unknown negotiation") else 409
        return HTTPException(status_code=status, detail=message)
    return HTTPException(status_code=400, detail=str(exc))


_NEGOTIATION_REFUSALS = (
    BareMetalNegotiationRefusal,
    StorefrontPausedError,
    NegotiationUnavailableError,
    OfferUnfulfillableError,
    NegotiationStateError,
    ValueError,
)


async def negotiate_new(
    body: generated.NegotiationOpening,
    request: Request,
) -> NegotiateNewResponse:
    runtime = _runtime(request)
    opening = body_as(NegotiateNewRequest, body)
    identity = _buyer(request, opening.buyer_principal)
    try:
        selection = exact_selection(opening.proposal, opening.settlement_selection)
        result = await runtime.negotiation_runtime.start(
            repository=runtime.db,
            listing_id=opening.listing_id,
            buyer_principal=identity,
            seller_principal=runtime.seller_principal,
            actor_principal=identity,
            proposal=opening_proposal(opening.proposal, selection),
            terms=opening.provision_terms,
            seller_agent_url=runtime.storefront_url,
            buyer_agent_url=opening.buyer_agent_url,
        )
    except _NEGOTIATION_REFUSALS as exc:
        raise _negotiation_error(exc) from exc
    return NegotiateNewResponse(**result)


async def negotiate_continue(
    negotiation_id: str,
    body: generated.NegotiationRound,
    request: Request,
) -> NegotiateContinueResponse:
    runtime = _runtime(request)
    turn = body_as(NegotiateContinueRequest, body)
    identity = _buyer(request, turn.buyer_principal)
    thread = await runtime.db.load_negotiation_thread_row(
        negotiation_id=negotiation_id,
    )
    if thread is None:
        raise HTTPException(status_code=404, detail="negotiation not found")
    if Identity.model_validate(thread.get("buyer_principal")) != identity:
        raise HTTPException(status_code=403, detail="negotiation buyer mismatch")
    if turn.action == "counter" and turn.proposal is None and turn.settlement_selection is None:
        raise HTTPException(
            status_code=400,
            detail="'proposal' or 'settlement_selection' required for counter",
        )
    try:
        result = await runtime.negotiation_runtime.continue_negotiation(
            repository=runtime.db,
            negotiation_id=negotiation_id,
            buyer_action=turn.action,
            buyer_proposal=opening_proposal(turn.proposal, turn.settlement_selection),
            buyer_reason=turn.reason,
            buyer_principal=turn.buyer_principal,
            actor_principal=identity,
            actor_role="buyer",
            seller_principal=runtime.seller_principal,
        )
    except _NEGOTIATION_REFUSALS as exc:
        raise _negotiation_error(exc) from exc
    return NegotiateContinueResponse(**result)


def _negotiation_controls(runtime: BareMetalStorefrontRuntime) -> NegotiationControlRouteService:
    return NegotiationControlRouteService(
        runtime=runtime.negotiation_runtime,
        repository=runtime.db,
        seller_principal=lambda: runtime.seller_principal,
    )


async def evaluate_negotiation(
    listing_id: str,
    body: generated.NegotiationTrial,
    request: Request,
) -> EvaluateNegotiateResponse:
    """Preview the opening ``negotiate/new`` would receive, writing nothing."""
    runtime = _runtime(request)
    return await _negotiation_controls(runtime).evaluate_negotiate(
        listing_id, body_as(EvaluateNegotiateRequest, body)
    )


async def force_accept_negotiation(
    listing_id: str,
    negotiation_id: str,
    body: generated.ForcedAcceptance,
    request: Request,
) -> ForceAcceptResponse:
    """Accept a negotiation at an administrator's amount, as a negotiated acceptance would."""
    runtime = _runtime(request)
    actor = _admitted(request).request.principal
    try:
        return await _negotiation_controls(runtime).force_accept(
            listing_id, negotiation_id, body_as(ForceAcceptRequest, body), actor_principal=actor
        )
    except DealControlRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except BareMetalNegotiationRefusal as exc:
        # Acceptance builds the domain's artifacts, so it can refuse for a
        # reason the domain owns; it answers as negotiate/{id} would.
        raise _negotiation_error(exc) from exc


async def list_negotiations(
    listing_id: str,
    request: Request,
    terminal_state: str | None = None,
    buyer_scheme: str | None = None,
    buyer_identifier: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NegotiationListResponse:
    """A listing's negotiation threads, for the storefront's administrator.

    Threads carry buyer principals and agreed terms, so they are read only
    through the administrator's signed contract, whose response is signed.
    """
    runtime = _runtime(request)
    if (buyer_scheme is None) != (buyer_identifier is None):
        raise HTTPException(
            status_code=422,
            detail="buyer_scheme and buyer_identifier must be supplied together",
        )
    try:
        buyer_principal = (
            Identity(scheme=buyer_scheme, identifier=buyer_identifier)
            if buyer_scheme is not None and buyer_identifier is not None
            else None
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="invalid buyer principal") from exc
    if await runtime.db.load_listing(listing_id=listing_id) is None:
        raise HTTPException(status_code=404, detail="listing not found")
    rows = await runtime.db.list_negotiations_for_listing(
        listing_id=listing_id,
        terminal_state=terminal_state,
        buyer_principal=buyer_principal,
        limit=limit,
        offset=offset,
    )
    return NegotiationListResponse(
        listing_id=listing_id,
        negotiations=rows,
        count=len(rows),
        limit=limit,
        offset=offset,
    )


async def get_negotiation(
    listing_id: str,
    negotiation_id: str,
    request: Request,
) -> NegotiationDetailResponse:
    """One negotiation thread, for the storefront's administrator."""
    runtime = _runtime(request)
    detail = await runtime.db.load_negotiation_detail(
        listing_id=listing_id,
        neg_id=negotiation_id,
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="negotiation not found")
    return NegotiationDetailResponse.model_validate(detail)


async def settle_escrow(
    escrow_uid: str,
    body: generated.SettleRequest,
    request: Request,
) -> JSONResponse:
    runtime = _runtime(request)
    settle = body_as(BareMetalSettleRequest, body)
    identity = _buyer(request, settle.buyer_principal)
    try:
        service = runtime.settlement_service()
        _refuse_settle(
            await service.owned_accepted_stage(
                negotiation_id=settle.negotiation_id, buyer_principal=identity
            )
        )
        result = await service.verify(
            escrow_uid=escrow_uid,
            request=settle,
            buyer_principal=identity,
        )
    except SettlementRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if isinstance(result, PaymentSettleResult):
        return JSONResponse(content=result.payload, status_code=result.status_code)
    return JSONResponse(result.model_dump(mode="json"))


async def refund_settlement(negotiation_id: str, request: Request) -> JSONResponse:
    """Refund an accepted deal through its seller entry; only the seller may ask."""
    runtime = _runtime(request)
    try:
        result = await runtime.settlement_service().refund(
            negotiation_id=negotiation_id
        )
    except SettlementRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return JSONResponse(content=result.payload, status_code=result.status_code)


async def get_settle_status(
    escrow_uid: str,
    request: Request,
) -> BareMetalSettleStatusResponse:
    runtime = _runtime(request)
    try:
        record = await runtime.db.load_bare_metal_settlement_record_by_ref(
            settlement_ref=escrow_uid
        ) or await runtime.db.load_bare_metal_settlement_record(negotiation_id=escrow_uid)
        if record is None:
            raise SettlementRequestError("settlement not found", status_code=404)
        thread = await runtime.db.load_negotiation_thread_row(
            negotiation_id=str(record["negotiation_id"]),
        )
        if thread is None:
            raise SettlementRequestError("negotiation not found", status_code=404)
        identity = _buyer(request, Identity.model_validate(thread["buyer_principal"]))
        _refuse_settle(
            accepted_seller_stage(
                runtime.domain.settlement.seller_stages,
                thread,
                str(record["negotiation_id"]),
            )
        )
        return await runtime.settlement_service().status(
            escrow_uid=escrow_uid,
            buyer_principal=identity,
        )
    except SettlementRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


#: Why a deal settled by introduction has nothing to settle, and no fulfillment
#: to read or tear down; bare metal's one such mechanism is contact exchange.
_SETTLED_BY_INTRODUCTION = "a contact exchange completes by introduction, not settlement"
_NO_FULFILLMENT = "this deal settled by introduction and has no fulfillment"


def _refuse_settle(stage: Any) -> None:
    """Answer a settle request for a deal its stage completes outside settlement."""
    try:
        refuse_introduction_settle(
            completes_outside_settlement=stage.completes_outside_settlement,
            reason=_SETTLED_BY_INTRODUCTION,
        )
    except LifecycleRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def _fulfillment_identity(
    *,
    request: Request,
    runtime: BareMetalStorefrontRuntime,
    negotiation_id: str,
) -> Identity:
    """The deal's buyer, once the deal is shown to have a fulfillment to serve.

    Ownership is checked first, against the accepted thread's recorded buyer,
    so another principal learns nothing of the deal's mechanism; then the
    accepted stage is resolved and a deal settled by introduction is answered
    404. Only after that may a route build the fulfillment service or load its
    context: an unbacked introduction's binding names no host to load.
    """
    thread = await runtime.db.load_negotiation_thread_row(
        negotiation_id=negotiation_id,
    )
    if thread is None:
        raise BareMetalFulfillmentError(
            "negotiation not found",
            status_code=404,
        )
    identity = _buyer(request, Identity.model_validate(thread["buyer_principal"]))
    try:
        stage = accepted_seller_stage(
            runtime.domain.settlement.seller_stages, thread, negotiation_id
        )
    except SettlementRequestError as exc:
        raise BareMetalFulfillmentError(exc.detail, status_code=exc.status_code) from exc
    try:
        refuse_introduction_fulfillment(
            completes_outside_settlement=stage.completes_outside_settlement,
            reason=_NO_FULFILLMENT,
        )
    except LifecycleRouteError as exc:
        raise BareMetalFulfillmentError(
            str(exc.detail), status_code=exc.status_code
        ) from exc
    return identity


def _fulfillment_error(exc: BareMetalFulfillmentError) -> HTTPException:
    """The refusal as the fulfillment routes answer it, its code beside its reason."""

    if exc.error is None:
        return HTTPException(status_code=exc.status_code, detail=exc.detail)
    return HTTPException(
        status_code=exc.status_code,
        detail={"error": exc.error, "reason": exc.detail},
    )


async def get_fulfillment_status(
    negotiation_id: str,
    request: Request,
) -> BareMetalFulfillmentResponse:
    runtime = _runtime(request)
    try:
        identity = await _fulfillment_identity(
            request=request,
            runtime=runtime,
            negotiation_id=negotiation_id,
        )
        lifecycle = await runtime.fulfillment_service().status(
            negotiation_id=negotiation_id,
            buyer_principal=identity,
        )
        attestation = await _evidence_attestation(runtime, lifecycle)
        return BareMetalFulfillmentResponse.model_validate(
            {
                **lifecycle,
                "escrow_uid": lifecycle["settlement_ref"],
                "evidence_attestation_uid": attestation,
            }
        )
    except BareMetalFulfillmentError as exc:
        raise _fulfillment_error(exc) from exc


async def _evidence_attestation(
    runtime: BareMetalStorefrontRuntime, lifecycle: Mapping[str, Any]
) -> str | None:
    """The attestation publishing the deal's evidence, once settlement recorded it.

    Settlement records it as the escrow obligation's fulfillment only after the
    chain accepted the submission, so a stored evidence digest alone never
    reports one.
    """

    status = await runtime.settlement_runtime.get_status(str(lifecycle["negotiation_id"]))
    for obligation in status.obligations:
        if (
            obligation.mechanism_ref == lifecycle.get("settlement_ref")
            and obligation.obligation.get("mechanism") == ALKAHEST_MECHANISM
            and obligation.fulfillment_ref
        ):
            return str(obligation.fulfillment_ref)
    return None


async def get_fulfillment_access(
    negotiation_id: str,
    request: Request,
) -> BareMetalAccessDeliveryResponse:
    runtime = _runtime(request)
    try:
        identity = await _fulfillment_identity(
            request=request,
            runtime=runtime,
            negotiation_id=negotiation_id,
        )
        access = await runtime.fulfillment_service().access(
            negotiation_id=negotiation_id,
            buyer_principal=identity,
        )
        return BareMetalAccessDeliveryResponse.model_validate(access)
    except BareMetalFulfillmentError as exc:
        raise _fulfillment_error(exc) from exc


async def get_fulfillment_result(
    negotiation_id: str,
    request: Request,
) -> BareMetalFulfillmentResultResponse:
    runtime = _runtime(request)
    try:
        identity = await _fulfillment_identity(
            request=request,
            runtime=runtime,
            negotiation_id=negotiation_id,
        )
        result = await runtime.fulfillment_service().result(
            negotiation_id=negotiation_id,
            buyer_principal=identity,
        )
        return BareMetalFulfillmentResultResponse.model_validate(result)
    except BareMetalFulfillmentError as exc:
        raise _fulfillment_error(exc) from exc


def _evidence_route_service(runtime: BareMetalStorefrontRuntime) -> Any:
    """The evidence route service over this storefront's store, trust, and signer."""

    def canonical(identity: Identity) -> CanonicalPrincipal:
        return CanonicalPrincipal.model_validate(identity.model_dump(mode="json"))

    return BareMetalEvidenceRouteService(
        load_evidence=lambda digest: runtime.db.load_bare_metal_lease_ready_evidence(
            evidence_digest=digest
        ),
        seller_principal=canonical(runtime.seller_principal),
        sign=runtime.marketplace_signer.sign,
        admin_principals=tuple(
            canonical(identity) for identity in runtime.admin_principals.identities
        ),
    )


async def get_lease_ready_evidence(
    evidence_digest: str,
    request: Request,
) -> BareMetalSignedLeaseReadyEvidence:
    """Resolve one content-addressed lease-ready document with seller proof."""
    runtime = _runtime(request)
    admitted = _admitted(request)
    service = _evidence_route_service(runtime)
    try:
        evidence_resource(evidence_digest)
    except BareMetalEvidenceContractError as exc:
        raise HTTPException(status_code=404, detail="evidence not found") from exc
    try:
        evidence = await service.evidence(evidence_digest)
    except BareMetalEvidenceRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    # Which principals a role admits depends on the evidence: its buyer, its
    # claimant, or the administrators.
    allowed = tuple(
        Identity.model_validate(principal.model_dump(mode="json"))
        for principal in service.readers(evidence).get(admitted.request.role, ())
    )
    if admitted.request.principal not in allowed:
        raise HTTPException(status_code=403, detail="Marketplace principal may not read this evidence")
    return service.respond(evidence)


async def get_health(request: Request) -> JSONResponse:
    return answer(generated.Health(**await _runtime(request).health()))


async def get_system_health(request: Request) -> JSONResponse:
    return await get_health(request)


async def get_system_status(request: Request) -> JSONResponse:
    """The administrator's status, whose readiness a configured site may also read.

    Any configured site's authority reads it under the ``service`` role to
    check that it can reach and authenticate to this storefront, verified
    against that site's service-peer principals, the trust its capacity-released
    callback is authenticated against. Pool overrides, obligations waiting for
    an operator, and introduction custody's live status (the retention window
    with the oldest unredacted introduction's age past it, and what each key
    holds) are reported to the administrator alone.
    """
    runtime = _runtime(request)
    as_site = _admitted(request).request.role == SERVICE_ROLE
    status = await runtime.status()
    status["time"] = StorefrontTimeRouteService().status()
    if not as_site:
        overrides = runtime.pool_override_service()
        if overrides is not None:
            status["pool_overrides"] = await overrides.statuses()
        status["settlement_manual_required"] = (
            await runtime.settlement_runtime.manual_required_count()
        )
        status["introduction_custody"] = await runtime.contact_exchange.custody_status()
    return answer(generated.SystemStatus(**status))


# -- deal controls ------------------------------------------------------------
# The kit's route services own these contracts; ``deal_controls`` supplies what
# is bare metal's own. The admission core has admitted each request as the
# storefront's specification signs it.


async def verify_escrow(
    escrow_uid: str, body: generated.EscrowVerification, request: Request
) -> BareMetalVerifyEscrowResponse:
    """Read the escrow from chain against an accepted deal's plan, writing nothing."""
    runtime = _runtime(request)
    try:
        result = await settlement_admin_routes(runtime).verify(
            escrow_uid, body_as(BareMetalVerifyEscrowRequest, body).model_dump(mode="python")
        )
    except SettlementAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return BareMetalVerifyEscrowResponse.model_validate(result)


async def evaluate_settlement(
    escrow_uid: str, body: generated.SettlementTrial, request: Request
) -> BareMetalEvaluateSettleResponse:
    """Preview the fulfillment settlement would start, writing nothing."""
    runtime = _runtime(request)
    try:
        result = await settlement_admin_routes(runtime).evaluate(
            escrow_uid, body_as(BareMetalEvaluateSettleRequest, body).model_dump(mode="python")
        )
    except SettlementAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return BareMetalEvaluateSettleResponse.model_validate(result)


async def wait_for_settlement(
    escrow_uid: str,
    request: Request,
    timeout: float = Query(default=60.0, gt=0, le=MAX_WAIT_SECONDS),
) -> BareMetalSettleWaitResponse:
    """Block until the settlement's fulfillment is delivered or cannot be."""
    runtime = _runtime(request)
    try:
        waited = await settlement_admin_routes(runtime).wait(
            escrow_uid, timeout=timeout
        )
    except SettlementAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return BareMetalSettleWaitResponse.model_validate(waited)


async def reserve_capacity(
    body: generated.CapacityHold, request: Request
) -> dict[str, Any]:
    """Reserve a listing's machine administratively, without negotiating."""
    runtime = _runtime(request)
    # The hold is this administrator request's own placement, so a repeat of
    # the request is answered with the hold it made.
    placement_key = f"admin:{_admitted(request).record.request_id}"
    try:
        return await capacity_admin_routes(runtime).reserve(
            body_as(BareMetalReserveCapacityRequest, body).model_dump(mode="python"), placement_key=placement_key
        )
    except CapacityAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def interrupt_deal(
    negotiation_id: str, body: generated.DealInterruption, request: Request
) -> BareMetalInterruptDealResponse:
    """Interrupt a committed payments deal as its administrator classifies it.

    Preemption sends the seller's notice under the accepted payee entitlement;
    failure ends delivery and files ``delivery_end``. The seller half's
    classification decides both, and refuses before any effect.
    """
    runtime = _runtime(request)
    interruption = body_as(BareMetalInterruptDealRequest, body)
    actor = _admitted(request).request.principal
    try:
        agreement, _ = await asyncio.to_thread(runtime.lifecycle.agreement, negotiation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown accepted deal {negotiation_id!r}") from exc
    if agreement.settlement is None or agreement.settlement.settlement_schema != ARKHAI_PAYMENTS_MECHANISM:
        raise HTTPException(status_code=409, detail="only a payments deal has an administrator interruption")
    if interruption.interrupted_at_utc is not None:
        raise HTTPException(status_code=400, detail="an interruption takes effect at receipt and accepts no time")
    try:
        result = await runtime.lifecycle.seller.interrupt(
            negotiation_id, actor=actor, reason=interruption.reason or "",
            operation_key=interruption.operation_key, interruption_kind=interruption.interruption_kind,
            dry_run=interruption.dry_run, physical=runtime.lifecycle.end.drive_physical,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return BareMetalInterruptDealResponse(
        escrow_uid=negotiation_id,
        listing_id=agreement.listing_id,
        status="dry_run" if interruption.dry_run else result.outcome.status,
        interrupted_at_utc=injected_time.now_datetime().isoformat().replace("+00:00", "Z"),
        settlement_action=result.settlement_action,
        lifecycle_outcome=result.outcome.model_dump(mode="json"),
        delivery=result.delivery.model_dump(mode="json"),
    )


async def report_capacity_released(
    body: generated.CapacityReleased, request: Request
) -> BareMetalCapacityEventResponse:
    """Record a site's report that a reservation's capacity is free again.

    Only the authority of the site the event names may send it, signed as the
    service that site runs: its signer must be one of that site's service-peer
    principals. The site is read from the body, which the proof covers.
    """
    runtime = _runtime(request)
    event = body_as(BareMetalCapacityReleasedEvent, body)
    _site_peer(request, runtime, event.site_id)
    try:
        recorded = await capacity_admin_routes(runtime).capacity_released(
            event.model_dump(mode="python", exclude_none=True)
        )
    except CapacityAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return BareMetalCapacityEventResponse.model_validate(recorded)


async def report_lease_ended(capacity_reservation_id: str, request: Request) -> dict[str, str]:
    runtime = _runtime(request)
    row = await runtime.db.load_bare_metal_fulfillment_lifecycle_by_reservation(
        capacity_reservation_id=capacity_reservation_id,
    )
    if row is None:
        # A reservation outside any of this storefront's deals, as capacity
        # reserved administratively is: the reporting site's own peer has its
        # lease's end acknowledged with nothing recorded, since a 404 would read
        # to the site as a storefront that takes no reports, and park every
        # later report to it.
        try:
            report = SignedLeaseEndedReport.model_validate_json(await request.body())
            event = LeaseEndedEvent.model_validate_json(report.payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if event.capacity_reservation_id != capacity_reservation_id:
            raise HTTPException(status_code=400, detail="report reservation differs from callback path")
        _site_peer(request, runtime, event.site_id)
        return {"status": "no_deal"}
    _site_peer(request, runtime, row["site_id"])
    # The site's own signed report is the evidence; the transport's headers are
    # not kept, as a report read back from the site's lease carries none.
    try:
        await asyncio.to_thread(
            runtime.lifecycle.ingress.site_report,
            row["negotiation_id"], body=await request.body(), headers={},
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    await runtime.lifecycle.end.drive_physical(row["negotiation_id"])
    return {"status": "recorded"}


# -- marketplace identity ------------------------------------------------------
# A site's service peer rotates through the same two-proof routes, signed
# operations, and resources every storefront serves, so the canonical
# administrator client drives them here too. Administrators are configuration,
# never a durable subject, so only service peers are registered here; a
# rotation naming another subject is refused as not registered.


def _changing_identity_authority(
    runtime: BareMetalStorefrontRuntime,
) -> StorefrontIdentityAuthority:
    """The identity authority a rotation or retirement commits through.

    It is the service-peer trust's, so a change to a site's peer reaches the
    principals that site's responses and callbacks are verified against as soon
    as it commits.
    """
    trust = runtime.service_peer_trust
    if trust is None:
        raise HTTPException(status_code=503, detail="service-peer trust is not composed")
    return trust.identity_authority()


async def rotate_identity(
    body: generated.RotationRequest, request: Request
) -> IdentityStatusResponse:
    """Apply a two-proof rotation of a site's service peer."""
    runtime = _runtime(request)
    operator = _admitted(request).request.principal
    try:
        return await asyncio.to_thread(
            identity_lifecycle.rotate_identity,
            _changing_identity_authority(runtime),
            request=body_as(RotationRequest, body),
            operator=operator,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def retire_identity(
    body: generated.IdentityRetirement, request: Request
) -> IdentityStatusResponse:
    """Retire the old principal of an applied rotation, ending its overlap."""
    runtime = _runtime(request)
    operator = _admitted(request).request.principal
    try:
        return await asyncio.to_thread(
            identity_lifecycle.retire_rotated_identity,
            _changing_identity_authority(runtime),
            request=body_as(IdentityRetirementRequest, body),
            operator=operator,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def get_identity_status(request: Request) -> IdentityStatusResponse:
    """One identity subject's bindings, each judged active or not now.

    The query must carry exactly one ``authority`` and one ``subject``; the
    request's signature covers the query, so nothing unsigned selects them.
    """
    runtime = _runtime(request)
    query = request.query_params
    if set(query.keys()) != {"authority", "subject"} or any(
        len(query.getlist(name)) != 1 for name in ("authority", "subject")
    ):
        raise HTTPException(
            status_code=400,
            detail="identity status requires exactly one authority and subject",
        )
    authority, subject = query["authority"], query["subject"]
    try:
        return await asyncio.to_thread(
            identity_lifecycle.inspect_identity,
            StorefrontIdentityAuthority(runtime.db.db_path),
            authority=authority,
            subject=subject,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
