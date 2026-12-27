"""Schema-opaque HTTP routes owned by the bare-metal composition."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any
from urllib.parse import parse_qsl

import injected_time
from arkhai_bare_metal import CanonicalPrincipal
from compute_provisioning_contracts.lease_ends import (
    LEASE_ENDED_CALLBACK,
    LeaseEndedEvent,
    SignedLeaseEndedReport,
)
from arkhai_bare_metal.evidence_routes import (
    EVIDENCE_OPERATION,
    EVIDENCE_PATH,
    EVIDENCE_READER_ROLES,
    BareMetalEvidenceContractError,
    BareMetalEvidenceRouteError,
    BareMetalEvidenceRouteService,
    BareMetalSignedLeaseReadyEvidence,
    evidence_resource,
)
from core_storefront.admission import (
    ADMIN_ROLE,
    ADMIN_TIME_OPERATION,
    BUYER_ROLE,
    SELLER_ROLE,
    SERVICE_ROLE,
)
from core_storefront.auth import AuthError
from core_storefront.identity_authority import (
    IdentityAuthorityError,
    StorefrontIdentityAuthority,
)
from core_storefront.identity_lifecycle import (
    identity_subject_resource,
    inspect_identity,
    retire_rotated_identity,
    rotate_identity,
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
from core_storefront.models.settle_models import RefundSettlementResponse
from core_storefront.models.system_models import (
    STAGE_EVENT_PAGE_CAP,
    AdminPauseResponse,
    IdentityRetirementRequest,
    IdentityStatusResponse,
)
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import (
    AdmissionCore,
    Admitted,
    BoundRequest,
    ContractAdmission,
    ResourceUnbound,
    RouteAdmission,
    RouteBinding,
    body_resource,
    path_resource,
)
from market_capacity_publication import (
    PublicationApprovalRouteError,
    PublicationApprovalRouteService,
    SQLitePublicationApprovalStore,
)
from market_capacity_publication.approval_contract import (
    PUBLICATION_APPROVALS_PATH,
    ApprovalListResponse,
    ApproveRequest,
    ApproveResponse,
    PublicationApprovalContractError,
    publication_approval_contract,
)
from market_contact_exchange import (
    DELETE_INTRODUCTION_PAYLOADS_OPERATION,
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_PAYLOADS_ROUTE,
    INTRODUCTION_ROUTE,
    INTRODUCTION_START_OPERATION,
    INTRODUCTION_START_ROUTE,
    IntroductionEnd,
    IntroductionStart,
    ObligationRef,
)
from market_contact_exchange_storefront import (
    INTRODUCTION_ROUTES,
    AuthorizedIntroductionRequest,
    IntroductionRouteError,
)
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM
from market_identity import EMPTY_BODY, CapturedEnvelope, ExactRetry, Identity, RotationRequest, TrustedIdentitySet
from market_negotiation_runtime import (
    NegotiationStateError,
    NegotiationUnavailableError,
    OfferUnfulfillableError,
    StorefrontPausedError,
)
from market_pool_overrides import (
    POOL_OVERRIDE_ROUTES,
    POOL_OVERRIDES_PATH,
    PoolOverrideContractError,
    PoolOverrideDeleteResponse,
    PoolOverrideListResponse,
    PoolOverrideResponse,
    PoolOverrideRouteError,
    PoolOverrideRouteService,
    PoolOverrideWriteResponse,
    pool_override_contract,
)
from market_storefront_kit import (
    DealControlRouteError,
    LifecycleRouteError,
    NegotiationControlRouteService,
    StageEventRouteService,
    StorefrontLifecycleRouteService,
    StorefrontTimeRouteService,
    TimeRouteError,
    TradingPauseRouteService,
    get_storefront_container,
    opening_proposal,
    refuse_introduction_fulfillment,
    refuse_introduction_settle,
    time_refusal_body,
)
from storefront_client.settlement_routes import REFUND, SETTLE, SETTLE_STATUS

from market_capacity_publication import CapacityAdminRouteError
from market_settlement_runtime import MAX_WAIT_SECONDS, SettlementAdminRouteError
from .deal_controls import capacity_admin_routes, settlement_admin_routes
from .fulfillment_service import BareMetalFulfillmentError
from .listing_controls import (
    ListingControlError,
    close_listing_as_seller,
    pause_listing,
    resume_listing,
)
from .models import (
    BareMetalAccessDeliveryResponse,
    BareMetalCapacityEventResponse,
    BareMetalCapacityReleasedEvent,
    BareMetalEvaluateSettleRequest,
    BareMetalEvaluateSettleResponse,
    BareMetalInterruptDealRequest,
    BareMetalInterruptDealResponse,
    BareMetalReserveCapacityRequest,
    BareMetalSettleWaitResponse,
    BareMetalVerifyEscrowRequest,
    BareMetalVerifyEscrowResponse,
    BareMetalFulfillmentResponse,
    BareMetalFulfillmentResultResponse,
    BareMetalHealthResponse,
    BareMetalSystemStatusResponse,
    BareMetalSettleRequest,
    BareMetalSettleResponse,
    BareMetalSettleStatusResponse,
)
from .admission import administrator_subject
from .negotiation_runtime import BareMetalNegotiationRefusal, exact_selection
from .publication import BareMetalPublicationError
from .publication_composition import derive_publication_approvals
from .runtime import BareMetalStorefrontRuntime
from .lifecycle_records import acceptance_envelope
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


async def _authorize_introduction_request(
    request: Request,
    operation: str,
    resource: str,
    allowed_principals: tuple[Identity, ...],
    body: Mapping[str, Any] | None,
) -> AuthorizedIntroductionRequest:
    """The introduction party the core admitted, refused unless the route service
    names it for this introduction."""
    admitted = _admitted(request)
    if (admitted.binding.operation, admitted.binding.resource) != (operation, resource):
        raise IntroductionRouteError(400, "request binds another introduction")
    if admitted.request.principal not in allowed_principals:
        raise IntroductionRouteError(403, "caller is not an introduction party")
    return AuthorizedIntroductionRequest(principal=admitted.request.principal)


def _introduction_service(request: Request) -> Any:
    service = _runtime(request).contact_exchange.reveal_service(
        _authorize_introduction_request
    )
    if service is None:
        raise HTTPException(status_code=404, detail="contact exchange is disabled")
    return service


async def start_introduction(
    body: IntroductionStart,
    request: Request,
) -> Mapping[str, Any]:
    try:
        return await _introduction_service(request).start(request, body)
    except IntroductionRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def read_introduction(
    obligation_ref: ObligationRef,
    request: Request,
) -> Mapping[str, Any]:
    try:
        return await _introduction_service(request).read(request, obligation_ref)
    except IntroductionRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def end_introduction(
    obligation_ref: ObligationRef,
    body: IntroductionEnd,
    request: Request,
) -> Mapping[str, Any]:
    """End one introduction's contact access for both parties, as either party."""
    try:
        return await _introduction_service(request).end(request, obligation_ref, body)
    except IntroductionRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def delete_introduction_payloads(
    obligation_ref: ObligationRef,
    request: Request,
) -> Mapping[str, Any]:
    """Delete one introduction's contact payloads now, whatever the window says.

    The same deletion operation the retention sweep runs. The deal and its
    obligation record remain; repeating the request converges.
    """
    runtime = _runtime(request)
    deleted = await runtime.delete_introduction(obligation_ref)
    if deleted is None:
        raise HTTPException(status_code=404, detail="contact exchange is disabled")
    return deleted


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
            await close_listing_as_seller(runtime, listing_id)
        )
    except ListingControlError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def pause_listing_route(listing_id: str, request: Request) -> PauseListingResponse:
    """Pause a listing, an administrator's operation: it stays published, and new
    negotiations on it are refused until it is resumed."""
    runtime = _runtime(request)
    try:
        return PauseListingResponse.model_validate(await pause_listing(runtime, listing_id))
    except ListingControlError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def resume_listing_route(listing_id: str, request: Request) -> PauseListingResponse:
    """Clear a listing's pause and re-list it; an administrator's operation.

    A listing its seller closed is reopened; one reconciliation closed is
    refused with a conflict naming why, since its source does not support it.
    """
    runtime = _runtime(request)
    try:
        return PauseListingResponse.model_validate(await resume_listing(runtime, listing_id))
    except ListingControlError as exc:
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
    body: NegotiateNewRequest,
    request: Request,
) -> NegotiateNewResponse:
    runtime = _runtime(request)
    identity = _buyer(request, body.buyer_principal)
    try:
        selection = exact_selection(body.proposal, body.settlement_selection)
        result = await runtime.negotiation_runtime.start(
            repository=runtime.db,
            listing_id=body.listing_id,
            buyer_principal=identity,
            seller_principal=runtime.seller_principal,
            actor_principal=identity,
            proposal=opening_proposal(body.proposal, selection),
            terms=body.provision_terms,
            seller_agent_url=runtime.storefront_url,
            buyer_agent_url=body.buyer_agent_url,
        )
    except _NEGOTIATION_REFUSALS as exc:
        raise _negotiation_error(exc) from exc
    return NegotiateNewResponse(**result)


async def negotiate_continue(
    negotiation_id: str,
    body: NegotiateContinueRequest,
    request: Request,
) -> NegotiateContinueResponse:
    runtime = _runtime(request)
    identity = _buyer(request, body.buyer_principal)
    thread = await runtime.db.load_negotiation_thread_row(
        negotiation_id=negotiation_id,
    )
    if thread is None:
        raise HTTPException(status_code=404, detail="negotiation not found")
    if Identity.model_validate(thread.get("buyer_principal")) != identity:
        raise HTTPException(status_code=403, detail="negotiation buyer mismatch")
    if body.action == "counter" and body.proposal is None and body.settlement_selection is None:
        raise HTTPException(
            status_code=400,
            detail="'proposal' or 'settlement_selection' required for counter",
        )
    try:
        result = await runtime.negotiation_runtime.continue_negotiation(
            repository=runtime.db,
            negotiation_id=negotiation_id,
            buyer_action=body.action,
            buyer_proposal=opening_proposal(body.proposal, body.settlement_selection),
            buyer_reason=body.reason,
            buyer_principal=body.buyer_principal,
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


async def evaluate_negotiate(
    listing_id: str,
    body: EvaluateNegotiateRequest,
    request: Request,
) -> EvaluateNegotiateResponse:
    """Preview the opening ``negotiate/new`` would receive, writing nothing."""
    runtime = _runtime(request)
    return await _negotiation_controls(runtime).evaluate_negotiate(listing_id, body)


async def force_accept_negotiation(
    listing_id: str,
    negotiation_id: str,
    body: ForceAcceptRequest,
    request: Request,
) -> ForceAcceptResponse:
    """Accept a negotiation at an administrator's amount, as a negotiated acceptance would."""
    runtime = _runtime(request)
    actor = _admitted(request).request.principal
    try:
        return await _negotiation_controls(runtime).force_accept(
            listing_id, negotiation_id, body, actor_principal=actor
        )
    except DealControlRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except BareMetalNegotiationRefusal as exc:
        # Acceptance builds the domain's artifacts, so it can refuse for a
        # reason the domain owns; it answers as negotiate/{id} would.
        raise _negotiation_error(exc) from exc


async def read_events(
    request: Request,
    since_id: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=STAGE_EVENT_PAGE_CAP)] = 100,
    stage: Annotated[str | None, Query()] = None,
    listing_id: Annotated[str | None, Query()] = None,
    negotiation_id: Annotated[str | None, Query()] = None,
    stream: Annotated[str | None, Query()] = None,
) -> Any:
    """A page of this storefront's stage-event log, chosen by the signed query alone.

    A signed answer is held whole before it is signed, so a stream request is
    refused, after admission and before the log is read.
    """
    runtime = _runtime(request)
    try:
        StageEventRouteService.check_stream(stream)
    except DealControlRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    events = StageEventRouteService(runtime.db)
    return await events.page(
        since_id=since_id,
        limit=limit,
        stage=stage,
        listing_id=listing_id,
        negotiation_id=negotiation_id,
    )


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


async def settle(
    escrow_uid: str,
    body: BareMetalSettleRequest,
    request: Request,
) -> BareMetalSettleResponse | JSONResponse:
    runtime = _runtime(request)
    identity = _buyer(request, body.buyer_principal)
    try:
        service = runtime.settlement_service()
        _refuse_settle(
            await service.owned_accepted_stage(
                negotiation_id=body.negotiation_id, buyer_principal=identity
            )
        )
        result = await service.verify(
            escrow_uid=escrow_uid,
            request=body,
            buyer_principal=identity,
        )
    except SettlementRequestError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if isinstance(result, PaymentSettleResult):
        return JSONResponse(content=result.payload, status_code=result.status_code)
    return result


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


async def settle_status(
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


async def fulfillment_status(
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


async def fulfillment_access(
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


async def fulfillment_result(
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


async def lease_ready_evidence(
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


async def health(request: Request) -> BareMetalHealthResponse:
    return BareMetalHealthResponse.model_validate(await _runtime(request).health())


async def system_status(request: Request) -> BareMetalSystemStatusResponse:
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
    return BareMetalSystemStatusResponse.model_validate(status)


# -- deal controls ------------------------------------------------------------
# The kit's route services own these contracts; ``deal_controls`` supplies what
# is bare metal's own. Each route authenticates the signed contract the
# canonical storefront client sends.


async def admin_verify_settlement(
    escrow_uid: str, body: BareMetalVerifyEscrowRequest, request: Request
) -> BareMetalVerifyEscrowResponse:
    """Read the escrow from chain against an accepted deal's plan, writing nothing."""
    runtime = _runtime(request)
    try:
        result = await settlement_admin_routes(runtime).verify(
            escrow_uid, body.model_dump(mode="python")
        )
    except SettlementAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return BareMetalVerifyEscrowResponse.model_validate(result)


async def admin_evaluate_settlement(
    escrow_uid: str, body: BareMetalEvaluateSettleRequest, request: Request
) -> BareMetalEvaluateSettleResponse:
    """Preview the fulfillment settlement would start, writing nothing."""
    runtime = _runtime(request)
    try:
        result = await settlement_admin_routes(runtime).evaluate(
            escrow_uid, body.model_dump(mode="python")
        )
    except SettlementAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return BareMetalEvaluateSettleResponse.model_validate(result)


async def admin_settle_wait(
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


async def admin_reserve_capacity(
    body: BareMetalReserveCapacityRequest, request: Request
) -> dict[str, Any]:
    """Reserve a listing's machine administratively, without negotiating."""
    runtime = _runtime(request)
    # The hold is this administrator request's own placement, so a repeat of
    # the request is answered with the hold it made.
    placement_key = f"admin:{_admitted(request).record.request_id}"
    try:
        return await capacity_admin_routes(runtime).reserve(
            body.model_dump(mode="python"), placement_key=placement_key
        )
    except CapacityAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def admin_interrupt_deal(
    negotiation_id: str, body: BareMetalInterruptDealRequest, request: Request
) -> BareMetalInterruptDealResponse:
    """Interrupt a committed payments deal as its administrator classifies it.

    Preemption sends the seller's notice under the accepted payee entitlement;
    failure ends delivery and files ``delivery_end``. The seller half's
    classification decides both, and refuses before any effect.
    """
    runtime = _runtime(request)
    actor = _admitted(request).request.principal
    try:
        agreement, _ = await asyncio.to_thread(runtime.lifecycle.agreement, negotiation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown accepted deal {negotiation_id!r}") from exc
    if agreement.settlement is None or agreement.settlement.settlement_schema != ARKHAI_PAYMENTS_MECHANISM:
        raise HTTPException(status_code=409, detail="only a payments deal has an administrator interruption")
    if body.interrupted_at_utc is not None:
        raise HTTPException(status_code=400, detail="an interruption takes effect at receipt and accepts no time")
    try:
        result = await runtime.lifecycle.seller.interrupt(
            negotiation_id, actor=actor, reason=body.reason or "",
            operation_key=body.operation_key, interruption_kind=body.interruption_kind,
            dry_run=body.dry_run, physical=runtime.lifecycle.end.drive_physical,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return BareMetalInterruptDealResponse(
        escrow_uid=negotiation_id,
        listing_id=agreement.listing_id,
        status="dry_run" if body.dry_run else result.outcome.status,
        interrupted_at_utc=injected_time.now_datetime().isoformat().replace("+00:00", "Z"),
        settlement_action=result.settlement_action,
        lifecycle_outcome=result.outcome.model_dump(mode="json"),
        delivery=result.delivery.model_dump(mode="json"),
    )


async def capacity_released(
    body: BareMetalCapacityReleasedEvent, request: Request
) -> BareMetalCapacityEventResponse:
    """Record a site's report that a reservation's capacity is free again.

    Only the authority of the site the event names may send it, signed as the
    service that site runs: its signer must be one of that site's service-peer
    principals. The site is read from the body, which the proof covers.
    """
    runtime = _runtime(request)
    _site_peer(request, runtime, body.site_id)
    try:
        recorded = await capacity_admin_routes(runtime).capacity_released(
            body.model_dump(mode="python", exclude_none=True)
        )
    except CapacityAdminRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return BareMetalCapacityEventResponse.model_validate(recorded)


async def lease_ended(capacity_reservation_id: str, request: Request) -> dict[str, str]:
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


async def rotate_marketplace_identity(
    body: RotationRequest, request: Request
) -> IdentityStatusResponse:
    """Apply a two-proof rotation of a site's service peer."""
    runtime = _runtime(request)
    operator = _admitted(request).request.principal
    try:
        return await asyncio.to_thread(
            rotate_identity,
            _changing_identity_authority(runtime),
            request=body,
            operator=operator,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def retire_marketplace_identity(
    body: IdentityRetirementRequest, request: Request
) -> IdentityStatusResponse:
    """Retire the old principal of an applied rotation, ending its overlap."""
    runtime = _runtime(request)
    operator = _admitted(request).request.principal
    try:
        return await asyncio.to_thread(
            retire_rotated_identity,
            _changing_identity_authority(runtime),
            request=body,
            operator=operator,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def marketplace_identity_status(request: Request) -> IdentityStatusResponse:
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
            inspect_identity,
            StorefrontIdentityAuthority(runtime.db.db_path),
            authority=authority,
            subject=subject,
            now=injected_time.now(),
        )
    except IdentityAuthorityError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# -- storefront pool overrides ----------------------------------------------
# Site and pool identifiers are operator-chosen strings with no character
# restriction, so they travel in the body or query, never the path. One method and
# path serve a single read and the list, so each request is admitted as the
# operation the kit's contract binds it to, the one its client signs.


def _pool_override_binding(bound: BoundRequest) -> RouteBinding:
    body: Any = EMPTY_BODY
    if bound.method == "PUT":
        try:
            body = json.loads(bound.body) if bound.body else EMPTY_BODY
        except ValueError as exc:
            raise ResourceUnbound("pool override body must be JSON") from exc
    try:
        contract = pool_override_contract(
            bound.method, parse_qsl(bound.query.removeprefix("?"), keep_blank_values=True), body
        )
    except PoolOverrideContractError as exc:
        raise ResourceUnbound(str(exc)) from exc
    route = contract.route
    return RouteBinding(
        operation=contract.operation,
        resource=contract.resource,
        roles=frozenset(route.roles),
        exact_retry=route.exact_retry,
    )


async def _pool_override_request(request: Request) -> tuple[Any, PoolOverrideRouteService]:
    runtime = _runtime(request)
    admitted = _admitted(request)
    body = json.loads(admitted.body) if request.method == "PUT" and admitted.body else EMPTY_BODY
    return body, PoolOverrideRouteService(runtime.pool_override_service())


async def put_pool_override(request: Request) -> PoolOverrideWriteResponse:
    body, routes = await _pool_override_request(request)
    try:
        return await routes.replace(body)
    except PoolOverrideRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def get_pool_overrides(
    request: Request,
) -> PoolOverrideResponse | PoolOverrideListResponse:
    _, routes = await _pool_override_request(request)
    query = request.query_params
    try:
        return await routes.read(
            site_id=query.get("site_id"),
            pool_id=query.get("pool_id"),
            offering_mode=query.get("offering_mode"),
        )
    except PoolOverrideRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def delete_pool_override(request: Request) -> PoolOverrideDeleteResponse:
    _, routes = await _pool_override_request(request)
    query = request.query_params
    try:
        return await routes.delete(
            site_id=query.get("site_id"),
            pool_id=query.get("pool_id"),
            offering_mode=query.get("offering_mode"),
        )
    except PoolOverrideRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


# -- publication approvals ----------------------------------------------------
# One path told apart by method, each admitted under the kit contract's
# declaration, as the kit's client binds its requests.


def _publication_approval_binding(bound: BoundRequest) -> RouteBinding:
    try:
        body = json.loads(bound.body) if bound.body else None
        contract = publication_approval_contract(bound.method, bound.query, body)
    except (ValueError, PublicationApprovalContractError) as exc:
        raise ResourceUnbound(str(exc)) from exc
    route = contract.route
    return RouteBinding(
        operation=contract.operation,
        resource=contract.resource,
        roles=frozenset(route.roles),
        exact_retry=route.exact_retry,
    )


def _publication_approvals(
    runtime: BareMetalStorefrontRuntime,
) -> PublicationApprovalRouteService:
    return PublicationApprovalRouteService(
        SQLitePublicationApprovalStore(runtime.db.db_path),
        mode=runtime.publication_approval_mode,
        derive=lambda: derive_publication_approvals(runtime),
        wake=runtime.publication_wake,
    )


async def approve_publication(body: ApproveRequest, request: Request) -> ApproveResponse:
    """Record an approval of one derivation key at its candidate's current terms
    digest, derived now, in the withdrawal epoch the request names, and wake the
    publication loop.

    Refused with 404 for a key nothing derives or holds once every site
    derived; 503 (retryable) for a candidate held or underivable, a listing with
    no candidate, an epoch that is not the key's current one, or an unmatched
    key while a site's derivation failed; 422 for a malformed digest or a body
    naming no epoch; and 409 for a digest that is not current, naming the
    current digest.
    """
    runtime = _runtime(request)
    principal = _admitted(request).request.principal
    try:
        return await _publication_approvals(runtime).approve(
            body, approved_by=administrator_subject(runtime, principal)
        )
    except (PublicationApprovalRouteError, BareMetalPublicationError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def list_publication_approvals(request: Request) -> ApprovalListResponse:
    """Each site's approvals and the candidates awaiting one or held."""
    runtime = _runtime(request)
    try:
        return await _publication_approvals(runtime).list()
    except (PublicationApprovalRouteError, BareMetalPublicationError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


async def pause(request: Request) -> AdminPauseResponse:
    runtime = _runtime(request)
    return TradingPauseRouteService(runtime.trading_pause).pause()


async def set_time(request: Request) -> JSONResponse:
    """Set the storefront's injected time to the instant the body carries.

    Admitted without the request timestamp's freshness, as the time-setting
    operation is under injected time; the response is signed at the instant set.
    """
    try:
        answer = StorefrontTimeRouteService().set_time(await request.body())
    except TimeRouteError as error:
        return JSONResponse(
            status_code=error.status_code, content=time_refusal_body(error)
        )
    return JSONResponse(content=answer)


async def resume(request: Request) -> AdminPauseResponse:
    runtime = _runtime(request)
    return TradingPauseRouteService(runtime.trading_pause).resume()


# Lifecycle controls: one pause holding the timer loops, and one step per loop.
# The signed operations and resources are the canonical storefront client's,
# so one administrator client drives every storefront.


def _lifecycle_routes(runtime: BareMetalStorefrontRuntime) -> StorefrontLifecycleRouteService:
    return StorefrontLifecycleRouteService(runtime.loops)


def _lifecycle_http_error(exc: LifecycleRouteError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


async def pause_lifecycle_loops(request: Request) -> dict[str, Any]:
    """Hold every timer loop at its next cycle boundary; trading is unaffected."""
    runtime = _runtime(request)
    return await _lifecycle_routes(runtime).pause()


async def resume_lifecycle_loops(request: Request) -> dict[str, Any]:
    """Return every timer loop to work."""
    runtime = _runtime(request)
    return await _lifecycle_routes(runtime).resume()


async def run_lifecycle_cycle(loop: str, request: Request) -> dict[str, Any]:
    """Run one cycle of a lifecycle loop and return what it reports.

    It is the cycle the loop's timer runs, whether or not the loops are held,
    and runs after any cycle of that loop already in progress, never alongside
    it. The publication cycle is the one its timer composes; the
    ``bare-metal-storefront publish`` command runs it through this route.
    """
    runtime = _runtime(request)
    try:
        return dict(await _lifecycle_routes(runtime).run_cycle(loop))
    except LifecycleRouteError as exc:
        raise _lifecycle_http_error(exc) from exc


async def dry_run_lifecycle_cycle(loop: str, request: Request) -> dict[str, Any]:
    """Report one cycle of a lifecycle loop without applying it, where it offers a preview."""
    runtime = _runtime(request)
    try:
        return dict(await _lifecycle_routes(runtime).dry_run(loop))
    except LifecycleRouteError as exc:
        raise _lifecycle_http_error(exc) from exc


# -- the route table -----------------------------------------------------------
# Every route this storefront serves, in the order it matches them, with the
# declaration the admission core admits its requests under: the signed
# operation, the roles it admits, how an exact retry is resolved, and, for an
# operation acting on one object, how that object's identifier is derived. A
# route with no operation is served without authentication.


def _identity_resource(*prefix: str) -> Callable[[dict[str, str], bytes], str]:
    """The identity subject a rotation or retirement body names."""

    def resource(path_params: dict[str, str], body: bytes) -> str:
        try:
            value: Any = json.loads(body)
            for key in prefix:
                value = value[key]
            return identity_subject_resource(value["authority"], value["subject"])
        except (ValueError, KeyError, TypeError, IdentityAuthorityError) as exc:
            raise ResourceUnbound("request body names no identity subject") from exc

    return resource


@dataclass(frozen=True)
class StorefrontRoute:
    """One route: where it is served, its endpoint, and how it is admitted.

    ``operation`` is ``None`` for a route served without authentication, and
    ``contract`` binds a route serving several operations from each request.
    """

    method: str
    path: str
    endpoint: Callable[..., Any]
    operation: str | None = None
    roles: frozenset[str] = frozenset()
    exact_retry: ExactRetry | None = None
    resource: Callable[[dict[str, str], bytes], str] | None = None
    contract: Callable[[BoundRequest], RouteBinding] | None = None
    response_model: Any = None
    mounted_with_time: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


_ADMIN = frozenset({ADMIN_ROLE})
_BUYER = frozenset({BUYER_ROLE})
_SELLER = frozenset({SELLER_ROLE})
_SERVICE = frozenset({SERVICE_ROLE})
_RECORDED = ExactRetry.RECORDED
_RERUN = ExactRetry.RERUN
_START = INTRODUCTION_ROUTES[INTRODUCTION_START_OPERATION]
_READ = next(route for route in INTRODUCTION_ROUTES.values() if route.path == INTRODUCTION_ROUTE)
_END = INTRODUCTION_ROUTES[INTRODUCTION_END_OPERATION]
_DELETE_PAYLOADS = INTRODUCTION_ROUTES[DELETE_INTRODUCTION_PAYLOADS_OPERATION]

STOREFRONT_ROUTES: tuple[StorefrontRoute, ...] = (
    StorefrontRoute(
        "POST", INTRODUCTION_START_ROUTE, start_introduction, _START.operation, _START.roles,
        _START.exact_retry, body_resource(_START.resource_field),
    ),
    StorefrontRoute(
        "GET", INTRODUCTION_ROUTE, read_introduction, _READ.operation, _READ.roles,
        _READ.exact_retry, path_resource(_READ.resource_field),
    ),
    StorefrontRoute(
        "POST", INTRODUCTION_END_ROUTE, end_introduction, _END.operation, _END.roles,
        _END.exact_retry, path_resource(_END.resource_field),
    ),
    StorefrontRoute(
        "DELETE", INTRODUCTION_PAYLOADS_ROUTE, delete_introduction_payloads,
        _DELETE_PAYLOADS.operation, _DELETE_PAYLOADS.roles, _DELETE_PAYLOADS.exact_retry,
        path_resource(_DELETE_PAYLOADS.resource_field),
    ),
    StorefrontRoute("GET", "/api/v1/listings", list_listings, response_model=ListingListResponse),
    StorefrontRoute("GET", "/api/v1/listings/{listing_id}", get_listing, response_model=ListingResponse),
    StorefrontRoute(
        "POST", "/api/v1/listings/{listing_id}/close", close_listing, "close_listing", _SELLER,
        _RECORDED, path_resource("listing_id"), response_model=CloseListingResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/listings/{listing_id}/pause", pause_listing_route, "admin_pause_listing",
        _ADMIN, _RECORDED, path_resource("listing_id"), response_model=PauseListingResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/listings/{listing_id}/resume", resume_listing_route, "admin_resume_listing",
        _ADMIN, _RECORDED, path_resource("listing_id"), response_model=PauseListingResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/negotiate/new", negotiate_new, "negotiate_new", _BUYER, _RECORDED,
        body_resource("listing_id"), response_model=NegotiateNewResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/negotiate/{negotiation_id}", negotiate_continue, "negotiate_continue",
        _BUYER, _RECORDED, path_resource("negotiation_id"), response_model=NegotiateContinueResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/listings/{listing_id}/evaluate-negotiate", evaluate_negotiate,
        "admin_evaluate_negotiation", _ADMIN, _RERUN, path_resource("listing_id"),
        response_model=EvaluateNegotiateResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/listings/{listing_id}/negotiations/{negotiation_id}/force-accept",
        force_accept_negotiation, "admin_force_accept_negotiation", _ADMIN, _RECORDED,
        lambda path, body: f"{path['listing_id']}/{path['negotiation_id']}",
        response_model=ForceAcceptResponse,
    ),
    StorefrontRoute("GET", "/api/v1/system/events", read_events, "admin_system_events", _ADMIN, _RERUN),
    StorefrontRoute(
        "GET", "/api/v1/listings/{listing_id}/negotiations", list_negotiations,
        "admin_list_negotiations", _ADMIN, _RERUN, path_resource("listing_id"),
        response_model=NegotiationListResponse,
    ),
    StorefrontRoute(
        "GET", "/api/v1/listings/{listing_id}/negotiations/{negotiation_id}", get_negotiation,
        "admin_get_negotiation", _ADMIN, _RERUN,
        lambda path, body: f"{path['listing_id']}/negotiations/{path['negotiation_id']}",
        response_model=NegotiationDetailResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/settle/{escrow_uid}", settle, SETTLE.operation, _BUYER, _RERUN,
        path_resource("escrow_uid"), extra={"response_model": None},
    ),
    StorefrontRoute(
        "POST", "/api/v1/settlements/{negotiation_id}/refund", refund_settlement, REFUND.operation,
        _SELLER, _RERUN, path_resource("negotiation_id"), response_model=RefundSettlementResponse,
    ),
    StorefrontRoute(
        "GET", "/api/v1/settle/{escrow_uid}/status", settle_status, SETTLE_STATUS.operation, _BUYER,
        _RERUN, path_resource("escrow_uid"), response_model=BareMetalSettleStatusResponse,
    ),
    StorefrontRoute(
        "GET", "/api/v1/fulfillments/{negotiation_id}/status", fulfillment_status,
        "bare_metal_fulfillment_status", _BUYER, _RERUN, path_resource("negotiation_id"),
        response_model=BareMetalFulfillmentResponse,
    ),
    StorefrontRoute(
        "GET", "/api/v1/fulfillments/{negotiation_id}/access", fulfillment_access,
        "bare_metal_fulfillment_access", _BUYER, _RERUN, path_resource("negotiation_id"),
        response_model=BareMetalAccessDeliveryResponse,
    ),
    StorefrontRoute(
        "GET", "/api/v1/fulfillments/{negotiation_id}/result", fulfillment_result,
        "bare_metal_fulfillment_result", _BUYER, _RERUN, path_resource("negotiation_id"),
        response_model=BareMetalFulfillmentResultResponse,
    ),
    StorefrontRoute(
        "GET", EVIDENCE_PATH, lease_ready_evidence, EVIDENCE_OPERATION,
        frozenset(EVIDENCE_READER_ROLES), _RERUN, path_resource("evidence_digest"),
        response_model=BareMetalSignedLeaseReadyEvidence,
    ),
    StorefrontRoute("GET", "/health", health, response_model=BareMetalHealthResponse),
    StorefrontRoute("GET", "/api/v1/system/health", health, response_model=BareMetalHealthResponse),
    StorefrontRoute(
        "GET", "/api/v1/system/status", system_status, "admin_system_status",
        frozenset({ADMIN_ROLE, SERVICE_ROLE}), _RERUN, response_model=BareMetalSystemStatusResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/settle/{escrow_uid}/verify", admin_verify_settlement,
        "admin_verify_settlement", _ADMIN, _RERUN, path_resource("escrow_uid"),
        response_model=BareMetalVerifyEscrowResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/settle/{escrow_uid}/evaluate", admin_evaluate_settlement,
        "admin_evaluate_settlement", _ADMIN, _RERUN, path_resource("escrow_uid"),
        response_model=BareMetalEvaluateSettleResponse,
    ),
    StorefrontRoute(
        "GET", "/api/v1/admin/settle/{escrow_uid}/wait", admin_settle_wait, "admin_settle_wait",
        _ADMIN, _RERUN, path_resource("escrow_uid"), response_model=BareMetalSettleWaitResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/portfolio/reservations", admin_reserve_capacity,
        "admin_reserve_capacity", _ADMIN, _RECORDED,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/deals/{negotiation_id}/interrupt", admin_interrupt_deal,
        "admin_interrupt_deal", _ADMIN, _RERUN, path_resource("negotiation_id"),
        response_model=BareMetalInterruptDealResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/fulfillment/events/capacity-released", capacity_released,
        "fulfillment_capacity_released", _SERVICE, _RERUN, body_resource("capacity_reservation_id"),
        response_model=BareMetalCapacityEventResponse,
    ),
    StorefrontRoute(
        LEASE_ENDED_CALLBACK["method"], LEASE_ENDED_CALLBACK["path"], lease_ended,
        LEASE_ENDED_CALLBACK["operation"], frozenset(LEASE_ENDED_CALLBACK["roles"]), _RERUN,
        path_resource("capacity_reservation_id"),
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/identity/rotations", rotate_marketplace_identity,
        "admin_rotate_identity", _ADMIN, _RERUN, _identity_resource("intent"),
        response_model=IdentityStatusResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/identity/retirements", retire_marketplace_identity,
        "admin_retire_identity", _ADMIN, _RERUN, _identity_resource(),
        response_model=IdentityStatusResponse,
    ),
    StorefrontRoute(
        "GET", "/api/v1/admin/identity/status", marketplace_identity_status,
        "admin_identity_status", _ADMIN, _RERUN, response_model=IdentityStatusResponse,
    ),
    StorefrontRoute(
        "POST", PUBLICATION_APPROVALS_PATH, approve_publication,
        contract=_publication_approval_binding, response_model=ApproveResponse,
    ),
    StorefrontRoute(
        "GET", PUBLICATION_APPROVALS_PATH, list_publication_approvals,
        contract=_publication_approval_binding, response_model=ApprovalListResponse,
    ),
    StorefrontRoute(
        "PUT", POOL_OVERRIDES_PATH, put_pool_override, contract=_pool_override_binding,
        response_model=PoolOverrideWriteResponse,
    ),
    StorefrontRoute(
        "GET", POOL_OVERRIDES_PATH, get_pool_overrides, contract=_pool_override_binding,
        response_model=PoolOverrideResponse | PoolOverrideListResponse,
    ),
    StorefrontRoute(
        "DELETE", POOL_OVERRIDES_PATH, delete_pool_override, contract=_pool_override_binding,
        response_model=PoolOverrideDeleteResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/pause", pause, "admin_pause", _ADMIN, _RECORDED,
        response_model=AdminPauseResponse,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/time", set_time, ADMIN_TIME_OPERATION, _ADMIN, _RERUN,
        mounted_with_time=True,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/resume", resume, "admin_resume", _ADMIN, _RECORDED,
        response_model=AdminPauseResponse,
    ),
    # The loop pause and resume precede the lifecycle routes' submit, whose
    # ``/api/v1/admin/lifecycle/{negotiation_id}`` matches these paths too.
    StorefrontRoute(
        "POST", "/api/v1/admin/lifecycle/pause", pause_lifecycle_loops,
        "admin_pause_lifecycle_loops", _ADMIN, _RECORDED,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/lifecycle/resume", resume_lifecycle_loops,
        "admin_resume_lifecycle_loops", _ADMIN, _RECORDED,
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/lifecycle/{loop}/run-cycle", run_lifecycle_cycle,
        "admin_run_lifecycle_cycle", _ADMIN, _RECORDED, path_resource("loop"),
    ),
    StorefrontRoute(
        "POST", "/api/v1/admin/lifecycle/{loop}/dry-run", dry_run_lifecycle_cycle,
        "admin_dry_run_lifecycle_cycle", _ADMIN, _RERUN, path_resource("loop"),
    ),
)

#: The paths served without authentication beyond ``/health`` and the OpenAPI
#: pages: the second health path and the public listing reads.
UNAUTHENTICATED_PATHS: tuple[str, ...] = tuple(
    route.path
    for route in STOREFRONT_ROUTES
    if route.operation is None and route.contract is None and route.path != "/health"
)


def storefront_operations() -> frozenset[str]:
    """Every operation the route table declares, the pool overrides' included."""

    return frozenset(
        route.operation for route in STOREFRONT_ROUTES if route.operation is not None
    ) | frozenset(POOL_OVERRIDE_ROUTES)


def build_storefront_routers(core: AdmissionCore, *, time_route: bool) -> tuple[APIRouter, ...]:
    """The storefront's routers, every declared route admitting through ``core``.

    The time-setting route is mounted only when ``time_route`` is set, while the
    process's time source is injected.
    """

    router = APIRouter()
    for route in STOREFRONT_ROUTES:
        if route.mounted_with_time and not time_route:
            continue
        dependencies = []
        if route.contract is not None:
            dependencies.append(
                Depends(ContractAdmission(core, bind=route.contract, label=f"{route.method} {route.path}"))
            )
        elif route.operation is not None:
            assert route.exact_retry is not None
            dependencies.append(
                Depends(
                    RouteAdmission(
                        core,
                        operation=route.operation,
                        roles=route.roles,
                        exact_retry=route.exact_retry,
                        resource=route.resource,
                    )
                )
            )
        options = dict(route.extra)
        if route.response_model is not None:
            options["response_model"] = route.response_model
        router.add_api_route(
            route.path, route.endpoint, methods=[route.method], dependencies=dependencies, **options
        )
    return (router,)
