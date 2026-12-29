"""The handlers of the registry's RFQ operations, served while ``REGISTRY_RFQS_ENABLED``
is on.

Each delegates to :class:`~core_registry.rfqs.Rfqs` or
:class:`~core_registry.rfq_responses.RfqResponses`, which hold the rules.
"""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from market_authenticated_requests import Admitted
from market_identity import principal_text
from market_introduction_custody import IntroductionCustody
from pydantic import MISSING
from sqlalchemy.orm import Session

from core_registry.api.admission import admitted_request, require_account_write_access
from core_registry.api.answers import answer
from core_registry.api.api_key_auth import require_read_access
from core_registry.api.filter_spec import FILTER_SPEC_ETAG_PARAM
from core_registry.api.rfq_model import RfqResponseSubmission, RfqSelection
from core_registry.api.write_attribution import report_target
from core_registry.config import settings
from core_registry.custody import RegistryCustody
from core_registry.db.database import get_db
from core_registry.generated.models import (
    OwnRfqPage,
    OwnRfqResponsePage,
    RfqAction,
    RfqClose,
    RfqDeadlineMove,
    RfqDeclaration,
    RfqDetail,
    RfqIntroduction,
    RfqIntroductionEnded,
    RfqPage,
    RfqResponse,
)
from core_registry.rfq_declaration import current_rfq_declaration
from core_registry.rfq_records import ConsentSigner
from core_registry.rfq_responses import RfqResponses
from core_registry.rfqs import RfqLimits, RfqRefused, Rfqs

_RESERVED_SEARCH_PARAMS = {"limit", "offset", FILTER_SPEC_ETAG_PARAM}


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
    # Only a registry offering RFQs serves these operations, and it composed custody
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


async def get_rfq_filter_spec(
    _access: None = Depends(require_read_access),
) -> JSONResponse:
    declaration = RfqDeclaration.model_validate(current_rfq_declaration().body())
    return answer(declaration, headers={"ETag": f'"{declaration.etag}"'})


async def create_rfq(
    request: Request,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Create an RFQ from the signed body, which the registry keeps verbatim."""

    detail = _rfqs(db).create(
        owner=_caller(admitted),
        body=admitted.body,
        record=admitted.record,
        on_created=lambda rfq_id: report_target(request, rfq_id),
    )
    return answer(RfqDetail.model_validate(detail), status_code=201)


async def search_rfqs(
    request: Request,
    _access: None = Depends(require_read_access),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    filter_spec_etag: Optional[str] = None,
    if_match: Optional[str] = Header(None, alias="If-Match"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    if if_match is not None:
        # The ETag travels as the signed query parameter; a header the signature
        # does not cover is refused rather than read or left unchecked.
        raise HTTPException(
            status_code=400,
            detail=f"If-Match is not read on an RFQ search; send the ETag as {FILTER_SPEC_ETAG_PARAM}",
        )
    filters = {key: value for key, value in request.query_params.items() if key not in _RESERVED_SEARCH_PARAMS}
    page = _rfqs(db).search(filters, etag=filter_spec_etag, limit=limit, offset=offset)
    return answer(RfqPage.model_validate(page))


async def list_own_rfqs(
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_read_access),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> JSONResponse:
    page = _rfqs(db).list_own(_caller(admitted), limit=limit, offset=offset)
    return answer(OwnRfqPage.model_validate(page))


async def get_rfq(
    rfq_id: str,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_read_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return answer(RfqDetail.model_validate(_rfqs(db).read(rfq_id, reader=_caller(admitted))))


async def move_rfq_deadline(
    rfq_id: str,
    move: RfqDeadlineMove,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    detail = _rfqs(db).move_deadline(
        rfq_id, owner=_caller(admitted), version=move.version, respond_by=move.respond_by
    )
    return answer(RfqDetail.model_validate(detail))


async def close_rfq(
    rfq_id: str,
    close: RfqClose,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    replacement = None if close.replacement is MISSING else close.replacement
    detail = _rfqs(db).close(rfq_id, owner=_caller(admitted), replacement=replacement)
    return answer(RfqDetail.model_validate(detail))


async def list_own_rfq_responses(
    request: Request,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_read_access),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> JSONResponse:
    page = _responses(request, db).list_own(_caller(admitted), limit=limit, offset=offset)
    return answer(OwnRfqResponsePage.model_validate(page))


async def respond_to_rfq(
    rfq_id: str,
    request: Request,
    submission: RfqResponseSubmission,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Respond, consenting to share the contact with the owner if it selects
    the response; the answer carries no contact."""

    response = _responses(request, db).respond(
        rfq_id,
        signer=_signer(admitted),
        counterparty=submission.counterparty,
        disclosed=submission.disclosed.model_dump(mode="json"),
        contact=submission.contact,
        node_count=submission.node_count,
    )
    return answer(RfqResponse.model_validate(response), status_code=201)


async def withdraw_rfq_response(
    rfq_id: str,
    reference: str,
    request: Request,
    action: RfqAction,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    response = _responses(request, db).withdraw(rfq_id, reference, respondent=_caller(admitted))
    return answer(RfqResponse.model_validate(response))


async def dismiss_rfq_response(
    rfq_id: str,
    reference: str,
    request: Request,
    action: RfqAction,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    response = _responses(request, db).dismiss(rfq_id, reference, owner=_caller(admitted))
    return answer(RfqResponse.model_validate(response))


async def select_rfq_response(
    rfq_id: str,
    request: Request,
    selection: RfqSelection,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    response = _responses(request, db).select(
        rfq_id,
        signer=_signer(admitted),
        counterparty=selection.counterparty,
        disclosed=selection.disclosed.model_dump(mode="json"),
        contact=selection.contact,
    )
    return answer(RfqResponse.model_validate(response))


async def get_rfq_introduction(
    introduction_id: str,
    request: Request,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_read_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    introduction = _responses(request, db).read_introduction(introduction_id, reader=_caller(admitted))
    return answer(RfqIntroduction.model_validate(introduction))


async def end_rfq_introduction(
    introduction_id: str,
    request: Request,
    action: RfqAction,
    admitted: Admitted = Depends(admitted_request),
    _access: None = Depends(require_account_write_access),
    db: Session = Depends(get_db),
) -> JSONResponse:
    ended = _responses(request, db).end_introduction(introduction_id, reader=_caller(admitted))
    return answer(RfqIntroductionEnded.model_validate(ended))
