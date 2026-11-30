"""The site's replay store is durable, and outlives the process admitting through it.

An authority restarting inside the skew still refuses a request ID its earlier
process admitted, and still answers a recorded route's exact retry with the outcome
it kept: the store is a table in the authority's own SQLite database, not process
memory. Library integration: each process is a fresh core and application over the
same ledger and replay databases, reached through a fresh typed client.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from market_authenticated_requests import REPLAY_TABLE
from market_site_client import SiteCapacityAdminClientError

from .site_authority import (
    HOST_ID,
    POOL_ID,
    SiteAuthority,
    migrated_ledger,
    migrated_replay_database,
    open_ledger,
    start_authority,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("source")]


@pytest.fixture
def first(tmp_path: Path) -> SiteAuthority:
    return start_authority(
        migrated_ledger(tmp_path / "ledger.sqlite3"),
        migrated_replay_database(tmp_path / "replay.sqlite3"),
    )


def _restarted(tmp_path: Path, first: SiteAuthority) -> SiteAuthority:
    return start_authority(open_ledger(tmp_path / "ledger.sqlite3"), first.replay_database)


async def test_an_admitted_request_is_reserved_in_the_replay_database(first: SiteAuthority):
    await first.client().snapshot(request_id="read-1")

    with closing(sqlite3.connect(first.replay_database)) as connection:
        reserved = connection.execute(f"SELECT request_id FROM {REPLAY_TABLE}").fetchall()

    assert reserved == [("read-1",)]


async def test_a_request_id_reused_after_a_restart_is_refused(tmp_path: Path, first: SiteAuthority):
    await first.admin_client().register_resource(
        HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID, request_id="declare-1"
    )
    restarted = _restarted(tmp_path, first)
    client = restarted.admin_client()

    with pytest.raises(SiteCapacityAdminClientError) as refused:
        await client.register_resource(
            HOST_ID, pool_id=POOL_ID, total_units=4, host_id=HOST_ID, request_id="declare-1"
        )

    # An answer the client cannot verify raises a subclass instead.
    assert type(refused.value) is SiteCapacityAdminClientError
    assert refused.value.status_code == 409
    assert [resource["capacity"] for resource in await client.list_resources()] == [{"units": 8}]


async def test_a_recorded_outcome_answers_its_exact_retry_after_a_restart(tmp_path: Path, first: SiteAuthority):
    client = first.admin_client()
    declared = await client.register_resource(
        HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID, request_id="declare-1"
    )
    await client.register_resource(HOST_ID, pool_id=POOL_ID, total_units=4, host_id=HOST_ID)
    restarted = _restarted(tmp_path, first).admin_client()

    retried = await restarted.register_resource(
        HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID, request_id="declare-1"
    )

    assert retried == declared
    assert [resource["capacity"] for resource in await restarted.list_resources()] == [{"units": 4}]
