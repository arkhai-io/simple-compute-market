"""The bare-metal storefront's migration command and the startup check it answers.

``bare-metal-storefront-migrate`` applies the storefront's chain to the database
its settings name, reading only the database path;
``--check`` reports the database's state, changes nothing, and succeeds only
for a compatible database; ``--redact-restored-introductions`` redacts every
contact a restored database at the chain holds, needing no key, and with
``--preview`` prints the counts and changes nothing. The startup check the
composition makes before anything opens the database,
``require_compatible_storefront_database``, refuses any other state naming the
command, and creates no file.

A database from before either publication-approval migration, holding a
published listing, is refused by the served application's own startup, built
from configuration files, until the command has migrated it; the same
application then starts in ``operator`` mode and serves the listing.

External boundary: file-backed SQLite in a temp directory; the command runs
through its entry point with its settings in the loader's environment layer and
no configuration file. Only the publication-approval cases start an
application, its site and registry unreachable.
"""

from __future__ import annotations

import dataclasses
import sqlite3
import time
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path

import httpx
import pytest
from custody_keysets import custody_store
from floor_database import create_floor_database
from injected_time import InjectedTime
from market_capacity_publication.approval_client import PublicationApprovalClient
from market_capacity_publication.migrations import (
    PUBLICATION_ACCEPTANCES,
    PUBLICATION_APPROVALS,
)
from market_contact_exchange_storefront import IntroductionRecord
from market_identity import TrustedIdentitySet
from market_schema_migrations import Chain, SqliteMigrationConnection, migrate, schema_snapshot
from storefront_client import StorefrontClient

from arkhai_bare_metal_storefront import migrate as migrate_command
from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.migrations import (
    CHAIN,
    MIGRATION_COMMAND,
    IncompatibleStorefrontDatabase,
    migrate_storefront_database,
    require_compatible_storefront_database,
)
from arkhai_bare_metal_storefront.pool_overrides import compile_publication_clauses
from arkhai_bare_metal_storefront.publication_composition import compose_publication_cycle
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from arkhai_bare_metal_storefront.settlement_composition import (
    BareMetalStorefrontSettlementComposition,
)
from storefront_configuration import (
    ADMIN,
    CONTACT_SECTION,
    SELLER,
    SITE_ID,
    publishable_configuration,
    write_configuration,
)
from test_http_system import _derivation_runtime
from test_publication_cycle import CONTACT_CLAUSE, Site, member, pool

_UNKNOWN_ID = "20991231_001_from_a_newer_image"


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
    """Settings beyond the database path leave no trace in what it migrates,
    including settings the storefront itself would refuse to start with."""
    first, second = tmp_path / "first.db", tmp_path / "second.db"

    assert command(first) == 0
    assert command(
        second,
        port="8123",
        negotiation_watchdog_interval="not-a-number",
    ) == 0

    assert _contents(first) == _contents(second)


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
    store = custody_store(path)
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
    store = custody_store(path)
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


def _contents_of_listings(path: Path) -> list[tuple]:
    with sqlite3.connect(path) as connection:
        return connection.execute(
            "SELECT listing_id, status, listing_resource, accepted_escrows, "
            "settlement_options, demands, max_duration_seconds FROM listings"
        ).fetchall()


async def _published_before(
    tmp_path: Path, monkeypatch, sites: dict[str, Site], missing: str
) -> tuple[Path, list[tuple]]:
    """A floor database brought to the head just before ``missing``, holding one
    listing a publication cycle published there in ``automatic`` mode."""
    path = tmp_path / "storefront.db"
    ids = [migration.id for migration in CHAIN.migrations]
    before = dataclasses.replace(
        CHAIN, migrations=CHAIN.migrations[: ids.index(missing)]
    )

    def migrate_before(target: str) -> None:
        connection = sqlite3.connect(target)
        try:
            migrate(before, SqliteMigrationConnection(connection))
        finally:
            connection.close()

    create_floor_database(path)
    migrate_before(str(path))
    # The application refuses a database behind its chain, so the earlier
    # publication is the cycle the loop composes from the runtime.
    earlier = _derivation_runtime(
        tmp_path, monkeypatch, sites,
        migrate_database=migrate_before,
    )
    earlier = dataclasses.replace(
        earlier,
        settlement_composition=BareMetalStorefrontSettlementComposition.from_raw_config(
            {
                "schema_version": 1,
                "priority": ["contact-exchange.v1"],
                "contact": CONTACT_SECTION,
            },
            resources={
                "marketplace_signer": SELLER,
                "claimant_principal": SELLER.identity,
            },
        ),
        publication_clauses=compile_publication_clauses([CONTACT_CLAUSE]),
        introduction_custody=custody_store(path),
    )
    await earlier.site_projections.poll_once()
    assert (await compose_publication_cycle(earlier).run())["counts"] == {"publish": 1}
    return path, _contents_of_listings(path)


@pytest.mark.parametrize(
    "missing",
    [PUBLICATION_APPROVALS.id, PUBLICATION_ACCEPTANCES.id],
    ids=["before-approvals", "before-acceptances"],
)
async def test_the_application_refuses_a_database_from_before_approval_until_migrated(
    tmp_path, monkeypatch, capsys, missing
):
    """Spec "A storefront upgrades with published listings"."""
    sites = {SITE_ID: Site(pool("pool-1", member("r1", "pool-1")))}
    path, captured = await _published_before(tmp_path, monkeypatch, sites, missing)
    ((listing_id, *_),) = captured
    old_bytes = path.read_bytes()
    write_configuration(
        monkeypatch,
        tmp_path,
        {
            **publishable_configuration(path),
            "capacity": {
                **publishable_configuration(path)["capacity"],
                "publication_approval": "operator",
            },
        },
    )
    monkeypatch.delenv("STOREFRONT_DB_PATH", raising=False)
    app = build_bare_metal_storefront_app(
        registry=build_bare_metal_storefront_registry(
            domain=get_market_domain_contract()
        )
    )

    with pytest.raises(IncompatibleStorefrontDatabase) as refused:
        async with app.router.lifespan_context(app):
            pass
    assert missing in str(refused.value)
    assert f"`{MIGRATION_COMMAND}`" in str(refused.value)
    assert path.read_bytes() == old_bytes

    capsys.readouterr()
    with pytest.raises(SystemExit) as checked:
        migrate_command.main(["--check"])
    assert checked.value.code == 1
    assert missing in capsys.readouterr().out
    assert path.read_bytes() == old_bytes

    migrate_command.main([])

    async with app.router.lifespan_context(app):
        async with StorefrontClient(
            "http://seller",
            signer=ADMIN,
            caller_role="admin",
            expected_publishers=TrustedIdentitySet(identities=(SELLER.identity,)),
            transport=httpx.ASGITransport(app=app),
        ) as admin:
            served = await admin.list_listings(status="open", limit=200)
            approvals = await PublicationApprovalClient(
                admin
            ).list_publication_approvals()

    assert [listing.listing_id for listing in served.listings] == [listing_id]
    assert approvals.mode == "operator"
    assert [(site.approvals, site.awaiting) for site in approvals.sites] == [([], [])]
    assert approvals.unmatched_approvals == []
    assert _contents_of_listings(path) == captured
