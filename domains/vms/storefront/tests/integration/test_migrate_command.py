"""The VM storefront's migration command and the startup check it answers.

``market-storefront-migrate`` applies the storefront's chain to the database its
settings name, reading only the database path and the log level; ``--check``
reports the database's state, changes nothing, and succeeds only for a
compatible database; ``--redact-restored-introductions`` redacts every contact
a restored database at the chain holds, needing no key, and with ``--preview``
prints the counts and changes nothing. The startup check the composition makes
before anything opens the database, ``require_compatible_storefront_database``,
refuses any other state naming the command, and creates no file.

External boundary: file-backed SQLite in a temp directory; the command runs
through its entry point with its settings in the loader's environment layer and
no configuration file. No application is started.
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path

import pytest
from injected_time import InjectedTime
from market_contact_exchange_storefront import (
    IntroductionRecord,
    open_custody_store,
)
from market_schema_migrations import Chain, SqliteMigrationConnection, migrate, schema_snapshot

from market_storefront import migrate as migrate_command
from market_storefront.utils.migrations import (
    CHAIN,
    MIGRATION_COMMAND,
    IncompatibleStorefrontDatabase,
    migrate_storefront_database,
    require_compatible_storefront_database,
)
from tests.custody_keysets import keyset_text
from tests.floor_database import create_floor_database

_UNKNOWN_ID = "20991231_001_from_a_newer_image"
#: A record no release of the chain lists, as a release before the floor left it.
_EARLIER_RECORD = "20250101_001_recorded_by_an_earlier_release"


def _behind(path: Path) -> Path:
    """A database its baselines built and no later migration reached."""
    connection = sqlite3.connect(path)
    try:
        migrate(
            Chain(
                service=CHAIN.service,
                command=CHAIN.command,
                baselines=CHAIN.baselines,
                floor=CHAIN.floor,
            ),
            SqliteMigrationConnection(connection),
        )
    finally:
        connection.close()
    return path


def _ahead(path: Path) -> Path:
    migrate_storefront_database(path)
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.execute("INSERT INTO schema_migrations (id) VALUES (?)", (_UNKNOWN_ID,))
    finally:
        connection.close()
    return path


def _contents(path: Path) -> tuple[dict, list[str], dict[str, list]]:
    """The schema, the recorded IDs, and every other table's rows."""
    connection = sqlite3.connect(path)
    try:
        snapshot = schema_snapshot(connection)
        recorded = sorted(r[0] for r in connection.execute("SELECT id FROM schema_migrations"))
        rows = {
            table: sorted(map(repr, connection.execute(f'SELECT * FROM "{table}"')))
            for table in snapshot["tables"]
        }
    finally:
        connection.close()
    return snapshot, recorded, rows


@pytest.fixture
def command(monkeypatch, tmp_path) -> Callable[..., int]:
    """Run the command with ``configuration`` in the loader's environment layer."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "no-configuration"))

    def run(database: Path, *arguments: str, **configuration: str) -> int:
        monkeypatch.setenv("STOREFRONT_DB_PATH", str(database))
        for name, value in configuration.items():
            monkeypatch.setenv(f"STOREFRONT_{name.upper()}", value)
        try:
            migrate_command.main(list(arguments))
        except SystemExit as exit_:
            return int(exit_.code or 0)
        return 0

    return run


def test_the_console_script_is_the_command():
    (script,) = entry_points(group="console_scripts", name=MIGRATION_COMMAND)
    assert script.load() is migrate_command.main


def test_check_reports_a_behind_database_and_changes_nothing(tmp_path, command, capsys):
    path = _behind(tmp_path / "storefront.db")
    before = path.read_bytes()

    assert command(path, "--check") == 1

    output = capsys.readouterr()
    assert "behind" in output.out
    for migration in CHAIN.migrations:
        assert migration.id in output.out
    assert MIGRATION_COMMAND in output.err
    assert path.read_bytes() == before


def test_check_previews_adopting_a_database_an_earlier_release_built(
    tmp_path, command, capsys
):
    """A v0.3.0 database carrying a record an earlier release wrote: the
    preview names what adoption records, replaces, sets aside, then applies."""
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
    before = path.read_bytes()

    assert command(path, "--check") == 1

    output = capsys.readouterr().out
    assert f"supported baseline to be adopted: {', '.join(CHAIN.baseline_ids)}" in output
    assert "replacing the records of marketplace 0.3.0" in output
    assert f"records set aside: {_EARLIER_RECORD}" in output
    assert f"pending: {', '.join(m.id for m in CHAIN.migrations)}" in output
    assert path.read_bytes() == before

    assert command(path) == 0
    assert command(path, "--check") == 0


def test_check_on_no_database_creates_none(tmp_path, command):
    path = tmp_path / "missing" / "storefront.db"

    assert command(path, "--check") == 1

    assert not path.parent.exists()


def test_check_passes_once_the_command_has_migrated(tmp_path, command):
    path = tmp_path / "storefront.db"

    assert command(path) == 0
    assert command(path) == 0
    assert command(path, "--check") == 0


def test_the_command_refuses_an_ahead_database(tmp_path, command, capsys):
    path = _ahead(tmp_path / "storefront.db")
    before = path.read_bytes()

    assert command(path) == 1

    assert _UNKNOWN_ID in capsys.readouterr().err
    assert path.read_bytes() == before


def test_two_configurations_give_one_schema_and_one_set_of_rows(tmp_path, command):
    """Settings beyond the database path leave no trace in what it migrates."""
    first, second = tmp_path / "first.db", tmp_path / "second.db"

    assert command(first) == 0
    assert command(
        second,
        log_level="DEBUG",
        agent_name="another-storefront",
        base_url="http://elsewhere.test:8001",
    ) == 0

    assert _contents(first) == _contents(second)


def test_the_command_resolves_none_of_the_storefronts_configuration():
    """The storefront's configuration module resolves its chains, agent id and
    base URL when it is imported; the command never imports it."""
    probe = (
        "import sys, market_storefront.migrate; "
        "sys.exit('market_storefront.utils.config' in sys.modules)"
    )
    assert subprocess.run([sys.executable, "-c", probe], check=False).returncode == 0


def test_a_configuration_naming_no_database_is_refused(tmp_path, command, capsys):
    assert command(tmp_path / "unused.db", db_path='""') == 1

    assert "db_path" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("database", "named"),
    [
        (_behind, lambda: [m.id for m in CHAIN.migrations]),
        (_ahead, lambda: [_UNKNOWN_ID]),
    ],
    ids=["behind", "ahead"],
)
def test_the_startup_check_refuses_a_database_not_at_the_chain(tmp_path, database, named):
    path = database(tmp_path / "storefront.db")
    before = path.read_bytes()

    with pytest.raises(IncompatibleStorefrontDatabase) as refused:
        require_compatible_storefront_database(path)

    assert f"`{MIGRATION_COMMAND}`" in str(refused.value)
    for migration_id in named():
        assert migration_id in str(refused.value)
    assert path.read_bytes() == before


def test_the_startup_check_refuses_no_database_and_creates_none(tmp_path):
    path = tmp_path / "missing" / "storefront.db"

    with pytest.raises(IncompatibleStorefrontDatabase) as refused:
        require_compatible_storefront_database(path)

    assert f"`{MIGRATION_COMMAND}`" in str(refused.value)
    assert not path.parent.exists()


_REDACTION = "--redact-restored-introductions"
#: Introductions a restored backup holds revealed, and one it holds redacted.
_RESTORED_REVEALED = ("a1" * 32, "a2" * 32)
_RESTORED_REDACTED = "a3" * 32
_HELD = "held-before-selection"


async def _restored(path: Path) -> Path:
    """A database at the chain holding contacts, as a restored backup does.

    Two introductions are revealed through custody as the storefront opens it,
    a third is revealed then redacted, and one contact is held before any
    introduction exists.
    """
    migrate_storefront_database(path)
    store = open_custody_store(path, keyset_text())
    try:
        for obligation_ref in (*_RESTORED_REVEALED, _RESTORED_REDACTED):
            await store.reveal(
                IntroductionRecord(
                    obligation_ref=obligation_ref,
                    agreement_ref="neg",
                    buyer_contact={"email": "restored-buyer@example.invalid"},
                    seller_contact={"telegram": "@restored_seller"},
                    introduction_package={"channel": "telegram"},
                )
            )
        await store.redact(_RESTORED_REDACTED)
        with store.engine.begin() as connection:
            store.custody.hold(connection, _HELD, "buyer", {"email": "held@example.invalid"})
    finally:
        store.dispose()
    return path


def _introductions(path: Path) -> list[tuple]:
    connection = sqlite3.connect(path)
    try:
        return connection.execute(
            "SELECT introduction_id, contact_a IS NULL, contact_b IS NULL, redacted_at "
            "FROM custody_introductions ORDER BY introduction_id"
        ).fetchall()
    finally:
        connection.close()


def _held(path: Path) -> list[tuple]:
    connection = sqlite3.connect(path)
    try:
        return connection.execute("SELECT held_id FROM custody_held_contacts").fetchall()
    finally:
        connection.close()


async def test_the_restore_redaction_redacts_every_contact_a_restored_database_holds(
    tmp_path, command, capsys, injected_source: InjectedTime
):
    path = await _restored(tmp_path / "restored.db")
    (earlier,) = [row[3] for row in _introductions(path) if row[0] == _RESTORED_REDACTED]
    assert earlier is not None
    injected_source.set(injected_source.now() + 60)
    redacted_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(injected_source.now()))

    # The command is given no keyset: the redaction decrypts nothing.
    assert command(path, _REDACTION) == 0

    assert capsys.readouterr().out == (
        f"{CHAIN.service}: restore redaction redacted 2 introduction(s) "
        "and discarded 1 held contact(s).\n"
    )
    assert _introductions(path) == sorted(
        [(ref, 1, 1, redacted_at) for ref in _RESTORED_REVEALED]
        + [(_RESTORED_REDACTED, 1, 1, earlier)]
    )
    assert _held(path) == []
    store = open_custody_store(path, keyset_text())
    try:
        for obligation_ref in _RESTORED_REVEALED:
            record = await store.read(obligation_ref, agreement_ref="neg")
            assert record is not None and record.payloads_deleted_at == redacted_at
    finally:
        store.dispose()
    # The database is still at the chain, so the storefront starts on it.
    assert command(path, "--check") == 0


async def test_the_restore_redaction_preview_prints_the_counts_and_changes_nothing(
    tmp_path, command, capsys, injected_source: InjectedTime
):
    path = await _restored(tmp_path / "restored.db")
    before = path.read_bytes()

    assert command(path, _REDACTION, "--preview") == 0

    assert capsys.readouterr().out == (
        f"{CHAIN.service}: restore redaction would redact 2 introduction(s) "
        "and discard 1 held contact(s); nothing was changed.\n"
    )
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "database",
    [_behind, _ahead, lambda path: path.parent / "missing" / "storefront.db"],
    ids=["behind", "ahead", "absent"],
)
@pytest.mark.parametrize("preview", [(), ("--preview",)], ids=["redaction", "preview"])
def test_the_restore_redaction_refuses_a_database_not_at_the_chain(
    tmp_path, command, capsys, database, preview
):
    path = database(tmp_path / "storefront.db")
    before = path.read_bytes() if path.exists() else None

    assert command(path, _REDACTION, *preview) == 1

    error = capsys.readouterr().err
    assert "restore redaction runs only on a database at its migrations" in error
    assert f"`{MIGRATION_COMMAND}`" in error
    if before is None:
        assert not path.parent.exists()
    else:
        assert path.read_bytes() == before


@pytest.mark.parametrize(
    "arguments",
    [("--preview",), ("--check", "--preview"), ("--check", _REDACTION)],
    ids=["preview-alone", "check-preview", "check-redaction"],
)
def test_the_preview_belongs_to_the_restore_redaction_alone(tmp_path, command, arguments):
    path = tmp_path / "storefront.db"

    assert command(path, *arguments) == 2

    assert not path.exists()
