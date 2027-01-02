"""The site's replay store is durable, and outlives the process admitting through it.

An authority restarting inside the skew still refuses a request ID its earlier
process admitted, and still answers a recorded route's exact retry with the outcome
it kept: the store is a table in the authority's own SQLite database, not process
memory. Library integration: each process is a fresh core and application over the
same ledger and replay databases, reached through a fresh caller.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from market_authenticated_requests import REPLAY_TABLE
from market_signed_http import RefusalError

from .site_authority import (
    SiteAuthority,
    declare,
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
    await first.caller().call("snapshot", request_id="read-1")

    with closing(sqlite3.connect(first.replay_database)) as connection:
        reserved = connection.execute(f"SELECT request_id FROM {REPLAY_TABLE}").fetchall()

    assert reserved == [("read-1",)]


async def test_a_request_id_reused_after_a_restart_is_refused(tmp_path: Path, first: SiteAuthority):
    await declare(first.caller(), 8, request_id="declare-1")
    restarted = _restarted(tmp_path, first).caller()

    with pytest.raises(RefusalError) as refused:
        await declare(restarted, 4, request_id="declare-1")

    assert refused.value.unverified is None
    assert refused.value.status == 409
    assert [resource["capacity"] for resource in (await restarted.call("list_resources"))["resources"]] == [{"units": 8}]


async def test_a_recorded_outcome_answers_its_exact_retry_after_a_restart(tmp_path: Path, first: SiteAuthority):
    caller = first.caller()
    declared = await declare(caller, 8, request_id="declare-1")
    await declare(caller, 4)
    restarted = _restarted(tmp_path, first).caller()

    retried = await declare(restarted, 8, request_id="declare-1")

    assert retried == declared
    assert [resource["capacity"] for resource in (await restarted.call("list_resources"))["resources"]] == [{"units": 4}]
