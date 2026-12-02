"""The site's query reads and exact retries under the admission core.

Library integration over a real ledger and a real SQLite replay store, through the
typed client: the reads whose query decides their answer, a query changed between
the client's signature and the site, and how each kind of route answers an exact
retry of a request it has admitted.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from market_site_client import SiteCapacityClientError

from .site_authority import (
    CLAIM,
    HOST_ID,
    POOL_ID,
    SiteAuthority,
    migrated_ledger,
    migrated_replay_database,
    start_authority,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("source")]


@pytest.fixture
def authority(tmp_path: Path) -> SiteAuthority:
    return start_authority(
        migrated_ledger(tmp_path / "ledger.sqlite3"),
        migrated_replay_database(tmp_path / "replay.sqlite3"),
    )


async def _with_capacity(site: SiteAuthority) -> SiteAuthority:
    await site.admin_client().register_resource(HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID)
    return site


class _QueryRewriting(httpx.AsyncBaseTransport):
    """An intermediary that replaces each request's query after the client signed
    it."""

    def __init__(self, inner: httpx.AsyncBaseTransport, query: bytes) -> None:
        self._inner = inner
        self._query = query

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.url = request.url.copy_with(query=self._query)
        return await self._inner.handle_async_request(request)


async def test_the_event_feed_is_read_with_its_query(authority: SiteAuthority):
    site = await _with_capacity(authority)
    client = site.client()
    await client.reserve(placement_key="placement-1", claim=CLAIM)
    every, head = await client.events_after(0)

    page, paged_head = await client.events_after(0, limit=1)

    assert len(every) > 1
    assert page == every[:1]
    assert paged_head == head


async def test_reservations_are_listed_with_and_without_a_filter(authority: SiteAuthority):
    site = await _with_capacity(authority)
    client = site.client()
    first = await client.reserve(placement_key="placement-1", claim=CLAIM, deal_ref={"escrow_uid": "0xa"})
    second = await client.reserve(placement_key="placement-2", claim=CLAIM, deal_ref={"escrow_uid": "0xb"})

    filtered = await client.list_reservations(escrow_uid="0xb")
    unfiltered = await client.list_reservations()

    assert [row["capacity_reservation_id"] for row in filtered] == [second["capacity_reservation_id"]]
    assert sorted(row["capacity_reservation_id"] for row in unfiltered) == sorted(
        [first["capacity_reservation_id"], second["capacity_reservation_id"]]
    )


async def test_a_reservation_list_whose_query_was_changed_after_signing_is_refused(
    authority: SiteAuthority,
):
    """The signature covers the query as sent, so a list read for one state that
    arrives asking for another is an invalid proof, refused signed over the read
    the client sent."""

    client = authority.client(transport=_QueryRewriting(authority.transport(), b"state=released"))

    with pytest.raises(SiteCapacityClientError) as refused:
        await client.list_reservations(state="reserved")

    # An answer the client cannot verify raises a subclass instead.
    assert type(refused.value) is SiteCapacityClientError
    assert refused.value.status_code == 401
    assert str(refused.value) == "Invalid request proof"


async def test_an_exact_retry_of_a_rerun_route_reaches_its_handler(authority: SiteAuthority):
    """A reserve re-runs on an exact retry, answering the reservation its placement
    key names in its current state: here released, which only the handler could
    answer, since the reserve itself answered it held."""

    site = await _with_capacity(authority)
    client = site.client()
    reserved = await client.reserve(placement_key="placement-1", claim=CLAIM, request_id="reserve-1")
    await client.release(capacity_reservation_id=reserved["capacity_reservation_id"])

    retried = await client.reserve(placement_key="placement-1", claim=CLAIM, request_id="reserve-1")

    assert reserved["state"] != "released"
    assert retried["capacity_reservation_id"] == reserved["capacity_reservation_id"]
    assert retried["state"] == "released"


async def test_an_exact_retry_of_a_recorded_route_is_answered_with_its_recorded_outcome(
    authority: SiteAuthority,
):
    """A resource declaration replaces the whole declaration, so its exact retry is
    answered with the outcome recorded for it and never dispatched: a later
    declaration stands."""

    client = authority.admin_client()
    declared = await client.register_resource(
        HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID, request_id="declare-1"
    )
    await client.register_resource(HOST_ID, pool_id=POOL_ID, total_units=4, host_id=HOST_ID)

    retried = await client.register_resource(
        HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID, request_id="declare-1"
    )

    assert retried == declared
    assert declared["capacity"] == {"units": 8}
    assert [resource["capacity"] for resource in await client.list_resources()] == [{"units": 4}]
