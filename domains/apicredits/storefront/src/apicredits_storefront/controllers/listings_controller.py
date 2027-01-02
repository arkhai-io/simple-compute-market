"""The handlers of the storefront's credit listings: the public reads, the administrator's
pause and resume, and the seller's quota-backed publication and close."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from market_authenticated_requests import answer

import apicredits_storefront.container as _container
from core_storefront.sqlite_client import ListingWriteNotCommitted

from apicredits_storefront.controllers.bodies import stated
from apicredits_storefront.generated.models import (
    Listing,
    ListingClosed,
    ListingPage,
    ListingPause,
    ListingPublication,
    ListingPublished,
)
from apicredits_storefront.services.listing_service import ListingService, SettlementMechanismUnreachable
from apicredits_storefront.services.publication_service import publish_order_to_registry
from apicredits_storefront.utils.sqlite_client import SQLiteClient

logger = logging.getLogger(__name__)


def _repository() -> SQLiteClient:
    """The database the lifespan opened, read per request."""

    repository = _container.resolved_sqlite_client
    if repository is None:
        raise RuntimeError("the storefront's database is not open")
    return repository


def _listing_service() -> ListingService:
    service = _container.resolved_listing_service
    if service is None:
        raise RuntimeError("the listing service is not resolved")
    return service


async def _load(repository: SQLiteClient, listing_id: str) -> dict[str, Any]:
    row = await repository.load_listing(listing_id=listing_id)
    if not row:
        raise HTTPException(status_code=404, detail=f"Listing {listing_id} not found")
    return row


async def list_listings(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status: str | None = Query(default=None),
    paused: bool | None = Query(default=None),
    repository: SQLiteClient = Depends(_repository),
) -> JSONResponse:
    rows = await repository.list_listings(status=status, paused=paused, limit=limit, offset=offset)
    return answer(ListingPage(listings=[Listing(**row) for row in rows], count=len(rows), limit=limit, offset=offset))


async def get_listing(listing_id: str, repository: SQLiteClient = Depends(_repository)) -> JSONResponse:
    return answer(Listing(**await _load(repository, listing_id)))


async def pause_listing(listing_id: str, repository: SQLiteClient = Depends(_repository)) -> JSONResponse:
    await _load(repository, listing_id)
    await repository.set_listing_paused(listing_id=listing_id, paused=True)
    return answer(
        ListingPause(
            listing_id=listing_id,
            paused=True,
            registry_status="",
            message="Listing paused. New negotiations will receive 503.",
        )
    )


async def resume_listing(listing_id: str, repository: SQLiteClient = Depends(_repository)) -> JSONResponse:
    row = await _load(repository, listing_id)
    await repository.set_listing_paused(listing_id=listing_id, paused=False)
    published = await publish_order_to_registry(row)
    registry_status = published.get("status", "unknown")
    return answer(
        ListingPause(
            listing_id=listing_id,
            paused=False,
            registry_status=registry_status,
            message=f"Listing resumed and {registry_status} to registry.",
        )
    )


async def publish_from_quota(
    body: ListingPublication, service: ListingService = Depends(_listing_service)
) -> JSONResponse:
    try:
        published = await service.publish_from_quota(
            resource_id=body.resource_id,
            service_name=body.service_name,
            accepted_escrows=stated(body.accepted_escrows) or [],
            settlement_clauses=stated(body.settlement_clauses),
            description=stated(body.description),
            openapi_url=stated(body.openapi_url),
            base_url=stated(body.base_url),
            paused=body.paused,
        )
    except SettlementMechanismUnreachable as exc:
        # Retryable: the resource, its pool, and the configuration were found sound, and a
        # mechanism the request uses has not been reached yet.
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("[LISTINGS] publish unexpected: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return answer(ListingPublished(**published))


async def close_listing(listing_id: str, service: ListingService = Depends(_listing_service)) -> JSONResponse:
    try:
        closed = await service.close_listing(listing_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ListingWriteNotCommitted as exc:
        # Recorded as this request's answer and replayed to its exact retry, possibly after
        # later writes, so it speaks of this attempt and never of how the listing stands.
        logger.error("[LISTINGS] close of %s not committed: %s", listing_id, exc, exc_info=True)
        raise HTTPException(
            status_code=503,
            detail={
                "error": "listing_close_incomplete",
                "hint": (
                    "This attempt did not close the listing. Send the close again as a new "
                    "request, under a new request ID."
                ),
            },
        ) from exc
    return answer(ListingClosed(**closed))
