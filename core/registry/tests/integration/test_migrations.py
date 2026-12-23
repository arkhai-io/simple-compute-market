"""The registry's migration over real databases.

Library integration, the application not started, but for one test that runs
the application's lifespan over an unmigrated database.

On SQLite and on PostgreSQL, the chain builds the head from an empty database
and a rerun applies nothing; the partial unique indexes hold the one-primary and
one-pending rules; a database holding RFQs gains the RFQ search values with none
built; the head holds the key issuance table its model describes, a database
holding keys gains it with no issuance record, and its revision refuses to
downgrade; and the startup check reads every state. The rest reads SQLite
files: the v0.3.0 release's fixture is a SQLite database, and compaction and
"unchanged byte for byte" are a file's.

A fresh database migrated through the chain reproduces the v0.3.0 floor
fixture; a database the release built (``ddl.sql`` at
``018_listing_resource_column``) is adopted at the baseline, keeping its rows;
a database from before the floor, or with tables and no revision, is refused
as unsupported and an unknown revision as ahead, each left byte for byte as it
was. A database as the 0.4.0 release leaves it loses its replay table, keeps its
version 2 seller evidence under the names the listing read serves, and is
compacted once, a rerun compacting nothing. The startup check refuses every state but compatible in the shared
message, naming ``registry-migrate``, and creates no file. ``registry-migrate``
and its ``--check`` run through the entry point with their settings in the
environment.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import subprocess
import sys
from importlib.metadata import entry_points
from pathlib import Path

import pytest
from alembic import command
from market_identity import Ed25519Signer, TrustedIdentitySet, verify_request_evidence
from market_identity.fixtures.messages import build_v2_request
from market_schema_migrations import (
    CheckState,
    MigrationRefused,
    UnsupportedCause,
    schema_snapshot,
)
import sqlalchemy as sa
from sqlalchemy import create_engine, inspect, make_url, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core_registry import migrate
from core_registry.config import settings
from core_registry.db.models import ApiKeyIssuance, Publisher, PublisherIdentity
from core_registry.main import app, lifespan
from core_registry.db.migrations import (
    FLOOR_REVISION,
    alembic_config,
    IncompatibleDatabase,
    check_database,
    migrate_database,
    require_compatible_database,
)

FLOOR = Path(__file__).resolve().parents[1] / "fixtures" / "v0_3_0_floor"
BASELINE = "v0_3_0_baseline"
RETAINED_PUBLICATIONS = "20261106_001_registry_retained_publications"
REPLAY_TABLE = "20261127_001_registry_replay_table"
RFQS = "20261209_001_registry_rfqs"
CUSTODY = "20261209_002_registry_introduction_custody"
SEARCH_VALUES = "20261213_001_registry_rfq_search_values"
KEY_ISSUANCES = "20261218_001_registry_api_key_issuances"
HEAD = KEY_ISSUANCES
CHAIN = (BASELINE, RETAINED_PUBLICATIONS, REPLAY_TABLE, RFQS, CUSTODY, SEARCH_VALUES, KEY_ISSUANCES)

#: Why a test runs on SQLite alone.
FLOOR_IS_SQLITE = "the v0.3.0 release's floor fixture is a SQLite database"
FILE_BYTES = "it compares the SQLite file byte for byte"
COMPACTION = "compaction is SQLite's: VACUUM and the user_version mark"


def _url(path: Path) -> str:
    return f"sqlite:///{path}"


def _snapshot(path: Path) -> dict:
    connection = sqlite3.connect(path)
    try:
        return schema_snapshot(connection)
    finally:
        connection.close()


def _revisions(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return [row[0] for row in connection.execute("SELECT version_num FROM alembic_version")]
    finally:
        connection.close()


def _floor_database(path: Path, revision: str = FLOOR_REVISION) -> Path:
    """A database as the v0.3.0 release built it, holding a publisher and a listing."""
    connection = sqlite3.connect(path)
    try:
        connection.executescript((FLOOR / "ddl.sql").read_text())
        connection.execute("INSERT INTO alembic_version VALUES (?)", (revision,))
        connection.execute(
            "INSERT INTO publishers VALUES (1, 'http://storefront.test/', "
            "'2026-11-01 00:00:00', '2026-11-01 00:00:00')"
        )
        connection.execute(
            "INSERT INTO listings (listing_id, publisher_id, listing_resource, status, "
            "created_at, updated_at) VALUES ('listing-1', 1, '{\"offering_mode\": \"vm\"}', "
            "'open', '2026-11-01 00:00:00', '2026-11-01 00:00:00')"
        )
        connection.commit()
    finally:
        connection.close()
    return path


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_the_chain_reproduces_the_floor_fixture(tmp_path: Path) -> None:
    database = tmp_path / "registry.db"
    command.upgrade(alembic_config(_url(database)), BASELINE)
    assert _snapshot(database) == json.loads((FLOOR / "schema.json").read_text())
    assert _revisions(database) == [BASELINE]
    assert check_database(_url(database)).state is CheckState.BEHIND


def test_the_chain_builds_the_head_and_a_rerun_applies_nothing(empty_database: str) -> None:
    assert check_database(empty_database).state is CheckState.ABSENT

    report = migrate_database(empty_database)

    assert report.applied == CHAIN and not report.adopted
    assert check_database(empty_database).compatible
    rerun = migrate_database(empty_database)
    assert rerun.applied == () and not rerun.adopted and not rerun.compacted


def test_a_migrated_database_refuses_a_second_primary_identity_for_one_publisher(
    registry_database: str,
) -> None:
    """The baseline's partial unique index holds the one-primary rule, and
    admits a publisher's other identities beside its primary."""
    engine = create_engine(registry_database)
    try:
        with Session(engine) as session:
            publisher = Publisher()
            session.add(publisher)
            session.flush()
            for identifier, status in (("a", "primary"), ("c", "rotating"), ("d", "retired")):
                session.add(
                    PublisherIdentity(
                        publisher_id=publisher.publisher_id,
                        scheme="ed25519",
                        identifier=identifier * 43,
                        status=status,
                    )
                )
            session.commit()
            session.add(
                PublisherIdentity(
                    publisher_id=publisher.publisher_id,
                    scheme="ed25519",
                    identifier="b" * 43,
                    status="primary",
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
    finally:
        engine.dispose()


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_the_chain_reaches_the_rfq_revision_from_the_floor(tmp_path: Path) -> None:
    """From a database the v0.3.0 release built, the chain reaches the RFQ
    revision, whose partial unique index refuses a second pending response from
    one respondent to one RFQ and admits one once the first is settled."""
    database = _floor_database(tmp_path / "registry.db")
    assert RFQS in migrate_database(_url(database)).applied
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "INSERT INTO rfqs (rfq_id, owner_principal, buyer_reference, body, respond_by, "
            "latest_respond_by, version, created_at) VALUES ('rfq-1', 'ed25519:owner', 'b-1', '{}', "
            "'2027-01-01 00:00:00', '2027-02-01 00:00:00', 1, '2026-12-09 00:00:00')"
        )
        respond = (
            "INSERT INTO rfq_responses (response_id, rfq_id, respondent_principal, respondent_reference, "
            "state, created_at) VALUES (?, 'rfq-1', 'ed25519:respondent', ?, ?, '2026-12-09 00:00:00')"
        )
        connection.execute(respond, ("response-1", "r-1", "pending"))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(respond, ("response-2", "r-2", "pending"))
        connection.execute("UPDATE rfq_responses SET state = 'withdrawn' WHERE response_id = 'response-1'")
        connection.execute(respond, ("response-3", "r-3", "pending"))
        assert connection.execute("SELECT count(*) FROM rfq_responses").fetchone() == (2,)
    finally:
        connection.close()


def test_the_rfq_revision_keeps_one_pending_response_per_respondent_and_rfq(registry_database: str) -> None:
    """On either database, the RFQ revision's partial unique index refuses a
    second pending response from one respondent to one RFQ and admits one once
    the first is settled."""
    engine = create_engine(registry_database)
    respond = text(
        "INSERT INTO rfq_responses (response_id, rfq_id, respondent_principal, respondent_reference, "
        "state, created_at) VALUES (:response, 'rfq-1', 'ed25519:respondent', :reference, 'pending', "
        "'2026-12-09 00:00:00')"
    )
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO rfqs (rfq_id, owner_principal, buyer_reference, body, respond_by, "
                    "latest_respond_by, version, created_at) VALUES ('rfq-1', 'ed25519:owner', 'b-1', '{}', "
                    "'2027-01-01 00:00:00', '2027-02-01 00:00:00', 1, '2026-12-09 00:00:00')"
                )
            )
            connection.execute(respond, {"response": "response-1", "reference": "r-1"})
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(respond, {"response": "response-2", "reference": "r-2"})
        with engine.begin() as connection:
            connection.execute(text("UPDATE rfq_responses SET state = 'withdrawn' WHERE response_id = 'response-1'"))
            connection.execute(respond, {"response": "response-3", "reference": "r-3"})
            assert connection.execute(text("SELECT count(*) FROM rfq_responses")).scalar_one() == 2
    finally:
        engine.dispose()


def test_a_database_holding_rfqs_gains_the_search_values_with_none_built(empty_database: str) -> None:
    """On either database, a database at the introduction custody revision
    holding an RFQ upgrades to the head: it gains the search values' table, empty,
    and the marker's one row, naming no declaration, its RFQ unchanged. No
    revision computes a search value, since none reads the filter specification."""
    command.upgrade(alembic_config(empty_database), CUSTODY)
    engine = create_engine(empty_database)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO rfqs (rfq_id, owner_principal, buyer_reference, body, respond_by, "
                    "latest_respond_by, version, created_at) VALUES ('rfq-1', 'ed25519:owner', 'b-1', "
                    "'{\"regions\": [\"DE\"]}', '2027-01-01 00:00:00', '2027-02-01 00:00:00', 1, "
                    "'2026-12-09 00:00:00')"
                )
            )
            rfqs_before = connection.execute(text("SELECT * FROM rfqs")).all()

        report = migrate_database(empty_database)

        assert report.applied == CHAIN[CHAIN.index(SEARCH_VALUES):]
        assert {"rfq_search_values", "rfq_search_state"} <= _tables(empty_database)
        with engine.connect() as connection:
            assert connection.execute(text("SELECT * FROM rfqs")).all() == rfqs_before
            assert connection.execute(text("SELECT count(*) FROM rfq_search_values")).scalar_one() == 0
            assert connection.execute(text("SELECT id, declaration_etag FROM rfq_search_state")).all() == [(1, None)]
        assert migrate_database(empty_database).applied == ()
    finally:
        engine.dispose()


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_a_floor_database_holding_rfqs_gains_the_search_values_with_none_built(tmp_path: Path) -> None:
    """From a database the v0.3.0 release built, adopted at the baseline as the
    command adopts it and brought to the introduction custody revision holding an
    RFQ, the search values revision adds its tables, empty but for the marker
    naming no declaration, and leaves the RFQ as it was."""
    database = _floor_database(tmp_path / "registry.db", BASELINE)
    command.upgrade(alembic_config(_url(database)), CUSTODY)
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "INSERT INTO rfqs (rfq_id, owner_principal, buyer_reference, body, respond_by, "
            "latest_respond_by, version, created_at) VALUES ('rfq-1', 'ed25519:owner', 'b-1', "
            "'{\"node_count\": 4}', '2027-01-01 00:00:00', '2027-02-01 00:00:00', 1, '2026-12-09 00:00:00')"
        )
        connection.commit()
        rfqs_before = connection.execute("SELECT * FROM rfqs").fetchall()
    finally:
        connection.close()

    assert migrate_database(_url(database)).applied == CHAIN[CHAIN.index(SEARCH_VALUES):]

    connection = sqlite3.connect(database)
    try:
        assert connection.execute("SELECT * FROM rfqs").fetchall() == rfqs_before
        assert connection.execute("SELECT count(*) FROM rfq_search_values").fetchone() == (0,)
        assert connection.execute("SELECT id, declaration_etag FROM rfq_search_state").fetchall() == [(1, None)]
    finally:
        connection.close()
    fresh = tmp_path / "fresh.db"
    migrate_database(_url(fresh))
    assert _snapshot(database) == _snapshot(fresh)


def _issuance_schema(table: dict) -> dict:
    """The parts of the issuance table its record relies on, in one form for a
    reflected table and the model's: each column's nullability, the primary
    key, the unique columns, the foreign key, and the issuance id's bound."""
    return {
        "nullable": {name: column["nullable"] for name, column in table["columns"].items()},
        "primary_key": table["primary_key"],
        "unique": table["unique"],
        "foreign_keys": table["foreign_keys"],
        "issuance_id_length": table["columns"]["issuance_id"]["type"].length,
        "types": {name: _type_family(column["type"]) for name, column in table["columns"].items()},
    }


def _type_family(column_type) -> str:
    """The family of a column's type, the same for a reflected type and the
    model's, whose time columns decorate a ``DateTime``."""
    column_type = getattr(column_type, "impl", column_type)
    for family in (sa.DateTime, sa.Integer, sa.String):
        if isinstance(column_type, family):
            return family.__name__
    raise AssertionError(f"no expected family for {column_type!r}")


def _reflected_issuances(url: str) -> dict:
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        return {
            "columns": {column["name"]: column for column in inspector.get_columns("api_key_issuances")},
            "primary_key": inspector.get_pk_constraint("api_key_issuances")["constrained_columns"],
            "unique": sorted(
                tuple(constraint["column_names"]) for constraint in inspector.get_unique_constraints("api_key_issuances")
            ),
            "foreign_keys": sorted(
                (tuple(key["constrained_columns"]), key["referred_table"], tuple(key["referred_columns"]))
                for key in inspector.get_foreign_keys("api_key_issuances")
            ),
        }
    finally:
        engine.dispose()


def _modelled_issuances() -> dict:
    table = ApiKeyIssuance.__table__
    return {
        "columns": {
            column.name: {"nullable": column.nullable, "type": column.type} for column in table.columns
        },
        "primary_key": [column.name for column in table.primary_key.columns],
        "unique": sorted((column.name,) for column in table.columns if column.unique),
        "foreign_keys": sorted(
            ((key.parent.name,), key.column.table.name, (key.column.name,)) for key in table.foreign_keys
        ),
    }


def test_the_chain_builds_the_issuance_table_the_model_describes(registry_database: str, dialect: str) -> None:
    """On either database the head holds the issuance record as its model
    declares it: an issuance id of at most 128 characters as its key, a key id
    that is optional, unique and a key's, its creation time, and its optional
    withdrawal time, both with their zone where the database keeps one; and no
    column for a secret, a hash, a name, a scope or the request."""
    reflected = _reflected_issuances(registry_database)

    assert set(reflected["columns"]) == {"issuance_id", "key_id", "created_at", "withdrawn_at"}
    assert _issuance_schema(reflected) == _issuance_schema(_modelled_issuances())
    assert _issuance_schema(reflected) == {
        "nullable": {"issuance_id": False, "key_id": True, "created_at": False, "withdrawn_at": True},
        "primary_key": ["issuance_id"],
        "unique": [("key_id",)],
        "foreign_keys": [(("key_id",), "api_keys", ("id",))],
        "issuance_id_length": 128,
        "types": {"issuance_id": "String", "key_id": "Integer", "created_at": "DateTime", "withdrawn_at": "DateTime"},
    }
    if dialect == "postgresql":
        # PostgreSQL keeps the zone the registry's times are written with;
        # SQLite keeps none, so there the column's type cannot show it.
        assert all(reflected["columns"][name]["type"].timezone for name in ("created_at", "withdrawn_at"))


def test_a_database_holding_keys_gains_the_issuance_table_with_no_record(empty_database: str) -> None:
    """On either database, a database at the RFQ search values revision holding
    keys -- a bootstrap key, a key a manual mint made, a revoked one -- upgrades
    to the head keeping every key as it was, with no issuance record for any of
    them; a rerun applies nothing, and the startup check reads the head as
    compatible."""
    command.upgrade(alembic_config(empty_database), SEARCH_VALUES)
    engine = create_engine(empty_database)
    try:
        with engine.begin() as connection:
            for name, digest, scope, revoked in (
                ("bootstrap", "a" * 64, "write", None),
                ("storefront-a", "b" * 64, "write", None),
                ("reader-b", "c" * 64, "read", "2026-12-10 00:00:00+00:00"),
            ):
                connection.execute(
                    text(
                        "INSERT INTO api_keys (name, key_hash, scope, created_at, revoked_at) "
                        "VALUES (:name, :digest, :scope, '2026-12-01 00:00:00+00:00', :revoked)"
                    ),
                    {"name": name, "digest": digest, "scope": scope, "revoked": revoked},
                )
            keys_before = connection.execute(text("SELECT * FROM api_keys ORDER BY id")).all()

        report = migrate_database(empty_database)

        assert report.applied == CHAIN[CHAIN.index(KEY_ISSUANCES):]
        with engine.connect() as connection:
            assert connection.execute(text("SELECT * FROM api_keys ORDER BY id")).all() == keys_before
            assert connection.execute(text("SELECT count(*) FROM api_key_issuances")).scalar_one() == 0
        assert migrate_database(empty_database).applied == ()
        assert require_compatible_database(empty_database).compatible
    finally:
        engine.dispose()


def test_the_issuance_revision_refuses_to_downgrade(empty_database: str) -> None:
    """On either database, downgrading the issuance revision refuses, naming the
    backup to restore, and leaves the database at that revision with its table:
    a dropped table would let an id withdrawn with no key mint again."""
    command.upgrade(alembic_config(empty_database), KEY_ISSUANCES)

    with pytest.raises(NotImplementedError, match="restore the backup"):
        command.downgrade(alembic_config(empty_database), SEARCH_VALUES)

    tables, revisions = _state(empty_database)
    assert "api_key_issuances" in tables
    assert revisions == [KEY_ISSUANCES]


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_a_floor_database_holding_keys_gains_the_issuance_table_with_no_record(tmp_path: Path) -> None:
    """From a database the v0.3.0 release built, adopted at the baseline as the
    command adopts it and brought to the RFQ search values revision holding keys,
    the issuance revision adds its table, empty, and leaves every key as it was;
    the result is a fresh database's schema."""
    database = _floor_database(tmp_path / "registry.db", BASELINE)
    command.upgrade(alembic_config(_url(database)), SEARCH_VALUES)
    connection = sqlite3.connect(database)
    try:
        connection.executemany(
            "INSERT INTO api_keys (name, key_hash, scope, created_at, revoked_at) VALUES (?, ?, ?, ?, ?)",
            [
                ("bootstrap", "a" * 64, "write", "2026-12-01 00:00:00", None),
                ("reader-b", "c" * 64, "read", "2026-12-01 00:00:00", "2026-12-10 00:00:00"),
            ],
        )
        connection.commit()
        keys_before = connection.execute("SELECT * FROM api_keys ORDER BY id").fetchall()
    finally:
        connection.close()

    assert migrate_database(_url(database)).applied == CHAIN[CHAIN.index(KEY_ISSUANCES):]

    connection = sqlite3.connect(database)
    try:
        assert connection.execute("SELECT * FROM api_keys ORDER BY id").fetchall() == keys_before
        assert connection.execute("SELECT count(*) FROM api_key_issuances").fetchone() == (0,)
    finally:
        connection.close()
    fresh = tmp_path / "fresh.db"
    migrate_database(_url(fresh))
    assert _snapshot(database) == _snapshot(fresh)


def _set_revision(url: str, revision: str) -> None:
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE alembic_version SET version_num = :revision"), {"revision": revision})
    finally:
        engine.dispose()


def _state(url: str) -> tuple[set[str], list[str]]:
    """The tables a database holds and the revisions it records."""
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            revisions = [row[0] for row in connection.execute(text("SELECT version_num FROM alembic_version"))]
        return tables, revisions
    finally:
        engine.dispose()


def _refused_unchanged(url: str, state: CheckState) -> None:
    """The startup check refuses ``url`` in ``state``, naming the command, and
    leaves its tables and revision as they were."""
    before = _state(url)
    with pytest.raises(IncompatibleDatabase) as refused:
        require_compatible_database(url)
    assert refused.value.result.state is state
    assert "`registry-migrate`" in str(refused.value)
    assert _state(url) == before


def test_the_startup_check_reads_every_state(empty_database: str) -> None:
    """Absent, behind and ahead each refused naming the command, the database
    left as it was; compatible admitted."""
    with pytest.raises(IncompatibleDatabase) as absent:
        require_compatible_database(empty_database)
    assert absent.value.result.state is CheckState.ABSENT
    assert "`registry-migrate`" in str(absent.value)

    command.upgrade(alembic_config(empty_database), BASELINE)
    assert check_database(empty_database).pending == CHAIN[1:]
    _refused_unchanged(empty_database, CheckState.BEHIND)

    migrate_database(empty_database)
    assert require_compatible_database(empty_database).compatible

    _set_revision(empty_database, "021_from_a_newer_image")
    _refused_unchanged(empty_database, CheckState.AHEAD)
    before = _state(empty_database)
    with pytest.raises(MigrationRefused) as ahead:
        migrate_database(empty_database)
    assert ahead.value.result.state is CheckState.AHEAD
    assert _state(empty_database) == before


def test_a_narrow_version_table_is_widened_before_the_chain_runs(empty_database: str) -> None:
    """A version table at Alembic's own width, 32 characters, holds none of the
    dated revision ids; the chain widens it before recording one. SQLite keeps
    no width, so there the chain simply runs."""
    engine = create_engine(empty_database)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL, "
                    "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
                )
            )
    finally:
        engine.dispose()

    assert migrate_database(empty_database).applied == CHAIN

    assert _state(empty_database)[1] == [HEAD]
    engine = create_engine(empty_database)
    try:
        (column,) = [c for c in inspect(engine).get_columns("alembic_version") if c["name"] == "version_num"]
    finally:
        engine.dispose()
    if engine.dialect.name == "postgresql":
        assert column["type"].length == 255


async def test_the_application_refuses_to_start_on_an_empty_database(
    empty_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On either database, the lifespan refuses a database the command has not
    migrated before anything else, leaving it empty."""
    monkeypatch.setattr(settings, "database_url", empty_database)
    with pytest.raises(IncompatibleDatabase) as refused:
        async with lifespan(app):
            raise AssertionError("the registry started on an unmigrated database")
    assert refused.value.result.state is CheckState.ABSENT
    if make_url(empty_database).get_backend_name() == "postgresql":
        assert _tables(empty_database) == set()


def test_the_command_migrates_either_database_and_then_checks_compatible(
    empty_database: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ("CONFIG_DIRECTORY", "ACTIVE_PROFILES", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", empty_database)

    with pytest.raises(SystemExit):
        migrate.main(["--check"])
    assert "absent" in capsys.readouterr().out
    migrate.main([])
    migrate.main([])
    migrate.main(["--check"])

    assert "compatible" in capsys.readouterr().out
    assert _state(empty_database)[1] == [HEAD]


def test_tables_without_a_revision_are_refused_on_either_database(empty_database: str) -> None:
    engine = create_engine(empty_database)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE listings (listing_id VARCHAR PRIMARY KEY)"))
    finally:
        engine.dispose()

    with pytest.raises(MigrationRefused) as refused:
        migrate_database(empty_database)

    assert refused.value.result.cause is UnsupportedCause.NOT_THIS_CHAIN
    engine = create_engine(empty_database)
    try:
        assert set(inspect(engine).get_table_names()) == {"listings"}
    finally:
        engine.dispose()


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_the_floor_fixture_is_the_release_revision() -> None:
    assert json.loads((FLOOR / "floor_revision.json").read_text()) == FLOOR_REVISION


@pytest.mark.sqlite_only(reason=FILE_BYTES)
def test_a_rerun_changes_nothing(tmp_path: Path) -> None:
    database = tmp_path / "registry.db"
    migrate_database(_url(database))
    before = database.read_bytes()
    report = migrate_database(_url(database))
    assert report.applied == () and not report.adopted
    assert database.read_bytes() == before


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_a_v0_3_0_database_is_adopted_keeping_its_rows(tmp_path: Path) -> None:
    database = _floor_database(tmp_path / "registry.db")
    result = check_database(_url(database))
    assert result.state is CheckState.BEHIND and result.adopting == (BASELINE,)
    assert result.current == FLOOR_REVISION

    report = migrate_database(_url(database))

    assert report.adopted and report.applied == CHAIN[1:]
    assert _revisions(database) == [HEAD]
    assert check_database(_url(database)).compatible
    fresh = tmp_path / "fresh.db"
    fresh_report = migrate_database(_url(fresh))
    assert fresh_report.applied == CHAIN
    assert _snapshot(database) == _snapshot(fresh)
    connection = sqlite3.connect(database)
    try:
        assert connection.execute("SELECT listing_id, publisher_id FROM listings").fetchall() == [
            ("listing-1", 1)
        ]
        assert connection.execute(
            "SELECT published_document, publication, updates FROM listings"
        ).fetchall() == [(None, None, None)]
        assert connection.execute("SELECT storefront_url FROM publishers").fetchall() == [
            ("http://storefront.test/",)
        ]
    finally:
        connection.close()


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
@pytest.mark.parametrize(
    ("revision", "state"),
    [
        ("014_agent_to_publisher", CheckState.UNSUPPORTED),
        ("017_publisher_replay_leases", CheckState.UNSUPPORTED),
        ("021_from_a_newer_image", CheckState.AHEAD),
    ],
)
def test_a_database_at_another_revision_is_refused_unchanged(
    tmp_path: Path, revision: str, state: CheckState
) -> None:
    database = _floor_database(tmp_path / "registry.db", revision)
    before = database.read_bytes()

    with pytest.raises(MigrationRefused) as refused:
        migrate_database(_url(database))

    assert refused.value.result.state is state
    if state is CheckState.AHEAD:
        assert revision in str(refused.value)
    assert "`registry-migrate`" in str(refused.value)
    assert database.read_bytes() == before


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_an_earlier_revision_is_refused_naming_what_it_lacks(tmp_path: Path) -> None:
    database = _floor_database(tmp_path / "registry.db", "016_marketplace_principal_auth")
    with pytest.raises(MigrationRefused) as refused:
        migrate_database(_url(database))
    message = str(refused.value)
    assert refused.value.result.cause is UnsupportedCause.OLDER_OR_SHARED
    assert "017_publisher_replay_leases" in message and FLOOR_REVISION in message
    assert "that marketplace 0.3.0's registry recorded" in message
    assert "If it is the registry's database" in message
    assert "upgrade it through marketplace 0.3.0 first" in message
    assert "fresh database" not in message


@pytest.mark.sqlite_only(reason=FILE_BYTES)
def test_tables_without_a_revision_are_refused_unchanged(tmp_path: Path) -> None:
    database = tmp_path / "registry.db"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE listings (listing_id VARCHAR PRIMARY KEY)")
    connection.commit()
    connection.close()
    before = database.read_bytes()

    with pytest.raises(MigrationRefused) as refused:
        migrate_database(_url(database))

    assert refused.value.result.state is CheckState.UNSUPPORTED
    assert refused.value.result.cause is UnsupportedCause.NOT_THIS_CHAIN
    assert "was not built by `registry-migrate`" in str(refused.value)
    assert "upgrade" not in str(refused.value)
    assert database.read_bytes() == before
    with pytest.raises(IncompatibleDatabase):
        require_compatible_database(_url(database))


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_the_startup_check_refuses_every_state_but_compatible(tmp_path: Path) -> None:
    """Behind, ahead, absent and unsupported, each refused in the shared form,
    naming the command, with the database unchanged and no file created."""
    behind = _floor_database(tmp_path / "behind.db")
    ahead = _floor_database(tmp_path / "ahead.db", "021_from_a_newer_image")
    unsupported = _floor_database(tmp_path / "unsupported.db", "013_api_key_scope")
    absent = tmp_path / "missing" / "registry.db"
    for path, state in (
        (behind, CheckState.BEHIND),
        (ahead, CheckState.AHEAD),
        (unsupported, CheckState.UNSUPPORTED),
        (absent, CheckState.ABSENT),
    ):
        before = path.read_bytes() if path.exists() else None
        with pytest.raises(IncompatibleDatabase) as refused:
            require_compatible_database(_url(path))
        assert refused.value.result.state is state
        assert "`registry-migrate`" in str(refused.value)
        assert (path.read_bytes() if path.exists() else None) == before
    assert not absent.parent.exists()
    # The floor's refusal names both revisions: the one it is at and the
    # baseline its adoption records.
    message = str(_refusal(behind))
    assert f"at {FLOOR_REVISION} is behind" in message
    assert f"supported baseline is to be adopted (recording {BASELINE})" in message


@pytest.mark.sqlite_only(reason="a missing SQLite file is its absent database")
async def test_the_application_refuses_to_start_on_an_unmigrated_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The application's lifespan checks its database before anything else and
    refuses, creating nothing, when the command has not run.

    The lifespan is entered directly, its settings object's database URL
    replaced as this suite's conftest replaces the registry's authority; the
    application serves no request here."""
    database = tmp_path / "missing" / "registry.db"
    monkeypatch.setattr(settings, "database_url", _url(database))
    with pytest.raises(IncompatibleDatabase) as refused:
        async with lifespan(app):
            raise AssertionError("the registry started on an unmigrated database")
    assert refused.value.result.state is CheckState.ABSENT
    assert "`registry-migrate`" in str(refused.value)
    assert not database.parent.exists()


def _refusal(path: Path) -> IncompatibleDatabase:
    try:
        require_compatible_database(_url(path))
    except IncompatibleDatabase as refused:
        return refused
    raise AssertionError(f"{path} was not refused")


@pytest.fixture
def command_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The command's settings in the environment, in a directory with no files."""
    monkeypatch.chdir(tmp_path)
    for name in ("CONFIG_DIRECTORY", "ACTIVE_PROFILES", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    database = tmp_path / "data" / "registry.db"
    database.parent.mkdir()
    monkeypatch.setenv("DATABASE_URL", _url(database))
    return database


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_check_lists_the_adoption_and_changes_nothing(
    command_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _floor_database(command_database)
    before = command_database.read_bytes()
    with pytest.raises(SystemExit) as exited:
        migrate.main(["--check"])
    assert exited.value.code == 1
    out, err = capsys.readouterr()
    assert "behind" in out and FLOOR_REVISION in out
    assert f"supported baseline to be adopted: {BASELINE}" in out
    assert "`registry-migrate`" in err
    assert command_database.read_bytes() == before


@pytest.mark.sqlite_only(reason="a missing SQLite file is its absent database")
def test_check_on_a_missing_database_creates_none(
    command_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exited:
        migrate.main(["--check"])
    assert exited.value.code == 1
    assert "absent" in capsys.readouterr().out
    assert not command_database.exists()


@pytest.mark.sqlite_only(reason="it reads the database the command's settings name as a SQLite file")
def test_the_command_migrates_and_then_checks_compatible(
    command_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    migrate.main([])
    migrate.main([])
    migrate.main(["--check"])
    assert "compatible" in capsys.readouterr().out
    assert _revisions(command_database) == [HEAD]


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_the_command_refuses_an_ahead_database_unchanged(
    command_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _floor_database(command_database, "021_from_a_newer_image")
    before = command_database.read_bytes()
    with pytest.raises(SystemExit) as exited:
        migrate.main([])
    assert exited.value.code == 1
    assert "021_from_a_newer_image" in capsys.readouterr().err
    assert command_database.read_bytes() == before


@pytest.mark.sqlite_only(reason="it reads the database the command's settings name as a SQLite file")
def test_the_command_reads_only_the_database_and_log_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A profile naming a credential file that does not exist and a setting the
    application would refuse still migrates: the command reads neither."""
    monkeypatch.chdir(tmp_path)
    for name in ("DATABASE_URL", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    database = tmp_path / "registry.db"
    (tmp_path / "config-registry.env").write_text(
        f"DATABASE_URL={_url(database)}\n"
        "REGISTRY_AUTHORITY_ID=registry-a\n"
        "REGISTRY_AUTHORITY_CREDENTIAL_FILE=/run/secrets/absent/credential\n"
        "REGISTRY_REQUIRE_WRITE_API_KEY=not-a-boolean\n"
    )
    monkeypatch.setenv("CONFIG_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("ACTIVE_PROFILES", "registry")
    migrate.main([])
    assert _revisions(database) == [HEAD]


@pytest.mark.sqlite_only(reason="it reaches no database")
def test_the_command_does_not_load_the_application_settings() -> None:
    """Importing the command loads neither the application's settings nor its
    engine, which read every setting the files state."""
    loaded = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, core_registry.migrate; "
            "print(sorted(m for m in ('core_registry.config', 'core_registry.db.database') "
            "if m in sys.modules))",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert loaded.stdout.strip() == "[]"


@pytest.mark.sqlite_only(reason="it reaches no database")
def test_the_console_script_entry_point_is_the_command() -> None:
    (script,) = entry_points(group="console_scripts", name="registry-migrate")
    assert script.load() is migrate.main


# A deterministic development key, never used on a public network: the seller
# whose version 2 publication a 0.4.0 registry kept.
_V2_SELLER = Ed25519Signer(bytes([41]) * 32)
_V2_BODY = b'{"listing_id":"listing-1"}'
_V2_PUBLICATION = {
    "body_base64": base64.b64encode(_V2_BODY).decode(),
    "request": build_v2_request(
        signer=_V2_SELLER, body=json.loads(_V2_BODY), role="seller", method="POST",
        operation="listing.publish", resource="listings", request_id="v2-request", timestamp=1_790_000_000,
    ).model_dump(mode="json"),
}


def _0_4_0_database(path: Path, *, replay_rows: int) -> Path:
    """A database as the 0.4.0 release leaves it, built from the floor fixture's
    DDL, the real upgrade path: adopted at the baseline, as the command adopts
    it, and brought to the 0.4.0 revision, its listing given version 2
    publication and update evidence and ``replay_rows`` reservations, each
    holding a response body, in ``publisher_replay_reservations``."""

    _floor_database(path, BASELINE)
    command.upgrade(alembic_config(_url(path)), RETAINED_PUBLICATIONS)
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "UPDATE listings SET published_document = '{\"listing_id\": \"listing-1\"}', "
            "publisher_publication = ?, publisher_updates = ?",
            (json.dumps(_V2_PUBLICATION), json.dumps({"status": _V2_PUBLICATION})),
        )
        connection.executemany(
            "INSERT INTO publisher_replay_reservations (principal_scheme, principal_identifier, "
            "request_id, request_hash, response_status, response_body, created_at, completed_at) "
            "VALUES ('ed25519', ?, ?, ?, 200, ?, '2026-11-01 00:00:00', '2026-11-01 00:00:00')",
            [
                ("a" * 43, f"request-{index}", "d" * 64, json.dumps({"items": ["x" * 2_000]}))
                for index in range(replay_rows)
            ],
        )
        connection.commit()
    finally:
        connection.close()
    return path


def _tables(database: Path | str) -> set[str]:
    """The tables a database holds: a SQLite file, or any database's URL."""
    if isinstance(database, str):
        engine = create_engine(database)
        try:
            return set(inspect(engine).get_table_names())
        finally:
            engine.dispose()
    connection = sqlite3.connect(database)
    try:
        return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        connection.close()


@pytest.mark.sqlite_only(reason=COMPACTION)
def test_the_0_4_0_replay_table_is_dropped_its_evidence_renamed_and_the_file_compacted(tmp_path: Path) -> None:
    database = _0_4_0_database(tmp_path / "registry.db", replay_rows=2_000)
    before = database.stat().st_size

    report = migrate_database(_url(database))

    assert report.applied == CHAIN[CHAIN.index(REPLAY_TABLE):] and report.compacted
    assert database.stat().st_size < before / 4
    assert "publisher_replay_reservations" not in _tables(database)
    assert "authenticated_request_replay" in _tables(database)
    connection = sqlite3.connect(database)
    try:
        publication, updates = connection.execute("SELECT publication, updates FROM listings").fetchone()
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
    finally:
        connection.close()
    assert json.loads(publication) == _V2_PUBLICATION
    assert json.loads(updates) == {"status": _V2_PUBLICATION}
    # The carried publication still verifies as the seller's, through the evidence
    # verifier a buyer reads it with.
    carried = json.loads(publication)
    assert verify_request_evidence(
        carried["request"], body=base64.b64decode(carried["body_base64"]),
        trusted=TrustedIdentitySet(identities=(_V2_SELLER.identity,)),
        expected_role="seller", expected_operation="listing.publish",
    ).verified
    fresh = tmp_path / "fresh.db"
    migrate_database(_url(fresh))
    assert _snapshot(database) == _snapshot(fresh)


@pytest.mark.sqlite_only(reason=COMPACTION)
def test_a_rerun_after_the_drop_compacts_nothing(tmp_path: Path) -> None:
    database = _0_4_0_database(tmp_path / "registry.db", replay_rows=10)
    assert migrate_database(_url(database)).compacted
    before = database.read_bytes()

    rerun = migrate_database(_url(database))

    assert rerun.applied == () and not rerun.compacted
    assert database.read_bytes() == before


@pytest.mark.sqlite_only(reason=FLOOR_IS_SQLITE)
def test_the_check_previews_the_drop_and_changes_nothing(
    command_database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """deployment-state "An operator previews the upgrade": the check names the
    revision that drops the table, drops nothing and compacts nothing."""
    _0_4_0_database(command_database, replay_rows=10)
    before = command_database.read_bytes()

    with pytest.raises(SystemExit) as exited:
        migrate.main(["--check"])

    assert exited.value.code == 1
    assert REPLAY_TABLE in capsys.readouterr().out
    assert command_database.read_bytes() == before
    assert "publisher_replay_reservations" in _tables(command_database)


@pytest.mark.sqlite_only(reason=COMPACTION)
def test_the_command_reports_the_compaction(
    command_database: Path, caplog: pytest.LogCaptureFixture
) -> None:
    _0_4_0_database(command_database, replay_rows=10)

    with caplog.at_level("INFO"):
        migrate.main([])

    assert "compacted the database" in caplog.text
    assert _revisions(command_database) == [HEAD]
