"""The handlers of the administrator's event operations, over the eventing component's
service."""

from __future__ import annotations

from typing import Any

from compute_provisioning.route_errors import require_composed
from compute_provisioning_contracts import (
    EventDeliveriesResponse,
    EventDestinationResumeResponse,
    EventListResponse,
)
from eventing import EventService, EventServiceError
from fastapi import Query
from fastapi.responses import JSONResponse
from pydantic import MISSING

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.generated.models import EventDestinationResumeRequest


def _service() -> EventService:
    return require_composed(lambda: _container_module.resolved_event_service, "the event service")


def _refusal(error: EventServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code, content={"code": error.code, "detail": error.detail}
    )


def list_events(
    kind: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    subject: str | None = Query(default=None),
    reference: str | None = Query(default=None),
    after: int | None = Query(default=None),
    limit: int = Query(default=100),
) -> Any:
    try:
        events = _service().list_events(
            kind=kind, severity=severity, subject=subject, reference=reference,
            after=after, limit=limit,
        )
    except EventServiceError as error:
        return _refusal(error)
    return EventListResponse.model_validate(events)


def get_event_deliveries() -> EventDeliveriesResponse:
    return EventDeliveriesResponse.model_validate(_service().deliveries())


def resume_event_destination(destination: str, body: EventDestinationResumeRequest) -> Any:
    consumer = None if body.consumer is MISSING else body.consumer
    try:
        resumed = _service().resume(destination, consumer=consumer)
    except EventServiceError as error:
        return _refusal(error)
    return EventDestinationResumeResponse.model_validate(resumed)
