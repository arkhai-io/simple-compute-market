"""The provisioning service's own stores stamp and decide by the process's time source.

Library integration: each store over a real SQLite database the service's
migration chain built, with the process source injected and held, so every
time a store writes or compares is the source's and none the wall clock's or
the database's.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import Ed25519Signer
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from market_site.events import lease_ended_draft

from compute_provisioning_service.db.database import migrate_database
from compute_provisioning_service.db.models import LeaseEndReport
from compute_provisioning_service.services.operator_events import (
    event_catalogue,
    event_recorder,
)

#: The instant the injected source starts at.
START = 1794821400


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    """The process time source, injected at ``START``; a test sets it forward."""
    before = injected_time.installed()
    installed = InjectedTime(start=START)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


@pytest.fixture
def sessions(tmp_path) -> sessionmaker[Session]:
    engine = create_engine(f"sqlite:///{tmp_path / 'provisioning.db'}")
    migrate_database(engine)
    return sessionmaker(bind=engine)


def _utc(instant: int) -> datetime:
    return datetime.fromtimestamp(instant, timezone.utc)


def _stored(value: datetime) -> datetime:
    """A stored time as the UTC instant it denotes: SQLite returns it naive."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def test_a_lease_end_s_signed_report_is_kept_at_the_source_s_instant(
    sessions: sessionmaker[Session], source: InjectedTime
):
    """The report's age, which its retention counts, is the source's."""
    recorder = event_recorder(event_catalogue(Ed25519Signer(b"\x11" * 32)), instance="site-west")
    payload = {
        "version": 1, "kind": "lease_ended", "event_id": "end-1",
        "capacity_reservation_id": "reservation-1", "site_id": "site-west",
        "effective_at": START, "source_state": "leased", "cause": "release", "reason": None,
        "caller": None, "claimed_deadline": None, "deadline_phase": None,
    }
    source.set(START + 10)
    with sessions.begin() as db:
        recorder.record(db, lease_ended_draft(payload, transition_key="end"))

    with sessions() as db:
        assert _stored(db.get(LeaseEndReport, "end-1").created_at) == _utc(START + 10)

