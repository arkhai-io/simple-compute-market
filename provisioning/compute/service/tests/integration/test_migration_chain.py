"""Compute provisioning's chain against the schema the v0.3.0 release built.

The floor fixture was written by that release's own migration command on a
fresh database (``tests/fixtures/v0_3_0_floor``). The baselines alone must
reproduce it; a fresh database migrated by the chain must equal a v0.3.0
database adopted and brought forward by the same chain, so the migrations after
the baseline are the only difference from the release; and every table and
column the service's models map must be one the chain creates, since nothing
else creates schema.

A database as the marketplace 0.4.0 release leaves it -- the floor adopted and
brought forward by every migration that release's chain held -- loses the
replay table its version 2 requests were reserved in, the file compacted once;
keeps every pending capacity-released notification, each given the instant it
was queued as its request origin; and keeps every applied principal rotation,
each given its answer from the trusted principals the rotation wrote.

External boundary: file-backed SQLite in a temp directory, migrated through the
engine as ``compute-provisioning-migrate`` runs it; no application.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest
from market_authenticated_requests import REPLAY_TABLE
from market_identity import Ed25519Signer, RotationIntent, sign_rotation
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from market_schema_migrations import CheckState, migrate, schema_snapshot
from market_schema_migrations.sqlalchemy_adapter import SqlAlchemyMigrationConnection

from compute_provisioning.hosts.db import Base as HostsBase
from compute_provisioning.jobs.db import Base as JobsBase
from compute_provisioning.relays.db import Base as RelaysBase
from compute_provisioning.jobs.migrations import ENDPOINT_IDENTITY as JOB_ENDPOINT_IDENTITY
from compute_provisioning.jobs.migrations import FAILURE as JOB_FAILURE
from compute_provisioning_service import config as config_module
from compute_provisioning_service.config import settings
from compute_provisioning_service.db import migrate as migrate_command
from compute_provisioning_service.db.database import check_database, migrate_database
from compute_provisioning_service.db.migrations import (
    CHAIN,
    FLOOR_IDS,
    SSH_CONNECTIONS_VERSION_3,
)
from compute_provisioning_service.db.models import Base as ServiceBase
from compute_provisioning_service.identity import ProvisioningIdentityContext
from compute_provisioning_service.services.principal_authority import (
    SqlAlchemyProvisioningPrincipalAuthority,
)
from eventing import metadata as EventingMetadata
from market_fulfillment.db import Base as FulfillmentBase
from market_resource_pools.db import Base as PoolsBase
from market_site.db import Base as SiteBase
from market_site.migrations import RESERVATION_ACTIVATION_DEADLINE
from vm_provisioning_adapter.db import Base as VmBase

from .floor_database import create_floor_database, floor_ids, floor_snapshot

#: A record no release of the chain lists, as a release before the floor left it.
_EARLIER_RECORD = "20250101_001_recorded_by_an_earlier_release"


def _snapshot(path: Path) -> dict:
    connection = sqlite3.connect(path)
    try:
        return schema_snapshot(connection)
    finally:
        connection.close()


def _recorded(path: Path) -> set[str]:
    connection = sqlite3.connect(path)
    try:
        return {row[0] for row in connection.execute("SELECT id FROM schema_migrations")}
    finally:
        connection.close()


def test_the_fixture_is_the_snapshot_of_its_own_ddl(tmp_path):
    """The committed snapshot and stored DDL describe one database."""
    assert _snapshot(create_floor_database(tmp_path / "floor.db")) == floor_snapshot()


def test_the_chain_adopts_exactly_the_ids_the_release_recorded():
    assert list(FLOOR_IDS) == floor_ids()
    assert CHAIN.floor.recorded == FLOOR_IDS


def test_the_baselines_alone_reproduce_the_v0_3_0_schema(tmp_path):
    path = tmp_path / "baselines.db"
    engine = create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as connection:
            adapter = SqlAlchemyMigrationConnection(connection)
            for baseline in CHAIN.baselines:
                with adapter.transaction():
                    baseline.apply(connection)
    finally:
        engine.dispose()

    assert _snapshot(path) == floor_snapshot()


def test_a_fresh_chain_is_the_v0_3_0_schema_with_the_later_migrations(tmp_path):
    fresh_path = tmp_path / "fresh.db"
    adopted_path = create_floor_database(tmp_path / "adopted.db")

    fresh = migrate_database(create_engine(f"sqlite:///{fresh_path}"))
    adopted = migrate_database(create_engine(f"sqlite:///{adopted_path}"))

    assert not fresh.adopted
    assert fresh.applied == CHAIN.ids
    # Adoption runs no baseline: it records them, and the migrations after the
    # baseline are all that run.
    assert adopted.adopted
    assert adopted.applied == tuple(m.id for m in CHAIN.migrations)
    assert _snapshot(adopted_path) == _snapshot(fresh_path)
    assert _recorded(adopted_path) == _recorded(fresh_path) == set(CHAIN.ids)
    # The later migrations are what the chain adds to the release's schema.
    assert _snapshot(fresh_path) != floor_snapshot()
    tables = _snapshot(fresh_path)["tables"]
    assert REPLAY_TABLE in tables
    assert "provisioning_replay_reservations" not in tables


def test_a_floor_database_carrying_an_earlier_releases_record_and_table_is_adopted(tmp_path):
    path = create_floor_database(
        tmp_path / "upgraded.db", earlier_records=(_EARLIER_RECORD,)
    )
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE earlier_release_extension (id TEXT PRIMARY KEY)"))
        connection.execute(text("INSERT INTO earlier_release_extension VALUES ('kept')"))
        connection.execute(text(
            "INSERT INTO resource_pools (id, label, provider, enabled, policy_tags) "
            "VALUES ('default', 'Default Pool', 'vm.ansible', 1, '{}')"
        ))
    later = tuple(m.id for m in CHAIN.migrations)

    result = check_database(engine)
    assert result.state is CheckState.BEHIND
    assert result.floor == "marketplace 0.3.0"
    assert result.adopting == CHAIN.baseline_ids
    assert result.set_aside == (_EARLIER_RECORD,)
    assert result.pending == later

    report = migrate_database(engine)

    assert report.adopted
    assert report.set_aside == (_EARLIER_RECORD,)
    assert report.applied == later
    assert check_database(engine).state is CheckState.COMPATIBLE
    assert _recorded(path) == set(CHAIN.ids)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM resource_pools")).all() == [("default",)]
        assert connection.execute(text("SELECT id FROM earlier_release_extension")).all() == [
            ("kept",)
        ]
    engine.dispose()


def test_adoption_keeps_every_row_the_database_holds(tmp_path):
    path = create_floor_database(tmp_path / "provisioning.db")
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO resource_pools (id, label, provider, enabled, policy_tags) "
            "VALUES ('default', 'Default Pool', 'vm.ansible', 1, '{}')"
        ))
        connection.execute(text(
            "INSERT INTO capacity_reservations (capacity_reservation_id, units, state) "
            "VALUES ('r-1', 1, 'leased')"
        ))

    migrate_database(engine)

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM resource_pools")).all() == [("default",)]
        assert connection.execute(text(
            "SELECT capacity_reservation_id, state, placement_key FROM capacity_reservations"
        )).all() == [("r-1", "leased", None)]


def test_a_v0_3_0_job_gains_execution_instants_that_read_null(tmp_path):
    """Nothing is backfilled: a job the release recorded has no recorded start
    or finish, whatever its status or handle, and a fresh database builds both
    columns."""
    path = create_floor_database(tmp_path / "provisioning.db")
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO ansible_jobs (id, status, params, retry_count, max_retries, "
            "execution_handle) VALUES "
            "('j-failed', 'failed', '{}', 0, 3, NULL), "
            "('j-ran', 'failed', '{}', 0, 3, '{\"pid\": 7}')"
        ))

    migrate_database(engine)

    with engine.connect() as connection:
        assert connection.execute(text(
            "SELECT id, status, execution_started_at, finished_at FROM ansible_jobs "
            "ORDER BY id"
        )).all() == [("j-failed", "failed", None, None), ("j-ran", "failed", None, None)]
    fresh = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    migrate_database(fresh)
    columns = {column["name"] for column in inspect(fresh).get_columns("ansible_jobs")}
    assert {"execution_started_at", "finished_at"} <= columns


def test_a_released_job_keeps_its_error_and_reads_no_structured_failure(tmp_path):
    """Nothing is backfilled: a job recorded before structured failures were
    kept reads ``failure`` null, its ``error`` text unchanged."""
    path = create_floor_database(tmp_path / "provisioning.db")
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO ansible_jobs (id, status, params, retry_count, max_retries, error) "
            "VALUES ('j-failed', 'failed', '{}', 3, 3, "
            "'Job failed (max retries exceeded): Playbook failed')"
        ))

    migrate_database(engine)

    with engine.connect() as connection:
        assert connection.execute(text(
            "SELECT id, error, failure FROM ansible_jobs"
        )).all() == [
            ("j-failed", "Job failed (max retries exceeded): Playbook failed", None)
        ]


def test_a_released_create_records_no_endpoint_identity(tmp_path):
    """Nothing is backfilled: a create the release recorded as succeeded reads
    ``endpoint_identity`` null, so its fulfillment has no endpoint identity, and a
    fresh database builds the column."""
    path = create_floor_database(tmp_path / "provisioning.db")
    engine = create_engine(f"sqlite:///{path}")
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO ansible_jobs (id, status, params, retry_count, max_retries, "
            "capacity_reservation_id, action_kind) "
            "VALUES ('j-created', 'succeeded', '{}', 0, 3, 'r-1', 'create')"
        ))

    migrate_database(engine)

    with engine.connect() as connection:
        assert connection.execute(text(
            "SELECT id, status, endpoint_identity FROM ansible_jobs"
        )).all() == [("j-created", "succeeded", None)]
    fresh = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    migrate_database(fresh)
    columns = {column["name"] for column in inspect(fresh).get_columns("ansible_jobs")}
    assert "endpoint_identity" in columns


def test_the_chain_builds_the_event_store_fresh_and_on_a_released_database(tmp_path):
    """A fresh database and one the release built and the chain brought forward
    both hold every table of the eventing component, its sequence counter at
    zero, and record its steps."""
    fresh = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    migrate_database(fresh)
    adopted = create_engine(f"sqlite:///{create_floor_database(tmp_path / 'adopted.db')}")
    migrate_database(adopted)

    for engine in (fresh, adopted):
        assert set(EventingMetadata.tables) <= set(inspect(engine).get_table_names())
        with engine.connect() as connection:
            assert connection.execute(text("SELECT value FROM eventing_sequence")).all() == [(0,)]
            recorded = {row[0] for row in connection.execute(text("SELECT id FROM schema_migrations"))}
        assert "eventing_0001" in recorded


def test_every_mapped_table_and_column_is_one_the_chain_creates(tmp_path):
    """The models are read against the migrated schema and create none of it,
    so a column added to a model without a migration fails here."""
    engine = create_engine(f"sqlite:///{tmp_path / 'provisioning.db'}")
    migrate_database(engine)
    inspector = inspect(engine)
    stored = {
        table: {column["name"] for column in inspector.get_columns(table)}
        for table in inspector.get_table_names()
    }

    missing = []
    for base in (
        PoolsBase.metadata, RelaysBase.metadata, VmBase.metadata, HostsBase.metadata,
        JobsBase.metadata, ServiceBase.metadata, FulfillmentBase.metadata,
        SiteBase.metadata, EventingMetadata,
    ):
        for table in base.sorted_tables:
            if table.name not in stored:
                missing.append(table.name)
                continue
            missing.extend(
                f"{table.name}.{column.name}"
                for column in table.columns
                if column.name not in stored[table.name]
            )
    assert missing == []


# The migrations the marketplace 0.4.0 release's chain held: every one through
# the SSH connections' version 3, but the job failure and endpoint identity
# migrations merged after that release among the job authority's, and the
# reservation activation deadline merged after it among the site ledger's.
_THROUGH_0_4_0 = tuple(
    m
    for m in CHAIN.migrations[: CHAIN.migrations.index(SSH_CONNECTIONS_VERSION_3) + 1]
    if m not in (JOB_FAILURE, JOB_ENDPOINT_IDENTITY, RESERVATION_ACTIVATION_DEADLINE)
)
_AFTER_0_4_0 = tuple(m.id for m in CHAIN.migrations if m not in _THROUGH_0_4_0)
_DROP = "20261129_001_drop_provisioning_replay_reservations"

# SQLAlchemy's stored form of a datetime on SQLite.
_STORED = "%Y-%m-%d %H:%M:%S.%f"


def _utc(text_value: str) -> datetime:
    return datetime.strptime(text_value, _STORED).replace(tzinfo=timezone.utc)


def _0_4_0_database(path: Path, *, replay_rows: int = 0) -> Path:
    """A database as the 0.4.0 release leaves it, built from the floor
    fixture's DDL, the real upgrade path: adopted at the baseline and brought
    forward by that release's migrations, holding ``replay_rows`` completed
    version 2 reservations, each with its recorded response body."""

    create_floor_database(path)
    engine = create_engine(f"sqlite:///{path}")
    try:
        with engine.connect() as connection:
            migrate(replace(CHAIN, migrations=_THROUGH_0_4_0), SqlAlchemyMigrationConnection(connection))
    finally:
        engine.dispose()
    connection = sqlite3.connect(path)
    try:
        connection.executemany(
            "INSERT INTO provisioning_replay_reservations (principal_scheme, principal_identifier, "
            "request_id, request_hash, dispatch_lease_expires_at, response_status, response_body, "
            "created_at, completed_at) VALUES ('ed25519', ?, ?, ?, '2026-11-01 00:00:30.000000', "
            "200, ?, '2026-11-01 00:00:00.000000', '2026-11-01 00:00:01.000000')",
            [
                ("a" * 43, f"request-{index}", "d" * 64, json.dumps({"jobs": ["x" * 2_000]}))
                for index in range(replay_rows)
            ],
        )
        connection.commit()
    finally:
        connection.close()
    return path


def _tables(path: Path) -> set[str]:
    connection = sqlite3.connect(path)
    try:
        return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        connection.close()


def _rows(path: Path, query: str) -> list[tuple]:
    connection = sqlite3.connect(path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def test_a_0_4_0_lease_carries_no_activation_deadline(tmp_path):
    """Nothing is backfilled: a lease the 0.4.0 release committed is due only
    at its lease end, and a fresh database builds the column."""
    database = _0_4_0_database(tmp_path / "provisioning.db")
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "INSERT INTO capacity_reservations (capacity_reservation_id, units, state, "
            "lease_start_utc, lease_end_utc) VALUES "
            "('r-1', 1, 'leased', '2026-11-01T00:00:00+00:00', '2026-11-02T00:00:00+00:00')"
        )
        connection.commit()
    finally:
        connection.close()

    report = migrate_database(create_engine(f"sqlite:///{database}"))

    assert RESERVATION_ACTIVATION_DEADLINE.id in report.applied
    assert _rows(
        database,
        "SELECT capacity_reservation_id, state, lease_end_utc, activation_deadline_utc "
        "FROM capacity_reservations",
    ) == [("r-1", "leased", "2026-11-02T00:00:00+00:00", None)]
    fresh = tmp_path / "fresh.db"
    migrate_database(create_engine(f"sqlite:///{fresh}"))
    assert _snapshot(database) == _snapshot(fresh)


def test_the_0_4_0_replay_table_is_dropped_and_the_file_compacted(tmp_path):
    database = _0_4_0_database(tmp_path / "provisioning.db", replay_rows=2_000)
    before = database.stat().st_size

    report = migrate_database(create_engine(f"sqlite:///{database}"))

    assert report.applied == _AFTER_0_4_0 and report.compacted
    assert database.stat().st_size < before / 4
    assert "provisioning_replay_reservations" not in _tables(database)
    assert REPLAY_TABLE in _tables(database)
    fresh = tmp_path / "fresh.db"
    migrate_database(create_engine(f"sqlite:///{fresh}"))
    assert _snapshot(database) == _snapshot(fresh)


def test_a_rerun_after_the_drop_changes_nothing(tmp_path):
    database = _0_4_0_database(tmp_path / "provisioning.db", replay_rows=10)
    engine = create_engine(f"sqlite:///{database}")
    assert migrate_database(engine).compacted
    engine.dispose()
    before = database.read_bytes()

    rerun = migrate_database(create_engine(f"sqlite:///{database}"))

    assert rerun.applied == () and not rerun.compacted
    assert database.read_bytes() == before


def test_the_check_previews_the_drop_and_changes_nothing(tmp_path, monkeypatch, capsys):
    """The command's check names the migration that drops the table, and drops
    nothing and compacts nothing."""
    database = _0_4_0_database(tmp_path / "provisioning.db", replay_rows=10)
    before = database.read_bytes()
    monkeypatch.setenv("PROVISIONING_DATABASE_URL", f"sqlite:///{database}")
    bootstrap = config_module._load_bootstrap(
        config_directory=os.environ.get("CONFIG_DIRECTORY"),
        active_profiles=os.environ.get("ACTIVE_PROFILES", ""),
    )
    monkeypatch.setattr(settings, "_source", bootstrap.settings)

    with pytest.raises(SystemExit) as exited:
        migrate_command.main(["--check"])

    assert exited.value.code == 1
    assert _DROP in capsys.readouterr().out
    assert database.read_bytes() == before
    assert "provisioning_replay_reservations" in _tables(database)


_SERVICE = Ed25519Signer(b"\x41" * 32)
_ADMIN = Ed25519Signer(b"\x42" * 32)
_FIRST = Ed25519Signer(b"\x43" * 32)
_SECOND = Ed25519Signer(b"\x44" * 32)
_THIRD = Ed25519Signer(b"\x45" * 32)
_EXPIRES_AT = 1_794_000_000


def _intent(current, replacement, nonce, overlap_seconds):
    return RotationIntent(
        current=current.identity,
        replacement=replacement.identity,
        subject="provisioning:storefront",
        authority="provisioning",
        nonce=nonce,
        overlap_seconds=overlap_seconds,
        expires_at=_EXPIRES_AT,
    )


def test_an_applied_rotation_takes_its_answer_from_the_trusted_principals(tmp_path):
    """Two seller rotations as the release's authority wrote them: the first
    principal rotated to the second, then the second to the third. Each audit
    row takes the generation its replacement holds and its current principal's
    end of overlap as the trusted principals record it now, so a repeat of the
    later rotation is answered as it was applied."""
    database = _0_4_0_database(tmp_path / "provisioning.db")
    first_applied, later_applied = "2026-11-01 00:00:00.000000", "2026-11-01 01:00:00.000000"
    # The later rotation ended the first principal's validity at its own
    # instant, and the second's sixty seconds after it.
    first_until, second_until = later_applied, "2026-11-01 01:01:00.000000"
    principals = [
        ("seller", _FIRST, 1, first_until),
        ("seller", _SECOND, 2, second_until),
        ("seller", _THIRD, 3, None),
        ("admin", _ADMIN, 1, None),
    ]
    rotations = [
        ("rotation-1", _FIRST, _SECOND, 300, first_applied),
        ("rotation-2", _SECOND, _THIRD, 60, later_applied),
    ]
    connection = sqlite3.connect(database)
    try:
        connection.executemany(
            "INSERT INTO provisioning_trusted_principals (role, principal_scheme, "
            "principal_identifier, generation, valid_until) VALUES (?, ?, ?, ?, ?)",
            [
                (role, signer.identity.scheme.value, signer.identity.identifier, generation, until)
                for role, signer, generation, until in principals
            ],
        )
        connection.executemany(
            "INSERT INTO provisioning_identity_rotation_audit (nonce, role, current_scheme, "
            "current_identifier, replacement_scheme, replacement_identifier, overlap_seconds, "
            "intent_expires_at, applied_at) VALUES (?, 'seller', ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    nonce,
                    current.identity.scheme.value,
                    current.identity.identifier,
                    replacement.identity.scheme.value,
                    replacement.identity.identifier,
                    overlap,
                    _EXPIRES_AT,
                    applied,
                )
                for nonce, current, replacement, overlap, applied in rotations
            ],
        )
        connection.commit()
    finally:
        connection.close()

    engine = create_engine(f"sqlite:///{database}")
    migrate_database(engine)

    assert _rows(
        database,
        "SELECT nonce, generation, current_valid_until FROM provisioning_identity_rotation_audit "
        "ORDER BY nonce",
    ) == [("rotation-1", 2, first_until), ("rotation-2", 3, second_until)]
    authority = SqlAlchemyProvisioningPrincipalAuthority(
        sessionmaker(bind=engine),
        ProvisioningIdentityContext(
            signer=_SERVICE,
            storefront_principal=_FIRST.identity,
            admin_principal=_ADMIN.identity,
            storefront_site_id="default",
        ),
    )
    repeated = sign_rotation(
        current_signer=_SECOND,
        replacement_signer=_THIRD,
        intent=_intent(_SECOND, _THIRD, "rotation-2", 60),
    )
    assert authority.rotate("seller", repeated, actor=_ADMIN.identity) == {
        "role": "seller",
        "generation": 3,
        "current_valid_until": _utc(second_until).isoformat(),
        "replacement": _THIRD.identity.model_dump(mode="json"),
    }


def test_a_rotation_whose_principals_are_gone_takes_its_applied_instant(tmp_path):
    """An audit row whose principals are absent keeps a generation of
    zero and the instant it was applied as its current principal's end."""
    database = _0_4_0_database(tmp_path / "provisioning.db")
    connection = sqlite3.connect(database)
    try:
        connection.execute(
            "INSERT INTO provisioning_identity_rotation_audit (nonce, role, current_scheme, "
            "current_identifier, replacement_scheme, replacement_identifier, overlap_seconds, "
            "intent_expires_at, applied_at) VALUES ('orphaned', 'seller', 'ed25519', 'gone-1', "
            "'ed25519', 'gone-2', 60, ?, '2026-11-01 00:00:00')",
            (_EXPIRES_AT,),
        )
        connection.commit()
    finally:
        connection.close()

    migrate_database(create_engine(f"sqlite:///{database}"))

    assert _rows(
        database,
        "SELECT generation, current_valid_until FROM provisioning_identity_rotation_audit",
    ) == [(0, "2026-11-01 00:00:00")]
