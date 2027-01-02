"""The pool-override handlers, called as a storefront's routes call them."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException

from market_pool_overrides import PoolOverrideRecord
from market_pool_overrides.handlers import pool_override_handlers

pytestmark = pytest.mark.asyncio

_ADDRESS = {"site_id": "west/1", "pool_id": "gpu pool", "offering_mode": "vm"}
_RECORD = PoolOverrideRecord(**_ADDRESS, asking_rates=[])


class _Service:
    """The write service, reduced to one stored override."""

    def __init__(self, stored: dict[str, Any] | None = None) -> None:
        self.stored = stored

    async def replace(self, record: PoolOverrideRecord) -> dict[str, Any]:
        self.stored = {"terms": None, "created_at": "t", "updated_at": "t", **record.model_dump()}
        return {"override": self.stored, "feasibility": [], "projection": {"revision": 1, "digest": "d"}}

    async def get(self, address: Any) -> dict[str, Any] | None:
        return self.stored

    async def list(self, *, site_id: str | None = None, pool_id: str | None = None) -> list[dict[str, Any]]:
        return [self.stored] if self.stored else []

    async def delete(self, address: Any) -> bool:
        found, self.stored = self.stored is not None, None
        return found


async def test_an_override_is_written_read_listed_and_deleted() -> None:
    service = _Service()
    handlers = pool_override_handlers(lambda: service)

    written = await handlers["put_pool_override"](_RECORD)
    entry = await handlers["get_pool_override"](**_ADDRESS)
    listed = await handlers["list_pool_overrides"](site_id="west/1", pool_id=None)
    deleted = await handlers["delete_pool_override"](**_ADDRESS)

    assert entry.override == written.override
    assert listed.overrides == [entry.override]
    assert deleted.deleted
    with pytest.raises(HTTPException) as gone:
        await handlers["get_pool_override"](**_ADDRESS)
    assert gone.value.status_code == 404


@pytest.mark.parametrize(
    ("operation", "arguments"),
    [
        ("list_pool_overrides", {"site_id": None, "pool_id": None}),
        ("get_pool_override", _ADDRESS),
        ("put_pool_override", {"record": _RECORD}),
        ("delete_pool_override", _ADDRESS),
    ],
)
async def test_a_storefront_that_composed_no_override_store_is_unavailable(operation, arguments) -> None:
    with pytest.raises(HTTPException) as refused:
        await pool_override_handlers(lambda: None)[operation](**arguments)

    assert refused.value.status_code == 503
