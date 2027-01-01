"""Revoking a key by its conditional write, on a session its caller gives.

Library integration on SQLite and on PostgreSQL: the write against the test's
database on a session of the test's own, one revocation after another. A revoke
and its repeat keep the first revocation time and log one line; an unknown key
is reported absent. The route's revocation, on the issuance engine, is
``test_api_keys.py``'s and ``test_api_key_issuance_races.py``'s.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import UTC, datetime

import injected_time
import pytest
from injected_time import InjectedTime
from sqlalchemy import select

from core_registry.api.api_key_auth import mint_api_key
from core_registry.db.models import ApiKey
from core_registry.key_records import log_revocation, set_revocation_time


@pytest.fixture
def clock() -> Iterator[InjectedTime]:
    """The process time source, injected and moved by the test, so a repeat
    would write a time of its own."""
    before = injected_time.installed()
    installed = InjectedTime(start=1_797_000_000)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


def revoke_once(db, *, key_id: int) -> bool:
    """One revocation as the service makes it: the conditional write, its
    commit, then its log line. Whether the key exists."""
    revocation = set_revocation_time(db, key_id=key_id)
    db.commit()
    log_revocation(revocation)
    return revocation.exists


def _utc(instant: datetime) -> datetime:
    return instant.replace(tzinfo=UTC) if instant.tzinfo is None else instant


def test_a_revoke_and_its_repeat_keep_the_first_time_and_log_one_line(
    db_session, clock, caplog
):
    caplog.set_level(logging.INFO, logger="core_registry.api.api_key_auth")
    _, key = mint_api_key(db_session, name="storefront-a", scope="write")
    first_time = clock.now()

    revoked = revoke_once(db_session, key_id=key.id)
    clock.set(first_time + 60)
    repeated = revoke_once(db_session, key_id=key.id)

    assert (revoked, repeated) == (True, True)
    stored = db_session.scalar(select(ApiKey.revoked_at).where(ApiKey.id == key.id))
    assert _utc(stored) == datetime.fromtimestamp(first_time, UTC)
    assert [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("[API_KEY] revoked")
    ] == [f"[API_KEY] revoked key id={key.id} name=storefront-a"]


def test_an_unknown_key_is_reported_absent(db_session):
    assert revoke_once(db_session, key_id=9999) is False
