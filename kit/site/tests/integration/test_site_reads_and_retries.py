"""The site's query reads and exact retries under the admission core.

Library integration over a real ledger and a real SQLite replay store, through the
authority's caller: the reads whose query decides their answer, a query changed between
the caller's signature and the site, and how each kind of route answers an exact
retry of a request it has admitted.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from market_signed_http import RefusalError

from .site_authority import (
    CLAIM,
    SiteAuthority,
    declare,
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
    await declare(site.caller(), 8)
    return site


class _QueryRewriting(httpx.AsyncBaseTransport):
    """An intermediary that replaces each request's query after the caller signed
    it."""

    def __init__(self, inner: httpx.AsyncBaseTransport, query: bytes) -> None:
        self._inner = inner
        self._query = query

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.url = request.url.copy_with(query=self._query)
        return await self._inner.handle_async_request(request)


async def test_the_event_feed_is_read_with_its_query(authority: SiteAuthority):
    site = await _with_capacity(authority)
    caller = site.caller()
    await caller.call("reserve", placement_key="placement-1", claim=CLAIM)
    every = await caller.call("events_after", after=0)

    page = await caller.call("events_after", after=0, limit=1)

    assert len(every["events"]) > 1
    assert page["events"] == every["events"][:1]
    assert page["latest_version"] == every["latest_version"]


async def test_reservations_are_listed_with_and_without_a_filter(authority: SiteAuthority):
    site = await _with_capacity(authority)
    caller = site.caller()
    first, second = [
        (await caller.call("reserve", placement_key=key, claim=CLAIM, deal_ref={"escrow_uid": escrow}))[
            "reservation"
        ]["capacity_reservation_id"]
        for key, escrow in (("placement-1", "0xa"), ("placement-2", "0xb"))
    ]

    filtered = await caller.call("list_reservations", escrow_uid="0xb")
    unfiltered = await caller.call("list_reservations")

    assert [row["capacity_reservation_id"] for row in filtered["reservations"]] == [second]
    assert sorted(row["capacity_reservation_id"] for row in unfiltered["reservations"]) == sorted(
        [first, second]
    )


async def test_a_reservation_list_whose_query_was_changed_after_signing_is_refused(
    authority: SiteAuthority,
):
    """The signature covers the query as sent, so a list read for one state that
    arrives asking for another is an invalid proof, refused signed over the read
    the caller sent."""

    caller = authority.caller(transport=_QueryRewriting(authority.transport(), b"state=released"))

    with pytest.raises(RefusalError) as refused:
        await caller.call("list_reservations", state="reserved")

    assert refused.value.unverified is None
    assert refused.value.status == 401
    assert refused.value.reason == "Invalid request proof"


async def test_an_exact_retry_of_a_rerun_route_reaches_its_handler(authority: SiteAuthority):
    """A reserve re-runs on an exact retry, answering the reservation its placement
    key names in its current state: here released, which only the handler could
    answer, since the reserve itself answered it held."""

    site = await _with_capacity(authority)
    caller = site.caller()
    reserve = {"placement_key": "placement-1", "claim": CLAIM, "request_id": "reserve-1"}
    reserved = (await caller.call("reserve", **reserve))["reservation"]
    await caller.call("release", capacity_reservation_id=reserved["capacity_reservation_id"])

    retried = (await caller.call("reserve", **reserve))["reservation"]

    assert reserved["state"] != "released"
    assert retried["capacity_reservation_id"] == reserved["capacity_reservation_id"]
    assert retried["state"] == "released"


async def test_an_exact_retry_of_a_recorded_route_is_answered_with_its_recorded_outcome(
    authority: SiteAuthority,
):
    """A resource declaration replaces the whole declaration, so its exact retry is
    answered with the outcome recorded for it and never dispatched: a later
    declaration stands."""

    caller = authority.caller()
    declared = await declare(caller, 8, request_id="declare-1")
    await declare(caller, 4)

    retried = await declare(caller, 8, request_id="declare-1")

    assert retried == declared
    assert declared["capacity"] == {"units": 8}
    assert [resource["capacity"] for resource in (await caller.call("list_resources"))["resources"]] == [{"units": 4}]
