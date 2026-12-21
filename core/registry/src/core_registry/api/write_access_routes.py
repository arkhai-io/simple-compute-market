"""The write-access check: a write key judged without a write.

POST /api/v1/write-access/check
    Admits a signed seller request and judges the key it presents as its bearer by
    the write rule's judgement of a presented key (:func:`judge_key`), writing no
    listing, publisher or other state. The judgement runs whether or not the
    registry requires write keys, so a holder can learn that a key would grant a
    write before the registry needs one: an ordinary write in that mode admits
    before reading its bearer, and so cannot tell.

The check is attributed in the registry's write log as every judged write is
(:mod:`core_registry.api.write_attribution`), naming the key by its id and name.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from market_authenticated_requests import Admitted, RouteAdmission
from market_identity import ExactRetry
from sqlalchemy.orm import Session

from core_registry.api.admission import WRITE_ROLES, judge_key, presented_key, refuse_missing_key, registry_core
from core_registry.api.write_access_model import WriteAccessCheckResponse
from core_registry.config import settings
from core_registry.db.database import get_db

#: The check's signed operation, as the typed client binds it.
OPERATION = "write_access.check"

router = APIRouter(prefix="/api/v1/write-access", tags=["write-access"])


@router.post(
    "/check",
    response_model=WriteAccessCheckResponse,
    summary="Judge a write key without writing",
    description=(
        "Judges the key presented as ``Authorization: Bearer`` as a write presenting it "
        "would be judged where the registry requires write keys: an unknown or revoked "
        "key is refused 401 ``key_refused``, a read-scoped key 403 ``key_not_write_scoped``, "
        "and a request presenting no key 401 ``key_required``. "
        "Writes nothing."
    ),
)
def check_write_access(
    request: Request,
    admitted: Admitted = Depends(
        RouteAdmission(registry_core, operation=OPERATION, roles=WRITE_ROLES, exact_retry=ExactRetry.RERUN)
    ),
    db: Session = Depends(get_db),
) -> WriteAccessCheckResponse:
    raw = presented_key(request)
    if raw is None:
        raise refuse_missing_key(admitted, request)
    admission = judge_key(admitted, request, db, raw)
    assert admission.key is not None
    return WriteAccessCheckResponse(
        granted=True,
        scope="write",
        key_id=admission.key.id,
        write_key_required=settings.require_write_api_key,
    )
