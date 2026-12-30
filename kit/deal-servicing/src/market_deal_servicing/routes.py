"""Mountable signed lifecycle routes with immutable role and Agreement bindings.

The routes admit their requests through the storefront's admission core, in its
dependency form: the core verifies each version 3 request, reserves it, and signs
every answer, so a route sees only a request the core admitted. Every route
re-runs an exact retry (``LIFECYCLE_ROUTES``): a submit and a peer message are
keyed by their ``operation_key``, and the rest are reads. The administrator routes
admit the core's trusted administrators; the buyer routes admit any verified
principal under the buyer role, and each refuses one that is not its Agreement's
buyer after admission.

Evidence is kept as records: a write's request record and exact body when it is
admitted, and the signed answer's record and exact body through
:func:`lifecycle_outcome_capture`, which the storefront registers on its core.
"""

import asyncio
import base64
import hashlib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeAlias

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from market_authenticated_requests import Admitted, AdmissionCore, RouteAdmission, SignedOutcome, path_resource
from market_deal_lifecycle.acknowledgements import verify_end_acknowledgement
from market_deal_lifecycle_contracts.models import (
    CommitMessage, EndDeliveryMessage, EvidenceItem, HintMessage, LifecycleCommand, ListDealsRequest,
    SignedEndDeliveryReceipt, SubmitResponse, WireModel,
)
from market_deal_lifecycle_contracts.routes import LIFECYCLE_ROUTES, has_target, lifecycle_route
from market_identity import Identity, canonical_json
from market_identity.records import principal_identity

from .end import EndService
from .evidence import EvidenceSession, in_transaction, transaction
from .ingress import DeliveryIngress
from .journal import EndSession
from .seller import SellerServicing

Peer: TypeAlias = CommitMessage | HintMessage
PeerHandler = Callable[[Peer], Awaitable[SubmitResponse]]

#: The operations the lifecycle routes serve, whose signed answers
#: :func:`lifecycle_outcome_capture` keeps.
LIFECYCLE_OPERATIONS: frozenset[str] = frozenset(str(route["operation"]) for route in LIFECYCLE_ROUTES)


@dataclass(frozen=True)
class LifecycleRouteBinding:
    """Project the accepted Agreement even before a commitment is registered."""

    buyer: Identity
    seller: Identity
    settlement: bool


@dataclass(frozen=True)
class LifecycleRouteServices:
    seller: SellerServicing
    binding: Callable[[str], LifecycleRouteBinding]
    peer: PeerHandler
    ingress: DeliveryIngress | None = None
    end: EndService | None = None


def lifecycle_handlers(services: Callable[[], LifecycleRouteServices]) -> dict[str, Callable[..., Any]]:
    """The handler of each lifecycle operation, by its ``operationId``, for a storefront
    whose routes its specification states.

    ``services`` is called per request, so a storefront may resolve it from its own
    lifespan, and its callbacks are those :func:`create_lifecycle_router` describes. Every
    request that reaches a handler was admitted by the storefront's admission core.
    """

    async def lifecycle_list(request: Request) -> Response:
        """One page of the storefront's deals, chosen from the signed query."""
        return await _answer(services, request, request.state.authenticated_request)

    async def lifecycle_submit(request: Request, negotiation_id: str) -> Response:
        """Submit an administrator's command to the deal's lifecycle."""
        return await _answer(services, request, request.state.authenticated_request, negotiation_id)

    async def lifecycle_seller_read(request: Request, negotiation_id: str) -> Response:
        """One deal as its seller reads it."""
        return await _answer(services, request, request.state.authenticated_request, negotiation_id)

    async def lifecycle_peer(request: Request, negotiation_id: str) -> Response:
        """Take the buyer's commit, hint or end of delivery."""
        return await _answer(services, request, request.state.authenticated_request, negotiation_id)

    async def lifecycle_buyer_read(request: Request, negotiation_id: str) -> Response:
        """One deal as its buyer reads it."""
        return await _answer(services, request, request.state.authenticated_request, negotiation_id)

    return {
        handler.__name__: handler
        for handler in (
            lifecycle_list, lifecycle_submit, lifecycle_seller_read, lifecycle_peer, lifecycle_buyer_read,
        )
    }


def create_lifecycle_router(
    services: Callable[[], LifecycleRouteServices], *, core: AdmissionCore,
) -> APIRouter:
    """Resolve lifespan-owned services, never a domain or global container.

    ``core`` is the admission core of the storefront mounting the routes, whose
    trust holds its administrators under the ``admin`` role and admits every
    verified principal under ``buyer``. The injected commit handler shares the
    domain's settlement implementation; it verifies the authority before effects.
    Hint handlers read the authority. Neither callback receives buyer authority
    commands. Mutating handlers must recover unknown results under the peer
    message's stable operation key.
    """
    router = APIRouter()

    def admission(operation: str) -> Any:
        route = lifecycle_route(operation)
        return Depends(RouteAdmission(
            core, operation=operation, roles=route["roles"], exact_retry=route["exact_retry"],
            resource=path_resource(route["path_resource"]) if has_target(operation) else None,
        ))

    @router.get("/api/v1/admin/lifecycle")
    async def list_deals(request: Request, admitted: Admitted = admission("lifecycle_list")):
        return await _answer(services, request, admitted)

    @router.post("/api/v1/admin/lifecycle/{negotiation_id}")
    async def submit(request: Request, negotiation_id: str, admitted: Admitted = admission("lifecycle_submit")):
        return await _answer(services, request, admitted, negotiation_id)

    @router.get("/api/v1/admin/lifecycle/{negotiation_id}")
    async def seller_read(
        request: Request, negotiation_id: str, admitted: Admitted = admission("lifecycle_seller_read"),
    ):
        return await _answer(services, request, admitted, negotiation_id)

    @router.post("/api/v1/negotiations/{negotiation_id}/lifecycle")
    async def peer(request: Request, negotiation_id: str, admitted: Admitted = admission("lifecycle_peer")):
        return await _answer(services, request, admitted, negotiation_id)

    @router.get("/api/v1/negotiations/{negotiation_id}/lifecycle")
    async def buyer_read(
        request: Request, negotiation_id: str, admitted: Admitted = admission("lifecycle_buyer_read"),
    ):
        return await _answer(services, request, admitted, negotiation_id)

    return router


async def _answer(
    services: Callable[[], LifecycleRouteServices], request: Request, admitted: Admitted, negotiation_id: str = "",
) -> Response:
    """The answer to one admitted lifecycle request, told apart by its signed operation."""

    operation = admitted.binding.operation
    svc = await asyncio.to_thread(services)
    role = admitted.request.role
    raw = admitted.body
    body: Any = None
    status = 200
    try:
        if raw:
            body = json.loads(raw)
        elif request.method == "POST":
            raise ValueError("a lifecycle write requires a JSON body")
        if request.method == "POST" and not isinstance(body, dict):
            raise ValueError("a lifecycle write requires a JSON object")
        if request.method == "GET" and raw:
            raise ValueError("a lifecycle read has no body")
        binding = await asyncio.to_thread(svc.binding, negotiation_id) if negotiation_id else None
        if role == "buyer" and binding is not None and admitted.request.principal != binding.buyer:
            raise RouteRefusal(403, "the request is not signed by the Agreement's buyer")
        if negotiation_id and raw:
            record = admitted.record
            await in_transaction(svc.seller.path, lambda conn: EvidenceSession(conn).put(
                negotiation_id, EvidenceItem(
                    evidence_id="lifecycle-request:" + hashlib.sha256(canonical_json(record)).hexdigest(),
                    kind="lifecycle_peer" if role == "buyer" else "lifecycle_submit",
                    classification="buyer_observation" if role == "buyer" else "seller_assertion",
                    recorded_at=svc.seller.clock(), body=base64.b64encode(raw),
                    context={"request": record.model_dump(mode="json")},
                ),
            ))
        result: WireModel
        if operation == "lifecycle_list":
            # The page selector is the query, which the request's signature covers.
            query = dict(request.query_params)
            if len(query) != len(request.query_params.multi_items()):
                raise ValueError("duplicate lifecycle page selector")
            page = ListDealsRequest.model_validate({
                **query, **({"limit": int(query["limit"])} if "limit" in query else {}),
            })
            result = await svc.seller.list(page)
        elif operation == "lifecycle_submit":
            value = dict(body)
            reason = value.pop("reason", None)
            command = LifecycleCommand.model_validate(value)
            if command.negotiation_id != negotiation_id:
                raise ValueError("command names another negotiation")
            result = SubmitResponse(outcome=await svc.seller.submit(
                command, actor=admitted.request.principal, reason=reason,
            ))
        elif operation == "lifecycle_buyer_read":
            result = await asyncio.to_thread(svc.seller.delivery_read, negotiation_id)
        elif operation == "lifecycle_seller_read":
            result = await svc.seller.read(negotiation_id)
        elif body.get("kind") == "end_delivery":
            message_end = EndDeliveryMessage.model_validate(body)
            if message_end.negotiation_id != negotiation_id:
                raise ValueError("peer message names another negotiation")
            if binding is None or not binding.settlement:
                raise RouteRefusal(409, "end_delivery requires a settlement-stage Agreement")
            if svc.ingress is None or svc.end is None:
                raise RouteRefusal(503, "delivery servicing is unavailable")
            if svc.ingress.path.resolve() != svc.seller.path.resolve() or svc.end.path.resolve() != svc.seller.path.resolve():
                raise RuntimeError("lifecycle delivery services must share persistence")
            acknowledgement = await asyncio.to_thread(svc.ingress.end_delivery, admitted.record, body=raw)
            try:
                await svc.end.drive_physical(negotiation_id)
            except Exception:
                # Receipt is durable even if physical I/O fails. The pending
                # effect keeps its key for the controller to retry.
                logging.getLogger(__name__).exception("Delivery end awaits physical recovery")
            delivery = await in_transaction(svc.seller.path, lambda conn: EndSession(conn).view(negotiation_id))
            result = acknowledgement.model_copy(update={
                "delivery": delivery, "selected_end": delivery.recorded_end,
            })
        else:
            message: Peer = (CommitMessage.model_validate(body) if body.get("kind") == "commit"
                             else HintMessage.model_validate(body))
            if message.negotiation_id != negotiation_id:
                raise ValueError("peer message names another negotiation")
            def retain_peer(conn):
                if not EndSession(conn).check_and_record(
                    negotiation_id, "lifecycle-peer:" + message.kind + ":" + message.operation_key,
                    hashlib.sha256(canonical_json(message)).hexdigest(),
                ):
                    raise RouteRefusal(409, "peer operation key changes content")
            await in_transaction(svc.seller.path, retain_peer)
            result = await svc.peer(message)
        payload = result.model_dump(mode="json")
    except RouteRefusal as exc:
        status, payload = exc.status, {"detail": str(exc)}
    except KeyError:
        status, payload = 404, {"detail": "accepted negotiation not found"}
    except (ValueError, TypeError) as exc:
        status, payload = 422, {"detail": str(exc)}
    return Response(canonical_json(payload), status_code=status, media_type="application/json")


def lifecycle_outcome_capture(
    services: Callable[[], LifecycleRouteServices],
) -> Callable[[SignedOutcome], None]:
    """Keep the storefront's signed answer to a lifecycle request about one deal.

    For the storefront's admission core to call with each signed answer to a
    verified lifecycle request (:data:`LIFECYCLE_OPERATIONS`). The answer is kept
    as a ``lifecycle_response`` item, its record and exact body, when it names a
    deal this storefront serves and its request came from a party of that deal:
    a buyer request signed by anyone else is refused, and kept by no one. A
    successful end-delivery answer is first checked as the receipt the buyer
    keeps, so a storefront whose signing identity is not the Agreement's seller
    never hands out an acknowledgement that does not verify.
    """

    def capture(outcome: SignedOutcome) -> None:
        request = outcome.request
        negotiation_id = request.resource
        if request.operation not in LIFECYCLE_OPERATIONS or negotiation_id is None:
            return
        svc = services()
        try:
            binding = svc.binding(negotiation_id)
        except KeyError:
            return
        if request.role == "buyer" and principal_identity(request.principal) != binding.buyer:
            return
        if outcome.response.status == 200 and _ends_delivery(outcome.request_body):
            verify_end_acknowledgement(SignedEndDeliveryReceipt(
                request=request, request_body=base64.b64encode(outcome.request_body),
                response=outcome.response, response_body=base64.b64encode(outcome.response_body),
            ), negotiation_id=negotiation_id, buyer=binding.buyer, seller=binding.seller)
        response = outcome.response
        with transaction(svc.seller.path) as conn:
            EvidenceSession(conn).put(negotiation_id, EvidenceItem(
                evidence_id="lifecycle-response:" + hashlib.sha256(canonical_json(response)).hexdigest(),
                kind="lifecycle_response", classification="seller_assertion",
                recorded_at=response.timestamp, body=base64.b64encode(outcome.response_body),
                context={"response": response.model_dump(mode="json")},
            ))

    return capture


def _ends_delivery(body: bytes) -> bool:
    try:
        value = json.loads(body) if body else None
    except ValueError:
        return False
    return isinstance(value, dict) and value.get("kind") == "end_delivery"


class RouteRefusal(ValueError):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status
