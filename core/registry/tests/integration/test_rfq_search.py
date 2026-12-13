"""The values RFQ search narrows by, written at create and rebuilt under the
current declaration.

Library integration over the registry's RFQ service module and its search
storage, against a database the registry's migration chain built, on SQLite and
PostgreSQL through the ``dialect`` fixture, with the clock held by an injected
time source. What a case seeds it seeds through the service module; what it
checks it reads back from the database, since no route serves the search values.
"""

from __future__ import annotations

import copy
import json
import math
from datetime import datetime

import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import Ed25519Signer, TrustedIdentitySet, principal_text
from registry_client import sign_registry_request
from sqlalchemy import inspect, select, text, update
from sqlalchemy.orm import Session

from core_registry.api.filter_spec import get_loaded_spec
from core_registry.db.models import Rfq, RfqSearchState, RfqSearchValue
from core_registry.rfq_administration import RfqAdministration
from core_registry.rfq_declaration import RfqDeclaration, current_rfq_declaration, derive_rfq_declaration
from core_registry.rfq_search import RfqSearch, search_rows
from core_registry.rfqs import RfqLimits, Rfqs

T = 1_794_822_300
DAY = 86_400
OWNER = Ed25519Signer(bytes(range(40, 72)))
#: An integer listing property no shipped filter specification declares.
ADDED_REQUIREMENT = "cooling_kw"

#: An RFQ stating a value at most of the shipped declaration's filter paths, and
#: the rows it yields under that declaration.
EXAMPLE_RFQ = {
    "requirements": {"gpu_model": "H100", "gpu_count": 8, "sla": 99.5, "static_ip": True},
    "node_count": 100,
    "regions": ["DE", "150", "eu-central-1"],
    "start_window": {"earliest": "2027-01-01T00:00:00Z", "latest": "2027-02-01T00:00:00Z"},
    "term_seconds": 15552000,
    "target_rate": {"amount": "18.50", "asset": "USD", "period": "hour"},
    "note": "Deposits by arrangement.",
}
EXAMPLE_ROWS = {
    ("$.requirements.gpu_model", "H100", None, None),
    ("$.requirements.gpu_count", None, 8.0, None),
    ("$.requirements.sla", None, 99.5, None),
    ("$.requirements.static_ip", "true", 1.0, None),
    ("$.node_count", None, 100.0, None),
    ("$.regions[*]", "DE", None, None),
    ("$.regions[*]", "150", None, None),
    ("$.regions[*]", "eu-central-1", None, None),
    ("$.start_window.latest", None, None, datetime(2027, 2, 1)),
    ("$.term_seconds", None, 15552000.0, None),
    ("$.target_rate.amount", None, 18.5, None),
    ("$.target_rate.asset", "USD", None, None),
    ("$.target_rate.period", "hour", None, None),
}
#: An RFQ stating an integer and a decimal beyond binary64's range.
BEYOND_BINARY64 = {
    "requirements": {"gpu_count": int("1" + "0" * 309)},
    "target_rate": {"amount": "1" + "0" * 309, "asset": "USD", "period": "hour"},
}

_values = RfqSearchValue.__table__
_state = RfqSearchState.__table__


@pytest.fixture(autouse=True)
def held_time():
    before = injected_time.installed()
    source = InjectedTime(start=T)
    injected_time.install(source)
    yield source
    injected_time.install(before)


def _service(session: Session, declaration: RfqDeclaration | None = None) -> Rfqs:
    return Rfqs(
        session,
        declaration=declaration or current_rfq_declaration(),
        limits=RfqLimits(max_horizon_seconds=90 * DAY, max_open_per_principal=1_000),
        registry="test-registry",
    )


def _create(session: Session, registry_authority, document: dict, declaration: RfqDeclaration | None = None) -> str:
    body = json.dumps(document).encode()
    record = sign_registry_request(
        signer=OWNER,
        role="buyer",
        method="POST",
        path="/rfqs",
        body=body,
        audience=TrustedIdentitySet(identities=(registry_authority.identity,)),
    ).record
    created = _service(session, declaration).create(owner=principal_text(OWNER.identity), body=body, record=record)
    return created["rfq_id"]


def _rows(session: Session, rfq_id: str | None = None) -> set[tuple]:
    query = select(_values.c.path, _values.c.text_value, _values.c.number_value, _values.c.instant_value)
    if rfq_id is not None:
        query = query.where(_values.c.rfq_id == rfq_id)
    return {tuple(row) for row in session.execute(query)}


def _marker(session: Session) -> str | None:
    return session.execute(select(_state.c.declaration_etag)).scalar_one()


def _mark(session: Session, etag: str | None) -> None:
    """Set the marker as a registry started under another declaration, or never
    started since the upgrade, leaves it: service-internal state no route sets."""
    session.execute(update(_state).values(declaration_etag=etag))
    session.commit()


def _schema(engine) -> dict[str, list[tuple[str, str]]]:
    """Every table's columns, by name and type."""
    inspector = inspect(engine)
    return {
        table: [(column["name"], str(column["type"])) for column in inspector.get_columns(table)]
        for table in inspector.get_table_names()
    }


def _with_added_requirement() -> RfqDeclaration:
    """The declaration a filter specification adding the integer listing property
    ``cooling_kw`` yields."""
    spec = get_loaded_spec()
    shape = copy.deepcopy(spec.listing_shape)
    shape["properties"]["listing_resource"]["properties"][ADDED_REQUIREMENT] = {"type": "integer", "minimum": 0}
    return derive_rfq_declaration(spec.model_copy(update={"listing_shape": shape}))


# -- At create -------------------------------------------------------------------


def test_a_create_writes_the_values_each_filter_path_yields(registry_authority, db_sessions) -> None:
    with db_sessions() as session:
        rfq_id = _create(session, registry_authority, EXAMPLE_RFQ)

        assert _rows(session, rfq_id) == EXAMPLE_ROWS
        assert not any(path == "$.start_window.earliest" for path, *_ in _rows(session))


def test_a_create_stating_values_beyond_binary64_keeps_infinities(registry_authority, db_sessions) -> None:
    with db_sessions() as session:
        rfq_id = _create(session, registry_authority, BEYOND_BINARY64)

        rows = _rows(session, rfq_id)
        assert ("$.requirements.gpu_count", None, math.inf, None) in rows
        assert ("$.target_rate.amount", None, math.inf, None) in rows


class _StopsBeforeCommit(Session):
    """A session whose commit never lands, as when the registry stops inside the
    creating transaction; it notes the search values its transaction holds then."""

    held_at_commit: set[tuple] | None = None

    def commit(self) -> None:
        self.held_at_commit = _rows(self)
        raise ConnectionError("the registry stopped before the create committed")


def test_a_create_that_never_commits_leaves_no_search_value(registry_authority, db_engine, db_sessions) -> None:
    with _StopsBeforeCommit(bind=db_engine) as session:
        with pytest.raises(ConnectionError):
            _create(session, registry_authority, EXAMPLE_RFQ)
        # The values were written in the creating transaction, and go with it.
        assert session.held_at_commit == EXAMPLE_ROWS
        session.rollback()

    with db_sessions() as session:
        assert session.query(Rfq).count() == 0
        assert _rows(session) == set()


# -- The rebuild -----------------------------------------------------------------


def _every_state(session: Session, registry_authority, held_time) -> dict[str, str]:
    """An open, a closed, an expired and a taken-down RFQ, each stating values."""
    owner = principal_text(OWNER.identity)
    created = {
        state: _create(session, registry_authority, {"regions": [region], "node_count": count, **extra})
        for state, region, count, extra in (
            ("open", "DE", 1, {}),
            ("closed", "FR", 2, {}),
            ("expired", "JP", 3, {"respond_by": "2026-11-16T12:00:00Z"}),
            ("taken_down", "US", 4, {}),
        )
    }
    _service(session).close(created["closed"], owner=owner, replacement=None)
    RfqAdministration(session).take_down(created["taken_down"])
    held_time.set(T + 2 * DAY)
    return created


@pytest.mark.parametrize("marker", [None, "0" * 64], ids=["never-built", "another-declaration"])
def test_a_stale_marker_rebuilds_every_stored_rfq_and_records_the_declaration(
    registry_authority, db_sessions, held_time, marker
) -> None:
    declaration = current_rfq_declaration()
    with db_sessions() as session:
        created = _every_state(session, registry_authority, held_time)
        expected = {rfq_id: _rows(session, rfq_id) for rfq_id in created.values()}
        session.execute(_values.delete())
        _mark(session, marker)

        rebuilt = RfqSearch(session, declaration).rebuild_if_stale()

        assert rebuilt == 4
        assert {rfq_id: _rows(session, rfq_id) for rfq_id in created.values()} == expected
        assert all(expected.values())
        assert _marker(session) == declaration.etag


def test_a_current_marker_changes_no_row(registry_authority, db_sessions) -> None:
    declaration = current_rfq_declaration()
    with db_sessions() as session:
        _create(session, registry_authority, EXAMPLE_RFQ)
        _mark(session, declaration.etag)
        before = session.execute(text("SELECT * FROM rfq_search_values ORDER BY id")).all()

        assert RfqSearch(session, declaration).rebuild_if_stale() is None

        assert session.execute(text("SELECT * FROM rfq_search_values ORDER BY id")).all() == before
        assert _marker(session) == declaration.etag


def test_a_rebuild_over_values_beyond_binary64_completes(registry_authority, db_sessions) -> None:
    with db_sessions() as session:
        rfq_id = _create(session, registry_authority, BEYOND_BINARY64)
        _mark(session, None)

        assert RfqSearch(session, current_rfq_declaration()).rebuild_if_stale() == 1

        assert ("$.requirements.gpu_count", None, math.inf, None) in _rows(session, rfq_id)


def test_a_declaration_reading_an_added_requirement_gains_its_rows_with_no_schema_change(
    registry_authority, db_engine, db_sessions
) -> None:
    extended = _with_added_requirement()
    path = f"$.requirements.{ADDED_REQUIREMENT}"
    with db_sessions() as session:
        rfq_id = _create(session, registry_authority, {"requirements": {ADDED_REQUIREMENT: 40}}, extended)
        # Built under the shipped declaration, which reads no such path.
        _mark(session, None)
        RfqSearch(session, current_rfq_declaration()).rebuild_if_stale()
        assert not any(row[0] == path for row in _rows(session, rfq_id))
        schema = _schema(db_engine)

        assert RfqSearch(session, extended).rebuild_if_stale() == 1

        assert (path, None, 40.0, None) in _rows(session, rfq_id)
        published = session.get(Rfq, rfq_id).published_request()
        assert _rows(session, rfq_id) == set(search_rows(published, extended.filters))
        assert _marker(session) == extended.etag
    assert _schema(db_engine) == schema
