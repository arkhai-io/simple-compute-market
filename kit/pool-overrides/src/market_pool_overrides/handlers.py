"""The handlers a storefront answers its pool-override operations with.

Each is named by the ``operationId`` a storefront's specification gives its operation,
which says everything else about its route. Authentication is the storefront's admission
core's: every request that reaches a handler was admitted.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from fastapi import HTTPException, Query

from market_pool_overrides.records import (
    PoolOverrideDeleteResponse,
    PoolOverrideListResponse,
    PoolOverrideRecord,
    PoolOverrideResponse,
    PoolOverrideWriteResponse,
)
from market_pool_overrides.route_service import PoolOverrideRouteError, PoolOverrideRouteService
from market_pool_overrides.service import PoolOverrideService

_Answer = TypeVar("_Answer")


def pool_override_handlers(
    get_service: Callable[[], PoolOverrideService | None],
) -> dict[str, Callable[..., Any]]:
    """The handler of each pool-override operation, by its ``operationId``.

    ``get_service`` is called per request, so a storefront may resolve it from its own
    container; every operation is answered 503 while it gives ``None``.
    """

    def routes() -> PoolOverrideRouteService:
        return PoolOverrideRouteService(get_service())

    async def list_pool_overrides(
        site_id: str | None = Query(default=None, min_length=1),
        pool_id: str | None = Query(default=None, min_length=1),
    ) -> PoolOverrideListResponse:
        """All of them, or those of one site or of one of its pools."""
        return await _answered(routes().listing(site_id=site_id, pool_id=pool_id))

    async def get_pool_override(
        site_id: str = Query(min_length=1),
        pool_id: str = Query(min_length=1),
        offering_mode: str = Query(min_length=1),
    ) -> PoolOverrideResponse:
        """The one override at this address."""
        return await _answered(routes().entry(site_id=site_id, pool_id=pool_id, offering_mode=offering_mode))

    async def put_pool_override(record: PoolOverrideRecord) -> PoolOverrideWriteResponse:
        """Replace the whole override at the record's address, checked against the live site."""
        return await _answered(routes().replace(record))

    async def delete_pool_override(
        site_id: str = Query(min_length=1),
        pool_id: str = Query(min_length=1),
        offering_mode: str = Query(min_length=1),
    ) -> PoolOverrideDeleteResponse:
        """Remove the override at this address; a repeat removes nothing more."""
        return await _answered(routes().delete(site_id=site_id, pool_id=pool_id, offering_mode=offering_mode))

    return {
        handler.__name__: handler
        for handler in (list_pool_overrides, get_pool_override, put_pool_override, delete_pool_override)
    }


async def _answered(answer: Awaitable[_Answer]) -> _Answer:
    try:
        return await answer
    except PoolOverrideRouteError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


__all__ = ["pool_override_handlers"]
