"""The bare-metal storefront's chain: its baselines, adoption at the floor, and refusals.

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
from custody_keysets import custody_store
from floor_database import create_floor_database, floor_ids, floor_snapshot
from injected_time import InjectedTime
from market_capacity_publication.migrations import (
    PUBLICATION_ACCEPTANCES,
    PUBLICATION_APPROVAL_TABLES,
)
from market_contact_exchange_storefront import (
    IntroductionPayloadsDeletedError,
    IntroductionRecord,
)
from market_deal_servicing import create_schema as create_servicing_schema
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

from arkhai_bare_metal_storefront.migrations import (
    CHAIN,
    FLOOR_IDS,
    migrate_storefront_database,
)

_LATER = tuple(migration.id for migration in CHAIN.migrations)
#: A record no release of the chain lists, as a release before the floor left it.
_EARLIER_RECORD = "bare-metal-storefront-0000-recorded-by-an-earlier-release"
_DROP_HOSTED_LIFECYCLE = "bare-metal-storefront-0021-drop-hosted-lifecycle"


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


def test_a_rerun_changes_nothing(tmp_path) -> None:
    path = tmp_path / "storefront.db"
    migrate_storefront_database(path)
    before = path.read_bytes()

    report = migrate_storefront_database(path)

    assert report.applied == ()
    assert path.read_bytes() == before


def test_a_floor_database_whose_store_never_opened_gains_its_tables(tmp_path) -> None:
    path = create_floor_database(tmp_path / "quiet.db")
    tables = _snapshot(path)["tables"]
    assert "bare_metal_lifecycle_cursor" not in tables
    assert not any(name.startswith("servicing_") for name in tables)

    migrate_storefront_database(path)

    fresh = tmp_path / "fresh.db"
    migrate_storefront_database(fresh)
    assert _snapshot(path) == _snapshot(fresh)
    tables = _snapshot(path)["tables"]
    assert "servicing_page_position" in tables
    assert "bare_metal_lifecycle_cursor" not in tables


def test_a_store_opened_cursor_is_tolerated_then_dropped_for_the_kits_page_position(tmp_path) -> None:
    """A v0.3.0 database whose store opened holds the lifecycle's cursor: the
    store-open migration tolerates it, and the page-position migration drops
    it, its rotation position lost, beside the kit's empty position table."""
    path = create_floor_database(tmp_path / "opened.db")
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS bare_metal_lifecycle_cursor "
            "(id INTEGER PRIMARY KEY CHECK (id=1), continuation TEXT)"
        )
        connection.execute("INSERT INTO bare_metal_lifecycle_cursor VALUES (1, 'page-7')")
    connection.close()

    report = migrate_storefront_database(path)

    assert report.applied == _LATER
    assert "bare-metal-storefront-0020-servicing-page-position" in _LATER
    fresh = tmp_path / "fresh.db"
    migrate_storefront_database(fresh)
    assert _snapshot(path) == _snapshot(fresh)
    connection = sqlite3.connect(path)
    try:
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name='bare_metal_lifecycle_cursor'"
        ).fetchall() == []
        assert connection.execute("SELECT * FROM servicing_page_position").fetchall() == []
    finally:
        connection.close()


def test_the_accepted_site_generations_table_is_dropped(tmp_path) -> None:
    """A build between v0.2.29 and v0.3.0 recorded the table's migration, which
    v0.3.0 kept and no later chain lists: adoption sets the record aside, and
    a migration after the baseline drops the table."""
    record = "bare-metal-storefront-0011-accepted-site-generations"
    path = create_floor_database(tmp_path / "old.db", earlier_records=(record,))
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "CREATE TABLE bare_metal_accepted_site_generations (site_id TEXT PRIMARY KEY)"
        )
        connection.execute("INSERT INTO bare_metal_accepted_site_generations VALUES ('site')")
    connection.close()

    report = migrate_storefront_database(path)

    assert report.adopted is True
    assert report.set_aside == (record,)
    assert "bare-metal-storefront-0018-drop-accepted-site-generations" in report.applied
    assert "bare_metal_accepted_site_generations" not in _snapshot(path)["tables"]
    assert _recorded(path) == sorted(CHAIN.ids)


def test_the_hosted_lifecycle_an_earlier_release_created_is_dropped(tmp_path) -> None:
    """Every v0.2.x release recorded the hosted lifecycle's migration under a
    number v0.3.0 reused: adoption sets the record aside, and the table and its
    rows are dropped by a migration after the baseline."""
    record = "bare-metal-storefront-0008-hosted-physical-lifecycle"
    path = create_floor_database(tmp_path / "hosted.db", earlier_records=(record,))
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "CREATE TABLE bare_metal_hosted_lifecycle (obligation_ref TEXT PRIMARY KEY, "
            "physical_state TEXT NOT NULL DEFAULT 'accepted')"
        )
        connection.execute(
            "CREATE INDEX idx_bare_metal_hosted_physical_state "
            "ON bare_metal_hosted_lifecycle(physical_state)"
        )
        connection.execute(
            "CREATE TRIGGER bare_metal_hosted_binding_immutable "
            "BEFORE UPDATE OF obligation_ref ON bare_metal_hosted_lifecycle "
            "BEGIN SELECT RAISE(ABORT, 'immutable'); END"
        )
        connection.execute("INSERT INTO bare_metal_hosted_lifecycle VALUES ('obligation', 'held')")
    connection.close()
    assert check_sqlite_file(CHAIN, path).set_aside == (record,)

    report = migrate_storefront_database(path)

    assert report.adopted is True
    assert report.set_aside == (record,)
    assert _DROP_HOSTED_LIFECYCLE in report.applied
    fresh = tmp_path / "fresh.db"
    migrate_storefront_database(fresh)
    assert _snapshot(path) == _snapshot(fresh)
    assert _recorded(path) == sorted(CHAIN.ids)


def test_the_hosted_lifecycle_drop_changes_nothing_on_a_fresh_database(tmp_path) -> None:
    without_drop = tuple(m for m in CHAIN.migrations if m.id != _DROP_HOSTED_LIFECYCLE)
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

        assert report.applied == (_DROP_HOSTED_LIFECYCLE,)
        assert schema_snapshot(connection) == before
    finally:
        connection.close()


def test_a_database_missing_a_floor_id_is_refused_and_unchanged(tmp_path) -> None:
    path = create_floor_database(tmp_path / "older.db")
    missing = FLOOR_IDS[-1]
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
    assert "bare-metal-storefront-migrate" in str(refused.value)
    assert path.read_bytes() == before


def test_a_failing_later_migration_is_named_and_left_pending(tmp_path) -> None:
    def fail(connection: sqlite3.Connection) -> None:
        connection.execute("CREATE TABLE half_done (id TEXT)")
        raise RuntimeError("domain migration failed")

    failing = dataclasses.replace(
        CHAIN,
        migrations=(*CHAIN.migrations, Migration("bare-metal-storefront-9999-fails", fail)),
    )
    path = tmp_path / "storefront.db"
    connection = sqlite3.connect(path)
    try:
        with pytest.raises(MigrationFailed) as failed:
            migrate(failing, SqliteMigrationConnection(connection))
        assert failed.value.migration_id == "bare-metal-storefront-9999-fails"

        result = check(failing, SqliteMigrationConnection(connection))
        assert result.state is CheckState.BEHIND
        assert result.pending == ("bare-metal-storefront-9999-fails",)
        assert "half_done" not in schema_snapshot(connection)["tables"]
    finally:
        connection.close()


def test_delivery_activation_marks_a_requested_delivery_dispatched_and_strips_access(
    tmp_path,
) -> None:
    path = create_floor_database(tmp_path / "floor.db")
    connection = sqlite3.connect(path)
    with connection:
        # The migration reads only whether a materialization artifact exists;
        # the artifact is planted without the listing, binding, and negotiation
        # its owner trigger requires.
        connection.execute("DROP TRIGGER storefront_domain_artifact_owner_insert")
        for negotiation_id, materialized in (("requested", True), ("unrequested", False)):
            connection.execute(
                "INSERT INTO bare_metal_fulfillment_lifecycle (negotiation_id, "
                "settlement_ref, site_id, physical_resource_id, capacity_reservation_id, "
                "state) VALUES (?, ?, 'site', 'host', ?, 'capacity_reserved')",
                (negotiation_id, f"ref-{negotiation_id}", f"reservation-{negotiation_id}"),
            )
            if materialized:
                connection.execute(
                    "INSERT INTO storefront_domain_artifacts (negotiation_id, "
                    "artifact_slot, offering_mode, domain_identity, contract_major, "
                    "contract_minor, artifact_json) VALUES (?, 'materialization', "
                    "'bare_metal', 'arkhai.bare_metal', 1, 0, '{}')",
                    (negotiation_id,),
                )
        # A private-range address standing for a host; nothing here reaches it.
        connection.execute(
            "INSERT INTO auth_replay_reservations (principal_scheme, principal_identifier, "
            "request_id, request_hash, response_status, response_body, created_at) "
            "VALUES ('eip191', 'buyer', 'access', 'hash', 200, ?, 't')",
            (json.dumps({"method": "ssh", "host": "10.0.0.1", "port": 22, "username": "u"}),),
        )
    connection.close()

    migrate_storefront_database(path)

    connection = sqlite3.connect(path)
    try:
        states = dict(
            connection.execute(
                "SELECT negotiation_id, state FROM bare_metal_fulfillment_lifecycle"
            ).fetchall()
        )
        assert states == {"requested": "dispatch", "unrequested": "capacity_reserved"}
        # The version 2 replay table, whose bodies held access, is gone.
        assert "auth_replay_reservations" not in schema_snapshot(connection)["tables"]
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(bare_metal_fulfillment_lifecycle)")
        }
        assert "activated_at_utc" in columns
    finally:
        connection.close()


#: The migrations after the floor the marketplace v0.4.0 release's chain held:
#: a database that release migrated records the chain's baselines and these.
_V0_4_0_LATER = (
    "20261106_001_negotiation_message_terms",
    "20261111_001_publication_published_payload",
    "20261111_002_negotiation_negotiated_scalar",
    "20261111_003_listing_availability",
    "bare-metal-storefront-0016-delivery-activation",
    "bare-metal-storefront-0017-store-open-tables",
    "bare-metal-storefront-0018-drop-accepted-site-generations",
    "bare-metal-storefront-0019-payment-observations",
    "bare-metal-storefront-0020-servicing-page-position",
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
    store = custody_store(path)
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


def _tables(path: Path) -> set[str]:
    connection = sqlite3.connect(path)
    try:
        return {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        connection.close()


def test_the_publication_approval_tables_are_created_empty_and_not_backfilled(tmp_path) -> None:
    """A database at the floor and a fresh one both reach the head with the
    approval record and withdrawal epochs, empty: a stored listing is its own
    approved baseline, so nothing is backfilled."""
    floor = create_floor_database(tmp_path / "floor.db")
    assert not _tables(floor) & PUBLICATION_APPROVAL_TABLES

    migrate_storefront_database(floor)
    migrate_storefront_database(tmp_path / "fresh.db")

    for path in (floor, tmp_path / "fresh.db"):
        assert PUBLICATION_APPROVAL_TABLES <= _tables(path)
        connection = sqlite3.connect(path)
        try:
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
