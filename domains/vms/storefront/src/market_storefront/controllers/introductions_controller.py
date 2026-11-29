"""Introduction reveal routes: the contact-exchange kit's service, bound here.

The buyer of an accepted introduction deal starts the reveal, and either party
may read it. Each request is admitted through the storefront's admission core
under the kit's declaration of its operation: both re-run on an exact retry and
record no body, since each answer carries the counterparty's contact. The kit
names the principals each request may come from -- for a start the buyer alone
-- and the binding refuses any other admitted principal with 403.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fastapi import APIRouter, HTTPException
from market_authenticated_requests import Admitted
from market_contact_exchange import (
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTES,
    INTRODUCTION_START_OPERATION,
    AuthorizedIntroductionRequest,
    IntroductionRouteError,
    IntroductionStart,
)
from market_identity import Identity

import market_storefront.container as _container
from market_storefront.admission import admission, body_resource, path_resource

router = APIRouter(prefix="/api/v1", tags=["introductions"])

_START = INTRODUCTION_ROUTES[INTRODUCTION_START_OPERATION]
_READ = INTRODUCTION_ROUTES[INTRODUCTION_READ_OPERATION]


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
    obligation_ref: str,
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
