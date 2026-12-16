"""The registry's RFQ routes, mounted only while ``REGISTRY_RFQS_ENABLED`` is on.

A registry that does not offer RFQs serves none of these paths, so a signed
request to one is answered by the admission core's signed 404
``operation_not_served``, as any path no route serves is, and its descriptor
says RFQs are not offered.

Each route admits its request through the admission core and delegates to
:class:`~core_registry.rfqs.Rfqs` or :class:`~core_registry.rfq_responses.RfqResponses`,
which hold the rules. The reads re-run behind the read gate, as listing discovery
does: the RFQ reads and lists under the read roles, an introduction's read under
either role of its pair, ``buyer`` or ``seller``. The writes are decided by the
registry's write rule granting to accounts, so on a gated registry a signed-in
party writes as an operator's write key would let it, under the role its part
fixes: the owner's create, deadline move, close, dismissal and selection as
``buyer``, a respondent's response and withdrawal as ``seller``, and an
introduction's end as either of its pair.

A write keyed by nothing, or an absolute setter, is not safe to run again, so
create, the deadline move, close, respond, withdraw and dismiss are recorded: an
exact retry is answered with the recorded outcome. A respond's answer carries no
contact, so recording it keeps none. A create or a response whose answer was lost
is found in its party's own list by the request ID it was sent with. Selection
re-runs, its repeat recognised by the introduction custody holds; so do an
introduction's read and end, each answered from custody's record, which only a
one-way redaction changes, so no counterparty's contact is ever recorded for a
retry.
"""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted, RouteAdmission, path_resource
from market_identity import ExactRetry, principal_text
from market_introduction_custody import IntroductionCustody
from market_introduction_custody_contracts import validate_contact_payload
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator
from sqlalchemy.orm import Session

from core_registry.api.admission import READ_ROLES, admit_write, registry_core
from core_registry.api.api_key_auth import require_read_access
from core_registry.api.filter_spec import FILTER_SPEC_ETAG_PARAM
from core_registry.api.write_attribution import report_target
from core_registry.config import settings
from core_registry.custody import RegistryCustody
from core_registry.db.database import get_db
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfq_records import ConsentSigner
from core_registry.rfq_responses import RfqResponses
from core_registry.rfqs import RfqLimits, RfqRefused, Rfqs

router = APIRouter(tags=["rfqs"])

RFQ_DECLARATION_OPERATION = "rfq.filter.get"
#: The roles each part signs under: the owner's writes, a respondent's writes,
#: and an introduction's read and end by its pair.
BUYER_ROLES = frozenset({"buyer"})
RESPONDENT_ROLES = frozenset({"seller"})
PAIR_ROLES = frozenset({"buyer", "seller"})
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


def _literal_true(value: object) -> object:
    # Only the JSON literal true is consent; a lax literal would take 1 for it.
    if value is not True:
        raise ValueError("consent must be the literal true")
    return value


class RfqRetentionShown(BaseModel):
    """The retention disclosure a consenting party was shown, as the registry's
    descriptor states it."""

    model_config = ConfigDict(extra="forbid")

    window_seconds: StrictInt
    basis: StrictStr
    scope: StrictStr


class RfqResponseDisclosed(BaseModel):
    """What a respondent consents under: the retention disclosure and the RFQ's
    latest deadline, which bounds how long its response may stay pending."""

    model_config = ConfigDict(extra="forbid")

    retention: RfqRetentionShown
    latest_respond_by: StrictStr


class RfqSelectionDisclosed(BaseModel):
    """What an owner consents under when it selects: the retention disclosure."""

    model_config = ConfigDict(extra="forbid")

    retention: RfqRetentionShown


class RfqResponseSubmission(BaseModel):
    """A response: the RFQ's buyer reference as its counterparty, the literal
    consent, what its sender was shown, its contact, and the node count it
    offers, if any."""

    model_config = ConfigDict(extra="forbid")

    counterparty: StrictStr
    consent: Literal[True]
    disclosed: RfqResponseDisclosed
    contact: dict[StrictStr, StrictStr]
    node_count: Optional[StrictInt] = Field(default=None, ge=1, le=1_000_000)

    @field_validator("consent", mode="before")
    @classmethod
    def validate_consent(cls, value: object) -> object:
        return _literal_true(value)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: dict[str, str]) -> dict[str, str]:
        # Introduction custody's one validator, so a contact admitted here is
        # one custody holds.
        return validate_contact_payload(value)


class RfqSelection(BaseModel):
    """A selection: the respondent's reference as its counterparty, the literal
    consent, what the owner was shown, and the owner's contact."""

    model_config = ConfigDict(extra="forbid")

    counterparty: StrictStr
    consent: Literal[True]
    disclosed: RfqSelectionDisclosed
    contact: dict[StrictStr, StrictStr]

    @field_validator("consent", mode="before")
    @classmethod
    def validate_consent(cls, value: object) -> object:
        return _literal_true(value)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: dict[str, str]) -> dict[str, str]:
        # Introduction custody's one validator, so a contact admitted here is
        # one custody holds.
        return validate_contact_payload(value)


class RfqResponseAction(BaseModel):
    """A body stating nothing but what its path names: a withdrawal, a dismissal,
    or an introduction's end."""

    model_config = ConfigDict(extra="forbid")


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


def _responses(request: Request, db: Session) -> RfqResponses:
    # Only a registry offering RFQs serves these routes, and it composed custody
    # with its keyset and states its retention before serving any.
    registry_custody: RegistryCustody = request.app.state.registry_custody
    custody: IntroductionCustody | None = registry_custody.custody
    retention = request.app.state.registry_descriptor.rfqs.retention
    assert custody is not None and retention is not None
    return RfqResponses(
        db,
        custody=custody,
        disclosure=retention.model_dump(mode="json"),
        limits=RfqLimits.from_settings(settings),
    )


def _response_resource(path_params: dict[str, str], body: bytes) -> str:
    """A response is named by its RFQ and its respondent's reference."""

    return f"{path_params['rfq_id']}:{path_params['reference']}"


def _caller(admitted: Admitted) -> str:
    return principal_text(admitted.request.principal)


def _signer(admitted: Admitted) -> ConsentSigner:
    """Who signed a consenting write, and when, as its admission verified it."""

    account = admitted.account
    return ConsentSigner(
        principal=_caller(admitted),
        account_issuer=None if account is None else account.issuer,
        account_subject=None if account is None else account.subject,
        request_id=admitted.request.request_id,
        signed_at=admitted.request.created,
    )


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
    detail = _rfqs(db).create(
        owner=_caller(admitted),
        body=admitted.body,
        record=admitted.record,
        on_created=lambda rfq_id: report_target(request, rfq_id),
    )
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


@router.get("/rfqs/responses/own", summary="The caller's own responses, in every state")
async def list_own_rfq_responses(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core, operation="rfq.responses.list_own", roles=READ_ROLES, exact_retry=ExactRetry.RERUN
        )
    ),
    limit: int = Query(50, ge=1, le=200, description="Maximum results"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    db: Session = Depends(get_db),
) -> dict:
    require_read_access(request, db)
    return _responses(request, db).list_own(_caller(admitted), limit=limit, offset=offset)


@router.post("/rfqs/{rfq_id}/responses", status_code=201, summary="Respond to an open RFQ")
async def respond_to_rfq(
    request: Request,
    submission: RfqResponseSubmission,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.respond",
            roles=RESPONDENT_ROLES,
            exact_retry=ExactRetry.RECORDED,
            resource=path_resource("rfq_id"),
        )
    ),
    rfq_id: str = Path(..., description="RFQ ID"),
    db: Session = Depends(get_db),
) -> Response:
    """Respond, consenting to share the contact with the owner if it selects
    the response; the answer carries no contact."""

    admit_write(admitted, request, db, accounts=True)
    response = _responses(request, db).respond(
        rfq_id,
        signer=_signer(admitted),
        counterparty=submission.counterparty,
        disclosed=submission.disclosed.model_dump(mode="json"),
        contact=submission.contact,
        node_count=submission.node_count,
    )
    return JSONResponse(status_code=201, content=response)


@router.post("/rfqs/{rfq_id}/responses/{reference}/withdraw", summary="Withdraw a pending response")
async def withdraw_rfq_response(
    request: Request,
    action: RfqResponseAction,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.response.withdraw",
            roles=RESPONDENT_ROLES,
            exact_retry=ExactRetry.RECORDED,
            resource=_response_resource,
        )
    ),
    rfq_id: str = Path(..., description="RFQ ID"),
    reference: str = Path(..., description="The response's respondent reference"),
    db: Session = Depends(get_db),
) -> dict:
    admit_write(admitted, request, db, accounts=True)
    return _responses(request, db).withdraw(rfq_id, reference, respondent=_caller(admitted))


@router.post("/rfqs/{rfq_id}/responses/{reference}/dismiss", summary="Dismiss a pending response")
async def dismiss_rfq_response(
    request: Request,
    action: RfqResponseAction,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.response.dismiss",
            roles=BUYER_ROLES,
            exact_retry=ExactRetry.RECORDED,
            resource=_response_resource,
        )
    ),
    rfq_id: str = Path(..., description="RFQ ID"),
    reference: str = Path(..., description="The response's respondent reference"),
    db: Session = Depends(get_db),
) -> dict:
    admit_write(admitted, request, db, accounts=True)
    return _responses(request, db).dismiss(rfq_id, reference, owner=_caller(admitted))


@router.post("/rfqs/{rfq_id}/select", summary="Select a pending response, completing its introduction")
async def select_rfq_response(
    request: Request,
    selection: RfqSelection,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.select",
            roles=BUYER_ROLES,
            exact_retry=ExactRetry.RERUN,
            resource=path_resource("rfq_id"),
        )
    ),
    rfq_id: str = Path(..., description="RFQ ID"),
    db: Session = Depends(get_db),
) -> dict:
    admit_write(admitted, request, db, accounts=True)
    return _responses(request, db).select(
        rfq_id,
        signer=_signer(admitted),
        counterparty=selection.counterparty,
        disclosed=selection.disclosed.model_dump(mode="json"),
        contact=selection.contact,
    )


@router.get("/rfqs/introductions/{introduction_id}", summary="Read an RFQ introduction")
async def get_rfq_introduction(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.introduction.get",
            roles=PAIR_ROLES,
            exact_retry=ExactRetry.RERUN,
            resource=path_resource("introduction_id"),
        )
    ),
    introduction_id: str = Path(..., description="Introduction ID"),
    db: Session = Depends(get_db),
) -> dict:
    require_read_access(request, db)
    return _responses(request, db).read_introduction(introduction_id, reader=_caller(admitted))


@router.post("/rfqs/introductions/{introduction_id}/end", summary="End an RFQ introduction for both of its pair")
async def end_rfq_introduction(
    request: Request,
    action: RfqResponseAction,
    admitted: Admitted = Depends(
        RouteAdmission(
            registry_core,
            operation="rfq.introduction.end",
            roles=PAIR_ROLES,
            exact_retry=ExactRetry.RERUN,
            resource=path_resource("introduction_id"),
        )
    ),
    introduction_id: str = Path(..., description="Introduction ID"),
    db: Session = Depends(get_db),
) -> dict:
    admit_write(admitted, request, db, accounts=True)
    return _responses(request, db).end_introduction(introduction_id, reader=_caller(admitted))
