"""The VM storefront's chain: its baselines, adoption at the floor, and refusals.

Library integration: real SQLite files migrated through the chain's engine, no
application. A v0.3.0 database is built from the floor fixture's stored DDL
with every ID that release's chain recorded (``tests/floor_database.py``).
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from pathlib import Path

import pytest
from market_deal_servicing import create_schema as create_servicing_schema
from market_identity import Ed25519Signer
from market_schema_migrations import (
    CheckState,
    Migration,
    MigrationFailed,
    MigrationRefused,
    SqliteMigrationConnection,
    UnsupportedCause,
    check,
    check_sqlite_file,
    migrate,
    schema_snapshot,
)

from market_storefront.utils.migrations import CHAIN, FLOOR_IDS, migrate_storefront_database
from tests.floor_database import (
    create_floor_database,
    create_upgraded_database,
    floor_ids,
    floor_snapshot,
    upgraded_recorded_ids,
)

_LATER = tuple(migration.id for migration in CHAIN.migrations)
#: A record no release of the chain lists, as a release before the floor left it.
_EARLIER_RECORD = "20250101_001_recorded_by_an_earlier_release"
_REPOSITORY = Path(__file__).resolve().parents[5]
#: The VM storefront migrations every v0.2.x release applied and v0.3.0 retired,
#: which the upgraded fixture's database recorded beside the v0.3.0 floor.
_RETIRED_BY_V0_3_0 = (
    "20260604_001_compute_allocation_callback_metadata",
    "20260604_002_compute_inventory_pools",
    "20260611_006_pool_member_sites",
    "20260611_007_allocation_hold_expiry",
    "20260716_008_rename_compute_capacity_pools",
    "20260813_010_resource_settlement_clauses",
    "20260815_005_hosted_settlement_funding_profile",
)
#: Columns v0.3.0 appended with ALTER TABLE to the ``negotiation_threads`` an
#: earlier release created, so an upgraded database holds them last, where a
#: fresh one holds them mid-table. Every read and write of the table addresses
#: its columns by name, so their position is harmless. Reordering them means
#: rebuilding a table three others reference, which a migration cannot do
#: safely: inside the engine's transaction SQLite ignores ``PRAGMA
#: foreign_keys``, so enforcement cannot be switched off around the rebuild.
_COLUMNS_ADDED_LAST = ("agreement_bytes", "settlement_data")
#: The seller a planted listing names; a development key, never used on a
#: public network.
_SELLER = Ed25519Signer(b"\x5d" * 32).identity


def _snapshot(path: Path) -> dict:
    connection = sqlite3.connect(path)
    try:
        return schema_snapshot(connection)
    finally:
        connection.close()


def _recorded(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return sorted(row[0] for row in connection.execute("SELECT id FROM schema_migrations"))
    finally:
        connection.close()


def test_the_baselines_reproduce_the_floor() -> None:
    connection = sqlite3.connect(":memory:")
    try:
        for baseline in CHAIN.baselines:
            baseline.apply(connection)
        assert schema_snapshot(connection) == floor_snapshot()
    finally:
        connection.close()


def test_the_chain_floor_is_the_fixture_floor() -> None:
    assert list(CHAIN.floor.recorded) == floor_ids()


def test_a_fresh_database_gets_the_floor_and_every_later_migration(tmp_path) -> None:
    fresh = tmp_path / "fresh.db"
    report = migrate_storefront_database(fresh)
    assert report.adopted is False
    assert report.applied == CHAIN.ids

    adopted = create_floor_database(tmp_path / "floor.db")
    migrate_storefront_database(adopted)

    assert _snapshot(fresh) == _snapshot(adopted)
    assert _recorded(fresh) == _recorded(adopted) == sorted(CHAIN.ids)


def test_a_floor_database_is_adopted_and_only_the_later_migrations_run(tmp_path) -> None:
    path = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO stage_events (ts, stage, event, data) "
            "VALUES ('t', 'kept', 'kept', '{}')"
        )
    connection.close()

    report = migrate_storefront_database(path)

    assert report.adopted is True
    assert report.applied == _LATER
    assert check_sqlite_file(CHAIN, path).state is CheckState.COMPATIBLE
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT stage FROM stage_events").fetchall() == [("kept",)]
    finally:
        connection.close()


def test_a_floor_database_carrying_an_earlier_releases_record_and_table_is_adopted(
    tmp_path,
) -> None:
    path = create_floor_database(tmp_path / "upgraded.db", earlier_records=(_EARLIER_RECORD,))
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("CREATE TABLE earlier_release_extension (id TEXT PRIMARY KEY)")
        connection.execute("INSERT INTO earlier_release_extension VALUES ('kept')")
        connection.execute(
            "INSERT INTO stage_events (ts, stage, event, data) "
            "VALUES ('t', 'kept', 'kept', '{}')"
        )
    connection.close()

    result = check_sqlite_file(CHAIN, path)
    assert result.state is CheckState.BEHIND
    assert result.floor == "marketplace 0.3.0"
    assert result.adopting == CHAIN.baseline_ids
    assert result.set_aside == (_EARLIER_RECORD,)
    assert result.pending == _LATER

    report = migrate_storefront_database(path)

    assert report.adopted is True
    assert report.set_aside == (_EARLIER_RECORD,)
    assert report.applied == _LATER
    assert check_sqlite_file(CHAIN, path).state is CheckState.COMPATIBLE
    assert _recorded(path) == sorted(CHAIN.ids)
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT stage FROM stage_events").fetchall() == [("kept",)]
        assert connection.execute("SELECT id FROM earlier_release_extension").fetchall() == [
            ("kept",)
        ]
    finally:
        connection.close()


def test_the_upgraded_fixture_records_the_floor_and_the_retired_migrations() -> None:
    recorded = upgraded_recorded_ids()
    assert set(recorded) == set(FLOOR_IDS) | set(_RETIRED_BY_V0_3_0)
    assert len(recorded) == len(FLOOR_IDS) + len(_RETIRED_BY_V0_3_0)


def _without_column_order(snapshot: dict, table: str) -> dict:
    """``snapshot`` with ``table``'s columns compared by name, not position."""
    columns = snapshot["tables"][table]["columns"]
    tables = {
        **snapshot["tables"],
        table: {
            **snapshot["tables"][table],
            "columns": sorted(columns, key=lambda column: column["name"]),
        },
    }
    return {**snapshot, "tables": tables}


def test_a_database_an_earlier_release_built_and_v0_3_0_ran_on_ends_as_a_fresh_one(
    tmp_path,
) -> None:
    """The real upgrade path: v0.2.29's storefront built the database and
    v0.3.0's then ran on it (``tests/fixtures/v0_3_0_floor/upgraded``)."""
    path = create_upgraded_database(tmp_path / "upgraded.db")
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO stage_events (ts, stage, event, data) "
            "VALUES ('t', 'kept', 'kept', '{}')"
        )
    connection.close()

    result = check_sqlite_file(CHAIN, path)
    assert result.state is CheckState.BEHIND
    assert result.adopting == CHAIN.baseline_ids
    assert result.set_aside == tuple(sorted(_RETIRED_BY_V0_3_0))

    report = migrate_storefront_database(path)

    assert report.adopted is True
    assert report.set_aside == tuple(sorted(_RETIRED_BY_V0_3_0))
    assert report.applied == _LATER
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT stage FROM stage_events").fetchall() == [("kept",)]
    finally:
        connection.close()
    fresh = tmp_path / "fresh.db"
    migrate_storefront_database(fresh)
    assert _recorded(path) == _recorded(fresh) == sorted(CHAIN.ids)
    upgraded, built = _snapshot(path), _snapshot(fresh)
    columns = [c["name"] for c in upgraded["tables"]["negotiation_threads"]["columns"]]
    assert tuple(columns[-len(_COLUMNS_ADDED_LAST) :]) == _COLUMNS_ADDED_LAST
    assert upgraded != built
    assert _without_column_order(upgraded, "negotiation_threads") == _without_column_order(
        built, "negotiation_threads"
    )


def test_the_derived_listing_mapping_an_earlier_release_created_is_dropped(tmp_path) -> None:
    path = create_upgraded_database(tmp_path / "upgraded.db")
    assert "derived_compute_listings" in _snapshot(path)["tables"]
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO derived_compute_listings (listing_id, resource_id, gpu_count, "
            "status, derivation_key) VALUES ('listing', 'pool', 1, 'open', 'key')"
        )
    connection.close()

    report = migrate_storefront_database(path)

    assert "20261126_001_vm_derived_listings_dropped" in report.applied
    assert "derived_compute_listings" not in _snapshot(path)["tables"]


def test_the_derived_listing_drop_changes_nothing_on_a_fresh_database(tmp_path) -> None:
    drop = "20261126_001_vm_derived_listings_dropped"
    without_drop = tuple(m for m in CHAIN.migrations if m.id != drop)
    assert len(without_drop) == len(CHAIN.migrations) - 1
    path = tmp_path / "fresh.db"
    connection = sqlite3.connect(path)
    try:
        migrate(
            dataclasses.replace(CHAIN, migrations=without_drop),
            SqliteMigrationConnection(connection),
        )
        before = schema_snapshot(connection)

        report = migrate(CHAIN, SqliteMigrationConnection(connection))

        assert report.applied == (drop,)
        assert schema_snapshot(connection) == before
    finally:
        connection.close()


def _ledger_database(path: Path, ids: list[str]) -> Path:
    """A database holding a table and a ledger recording ``ids``."""
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "CREATE TABLE schema_migrations (id VARCHAR(255) PRIMARY KEY, "
            "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.execute("CREATE TABLE stage_events (ts TEXT, stage TEXT)")
        connection.executemany(
            "INSERT INTO schema_migrations (id) VALUES (?)", [(i,) for i in ids]
        )
    connection.close()
    return path


def test_the_bare_metal_storefronts_database_is_refused_as_older_or_shared(tmp_path) -> None:
    """The storefronts share core storefront's migrations, so a bare-metal
    storefront's v0.3.0 ledger records most of the VM floor: it reads as an
    older VM storefront database, and is refused with the conditional upgrade."""
    bare_metal_floor = json.loads(
        (
            _REPOSITORY
            / "domains/bare_metal/storefront/tests/fixtures/v0_3_0_floor/floor_ids.json"
        ).read_text(encoding="utf-8")
    )
    path = _ledger_database(tmp_path / "bare-metal.db", bare_metal_floor)
    before = path.read_bytes()

    with pytest.raises(MigrationRefused) as refused:
        migrate_storefront_database(path)

    result = refused.value.result
    assert result.state is CheckState.UNSUPPORTED
    assert result.cause is UnsupportedCause.OLDER_OR_SHARED
    assert result.adopting == ()
    assert result.missing == tuple(i for i in FLOOR_IDS if i not in bare_metal_floor)
    assert result.missing
    message = str(refused.value)
    assert all(migration_id in message for migration_id in result.missing)
    assert "If it is the VM storefront's database" in message
    assert "upgrade it through marketplace 0.3.0 first" in message
    assert "cannot tell another service's database from an older one of its own" in message
    assert path.read_bytes() == before


def test_compute_provisionings_database_is_refused_as_not_the_storefronts(tmp_path) -> None:
    provisioning_floor = json.loads(
        (
            _REPOSITORY
            / "provisioning/compute/service/tests/fixtures/v0_3_0_floor/floor_ids.json"
        ).read_text(encoding="utf-8")
    )
    assert not set(provisioning_floor) & set(FLOOR_IDS)
    path = _ledger_database(tmp_path / "provisioning.db", provisioning_floor)
    before = path.read_bytes()

    with pytest.raises(MigrationRefused) as refused:
        migrate_storefront_database(path)

    assert refused.value.result.cause is UnsupportedCause.NOT_THIS_CHAIN
    assert "was not built by `market-storefront-migrate`" in str(refused.value)
    assert "upgrade" not in str(refused.value)
    assert "fresh" not in str(refused.value)
    assert path.read_bytes() == before


def test_a_rerun_changes_nothing(tmp_path) -> None:
    path = tmp_path / "storefront.db"
    migrate_storefront_database(path)
    before = path.read_bytes()

    report = migrate_storefront_database(path)

    assert report.applied == ()
    assert path.read_bytes() == before


def test_a_floor_database_that_never_opened_a_store_gains_its_tables(tmp_path) -> None:
    """No deal was ever delivered, so no deal-servicing table exists."""
    path = create_floor_database(tmp_path / "quiet.db")
    assert not any(name.startswith("servicing_") for name in _snapshot(path)["tables"])

    migrate_storefront_database(path)

    fresh = tmp_path / "fresh.db"
    migrate_storefront_database(fresh)
    assert _snapshot(path) == _snapshot(fresh)


def test_an_upgraded_database_gains_the_kits_empty_page_position(tmp_path) -> None:
    """Deal servicing's page position is created by its own migration, empty,
    so the first cycle after the upgrade starts from the first deal."""
    path = create_floor_database(tmp_path / "floor.db")

    report = migrate_storefront_database(path)

    assert "20261116_001_vm_servicing_page_position" in report.applied
    assert "servicing_page_position" in _snapshot(path)["tables"]
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT * FROM servicing_page_position").fetchall() == []
    finally:
        connection.close()


def test_store_open_tables_already_present_are_left_as_they_are(tmp_path) -> None:
    path = create_floor_database(tmp_path / "delivered.db")
    connection = sqlite3.connect(path)
    with connection:
        create_servicing_schema(connection)
    tables = sorted(
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'servicing_%'"
        )
    )
    connection.close()
    assert tables, "the deal-servicing schema creates servicing tables"
    with_tables = _snapshot(path)

    migrate_storefront_database(path)

    migrated = _snapshot(path)
    for table in tables:
        assert migrated["tables"][table] == with_tables["tables"][table]


def test_the_frozen_inventory_tables_are_dropped(tmp_path) -> None:
    path = create_floor_database(tmp_path / "old.db")
    frozen = (
        "compute_allocations",
        "resource_transition_events",
        "compute_pool_members",
        "resources",
        "hosts",
        "compute_capacity_pools",
        "compute_inventory_pools",
    )
    connection = sqlite3.connect(path)
    with connection:
        for table in frozen:
            connection.execute(f"CREATE TABLE {table} (id TEXT PRIMARY KEY)")
            connection.execute(f"INSERT INTO {table} VALUES ('retained')")
    connection.close()

    migrate_storefront_database(path)

    assert not set(frozen) & set(_snapshot(path)["tables"])


def test_a_database_missing_a_floor_id_is_refused_and_unchanged(tmp_path) -> None:
    path = create_floor_database(tmp_path / "older.db")
    missing = FLOOR_IDS[5]
    connection = sqlite3.connect(path)
    with connection:
        connection.execute("DELETE FROM schema_migrations WHERE id = ?", (missing,))
    connection.close()
    before = path.read_bytes()

    with pytest.raises(MigrationRefused) as refused:
        migrate_storefront_database(path)

    assert refused.value.result.state is CheckState.UNSUPPORTED
    assert refused.value.result.cause is UnsupportedCause.OLDER_OR_SHARED
    assert refused.value.result.missing == (missing,)
    assert missing in str(refused.value)
    assert "marketplace 0.3.0" in str(refused.value)
    assert "market-storefront-migrate" in str(refused.value)
    assert path.read_bytes() == before


def test_a_failing_later_migration_is_named_and_left_pending(tmp_path) -> None:
    def fail(connection: sqlite3.Connection) -> None:
        connection.execute("CREATE TABLE half_done (id TEXT)")
        raise RuntimeError("domain migration failed")

    failing = dataclasses.replace(
        CHAIN, migrations=(*CHAIN.migrations, Migration("29990101_001_fails", fail))
    )
    path = tmp_path / "storefront.db"
    connection = sqlite3.connect(path)
    try:
        with pytest.raises(MigrationFailed) as failed:
            migrate(failing, SqliteMigrationConnection(connection))
        assert failed.value.migration_id == "29990101_001_fails"
        assert "29990101_001_fails" in str(failed.value)

        result = check(failing, SqliteMigrationConnection(connection))
        assert result.state is CheckState.BEHIND
        assert result.pending == ("29990101_001_fails",)
        assert "half_done" not in schema_snapshot(connection)["tables"]
    finally:
        connection.close()


def test_delivery_activation_reads_a_provider_ready_phase_as_ready(tmp_path) -> None:
    path = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO vm_settlement_evidence VALUES "
            "('neg-1', 'arkhai.payments.v1', 'digest', 'ref-1', 'verified', '{}')"
        )
        connection.execute(
            "INSERT INTO vm_settlement_evidence VALUES "
            "('neg-2', 'arkhai.payments.v1', 'digest', 'ref-2', 'verified', '{}')"
        )
        connection.executemany(
            "INSERT INTO vm_delivery_records (negotiation_id, status, fulfillment_phase, "
            "created_at, updated_at) VALUES (?, 'provisioning', ?, 't', 't')",
            [("neg-1", "activate"), ("neg-2", "dispatch")],
        )
    connection.close()

    migrate_storefront_database(path)

    connection = sqlite3.connect(path)
    try:
        assert connection.execute(
            "SELECT negotiation_id, fulfillment_phase, activated_at_utc "
            "FROM vm_delivery_records ORDER BY negotiation_id"
        ).fetchall() == [("neg-1", "ready", None), ("neg-2", "dispatch", None)]
    finally:
        connection.close()


def test_a_recorded_publication_gains_no_published_payload(tmp_path) -> None:
    """A v0.3.0 row's payload is the last attempt's, not one known accepted, so
    its listing has no published payload until its next successful publish."""
    path = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO publications (listing_id, registry_url, payload_json, "
            "published_at, status) VALUES ('L1', 'http://registry.test', '{}', 1, "
            "'published')"
        )
    connection.close()

    migrate_storefront_database(path)

    connection = sqlite3.connect(path)
    try:
        assert connection.execute(
            "SELECT payload_json, published_payload_json FROM publications"
        ).fetchall() == [("{}", None)]
    finally:
        connection.close()


def test_a_recorded_thread_keeps_its_negotiated_scalar(tmp_path) -> None:
    """A v0.3.0 thread's accepted scalar is read under ``negotiated_scalar``,
    exact and unchanged, after the chain runs."""
    path = create_floor_database(tmp_path / "floor.db")
    scalar = str(150 * 10**18)
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO negotiation_threads (negotiation_id, buyer_scheme, "
            "buyer_identifier, seller_scheme, seller_identifier, terminal_state, "
            "agreed_price) VALUES ('neg-1', ?, ?, ?, ?, 'success', ?)",
            (_SELLER.scheme.value, "buyer", _SELLER.scheme.value, _SELLER.identifier, scalar),
        )
    connection.close()

    migrate_storefront_database(path)

    connection = sqlite3.connect(path)
    try:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(negotiation_threads)")
        }
        assert "negotiated_scalar" in columns
        assert "agreed_price" not in columns
        assert connection.execute(
            "SELECT negotiation_id, typeof(negotiated_scalar), negotiated_scalar "
            "FROM negotiation_threads"
        ).fetchall() == [("neg-1", "text", scalar)]
    finally:
        connection.close()


def test_stored_vm_credentials_are_cleared(tmp_path) -> None:
    path = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO vm_settlement_evidence VALUES "
            "('neg-1', 'arkhai.payments.v1', 'digest', 'ref-1', 'verified', '{}')"
        )
        connection.execute(
            "INSERT INTO vm_delivery_records (negotiation_id, status, tenant_credentials, "
            "created_at, updated_at) VALUES ('neg-1', 'ready', 'secret', 't', 't')"
        )
        connection.execute(
            "INSERT INTO escrows (escrow_uid, negotiation_id, status, tenant_credentials, "
            "created_at, updated_at) VALUES ('escrow-1', 'neg-1', 'ready', 'secret', 't', 't')"
        )
        connection.execute(
            "INSERT INTO listings (listing_id, status, created_at, updated_at, "
            "listing_resource, seller_scheme, seller_identifier, storefront_url) "
            "VALUES ('bm-listing', 'open', 't', 't', '{}', ?, ?, 'http://seller.test')",
            (_SELLER.scheme.value, _SELLER.identifier),
        )
        connection.execute(
            "INSERT INTO storefront_listing_bindings (listing_id, site_id, offering_mode, "
            "domain_identity, contract_major, contract_minor, derivation_key, "
            "source_envelope_json, last_reconciled_at, capacity_backing) VALUES "
            "('bm-listing', 'site', 'bare_metal', 'bare_metal.v1', 1, 0, 'key', '{}', 't', "
            "'backed')"
        )
        connection.executemany(
            "INSERT INTO credentials (id, listing_id, role, granted_to, password, created_at) "
            "VALUES (?, ?, 'tenant', 'buyer', 'secret', 't')",
            [("cred-vm", "vm-listing"), ("cred-bm", "bm-listing")],
        )
        connection.execute(
            "INSERT INTO auth_replay_reservations (principal_scheme, principal_identifier, "
            "request_id, request_hash, response_status, response_body, created_at) "
            "VALUES ('eip191', 'buyer', 'req-1', 'hash', 200, ?, 't')",
            (json.dumps({"status": "ready", "tenant_credentials": {"password": "secret"}}),),
        )
        connection.execute(
            "INSERT INTO auth_replay_reservations (principal_scheme, principal_identifier, "
            "request_id, request_hash, response_status, response_body, created_at) "
            "VALUES ('eip191', 'buyer', 'req-2', 'hash', 200, ?, 't')",
            (json.dumps({"action": "accept"}),),
        )
    connection.close()

    migrate_storefront_database(path)

    connection = sqlite3.connect(path)
    try:
        assert connection.execute(
            "SELECT tenant_credentials FROM vm_delivery_records"
        ).fetchall() == [(None,)]
        assert connection.execute("SELECT tenant_credentials FROM escrows").fetchall() == [
            (None,)
        ]
        # Only a listing another offering mode binds keeps its rows.
        assert connection.execute("SELECT id FROM credentials").fetchall() == [("cred-bm",)]
        # The version 2 replay table, whose bodies held them too, is gone.
        assert "auth_replay_reservations" not in schema_snapshot(connection)["tables"]
    finally:
        connection.close()


def test_a_database_from_marketplace_0_4_0_loses_its_replay_table_and_is_compacted(
    tmp_path,
) -> None:
    """deployment-state, "A storefront upgrades from marketplace 0.4.0": the
    version 2 replay table is dropped with its rows, the admission core's table
    added, and the file compacted."""
    path = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(path)
    with connection:
        connection.executemany(
            "INSERT INTO auth_replay_reservations (principal_scheme, principal_identifier, "
            "request_id, request_hash, response_status, response_body, created_at) "
            "VALUES ('eip191', 'buyer', ?, 'hash', 200, ?, 't')",
            [(f"req-{n}", json.dumps({"page": "x" * 2_000})) for n in range(2_000)],
        )
    connection.close()
    before = path.stat().st_size

    report = migrate_storefront_database(path)

    assert report.compacted is True
    assert path.stat().st_size < before / 4
    tables = _snapshot(path)["tables"]
    assert "auth_replay_reservations" not in tables
    assert "authenticated_request_replay" in tables
    assert check_sqlite_file(CHAIN, path).state is CheckState.COMPATIBLE


def test_a_database_with_lifecycle_transport_rows_loses_them_alone_and_is_compacted(tmp_path) -> None:
    """deployment-state, "A storefront upgrades with lifecycle transport rows":
    the lifecycle routes' replay rows are deleted, every other operation row and
    evidence item is kept, and the file is compacted."""
    path = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(path)
    with connection:
        create_servicing_schema(connection)
        connection.executemany(
            "INSERT INTO servicing_operations VALUES ('_lifecycle_transport', ?, ?)",
            [(f"{n:064x}", f"{n:064x}") for n in range(20_000)],
        )
        connection.execute("INSERT INTO servicing_operations VALUES ('deal-1', 'notice-1', 'digest')")
        connection.execute(
            "INSERT INTO servicing_evidence_items (negotiation_id, evidence_id, item) "
            "VALUES ('deal-1', 'lifecycle-request:a', '{}')"
        )
    connection.close()
    before = path.stat().st_size

    report = migrate_storefront_database(path)

    assert report.compacted is True
    assert path.stat().st_size < before / 2
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("SELECT * FROM servicing_operations").fetchall() == [
            ("deal-1", "notice-1", "digest")
        ]
        assert connection.execute(
            "SELECT negotiation_id, evidence_id FROM servicing_evidence_items"
        ).fetchall() == [("deal-1", "lifecycle-request:a")]
    finally:
        connection.close()
    assert check_sqlite_file(CHAIN, path).state is CheckState.COMPATIBLE
