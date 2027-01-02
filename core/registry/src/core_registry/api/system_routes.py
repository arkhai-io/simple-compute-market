"""The handlers of the registry's health and its population counts."""

from __future__ import annotations

from fastapi import Depends
from fastapi.responses import JSONResponse
from sqlalchemy import func, text
from sqlalchemy.orm import Session
from market_authenticated_requests import answer

from core_registry.api.api_key_auth import require_read_access
from core_registry.db.database import get_db
from core_registry.db.models import Listing, OrderStatusEnum, Publisher
from core_registry.generated.models import Health, HealthChecks, ListingStatusCounts, SystemStats


def _health(db: Session) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:
        database = f"error: {exc}"
    healthy = database == "ok"
    return answer(
        Health(status="ok" if healthy else "degraded", checks=HealthChecks(api="ok", database=database)),
        status_code=200 if healthy else 503,
    )


async def check_health(db: Session = Depends(get_db)) -> JSONResponse:
    """The public probe; a marketplace client reads the signed one."""

    return _health(db)


async def get_health(
    _access: None = Depends(require_read_access), db: Session = Depends(get_db)
) -> JSONResponse:
    return _health(db)


async def get_system_stats(
    _access: None = Depends(require_read_access), db: Session = Depends(get_db)
) -> JSONResponse:
    counts = {status.value: 0 for status in OrderStatusEnum}
    for status, count in db.query(Listing.status, func.count(Listing.listing_id)).group_by(Listing.status):
        counts[status.value] = count
    return answer(
        SystemStats(
            publisher_count=db.query(func.count(Publisher.publisher_id)).scalar(),
            order_count=sum(counts.values()),
            orders_by_status=ListingStatusCounts(**counts),
        )
    )
