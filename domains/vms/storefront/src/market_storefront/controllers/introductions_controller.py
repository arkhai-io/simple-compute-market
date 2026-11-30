"""Introduction routes: the contact-exchange kit's service, bound here.

The buyer of an accepted introduction deal starts the reveal, and either party
may read it or end it. Each request is admitted through the storefront's
admission core under the kit's declaration of its operation: all three re-run
on an exact retry and record no body, so no counterparty's contact is kept for
replay and a retry after a redaction answers the deleted outcome. The kit names
the principals each request may come from -- for a start the buyer alone -- and
the binding refuses any other admitted principal with 403.

The path's obligation reference and each body are bound by the mechanism's
route contract, so a request malformed by itself is refused as 422 before
the route service looks anything up, whatever client sent it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, HTTPException
from market_authenticated_requests import Admitted
from market_contact_exchange import (
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_START_OPERATION,
    IntroductionEnd,
    IntroductionStart,
    ObligationRef,
)
from market_contact_exchange_storefront import (
    INTRODUCTION_ROUTES,
    AuthorizedIntroductionRequest,
    IntroductionRouteError,
)
from market_identity import Identity

import market_storefront.container as _container
from market_storefront.admission import admission, body_resource, path_resource

router = APIRouter(prefix="/api/v1", tags=["introductions"])

_START = INTRODUCTION_ROUTES[INTRODUCTION_START_OPERATION]
_READ = INTRODUCTION_ROUTES[INTRODUCTION_READ_OPERATION]
_END = INTRODUCTION_ROUTES[INTRODUCTION_END_OPERATION]


async def authorize_introduction_request(
    admitted: Admitted,
    operation: str,
    resource: str,
    allowed_principals: tuple[Identity, ...],
    body: Mapping[str, Any] | None,
) -> AuthorizedIntroductionRequest:
    """Admit only a principal the kit names for this introduction request."""

    if admitted.request.principal not in allowed_principals:
        raise IntroductionRouteError(403, "caller is not an introduction party")
    return AuthorizedIntroductionRequest(principal=admitted.request.principal)


def _service() -> Any:
    composition = _container.resolved_contact_exchange
    service = (
        composition.reveal_service(authorize_introduction_request)
        if composition is not None
        else None
    )
    if service is None:
        raise HTTPException(status_code=404, detail="contact exchange is disabled")
    return service


@router.post("/introductions", summary="Start one accepted introduction")
async def start_introduction(
    body: IntroductionStart,
    admitted: Admitted = admission(
        _START.operation,
        roles=_START.roles,
        exact_retry=_START.exact_retry,
        resource=body_resource(_START.resource_field),
    ),
) -> Mapping[str, Any]:
    try:
        return await _service().start(admitted, body)
    except IntroductionRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/introductions/{obligation_ref}", summary="Re-read one revealed introduction"
)
async def read_introduction(
    obligation_ref: ObligationRef,
    admitted: Admitted = admission(
        _READ.operation,
        roles=_READ.roles,
        exact_retry=_READ.exact_retry,
        resource=path_resource(_READ.resource_field),
    ),
) -> Mapping[str, Any]:
    try:
        return await _service().read(admitted, obligation_ref)
    except IntroductionRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/introductions/{obligation_ref}/end",
    summary="End one introduction's contact access for both parties",
)
async def end_introduction(
    obligation_ref: ObligationRef,
    body: IntroductionEnd,
    admitted: Admitted = admission(
        _END.operation,
        roles=_END.roles,
        exact_retry=_END.exact_retry,
        resource=path_resource(_END.resource_field),
    ),
) -> Mapping[str, Any]:
    try:
        return await _service().end(admitted, obligation_ref, body)
    except IntroductionRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
