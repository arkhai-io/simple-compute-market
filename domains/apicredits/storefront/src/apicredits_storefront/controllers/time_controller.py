"""The time-setting route: the storefront's injected time, set by its administrator.

Bound through the storefront kit's route service, so the path, the signed
operation and the answers are the canonical storefront client's, the same on
every storefront. The application mounts this router only while the process's
source is injected time, and the admission core admits the request without its
freshness bounds, as the time-setting operation is.
"""

from __future__ import annotations

from core_storefront.admission import ADMIN_TIME_OPERATION
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted
from market_storefront_kit import (
    StorefrontTimeRouteService,
    TimeRouteError,
    time_refusal_body,
)

import apicredits_storefront.container as _container

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.post("/time")
async def set_time(
    request: Request, admitted: Admitted = _container.ADMISSION.admission(ADMIN_TIME_OPERATION)
) -> JSONResponse:
    """Set the storefront's injected time to the instant the body carries."""
    try:
        answer = StorefrontTimeRouteService().set_time(await request.body())
    except TimeRouteError as error:
        return JSONResponse(
            status_code=error.status_code, content=time_refusal_body(error)
        )
    return JSONResponse(content=answer)
