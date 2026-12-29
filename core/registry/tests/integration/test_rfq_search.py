"""RFQ search narrowed in the database: the values written at create and
rebuilt under the current declaration, and the candidates a search narrows to.

Library integration over the registry's RFQ service module and its search
storage, against a database the registry's migration chain built, on SQLite and
PostgreSQL through the ``dialect`` fixture, with the clock held by an injected
time source. What a case seeds it seeds through the service module, but for the
generated corpus, whose bodies include values no current declaration admits and
are stored as rows for the rebuild to project; what it checks it reads back from
the database or the service, since no route serves the search values.

The rebuild at startup is application integration: the registry started through
its own lifespan over the case's database, with RFQs on or off, and searched
through the typed client.

The narrowing's one property is the superset: every open RFQ the filter
evaluator passes is a candidate. It is proven over a corpus of RFQ bodies and
searches generated under a fixed seed, against the evaluator itself. What the
narrowing saves is counted, not timed: the bodies a search hands the evaluator,
through a spy on the evaluator the service is given.
"""

from __future__ import annotations

import copy
import json
import logging
import math
import random
from datetime import datetime, timedelta

import httpx
import injected_time
import pytest
import yaml
from injected_time import InjectedTime
from market_identity import Ed25519Signer, TrustedIdentitySet, principal_text
from registry_client import RegistryClient, sign_registry_request
from sqlalchemy import inspect, select, text, update
from sqlalchemy.orm import Session

from core_registry.api import filter_spec
from core_registry.api.filter_eval import FilterParamError, build_criteria, evaluate_all
from core_registry.api.filter_spec import get_loaded_spec
from core_registry.config import Settings
from core_registry.db.models import Rfq, RfqSearchState, RfqSearchValue, utcnow
from core_registry.main import app, lifespan
from core_registry.rfq_administration import RfqAdministration
from core_registry.rfq_declaration import (
    MAX_REQUIREMENT_NAME_LENGTH,
    RfqDeclaration,
    current_rfq_declaration,
    derive_rfq_declaration,
)
from core_registry.rfq_search import RfqSearch, search_rows, text_key
from core_registry.rfqs import RfqLimits, Rfqs
from tests.integration.conftest import configure_startup, full_app, new_keyset_text, served

T = 1_794_822_300
DAY = 86_400
OWNER = Ed25519Signer(bytes(range(40, 72)))
RESPONDENT = Ed25519Signer(bytes(range(80, 112)))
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


def _service(session: Session, declaration: RfqDeclaration | None = None, **collaborators) -> Rfqs:
    return Rfqs(
        session,
        declaration=declaration or current_rfq_declaration(),
        limits=RfqLimits(max_horizon_seconds=90 * DAY, max_open_per_principal=1_000),
        registry="test-registry",
        **collaborators,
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


def _with_added_requirement(name: str = ADDED_REQUIREMENT) -> RfqDeclaration:
    """The declaration a filter specification adding the integer listing property
    ``name``, ``cooling_kw`` unless named, yields."""
    spec = get_loaded_spec()
    shape = copy.deepcopy(spec.listing_shape)
    shape["properties"]["listing_resource"]["properties"][name] = {"type": "integer", "minimum": 0}
    return derive_rfq_declaration(spec.model_copy(update={"listing_shape": shape}))


#: The seed a long text is drawn under, fixed so a failure reproduces.
LONG_TEXT_SEED = 20261213


def _with_unbounded_asset() -> RfqDeclaration:
    """The declaration a filter specification whose asking-rate asset is any
    string yields: its RFQs' ``target_rate.asset`` has no length bound."""
    spec = get_loaded_spec()
    shape = copy.deepcopy(spec.listing_shape)
    shape["properties"]["pricing"]["properties"]["asking_rate"]["properties"]["asset"] = {"type": "string"}
    return derive_rfq_declaration(spec.model_copy(update={"listing_shape": shape}))


def _long_text(length: int = 4_000) -> str:
    """Letters and digits drawn under a fixed seed, so the text does not
    compress below a PostgreSQL index entry's limit, about 2.7 KB."""
    rng = random.Random(LONG_TEXT_SEED)
    return "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789") for _ in range(length))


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


def test_a_requirement_with_the_longest_name_is_stored_and_found(registry_authority, db_sessions) -> None:
    """The longest name a requirement can carry yields a path the path column
    holds on either database, and a search by it finds the RFQ stating it."""
    name = "c" * MAX_REQUIREMENT_NAME_LENGTH
    extended = _with_added_requirement(name)
    path = f"$.requirements.{name}"
    with db_sessions() as session:
        stating = _create(session, registry_authority, {"requirements": {name: 40}}, extended)
        _create(session, registry_authority, {"requirements": {name: 5}}, extended)

        assert (path, None, 40.0, None) in _rows(session, stating)
        found = _service(session, extended).search({f"{name}_min": "40"}, etag=None, limit=50, offset=0)
        assert [item["rfq_id"] for item in found["items"]] == [stating] and found["count"] == 1


def test_a_text_value_beyond_an_index_entry_is_stored_found_and_rebuilt(registry_authority, db_sessions) -> None:
    """A text a filter reads longer than a PostgreSQL index entry holds is kept,
    keyed, on either database: the create, a search by it and a rebuild over it
    all complete."""
    unbounded = _with_unbounded_asset()
    asset = _long_text()

    def rate(stated: str) -> dict:
        return {"target_rate": {"amount": "18.50", "asset": stated, "period": "hour"}}

    with db_sessions() as session:
        stating = _create(session, registry_authority, rate(asset), unbounded)
        _create(session, registry_authority, rate("USD"), unbounded)

        def found() -> list[str]:
            answer = _service(session, unbounded).search({"target_rate_asset": asset}, etag=None, limit=50, offset=0)
            assert answer["count"] == len(answer["items"])
            return [item["rfq_id"] for item in answer["items"]]

        keyed = select(_values.c.text_key).where(_values.c.rfq_id == stating, _values.c.text_value == asset)
        assert session.execute(keyed).scalar_one() == text_key(asset)
        assert found() == [stating]

        _mark(session, None)
        assert RfqSearch(session, unbounded).rebuild_if_stale() == 2

        assert ("$.target_rate.asset", asset, None, None) in _rows(session, stating)
        assert found() == [stating]


def test_a_stored_region_utf_8_cannot_encode_has_no_value_and_is_rebuilt_and_found(db_sessions) -> None:
    """A region holding a lone surrogate, which a create refuses but a stored
    RFQ's body may hold escaped, has no search value on either database: a
    rebuild over such RFQs completes, and a search finds an RFQ stating one by
    the region it states beside it."""
    now = utcnow()
    bodies = {
        "beside": {"regions": ["\ud800", "DE"], "node_count": 1},
        "alone": {"regions": ["\udfff"], "node_count": 2},
    }
    with db_sessions() as session:
        for index, (rfq_id, body) in enumerate(bodies.items()):
            session.add(
                Rfq(
                    rfq_id=rfq_id,
                    owner_principal=principal_text(OWNER.identity),
                    buyer_reference=f"br-{rfq_id}",
                    body=json.dumps(body),
                    respond_by=now + timedelta(days=10),
                    latest_respond_by=now + timedelta(days=90),
                    version=1,
                    created_at=now - timedelta(seconds=index),
                )
            )
        session.commit()

        _mark(session, None)
        assert RfqSearch(session, current_rfq_declaration()).rebuild_if_stale() == 2

        assert {rfq_id: _rows(session, rfq_id) for rfq_id in bodies} == {
            "beside": {("$.regions[*]", "DE", None, None), ("$.node_count", None, 1.0, None)},
            "alone": {("$.node_count", None, 2.0, None)},
        }
        found = _service(session).search({"region": "DE"}, etag=None, limit=50, offset=0)
        assert [item["rfq_id"] for item in found["items"]] == ["beside"] and found["count"] == 1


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


# -- The superset ------------------------------------------------------------------

#: The corpus's and the searches' seed, fixed so a failure reproduces.
SEED = 20261213
CORPUS_SIZE = 80
SEARCHES = 400
HUGE = "1" + "0" * 309

#: What a generated RFQ may state at each field, each kept or left out at random:
#: values the declaration admits, values beside the bounds searched, magnitudes
#: beyond 64 bits and beyond binary64, a boolean where a number is read, and values
#: of a type the filter reading them does not compare -- a body stored under
#: another declaration, which only a rebuild projects.
_STATED = {
    ("requirements", "gpu_model"): ["H100", "B300", "A100", 7, True],
    ("requirements", "static_ip"): [True, False, 1, 0, 1.0, "true", 2],
    ("requirements", "gpu_count"): [0, 1, 8, 9, -1, 2**64 + 1, int(HUGE), -int(HUGE), 8.0, 8.5, True, "8"],
    ("requirements", "sla"): [85.0, 90.0, 99.5, 99.9, 1e308, -1e308, 90, "high", False],
    ("node_count",): [1, 4, 100, 10**20, "many"],
    ("term_seconds",): [3600, 15552000, 2**63, 3600.0],
    ("regions",): [["DE"], ["150"], ["FR", "JP"], ["eu-central-1"], ["001"], ["US", "019"], [5], "DE"],
    ("start_window",): [
        {"earliest": "2027-01-01T00:00:00Z", "latest": "2027-01-15T00:00:00Z"},
        {"latest": "2027-02-01T00:00:00Z"},
        {"latest": "2027-01-15T00:00:00.000001Z"},
        {"earliest": "2027-01-01T00:00:00Z"},
        {"latest": "2027-01-15T00:00:00+01:00"},
        {"latest": "soon"},
        {"latest": 1_800_000_000},
    ],
    ("target_rate", "amount"): ["18.00", "18.000000000000000001", "17.999999999999999999", "20.00", HUGE, 18, "NaN"],
    ("target_rate", "asset"): ["USD", "EUR"],
}

#: What a generated search may ask of each filter: URL sugar and set forms,
#: inclusive and exclusive bounds, bounds beyond 64 bits and beyond binary64, a
#: NaN and the infinities, decimals beside a bound, and ``on_missing`` overridden
#: both ways.
_ASKED = {
    "gpu_model": ["H100", "B300", "in:[H100,A100]", "in:[]"],
    "static_ip": ["true", "false"],
    "gpu_count": ["8", "0", "9", str(2**64), HUGE, "-" + HUGE, "range:(8,9]", "range:[,8)"],
    "gpu_count_min": ["8", "1", str(2**64), "-" + HUGE, HUGE, "range:(18446744073709551616,)"],
    "sla": ["90", "99.5", "1e308", "inf", "nan", "range:(85,99.9)", "range:[99.5,99.5]"],
    "sla_min": ["90.0", "99.9", "-inf", "nan", "1e308", "range:(90,)"],
    "node_count": ["4", "100", "range:(1,100)"],
    "node_count_min": ["4", str(10**20)],
    "term_seconds": ["3600", "range:(3600,]"],
    "region": ["DE", "150", "001", "eu-central-1", "FR", "019", "in:[US,DE]"],
    "start_from": [
        "2027-01-15T00:00:00Z",
        "2027-02-01T00:00:00Z",
        "range:(2027-01-15T00:00:00Z,2027-02-01T00:00:00Z)",
    ],
    "target_rate": ["18.000000000000000001", "18", "17.999999999999999999", HUGE, "range:(18,20]"],
    "target_rate_max": ["18", "20.00", HUGE],
    "strict.start_from": ["true", "false"],
    "strict.gpu_count": ["false"],
    "strict.region": ["false"],
    "strict.target_rate": ["false"],
    "strict.static_ip": ["false"],
}


def _generated_body(rng: random.Random) -> dict:
    body: dict = {}
    for path, choices in _STATED.items():
        if rng.random() < 0.6:
            target = body
            for key in path[:-1]:
                target = target.setdefault(key, {})
            target[path[-1]] = copy.deepcopy(rng.choice(choices))
    if "target_rate" in body:
        body["target_rate"].setdefault("asset", "USD")
        body["target_rate"]["period"] = "hour"
    return body


def _generated_search(rng: random.Random) -> dict[str, str]:
    asked = {name: rng.choice(_ASKED[name]) for name in rng.sample(sorted(_ASKED), rng.randint(1, 3))}
    if "target_rate" in asked or "target_rate_max" in asked:
        asked |= {"target_rate_asset": rng.choice(["USD", "EUR"]), "target_rate_period": "hour"}
    return asked


def _store_corpus(session: Session, rng: random.Random) -> None:
    """The generated bodies as stored RFQs, some closed or past their deadline,
    created over a few seconds so some tie on ``created_at``; stored as rows,
    since some state values no declaration admits."""
    now = utcnow()
    for index in range(CORPUS_SIZE):
        created = now - timedelta(seconds=rng.randint(0, 5))
        ended = rng.random() < 0.15
        session.add(
            Rfq(
                rfq_id=f"rfq-{index:03d}",
                owner_principal=principal_text(OWNER.identity),
                buyer_reference=f"br-{index:03d}",
                body=json.dumps(_generated_body(rng)),
                respond_by=now + timedelta(days=-1 if rng.random() < 0.1 else 10),
                latest_respond_by=now + timedelta(days=90),
                version=1,
                closed_at=now if ended else None,
                ended_at=now if ended else None,
                created_at=created,
            )
        )
    session.commit()


def test_every_open_rfq_the_evaluator_passes_is_a_candidate(db_sessions) -> None:
    rng = random.Random(SEED)
    declaration = current_rfq_declaration()
    with db_sessions() as session:
        _store_corpus(session, rng)
        _mark(session, None)
        RfqSearch(session, declaration).rebuild_if_stale()
        now = utcnow()
        open_rfqs = list(session.scalars(select(Rfq).where(Rfq.open_at(now))))
        search = RfqSearch(session, declaration)

        searched = narrowed = 0
        for _ in range(SEARCHES):
            asked = _generated_search(rng)
            try:
                criteria = build_criteria(declaration.search_spec, asked)
            except FilterParamError:
                continue
            passing = {rfq.rfq_id for rfq in open_rfqs if evaluate_all(rfq.published_request(), criteria)}
            candidates = search.candidates(criteria, now)

            assert passing <= set(candidates), (asked, sorted(passing - set(candidates)))
            assert len(candidates) == len(set(candidates)) and set(candidates) <= {rfq.rfq_id for rfq in open_rfqs}
            searched += 1
            narrowed += len(candidates) < len(open_rfqs)

    # Enough of the generated searches compile, and the narrowing narrows, for
    # the property to say something.
    assert searched >= SEARCHES // 2
    assert narrowed >= searched // 2


# -- What a search evaluates ----------------------------------------------------------


class _CountingEvaluator:
    """The registry's filter evaluator, counting the bodies it is handed."""

    def __init__(self) -> None:
        self.evaluated: list[dict] = []

    def __call__(self, published: dict, criteria: list) -> bool:
        self.evaluated.append(published)
        return evaluate_all(published, criteria)


#: Open RFQs none of which states ``gpu_model`` ``B300``: other models, the right
#: one under no requirement at all, and none.
_NOT_B300 = [
    {"requirements": {"gpu_model": "H100"}},
    {"requirements": {"gpu_model": "A100", "gpu_count": 8}},
    {"regions": ["DE"], "note": "B300 preferred"},
    {},
]


def test_a_search_no_open_rfq_matches_evaluates_no_body(registry_authority, db_sessions) -> None:
    with db_sessions() as session:
        for index in range(20):
            _create(session, registry_authority, _NOT_B300[index % len(_NOT_B300)])
        spy = _CountingEvaluator()

        found = _service(session, evaluate=spy).search({"gpu_model": "B300"}, etag=None, limit=50, offset=0)

        assert found == {"items": [], "count": 0}
        assert spy.evaluated == []


def test_a_search_evaluates_the_bodies_of_the_rfqs_matching_it(registry_authority, db_sessions) -> None:
    with db_sessions() as session:
        for index in range(20):
            _create(session, registry_authority, _NOT_B300[index % len(_NOT_B300)])
        matching = {_create(session, registry_authority, {"requirements": {"gpu_model": "B300"}}) for _ in range(3)}
        spy = _CountingEvaluator()

        found = _service(session, evaluate=spy).search({"gpu_model": "B300"}, etag=None, limit=50, offset=0)

        assert {item["rfq_id"] for item in found["items"]} == matching and found["count"] == 3
        assert len(spy.evaluated) == 3
        assert all(body["requirements"] == {"gpu_model": "B300"} for body in spy.evaluated)


def test_a_search_without_filters_evaluates_nothing(registry_authority, db_sessions) -> None:
    with db_sessions() as session:
        for index in range(5):
            _create(session, registry_authority, _NOT_B300[index % len(_NOT_B300)])
        spy = _CountingEvaluator()

        found = _service(session, evaluate=spy).search({}, etag=None, limit=2, offset=1)

        assert found["count"] == 5 and len(found["items"]) == 2
        assert spy.evaluated == []


# -- At startup -------------------------------------------------------------------


@pytest.fixture
def start(tmp_path, monkeypatch, registry_database, registry_authority):
    """Configure the registry's startup, RFQs on with a keyset of the case's own
    unless it says otherwise."""

    def configure(*, rfqs_enabled: bool = True) -> None:
        configure_startup(
            tmp_path,
            monkeypatch,
            registry_database,
            registry_authority,
            rfqs_enabled=rfqs_enabled,
            introduction_custody_keyset=new_keyset_text() if rfqs_enabled else None,
        )

    return configure


@pytest.fixture
def served_spec(tmp_path):
    """Serve the shipped filter specification with the integer listing property
    ``cooling_kw`` added, as an operator's replacement file names it, restoring
    the configured one after."""

    def serve() -> None:
        raw = yaml.safe_load(filter_spec.resolve_spec_path().read_text(encoding="utf-8"))
        raw["listing_shape"]["properties"]["listing_resource"]["properties"][ADDED_REQUIREMENT] = {
            "type": "integer",
            "minimum": 0,
        }
        path = tmp_path / "extended-spec.yaml"
        path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        filter_spec.reset_cache(Settings(_env_file=None, REGISTRY_FILTER_SPEC_PATH=str(path)))

    yield serve
    filter_spec.reset_cache()


def _respondent(registry_authority) -> RegistryClient:
    return RegistryClient(
        "http://test",
        transport=served(full_app),
        signer=RESPONDENT,
        caller_role="buyer",
        expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
        registry_authority="test-registry",
    )


async def _search_ids(registry_authority, **filters) -> set[str]:
    """A search as a typed client makes one: under the ETag of the declaration it
    has just read."""
    async with _respondent(registry_authority) as client:
        declaration = await client.get_rfq_filter_spec()
        found = await client.search_rfqs(etag=declaration.etag, **filters)
    return {item.rfq_id for item in found.items}


async def test_a_registry_upgraded_with_rfqs_stored_builds_their_values_before_its_first_search(
    start, registry_authority, db_sessions, rfqs_offered, caplog
) -> None:
    """The revision leaves an upgraded database's RFQs with no search value and
    a marker naming no declaration (as ``test_migrations.py`` shows); startup
    builds them before serving, so the first filtered search finds each RFQ it
    matches, and a second start finds them current."""
    with db_sessions() as session:
        eight = _create(session, registry_authority, {"requirements": {"gpu_count": 8}, "regions": ["JP"]})
        four = _create(session, registry_authority, {"requirements": {"gpu_count": 4}, "regions": ["JP"]})
        sixteen = _create(session, registry_authority, {"requirements": {"gpu_count": 16}, "regions": ["JP"]})
        in_europe = _create(session, registry_authority, {"regions": ["FR"]})
        expected = {rfq_id: _rows(session, rfq_id) for rfq_id in (eight, four, sixteen, in_europe)}
        session.execute(_values.delete())
        _mark(session, None)
    start()
    etag = current_rfq_declaration().etag

    with caplog.at_level(logging.INFO, logger="core_registry.main"):
        async with lifespan(app):
            # Nothing has been requested yet: startup did this before serving.
            with db_sessions() as session:
                marker = _marker(session)
                built = {rfq_id: _rows(session, rfq_id) for rfq_id in expected}
            by_count = await _search_ids(registry_authority, gpu_count=8)
            by_region = await _search_ids(registry_authority, region="150")
        async with lifespan(app):
            pass

    assert marker == etag
    assert built == expected and all(built.values())
    # A seller offering eight GPUs meets each RFQ asking for at most eight.
    assert by_count == {eight, four}
    assert by_region == {in_europe}
    assert f"[STARTUP] RFQ search values rebuilt for 4 RFQ(s) under declaration {etag}" in caplog.messages
    assert f"[STARTUP] RFQ search values current under declaration {etag}" in caplog.messages


async def test_a_registry_restarted_under_a_replaced_specification_rebuilds_before_any_rfq_route_answers(
    start, registry_authority, db_sessions, rfqs_offered, served_spec
) -> None:
    """Values built under the shipped declaration read no ``cooling_kw``; a
    restart under a specification adding it records the new declaration before
    serving, and a search by that requirement finds the RFQ stating it."""
    extended = _with_added_requirement()
    path = f"$.requirements.{ADDED_REQUIREMENT}"
    with db_sessions() as session:
        cooled = _create(session, registry_authority, {"requirements": {ADDED_REQUIREMENT: 40}}, extended)
        _create(session, registry_authority, {"requirements": {ADDED_REQUIREMENT: 5}}, extended)
        _mark(session, None)
    start()
    async with lifespan(app):
        pass
    with db_sessions() as session:
        assert _marker(session) == current_rfq_declaration().etag != extended.etag
        assert not any(row[0] == path for row in _rows(session, cooled))
    served_spec()

    async with lifespan(app):
        # Nothing has been requested yet: startup did this before serving.
        with db_sessions() as session:
            marker = _marker(session)
            rows = _rows(session, cooled)
        found = await _search_ids(registry_authority, **{f"{ADDED_REQUIREMENT}_min": 40})

    assert marker == current_rfq_declaration().etag == extended.etag
    assert (path, None, 40.0, None) in rows
    assert found == {cooled}


async def test_a_registry_started_with_rfqs_off_leaves_the_search_values_as_they_were(
    start, registry_authority, db_sessions
) -> None:
    with db_sessions() as session:
        _create(session, registry_authority, EXAMPLE_RFQ)
        session.execute(_values.delete())
        _mark(session, "0" * 64)
    start(rfqs_enabled=False)

    async with lifespan(app):
        with db_sessions() as session:
            marker, rows = _marker(session), _rows(session)

    assert marker == "0" * 64
    assert rows == set()
