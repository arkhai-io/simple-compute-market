"""The registry's RFQ routes, mounted only while ``REGISTRY_RFQS_ENABLED`` is on.

A registry that does not offer RFQs serves none of these paths, so a signed
request to one is answered by the admission core's signed 404
``operation_not_served``, as any path no route serves is, and its descriptor
says RFQs are not offered.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted, RouteAdmission
from market_identity import ExactRetry
from sqlalchemy.orm import Session

from core_registry.api.admission import READ_ROLES, registry_core
from core_registry.api.api_key_auth import require_read_access
from core_registry.db.database import get_db
from core_registry.rfq_declaration import current_rfq_declaration

router = APIRouter(tags=["rfqs"])

RFQ_DECLARATION_OPERATION = "rfq.filter.get"


@router.get(
    "/rfqs/filter-spec",
    summary="The RFQ declaration: what an RFQ may state and how RFQs are searched",
    description=(
        "Returns the RFQ declaration derived from the listing schema the registry "
        "serves: `derived_from` names that schema's id, version and etag, "
        "`rfq_shape` is the JSON Schema of an RFQ body, and `filters` the "
        "vocabulary of RFQ search. The `etag` is a stable hash of the declaration."
    ),
)
async def get_rfq_filter_spec(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core, operation=RFQ_DECLARATION_OPERATION, roles=READ_ROLES, exact_retry=ExactRetry.RERUN
        )
    ),
    db: Session = Depends(get_db),
) -> Response:
    require_read_access(request, db)
    body = current_rfq_declaration().body()
    return JSONResponse(content=body, headers={"ETag": f'"{body["etag"]}"'})
