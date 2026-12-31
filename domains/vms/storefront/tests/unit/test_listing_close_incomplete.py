"""A seller's close that does not reach local state is reported as retryable.

The close is local first: when the listing write fails, no registry has been
told, and the listing is unchanged. The caller learns it can retry rather than
seeing a server fault.
"""

from __future__ import annotations

import sqlite3

import pytest
from fastapi import HTTPException

from market_storefront.controllers.listings_controller import close_listing


class _Service:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def close_listing(self, listing_id: str):
        raise self._error


async def test_a_local_database_failure_is_reported_as_retryable():
    service = _Service(sqlite3.OperationalError("database is locked"))

    with pytest.raises(HTTPException) as exc_info:
        await close_listing("listing-1", service)

    assert exc_info.value.status_code == 503
    assert exc_info.value.detail["error"] == "listing_close_incomplete"


async def test_an_unexpected_failure_remains_a_server_fault():
    service = _Service(RuntimeError("boom"))

    with pytest.raises(HTTPException) as exc_info:
        await close_listing("listing-1", service)

    assert exc_info.value.status_code == 500
