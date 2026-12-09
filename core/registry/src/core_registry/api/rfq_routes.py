"""The registry's RFQ routes, mounted only while ``REGISTRY_RFQS_ENABLED`` is on.

A registry that does not offer RFQs serves none of these paths, so a signed
request to one is answered by the admission core's signed 404
``operation_not_served``, as any path no route serves is, and its descriptor
says RFQs are not offered.

Each route admits its request through the admission core and delegates to
:class:`~core_registry.rfqs.Rfqs`, which holds the rules. The reads re-run, under
the read roles and the read gate, as listing discovery does. The writes are
signed as ``buyer`` and decided by the registry's write rule granting to
accounts, so on a gated registry a signed-in buyer writes as an operator's write
key would let it; each is recorded, since a create keyed by nothing and the
absolute setters that move a deadline or close an RFQ are not safe to run again:
an exact retry is answered with the recorded outcome. A create whose answer was
lost is found in the owner's list by the request ID it was sent with.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted, RouteAdmission, path_resource
from market_identity import ExactRetry, principal_text
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr
from sqlalchemy.orm import Session

from core_registry.api.admission import READ_ROLES, admit_write, registry_core
from core_registry.api.api_key_auth import require_read_access
from core_registry.api.filter_spec import FILTER_SPEC_ETAG_PARAM
from core_registry.config import settings
from core_registry.db.database import get_db
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfqs import RfqLimits, RfqRefused, Rfqs

router = APIRouter(tags=["rfqs"])

RFQ_DECLARATION_OPERATION = "rfq.filter.get"
#: The roles an RFQ write is signed under.
BUYER_ROLES = frozenset({"buyer"})
_RESERVED_SEARCH_PARAMS = {"limit", "offset", FILTER_SPEC_ETAG_PARAM}


class RfqDeadlineMove(BaseModel):
    """A deadline move: the RFQ version its owner read, and the new deadline."""

    model_config = ConfigDict(extra="forbid")

    version: StrictInt = Field(ge=1)
    respond_by: StrictStr


class RfqClose(BaseModel):
    """A close, naming the RFQ that replaces it, if any."""

    model_config = ConfigDict(extra="forbid")

    replacement: Optional[StrictStr] = None


def rfq_refusal_response(request: Request, refusal: Exception) -> JSONResponse:
    """The registry's answer to :class:`~core_registry.rfqs.Rfqs`' refusals, which
    the admission core signs as it signs everything a route answers."""

    assert isinstance(refusal, RfqRefused)
    return JSONResponse(status_code=refusal.status, content=refusal.body())


def _rfqs(db: Session) -> Rfqs:
    return Rfqs(
        db,
        declaration=current_rfq_declaration(),
        limits=RfqLimits.from_settings(settings),
        registry=settings.registry_authority_id,
    )


def _caller(admitted: Admitted) -> str:
    return principal_text(admitted.request.principal)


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


@router.post("/rfqs", status_code=201, summary="Create an RFQ")
async def create_rfq(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(registry_core, operation="rfq.create", roles=BUYER_ROLES, exact_retry=ExactRetry.RECORDED)
    ),
    db: Session = Depends(get_db),
) -> Response:
    """Create an RFQ from the signed body, which the registry keeps verbatim."""

    admit_write(admitted, request, db, accounts=True)
    detail = _rfqs(db).create(owner=_caller(admitted), body=admitted.body, record=admitted.record)
    return JSONResponse(status_code=201, content=detail)


@router.get("/rfqs", summary="Search open RFQs")
async def search_rfqs(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(registry_core, operation="rfq.search", roles=READ_ROLES, exact_retry=ExactRetry.RERUN)
    ),
    limit: int = Query(50, ge=1, le=200, description="Maximum results"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    filter_spec_etag: Optional[str] = Query(
        None,
        description=(
            "The RFQ declaration's ETag the search's filters were compiled under; a "
            "stale value is refused with 412"
        ),
    ),
    if_match: Optional[str] = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
) -> dict:
    require_read_access(request, db)
    if if_match is not None:
        # The ETag travels as the signed query parameter; a header the signature
        # does not cover is refused rather than read or left unchecked.
        raise HTTPException(
            status_code=400,
            detail=f"If-Match is not read on an RFQ search; send the ETag as {FILTER_SPEC_ETAG_PARAM}",
        )
    filters = {key: value for key, value in request.query_params.items() if key not in _RESERVED_SEARCH_PARAMS}
    return _rfqs(db).search(filters, etag=filter_spec_etag, limit=limit, offset=offset)


@router.get("/rfqs/own", summary="The caller's own RFQs, in every state")
async def list_own_rfqs(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(registry_core, operation="rfq.list_own", roles=READ_ROLES, exact_retry=ExactRetry.RERUN)
    ),
    limit: int = Query(50, ge=1, le=200, description="Maximum results"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: Session = Depends(get_db),
) -> dict:
    require_read_access(request, db)
    return _rfqs(db).list_own(_caller(admitted), limit=limit, offset=offset)


@router.get("/rfqs/{rfq_id}", summary="Read an RFQ")
async def get_rfq(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.get",
            roles=READ_ROLES,
            exact_retry=ExactRetry.RERUN,
            resource=path_resource("rfq_id"),
        )
    ),
    rfq_id: str = Path(..., description="RFQ ID"),
    db: Session = Depends(get_db),
) -> dict:
    require_read_access(request, db)
    return _rfqs(db).read(rfq_id, reader=_caller(admitted))


@router.post("/rfqs/{rfq_id}/deadline", summary="Move an open RFQ's deadline")
async def move_rfq_deadline(
    request: Request,
    move: RfqDeadlineMove,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.deadline.move",
            roles=BUYER_ROLES,
            exact_retry=ExactRetry.RECORDED,
            resource=path_resource("rfq_id"),
        )
    ),
    rfq_id: str = Path(..., description="RFQ ID"),
    db: Session = Depends(get_db),
) -> dict:
    admit_write(admitted, request, db, accounts=True)
    return _rfqs(db).move_deadline(
        rfq_id, owner=_caller(admitted), version=move.version, respond_by=move.respond_by
    )


@router.post("/rfqs/{rfq_id}/close", summary="Close an open RFQ")
async def close_rfq(
    request: Request,
    close: RfqClose,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.close",
            roles=BUYER_ROLES,
            exact_retry=ExactRetry.RECORDED,
            resource=path_resource("rfq_id"),
        )
    ),
    rfq_id: str = Path(..., description="RFQ ID"),
    db: Session = Depends(get_db),
) -> dict:
    admit_write(admitted, request, db, accounts=True)
    return _rfqs(db).close(rfq_id, owner=_caller(admitted), replacement=close.replacement)
