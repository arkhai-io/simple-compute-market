"""The VM storefront's chain: its baselines, adoption at the floor, and refusals.

Library integration: real SQLite files migrated through the chain's engine, no
application. A v0.3.0 database is built from the floor fixture's stored DDL
with every ID that release's chain recorded (``tests/floor_database.py``); a
v0.4.0 database is that database migrated through the later migrations the
v0.4.0 release's chain held, which are unchanged since.
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3
import time
from pathlib import Path

import pytest
from injected_time import InjectedTime
from market_capacity_publication.migrations import (
    PUBLICATION_ACCEPTANCES,
    PUBLICATION_APPROVAL_TABLES,
)
from market_contact_exchange_storefront import (
    IntroductionPayloadsDeletedError,
    IntroductionRecord,
    open_custody_store,
)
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
from tests.custody_keysets import keyset_text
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


_OPENING_LISTINGS = "20261202_001_vm_opening_listings"


def _rows_by_table(path: Path) -> dict:
    connection = sqlite3.connect(path)
    try:
        return {
            name: connection.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall()
            for (name,) in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name != 'schema_migrations' "
                "AND sql NOT LIKE '%WITHOUT ROWID%'"
            ).fetchall()
        }
    finally:
        connection.close()


@pytest.mark.parametrize("start", ["floor", "head-before"])
def test_the_opening_listing_table_is_created_empty(tmp_path, start) -> None:
    """No earlier opening was recorded, so nothing is backfilled."""
    path = create_floor_database(tmp_path / "floor.db")
    if start == "head-before":
        ids = [migration.id for migration in CHAIN.migrations]
        earlier = dataclasses.replace(
            CHAIN, migrations=CHAIN.migrations[: ids.index(_OPENING_LISTINGS)]
        )
        connection = sqlite3.connect(path)
        try:
            migrate(earlier, SqliteMigrationConnection(connection))
        finally:
            connection.close()
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "INSERT INTO stage_events (ts, stage, event, data) "
            "VALUES ('t', 'kept', 'kept', '{}')"
        )
    connection.close()
    assert "vm_opening_listings" not in _snapshot(path)["tables"]
    before = _rows_by_table(path)

    report = migrate_storefront_database(path)

    assert _OPENING_LISTINGS in report.applied
    after = _rows_by_table(path)
    assert after["vm_opening_listings"] == []
    assert after["stage_events"] == before["stage_events"]
    if start == "head-before":
        assert report.applied == (_OPENING_LISTINGS,)
        del after["vm_opening_listings"]
        assert after == before
    migrated = path.read_bytes()
    assert migrate_storefront_database(path).applied == ()
    assert path.read_bytes() == migrated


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


#: The migrations after the floor the marketplace v0.4.0 release's chain held:
#: a database that release migrated records the chain's baselines and these.
_V0_4_0_LATER = (
    "20261106_001_negotiation_message_terms",
    "20261111_001_publication_published_payload",
    "20261111_002_negotiation_negotiated_scalar",
    "20261111_003_listing_availability",
    "20261106_001_vm_delivery_activation",
    "20261106_002_vm_credentials_cleared",
    "20261109_001_vm_store_open_tables",
    "20261109_002_vm_frozen_inventory_dropped",
    "20261115_001_vm_payment_observations",
    "20261116_001_vm_servicing_page_position",
)
_INTRODUCTIONS_INTO_CUSTODY = "contact_exchange_introductions_into_custody"
_MECHANISM = "contact-exchange.v1"
#: Introductions a release revealed: one still revealed, one whose payloads the
#: release deleted, and one whose seller-side delivery was claimed.
_REVEALED = "aa" * 32
_REDACTED = "bb" * 32
_CLAIMED = "cc" * 32
_CREATED_AT = {
    _REVEALED: "2026-10-01T09:00:00Z",
    _REDACTED: "2026-09-01T09:00:00Z",
    _CLAIMED: "2026-10-02T09:00:00Z",
}
_DELETED_AT = "2026-10-15T08:00:00Z"
_RELEASE_BUYER = {"email": "release-buyer@example.invalid"}
_RELEASE_SELLER = {"telegram": "@release_seller_handle"}
#: Every contact value a release database holds, none of which may remain.
_RELEASE_CONTACT_VALUES = (b"release-buyer@example.invalid", b"@release_seller_handle")
_PACKAGE = '{"channel": "telegram", "profile": "default", "terms": "Net-30 prose."}'
_RETENTION = {
    "window_seconds": 2592000,
    "basis": "current_policy",
    "scope": "introduction_record",
}
#: The principals the recorded outcomes are keyed under; neither is a real identity.
_BUYER_PRINCIPAL = ("eip191", "0x" + "b1" * 20)
_SELLER_PRINCIPAL = ("ed25519", "5e" * 32)
_RELEASES = pytest.mark.parametrize("release", ["0.3.0", "0.4.0"])


def _recorded_form(body: object) -> str:
    """A body as the storefront records an outcome."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _release_reveal(obligation_ref: str, counterparty: dict) -> dict:
    """A reveal as the release's introduction routes answered and recorded it."""
    return {
        "obligation_ref": obligation_ref,
        "mechanism": _MECHANISM,
        "revealed": True,
        "introduction": json.loads(_PACKAGE),
        "counterparty_contact": counterparty,
        "retention": _RETENTION,
    }


#: The outcomes a release recorded for exact retry, keyed by request ID: the
#: principal, the status and the body (``None`` for a request still running).
#: Three hold a counterparty's contact, which the dropped replay table takes
#: with it.
_RECORDED: dict[str, tuple[tuple[str, str], int | None, object]] = {
    "start-revealed": (_BUYER_PRINCIPAL, 200, _release_reveal(_REVEALED, _RELEASE_SELLER)),
    "read-claimed": (_SELLER_PRINCIPAL, 200, _release_reveal(_CLAIMED, _RELEASE_BUYER)),
    "start-claimed": (_BUYER_PRINCIPAL, 200, _release_reveal(_CLAIMED, _RELEASE_SELLER)),
    "read-redacted": (
        _BUYER_PRINCIPAL,
        410,
        {"code": "introduction_payloads_deleted", "payloads_deleted_at": _DELETED_AT},
    ),
    "read-unstarted": (
        _SELLER_PRINCIPAL,
        409,
        {"detail": "introduction has not been started"},
    ),
    "negotiate": (_BUYER_PRINCIPAL, 200, {"action": "accept", "negotiation_id": "neg-1"}),
    "running": (_BUYER_PRINCIPAL, None, None),
}


def _release_database(path: Path, release: str) -> Path:
    """A database as the ``release`` storefront left it, holding no rows."""
    create_floor_database(path)
    if release == "0.4.0":
        through_v0_4_0 = tuple(m for m in CHAIN.migrations if m.id in _V0_4_0_LATER)
        assert len(through_v0_4_0) == len(_V0_4_0_LATER)
        connection = sqlite3.connect(path)
        try:
            migrate(
                dataclasses.replace(CHAIN, migrations=through_v0_4_0),
                SqliteMigrationConnection(connection),
            )
        finally:
            connection.close()
        assert _recorded(path) == sorted((*CHAIN.baseline_ids, *_V0_4_0_LATER))
    return path


def _plant_introductions(path: Path) -> None:
    """The introductions and recorded outcomes the release wrote, as it wrote them."""
    connection = sqlite3.connect(path)
    with connection:
        for obligation_ref in (_REVEALED, _REDACTED, _CLAIMED):
            connection.execute(
                "INSERT INTO contact_introductions (obligation_ref, agreement_ref, "
                "buyer_contact, seller_contact, introduction_package, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    obligation_ref,
                    f"neg-{obligation_ref[:2]}",
                    json.dumps(_RELEASE_BUYER, sort_keys=True),
                    json.dumps(_RELEASE_SELLER, sort_keys=True),
                    _PACKAGE,
                    _CREATED_AT[obligation_ref],
                ),
            )
        # The release's one-way redaction, the only update its trigger admits.
        connection.execute(
            "UPDATE contact_introductions SET payloads_deleted_at = ?, "
            "buyer_contact = '{}', seller_contact = '{}' WHERE obligation_ref = ?",
            (_DELETED_AT, _REDACTED),
        )
        connection.execute(
            "INSERT INTO contact_introduction_seller_dispatches (obligation_ref, claimed_at) "
            "VALUES (?, '2026-10-02T09:00:05Z')",
            (_CLAIMED,),
        )
        for request_id, ((scheme, identifier), status, body) in _RECORDED.items():
            connection.execute(
                "INSERT INTO auth_replay_reservations (principal_scheme, "
                "principal_identifier, request_id, request_hash, response_status, "
                "response_body, attempt_token, lease_until, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, '2026-10-01T09:00:00Z')",
                (
                    scheme,
                    identifier,
                    request_id,
                    "0" * 64,
                    status,
                    None if body is None else _recorded_form(body),
                    "attempt" if body is None else None,
                    1_790_000_000 if body is None else None,
                ),
            )
    connection.close()


def _plant_overflowing_introductions(path: Path) -> None:
    """Introductions as long as the release's bounds admit, half of them redacted.

    Each row overflows its page; the release's redaction shrank half of them,
    freeing their overflow pages with the contacts still written on them.
    """
    buyer = json.dumps(
        {f"key{index}": f"overflowing-buyer-{index}-" + "x" * 480 for index in range(16)},
        sort_keys=True,
    )
    seller = json.dumps({"telegram": "@overflowing_seller"}, sort_keys=True)
    package = json.dumps({"channel": "telegram", "terms": "t" * 4000}, sort_keys=True)
    connection = sqlite3.connect(path)
    try:
        with connection:
            for index in range(8):
                connection.execute(
                    "INSERT INTO contact_introductions (obligation_ref, agreement_ref, "
                    "buyer_contact, seller_contact, introduction_package) "
                    "VALUES (?, 'neg-long', ?, ?, ?)",
                    (f"{index:064x}", buyer, seller, package),
                )
        with connection:
            connection.execute(
                "UPDATE contact_introductions SET payloads_deleted_at = ?, "
                "buyer_contact = '{}', seller_contact = '{}' "
                "WHERE agreement_ref = 'neg-long' AND CAST(substr(obligation_ref, 64) "
                "AS INTEGER) % 2 = 0",
                (_DELETED_AT,),
            )
        assert connection.execute("PRAGMA freelist_count").fetchone()[0] > 0
    finally:
        connection.close()


def _rows(path: Path, query: str) -> list[tuple]:
    connection = sqlite3.connect(path)
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def _migration_time(source: InjectedTime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(source.now()))


@_RELEASES
def test_every_release_introduction_becomes_a_tombstone_and_its_claim_is_kept(
    tmp_path, release, injected_source
) -> None:
    path = _release_database(tmp_path / "release.db", release)
    _plant_introductions(path)
    claims = "SELECT * FROM contact_introduction_seller_dispatches ORDER BY obligation_ref"
    claims_schema = (
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE name LIKE 'contact_introduction%' ORDER BY name"
    )
    claims_before = _rows(path, claims)
    assert claims_before == [(_CLAIMED, "2026-10-02T09:00:05Z")]
    schema_before = [row for row in _rows(path, claims_schema) if "seller_dispatches" in row[1]]

    report = migrate_storefront_database(path)

    assert _INTRODUCTIONS_INTO_CUSTODY in report.applied
    migrated_at = _migration_time(injected_source)
    assert _rows(
        path,
        "SELECT introduction_id, role_a, contact_a, role_b, contact_b, context, "
        "revealed_at, redacted_at, promoted_from, promoted_slot "
        "FROM custody_introductions ORDER BY introduction_id",
    ) == [
        (_REVEALED, "buyer", None, "seller", None, _PACKAGE, _CREATED_AT[_REVEALED],
         migrated_at, None, None),
        (_REDACTED, "buyer", None, "seller", None, _PACKAGE, _CREATED_AT[_REDACTED],
         _DELETED_AT, None, None),
        (_CLAIMED, "buyer", None, "seller", None, _PACKAGE, _CREATED_AT[_CLAIMED],
         migrated_at, None, None),
    ]
    assert _rows(path, "SELECT * FROM custody_held_contacts") == []
    # The plaintext table goes with its triggers and index; the claims stay.
    assert _rows(path, claims_schema) == schema_before
    assert _rows(path, claims) == claims_before
    fresh = tmp_path / "fresh.db"
    migrate_storefront_database(fresh)
    assert _snapshot(path) == _snapshot(fresh)


@_RELEASES
def test_no_release_contact_remains_in_the_database_file(
    tmp_path, release, injected_source
) -> None:
    """Pages a release's redaction freed may still hold contacts, wherever any
    table has since reused them, and the release's recorded reveals held them
    too; the version 2 replay table is dropped, and the run compacts the
    database after the chain."""
    path = _release_database(tmp_path / "release.db", release)
    _plant_introductions(path)
    _plant_overflowing_introductions(path)
    raw = path.read_bytes()
    assert all(value in raw for value in _RELEASE_CONTACT_VALUES)
    assert b"overflowing-buyer-" in raw

    migrate_storefront_database(path)

    raw = path.read_bytes()
    for value in (*_RELEASE_CONTACT_VALUES, b"overflowing-buyer-", b"@overflowing_seller"):
        assert value not in raw
    assert _rows(path, "SELECT COUNT(*) FROM custody_introductions") == [(11,)]
    assert _rows(
        path, "SELECT COUNT(*) FROM custody_introductions WHERE redacted_at IS NULL"
    ) == [(0,)]


@_RELEASES
async def test_a_start_read_or_end_of_a_release_introduction_answers_the_deleted_outcome(
    tmp_path, release, injected_source
) -> None:
    """Through custody as the storefront opens it over its migrated database."""
    path = _release_database(tmp_path / "release.db", release)
    _plant_introductions(path)
    migrate_storefront_database(path)
    migrated_at = _migration_time(injected_source)
    store = open_custody_store(path, keyset_text())
    try:
        for obligation_ref, deleted_at in (
            (_REVEALED, migrated_at),
            (_REDACTED, _DELETED_AT),
            (_CLAIMED, migrated_at),
        ):
            record = await store.read(obligation_ref, agreement_ref="neg")
            assert record is not None
            assert record.payloads_deleted_at == deleted_at
            assert record.buyer_contact == record.seller_contact == {}
            with pytest.raises(IntroductionPayloadsDeletedError) as deleted:
                await store.reveal(
                    IntroductionRecord(
                        obligation_ref=obligation_ref,
                        agreement_ref="neg",
                        buyer_contact=_RELEASE_BUYER,
                        seller_contact=_RELEASE_SELLER,
                        introduction_package=json.loads(_PACKAGE),
                    )
                )
            assert deleted.value.payloads_deleted_at == deleted_at
            assert await store.end(obligation_ref) == deleted_at
    finally:
        store.dispose()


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


def test_the_publication_approval_tables_are_created_empty_and_not_backfilled(tmp_path) -> None:
    """A database at the floor and a fresh one both reach the head with the
    approval record and withdrawal epochs, empty, and
    no row is backfilled: a stored listing is its own approved baseline."""
    floor = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(floor)
    try:
        assert not _tables(connection) & PUBLICATION_APPROVAL_TABLES
    finally:
        connection.close()

    migrate_storefront_database(floor)
    migrate_storefront_database(tmp_path / "fresh.db")

    for path in (floor, tmp_path / "fresh.db"):
        connection = sqlite3.connect(path)
        try:
            assert PUBLICATION_APPROVAL_TABLES <= _tables(connection)
            for table in PUBLICATION_APPROVAL_TABLES:
                assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,)
            columns = {
                table: [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]
                for table in PUBLICATION_APPROVAL_TABLES
            }
        finally:
            connection.close()
        assert columns["publication_approvals"] == [
            "derivation_key", "terms_digest", "epoch", "approved_by", "approved_at",
        ]
        assert columns["publication_withdrawals"] == [
            "derivation_key", "epoch", "closed", "withdrawn_at",
        ]


def _tables(connection: sqlite3.Connection) -> set[str]:
    return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_the_publication_acceptance_record_joins_the_chain(tmp_path) -> None:
    """A database at the floor and a fresh one reach one schema with the
    acceptance record, and the chain without it refuses the upgraded database
    as ahead, unchanged."""
    floor = create_floor_database(tmp_path / "floor.db")
    fresh = tmp_path / "fresh.db"
    with sqlite3.connect(floor) as connection:
        connection.execute(
            "INSERT INTO publications (listing_id, registry_url, payload_json, "
            "published_at, status) VALUES "
            "('lst-1', 'https://registry.example', '{}', 1, 'published')"
        )
    migrate_storefront_database(floor)
    migrate_storefront_database(fresh)

    with sqlite3.connect(floor) as connection:
        assert connection.execute("SELECT * FROM publication_acceptances").fetchall() == [
            ("lst-1", "https://registry.example")
        ]
    assert _snapshot(floor) == _snapshot(fresh)
    assert "publication_acceptances" in _snapshot(fresh)["tables"]
    earlier = dataclasses.replace(
        CHAIN,
        migrations=tuple(
            migration
            for migration in CHAIN.migrations
            if migration.id != PUBLICATION_ACCEPTANCES.id
        ),
    )
    assert check_sqlite_file(earlier, floor).state is CheckState.AHEAD
    connection = sqlite3.connect(floor)
    try:
        with pytest.raises(MigrationRefused):
            migrate(earlier, SqliteMigrationConnection(connection))
    finally:
        connection.close()
    assert _snapshot(floor) == _snapshot(fresh)
