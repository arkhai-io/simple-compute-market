"""Framework-free route services for a quota-backed storefront's routes.

Each service validates and performs one router's routes over the collaborators
its storefront injects and reports a refusal as ``RouteRefusal``, carrying the
status code and detail the storefront serves. A storefront's binding maps each
route to its service and the refusal to a response, and holds nothing else.
Every collaborator is read when a route runs, since most exist only while the
storefront's lifespan runs.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from typing import Any

from core_storefront.models.listing_models import (
    CloseListingResponse,
    ListingListResponse,
    ListingResponse,
    PauseListingResponse,
)
from core_storefront.models.negotiation_models import (
    AdvanceRequest,
    AdvanceResponse,
    ForceAcceptRequest,
    ForceAcceptResponse,
    NegotiateContinueRequest,
    NegotiateContinueResponse,
    NegotiateNewRequest,
    NegotiateNewResponse,
    NegotiationDetailResponse,
    NegotiationListResponse,
)
from core_storefront.models.settle_models import (
    AgreementSettleResponse,
    RefundSettlementResponse,
    SettleRequest,
    SettleStatusResponse,
    SettleWaitResponse,
)
from core_storefront.models.system_models import HealthResponse
from core_storefront.services.negotiation_service import NegotiationServiceError
from market_identity import Identity, Signer
from market_negotiation_runtime import (
    NegotiationRuntime,
    NegotiationUnavailableError,
    OfferUnfulfillableError,
    StorefrontPausedError,
)
from market_settlement_runtime import SettlementAdminRouteService, SettlementLookup
from market_storefront_kit import (
    LifecycleRouteError,
    NegotiationControlRouteService,
    StageEventRouteService,
    StorefrontLoopController,
    TradingPause,
    opening_proposal,
)
from pydantic import ValidationError

from arkhai_api_selling.issuance import SettlementRefusal, accepted_agreement
from arkhai_api_selling.listings import ListingService, SettlementMechanismUnreachable
from arkhai_api_selling.publication import ResumeRefused
from arkhai_api_selling.publish_route import PublishFromQuotaRequest, PublishFromQuotaResponse
from arkhai_api_selling.system import SystemService

logger = logging.getLogger(__name__)

NOT_INITIALIZED = "storefront is not initialized"


class RouteRefusal(Exception):
    """A route refused; ``status_code`` and ``detail`` are the response as served."""

    def __init__(self, status_code: int, detail: Any) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


class SettleOutcome:
    """A settlement route's answer: the stage's payload at the stage's status."""

    __slots__ = ("payload", "status_code")

    def __init__(self, status_code: int, payload: Mapping[str, Any]) -> None:
        self.status_code = status_code
        self.payload = dict(payload)


def _required(value: Any, detail: str = NOT_INITIALIZED) -> Any:
    if value is None:
        raise RouteRefusal(503, detail)
    return value


def _kit_refusal(exc: LifecycleRouteError) -> RouteRefusal:
    return RouteRefusal(exc.status_code, exc.detail)


def checked_settle_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """A stage's settle payload, refused unless it parses as the cross-domain settle response."""
    AgreementSettleResponse.model_validate(payload)
    return dict(payload)


def checked_refund_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """A stage's refund payload, refused unless it parses as the cross-domain refund response."""
    RefundSettlementResponse.model_validate(payload)
    return dict(payload)


class QuotaSettleRequest(SettleRequest):
    """Settlement input for Alkahest or payments by negotiation ID."""

    buyer_evm_address: str | None = None
    chain_name: str | None = None
    settlement_mechanism: str | None = None


_RESUMED = {
    "withheld": "Listing resumed; it is withheld from registries until its settlement terms are derived.",
}


class ListingRoutes:
    """The listing routes: reads, the administrator's pause and resume, the seller's publish and close."""

    def __init__(
        self,
        *,
        repository: Callable[[], Any | None],
        listing_service: Callable[[], ListingService | None],
        publication: Any,
    ) -> None:
        self._repository = repository
        self._listing_service = listing_service
        self._publication = publication

    async def _listing(self, listing_id: str) -> tuple[Any, dict[str, Any]]:
        db = _required(self._repository())
        row = await db.load_listing(listing_id=listing_id)
        if not row:
            raise RouteRefusal(404, f"Listing {listing_id} not found")
        return db, row

    async def list(
        self,
        *,
        limit: int,
        offset: int,
        status: str | None,
        paused: bool | None,
    ) -> ListingListResponse:
        db = _required(self._repository())
        listings = await db.list_listings(
            status=status, paused=paused, limit=limit, offset=offset
        )
        return ListingListResponse(
            listings=listings, count=len(listings), limit=limit, offset=offset
        )

    async def get(self, listing_id: str) -> ListingResponse:
        _db, row = await self._listing(listing_id)
        if "paused" not in row:
            row["paused"] = False
        return ListingResponse(**row)

    async def pause(self, listing_id: str) -> PauseListingResponse:
        db, _row = await self._listing(listing_id)
        await db.set_listing_paused(listing_id=listing_id, paused=True)
        return PauseListingResponse(
            listing_id=listing_id,
            paused=True,
            message="Listing paused. New negotiations will receive 503.",
        )

    async def resume(self, listing_id: str) -> PauseListingResponse:
        """Publish a listing its seller resumes, clearing the pause and the seller's close.

        Every refusal writes nothing. A listing whose source cannot be
        confirmed answers 503, and one whose source does not support it 409,
        as ``QuotaPublication.resume`` decides. A listing the domain's guards
        refuse stays as it is. A listing reconciliation closed is not the
        seller's to re-list: it reopens when its source supports it again. A
        listing bound before routes is never reopened.
        """
        db, row = await self._listing(listing_id)
        closed = row.get("status") == "closed"
        if closed and row.get("closed_by") != "seller":
            raise RouteRefusal(
                409,
                {
                    "error": "listing_closed_by_reconciliation",
                    "closed_by": row.get("closed_by"),
                    "hint": (
                        "Its source does not currently support this listing; it "
                        "reopens when the source does."
                    ),
                },
            )
        if await self._publication.bound_before_routes(db, listing_id):
            raise RouteRefusal(
                409,
                {
                    "error": "listing_bound_before_routes",
                    "hint": "The listing derived from its route succeeds it; resume that one.",
                },
            )
        refusal = self._publication.refusal(row)
        if refusal is not None:
            raise RouteRefusal(409, refusal)
        try:
            result = await self._publication.resume(db, row)
        except ResumeRefused as exc:
            if exc.confirmed:
                raise RouteRefusal(
                    409, {"error": "listing_source_unsupported", "reason": exc.reason}
                ) from exc
            raise RouteRefusal(
                503,
                {
                    "error": "listing_source_unavailable",
                    "hint": "The listing is unchanged; resume it again with a new request.",
                },
            ) from exc
        registry_status = result.get("status", "unknown")
        return PauseListingResponse(
            listing_id=listing_id,
            paused=False,
            registry_status=registry_status,
            message=_RESUMED.get(
                registry_status, f"Listing resumed and {registry_status} to registry."
            ),
        )

    async def publish_from_quota(self, body: PublishFromQuotaRequest) -> PublishFromQuotaResponse:
        service = _required(self._listing_service())
        try:
            result = await service.publish_from_quota(
                resource_id=body.resource_id,
                accepted_escrows=body.accepted_escrows,
                settlement_clauses=body.settlement_clauses,
                paused=body.paused,
                **body.listing_request(),
            )
        except SettlementMechanismUnreachable as exc:
            # Retryable: the resource, its pool, and the configuration were found
            # sound, and a mechanism the request uses has not been reached yet.
            raise RouteRefusal(503, str(exc)) from exc
        except ValueError as exc:
            raise RouteRefusal(400, str(exc)) from exc
        except Exception as exc:
            logger.error("[LISTINGS] publish unexpected: %s", exc, exc_info=True)
            raise RouteRefusal(500, str(exc)) from exc
        return PublishFromQuotaResponse(**result)

    async def close(self, listing_id: str) -> CloseListingResponse:
        service = _required(self._listing_service())
        try:
            result = await service.close_listing(listing_id)
        except ValueError as exc:
            raise RouteRefusal(400, str(exc)) from exc
        except Exception as exc:
            logger.error("[LISTINGS] close unexpected: %s", exc, exc_info=True)
            raise RouteRefusal(500, str(exc)) from exc
        return CloseListingResponse(**result)


def _require_buyer(principal: Identity, buyer: Identity) -> None:
    """A negotiation is the buyer's it names: another signer is refused."""
    if principal != buyer:
        raise RouteRefusal(403, "Request principal is not the negotiation's buyer")


def _require_settlement_buyer(principal: Identity, buyer: Identity) -> None:
    """A settlement is its buyer's to settle and read: another signer is refused."""
    if principal != buyer:
        raise RouteRefusal(403, "Request principal is not the settlement's buyer")


class NegotiateRoutes:
    """The buyer's negotiation routes over the composed negotiation runtime."""

    def __init__(
        self,
        *,
        repository: Callable[[], Any | None],
        runtime: Callable[[], NegotiationRuntime | None],
        signer: Callable[[], Signer | None],
        storefront_url: Callable[[], str],
    ) -> None:
        self._repository = repository
        self._runtime = runtime
        self._signer = signer
        self._storefront_url = storefront_url

    def _seller_principal(self) -> Identity:
        return _required(self._signer()).identity

    def _composed(self) -> tuple[Any, NegotiationRuntime]:
        return _required(self._repository()), _required(
            self._runtime(), "storefront negotiation is unavailable"
        )

    async def new(self, body: NegotiateNewRequest, principal: Identity) -> NegotiateNewResponse:
        """Open a negotiation for ``principal``, the admitted signer, who must be its buyer."""
        _require_buyer(principal, body.buyer_principal)
        seller_principal = self._seller_principal()
        db, runtime = self._composed()
        try:
            result = await runtime.start(
                repository=db,
                listing_id=body.listing_id,
                buyer_principal=body.buyer_principal,
                seller_principal=seller_principal,
                actor_principal=principal,
                terms=body.provision_terms,
                proposal=opening_proposal(body.proposal, body.settlement_selection),
                seller_agent_url=self._storefront_url() or "",
                buyer_agent_url=body.buyer_agent_url,
            )
        except StorefrontPausedError as exc:
            raise RouteRefusal(
                503,
                {
                    "error": "paused",
                    "reason": exc.reason,
                    "hint": "Storefront or listing is paused.",
                },
            ) from exc
        except OfferUnfulfillableError as exc:
            raise RouteRefusal(
                409,
                {
                    "error": "offer_unfulfillable",
                    "reason": exc.reason,
                    "listing_id": exc.listing_id,
                    "hint": (
                        "Seller refused: listing is closed, the quota cannot "
                        "cover the requested quantity, or the key claim was "
                        "rejected. See `reason`."
                    ),
                },
            ) from exc
        except NegotiationUnavailableError as exc:
            # The listing's source could not be confirmed; nothing is known to be
            # wrong, so a retry may succeed.
            raise RouteRefusal(503, _source_unavailable(exc)) from exc
        except ValidationError as exc:
            raise RouteRefusal(
                400, {"error": "incompatible_provision_terms", "reason": str(exc)}
            ) from exc
        except ValueError as exc:
            raise RouteRefusal(404, str(exc)) from exc
        except Exception as exc:
            logger.error("[NEGOTIATE/new] %s", exc, exc_info=True)
            raise RouteRefusal(500, str(exc)) from exc

        # The response is validated under its own handler, not the one above:
        # that one maps a `ValidationError` to a 400 about the buyer's terms,
        # and a wire-shape defect on this side must not blame the caller.
        try:
            return NegotiateNewResponse(**result)
        except Exception as exc:
            logger.error(
                "[NEGOTIATE/new] response does not satisfy NegotiateNewResponse: %s",
                exc,
                exc_info=True,
            )
            raise RouteRefusal(500, str(exc)) from exc

    async def continue_negotiation(
        self, neg_id: str, body: NegotiateContinueRequest, principal: Identity
    ) -> NegotiateContinueResponse:
        _require_buyer(principal, body.buyer_principal)
        seller_principal = self._seller_principal()
        db, runtime = self._composed()
        if (
            body.action == "counter"
            and body.proposal is None
            and body.settlement_selection is None
        ):
            raise RouteRefusal(400, "'proposal' required for counter")

        proposal_payload = opening_proposal(body.proposal, body.settlement_selection)
        candidate_selection = (
            proposal_payload.get("settlement_selection")
            if isinstance(proposal_payload, Mapping)
            else None
        )
        if body.action == "accept" and candidate_selection is not None:
            thread = await db.load_negotiation_thread_row(negotiation_id=neg_id)
            carrier = (
                thread.get("buyer_escrow_proposal")
                if isinstance(thread, Mapping)
                and isinstance(thread.get("buyer_escrow_proposal"), Mapping)
                else {}
            )
            pinned_selection = carrier.get("settlement_selection")
            if (
                not isinstance(candidate_selection, Mapping)
                or not isinstance(pinned_selection, Mapping)
                or dict(candidate_selection) != dict(pinned_selection)
            ):
                raise RouteRefusal(
                    409, "opening settlement selection cannot change during negotiation"
                )

        try:
            result = await runtime.continue_negotiation(
                repository=db,
                negotiation_id=neg_id,
                buyer_action=body.action,
                buyer_proposal=proposal_payload,
                buyer_reason=body.reason,
                buyer_principal=body.buyer_principal,
                actor_principal=principal,
                actor_role="buyer",
                seller_principal=seller_principal,
            )
        except OfferUnfulfillableError as exc:
            # A buyer's accept on a listing its source does not support, or
            # whose capacity is taken.
            raise RouteRefusal(
                409,
                {
                    "error": "offer_unfulfillable",
                    "reason": exc.reason,
                    "listing_id": exc.listing_id,
                },
            ) from exc
        except NegotiationUnavailableError as exc:
            raise RouteRefusal(503, _source_unavailable(exc)) from exc
        except ValueError as exc:
            raise RouteRefusal(404, str(exc)) from exc
        except Exception as exc:
            logger.error("[NEGOTIATE/%s] %s", neg_id, exc, exc_info=True)
            raise RouteRefusal(500, str(exc)) from exc
        return NegotiateContinueResponse(**result)


def _source_unavailable(exc: NegotiationUnavailableError) -> dict[str, Any]:
    return {
        "error": "listing_source_unavailable",
        "reason": exc.reason,
        "listing_id": exc.listing_id,
        "hint": "The seller could not confirm the listing; retry later.",
    }


class NegotiationRoutes:
    """The administrator's negotiation reads, advance, and force-accept."""

    def __init__(
        self,
        *,
        repository: Callable[[], Any | None],
        negotiation_service: Callable[[], Any | None],
        runtime: Callable[[], NegotiationRuntime | None],
        signer: Callable[[], Signer | None],
    ) -> None:
        self._repository = repository
        self._negotiation_service = negotiation_service
        self._runtime = runtime
        self._signer = signer

    def _service(self) -> Any:
        return _required(self._negotiation_service())

    async def list(
        self,
        listing_id: str,
        *,
        terminal_state: str | None,
        buyer_scheme: str | None = None,
        buyer_identifier: str | None = None,
        limit: int,
        offset: int,
    ) -> NegotiationListResponse:
        if (buyer_scheme is None) != (buyer_identifier is None):
            raise RouteRefusal(
                422, "buyer_scheme and buyer_identifier must be supplied together"
            )
        try:
            buyer_principal = (
                Identity(scheme=buyer_scheme, identifier=buyer_identifier)
                if buyer_scheme is not None and buyer_identifier is not None
                else None
            )
        except (TypeError, ValueError) as exc:
            raise RouteRefusal(422, "invalid buyer principal") from exc
        try:
            threads = await self._service().list_for_order(
                listing_id=listing_id,
                terminal_state=terminal_state or None,
                buyer_principal=buyer_principal,
                limit=limit,
                offset=offset,
            )
        except NegotiationServiceError as exc:
            raise RouteRefusal(exc.status_code, str(exc)) from exc
        return NegotiationListResponse(
            listing_id=listing_id,
            negotiations=threads,
            count=len(threads),
            limit=limit,
            offset=offset,
        )

    async def get(self, listing_id: str, neg_id: str) -> NegotiationDetailResponse:
        try:
            detail = await self._service().get_detail(listing_id=listing_id, neg_id=neg_id)
        except NegotiationServiceError as exc:
            raise RouteRefusal(exc.status_code, str(exc)) from exc
        return NegotiationDetailResponse(**detail)

    async def advance(
        self,
        listing_id: str,
        neg_id: str,
        body: AdvanceRequest,
        *,
        actor_principal: Identity,
    ) -> AdvanceResponse:
        try:
            result = await self._service().advance(
                listing_id=listing_id,
                neg_id=neg_id,
                action=body.action,
                proposal=body.proposal,
                reason=body.reason,
                actor_principal=actor_principal,
            )
        except NegotiationServiceError as exc:
            raise RouteRefusal(exc.status_code, str(exc)) from exc
        except Exception as exc:
            logger.error("[NEGOTIATIONS] advance: %s", exc, exc_info=True)
            raise RouteRefusal(500, str(exc)) from exc
        return AdvanceResponse(**result)

    async def force_accept(
        self,
        listing_id: str,
        neg_id: str,
        body: ForceAcceptRequest,
        *,
        actor_principal: Identity,
    ) -> ForceAcceptResponse:
        runtime = _required(self._runtime(), "storefront negotiation is unavailable")
        controls = NegotiationControlRouteService(
            runtime=runtime,
            repository=_required(self._repository()),
            seller_principal=lambda: _required(self._signer()).identity,
        )
        try:
            return await controls.force_accept(
                listing_id, neg_id, body, actor_principal=actor_principal
            )
        except LifecycleRouteError as exc:
            raise _kit_refusal(exc) from exc


class SettleRoutes:
    """The buyer's settle and status, the administrator's wait, and the seller's refund.

    Each route resolves the seller stage the accepted Agreement selects and
    answers with that stage's response; mechanism behaviour is the stage's.
    """

    def __init__(
        self,
        *,
        repository: Callable[[], Any | None],
        composition: Callable[[], Any | None],
        coordinator: Callable[[], Any | None],
        signer: Callable[[], Signer | None],
    ) -> None:
        self._repository = repository
        self._composition = composition
        self._coordinator = coordinator
        self._signer = signer
        # Settle and status for one negotiation are serialized here, so a
        # status poll never re-drives a delivery a settle call is driving.
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, negotiation_id: str) -> asyncio.Lock:
        return self._locks.setdefault(negotiation_id, asyncio.Lock())

    @staticmethod
    def _accepted_stage(composition: Any, thread: Any) -> tuple[Any, Any]:
        try:
            agreement, _raw = accepted_agreement(thread or {})
        except (KeyError, TypeError, ValueError) as exc:
            raise RouteRefusal(409, "accepted Agreement is unavailable or invalid") from exc
        stage = composition.stages.get(agreement.settlement.settlement_schema)
        if stage is None:
            raise RouteRefusal(400, "unsupported accepted settlement mechanism")
        return agreement, stage

    async def _context(
        self, negotiation_id: str, reference: str, body: Any
    ) -> tuple[Any, dict[str, Any]]:
        composition = self._composition()
        signer = self._signer()
        if composition is None or signer is None:
            raise RouteRefusal(503, "settlement composition is not initialized")
        db = _required(self._repository())
        thread = await db.load_negotiation_thread_row(negotiation_id=negotiation_id)
        agreement, stage = self._accepted_stage(composition, thread)
        if (
            Identity.model_validate(agreement.buyer) != body.buyer_principal
            or Identity.model_validate(agreement.seller) != signer.identity
        ):
            raise RouteRefusal(403, "settlement parties differ from accepted Agreement")
        if (
            body.settlement_mechanism is not None
            and body.settlement_mechanism != agreement.settlement.settlement_schema
        ):
            raise RouteRefusal(400, "settlement mechanism conflicts with accepted Agreement")
        return stage, {
            "db": db,
            "composition": composition,
            "coordinator": self._coordinator(),
            "reference": reference,
            "body": body,
            "signer": signer,
            "thread": thread,
        }

    async def settle(
        self, escrow_uid: str, body: QuotaSettleRequest, principal: Identity
    ) -> SettleOutcome:
        """Settle for ``principal``, the admitted signer, who must be the deal's buyer."""
        _require_settlement_buyer(principal, body.buyer_principal)
        stage, context = await self._context(body.negotiation_id, escrow_uid, body)
        try:
            async with self._lock(body.negotiation_id):
                result = await stage.settle(**context)
        except SettlementRefusal as exc:
            raise RouteRefusal(exc.status_code, exc.detail) from exc
        except ValueError as exc:
            raise RouteRefusal(400, str(exc)) from exc
        except Exception as exc:
            logger.exception("Settlement is unavailable for %s", body.negotiation_id)
            raise RouteRefusal(502, "settlement authority is unavailable") from exc
        return SettleOutcome(result.status_code, result.payload)

    async def status(self, escrow_uid: str, principal: Identity) -> SettleStatusResponse:
        """The deal's settlement status, for ``principal`` only when it is the thread's buyer.

        The buyer is known only from the thread the reference resolves. A
        payment settlement is keyed by negotiation ID and may have no issuance
        progress yet; other references resolve through their progress row.
        """
        db = _required(self._repository())
        row = await db.load_issuance_progress(reference=escrow_uid)
        negotiation_id = str(row["negotiation_id"]) if row is not None else escrow_uid
        thread = await db.load_negotiation_thread_row(negotiation_id=negotiation_id)
        if thread is None:
            raise RouteRefusal(404, "settlement progress is unavailable")
        buyer = Identity.model_validate(thread["buyer_principal"])
        _require_settlement_buyer(principal, buyer)
        body = QuotaSettleRequest(negotiation_id=negotiation_id, buyer_principal=buyer)
        stage, context = await self._context(negotiation_id, escrow_uid, body)
        try:
            async with self._lock(negotiation_id):
                result = await stage.status(**context)
        except SettlementRefusal as exc:
            raise RouteRefusal(exc.status_code, exc.detail) from exc
        if result is None:
            raise RouteRefusal(404, "settlement progress is unavailable")
        return SettleStatusResponse(**result.payload)

    async def wait(
        self, escrow_uid: str, *, timeout: float, stated_timeout: str | None
    ) -> SettleWaitResponse:
        """Long-poll until the settlement reaches a terminal state.

        ``stated_timeout`` is the timeout as the request sent it. It is stated,
        never defaulted, and the signature covers the query, so the wait the
        administrator authorized cannot be lengthened.
        """
        if stated_timeout is None:
            raise RouteRefusal(400, "admin settlement wait requires explicit timeout")
        db = _required(self._repository())

        async def by_reference(settlement_ref: str):
            return await db.load_settlement_evidence_by_ref(settlement_ref=settlement_ref)

        async def by_negotiation(negotiation_id: str):
            return await db.load_settlement_evidence(negotiation_id=negotiation_id)

        async def delivery_status(evidence):
            # Delivery is credit issuance; a settlement whose issuance has not
            # begun reports its evidence's own status. Pending, verified and
            # refund statuses keep the wait polling; failed evidence ends it,
            # since that settlement will never be delivered.
            progress = await db.load_issuance_progress(reference=evidence.negotiation_id)
            return progress if progress is not None else {"status": evidence.status}

        waited = await SettlementAdminRouteService(
            settlements=SettlementLookup(by_reference=by_reference, by_negotiation=by_negotiation),
            delivery_status=delivery_status,
        ).wait(escrow_uid, timeout=timeout)
        return SettleWaitResponse(
            ready=waited["ready"],
            status=waited["status"],
            elapsed_ms=waited["elapsed_ms"],
            last_error=waited.get("last_error"),
        )

    async def refund(self, negotiation_id: str) -> SettleOutcome:
        composition = self._composition()
        db = self._repository()
        if composition is None or db is None:
            raise RouteRefusal(503, "settlement composition is not initialized")
        thread = await db.load_negotiation_thread_row(negotiation_id=negotiation_id)
        if not thread or thread.get("terminal_state") != "success":
            raise RouteRefusal(404, "accepted negotiation not found")
        _agreement, stage = self._accepted_stage(composition, thread)
        # Deliberately not serialized behind an in-flight settle: refund intent and
        # delivery start are ordered by their durable transitions, and a refund must
        # be able to land while issuance is under way.
        try:
            result = await stage.refund(db=db, composition=composition, negotiation_id=negotiation_id)
        except SettlementRefusal as exc:
            raise RouteRefusal(exc.status_code, exc.detail) from exc
        return SettleOutcome(result.status_code, result.payload)


class SystemRoutes:
    """Health, the administrator's status read, and the stage-event log."""

    def __init__(
        self,
        *,
        repository: Callable[[], Any | None],
        system_service: Callable[[], SystemService | None],
        trading_pause: TradingPause,
        loops: Callable[[], StorefrontLoopController | None],
    ) -> None:
        self._repository = repository
        self._system_service = system_service
        self._trading_pause = trading_pause
        self._loops = loops

    async def health(self) -> HealthResponse:
        return HealthResponse(**(await _required(self._system_service()).get_health()))

    async def status(self) -> HealthResponse:
        """The administrator's read: every check, the storefront's principal, the trading pause, and every loop."""
        service = _required(self._system_service())
        return HealthResponse(
            **await service.status(paused=self._trading_pause.paused, loops=self._loops())
        )

    async def events(
        self,
        *,
        since_id: int,
        limit: int,
        stream: str | None,
        stage: str | None,
        listing_id: str | None,
        negotiation_id: str | None,
    ) -> Any:
        """One page of stage events, chosen from the signed query alone.

        A stream request is refused, since a signed answer is held whole before
        it is sent.
        """
        try:
            StageEventRouteService.check_stream(stream)
        except LifecycleRouteError as exc:
            raise _kit_refusal(exc) from exc
        return await StageEventRouteService(_required(self._repository())).page(
            since_id=since_id,
            limit=limit,
            stage=stage,
            listing_id=listing_id,
            negotiation_id=negotiation_id,
        )


__all__ = [
    "ListingRoutes",
    "NOT_INITIALIZED",
    "NegotiateRoutes",
    "NegotiationRoutes",
    "QuotaSettleRequest",
    "RouteRefusal",
    "SettleOutcome",
    "SettleRoutes",
    "SystemRoutes",
    "checked_refund_payload",
    "checked_settle_payload",
]
