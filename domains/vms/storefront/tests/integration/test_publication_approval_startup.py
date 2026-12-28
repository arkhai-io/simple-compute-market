"""The VM storefront started over a database from before publication approval.

The database starts as the v0.3.0 release left it and is brought to the head
before each migration the publication approval record adds, then holds what a
storefront publishing one listing wrote. The real app and lifespan refuse it,
the migration command previews and applies it through its entry point, and the
same app then starts in `operator` mode. Its site, registry and chain refuse
connections there, so no candidate is derived; a cycle over the same database,
with the publication tests' fake site and registries, then judges the listing.

Every key, address, and principal here is a deterministic development value,
never used on a public network.
"""

from __future__ import annotations

import sqlite3
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import pytest
from market_capacity_publication.approval_client import PublicationApprovalClient
from market_capacity_publication.migrations import (
    PUBLICATION_ACCEPTANCES,
    PUBLICATION_APPROVALS,
)
from market_schema_migrations import Chain, SqliteMigrationConnection, migrate

import market_storefront.server as server
from market_storefront import migrate as migrate_command
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils import sqlite_client as sqlite_module
from market_storefront.utils.migrations import (
    CHAIN,
    MIGRATION_COMMAND,
    IncompatibleStorefrontDatabase,
)
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file
from tests.floor_database import create_floor_database
from tests.integration.test_degraded_startup import (
    _CHAINS,
    _CONFIGURATION,
    _HARNESS_SEED,
    _admin,
    _principal,
    lifecycle_registry,  # noqa: F401 - the clean-loop fixture
)
from tests.integration.test_publication_approval import (
    _UNBACKED_PUBLISHABLE,
    _cycle,
    _listings,
    _of,
)
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.publication_app import ADMIN_SIGNER as HARNESS_ADMIN
from tests.publication_app import pool, publication_app

pytestmark = pytest.mark.asyncio

#: What a listing is sold as: what an upgrade must leave exactly as it was.
_TERMS = ("listing_resource", "accepted_escrows", "settlement_options")


def _database_before(path: Path, migration_id: str) -> Path:
    """A v0.3.0 database brought to the head just before ``migration_id``."""
    create_floor_database(path)
    ids = [migration.id for migration in CHAIN.migrations]
    connection = sqlite3.connect(path)
    try:
        migrate(
            Chain(
                service=CHAIN.service,
                command=CHAIN.command,
                baselines=CHAIN.baselines,
                floor=CHAIN.floor,
                migrations=CHAIN.migrations[: ids.index(migration_id)],
            ),
            SqliteMigrationConnection(connection),
        )
    finally:
        connection.close()
    return path


def _copy_rows(source: Path, target: Path) -> None:
    """Put ``source``'s rows in ``target``, in the tables ``target`` has."""
    connection = sqlite3.connect(target)
    try:
        connection.execute("ATTACH DATABASE ? AS source", (str(source),))
        tables = [
            name
            for (name,) in connection.execute(
                "SELECT name FROM main.sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name != 'schema_migrations'"
            )
        ]
        with connection:
            for table in tables:
                columns = ", ".join(
                    f'"{column[1]}"'
                    for column in connection.execute(f'PRAGMA main.table_info("{table}")')
                )
                connection.execute(
                    f'INSERT OR REPLACE INTO main."{table}" ({columns}) '
                    f'SELECT {columns} FROM source."{table}"'
                )
    finally:
        connection.close()


@pytest.mark.parametrize(
    "missing",
    [PUBLICATION_APPROVALS.id, PUBLICATION_ACCEPTANCES.id],
    ids=["before-approvals", "before-acceptances"],
)
async def test_a_database_from_before_approval_is_refused_migrated_and_keeps_its_listing(
    tmp_path,
    monkeypatch,
    capsys,
    lifecycle_registry,  # noqa: F811
    missing,
):
    """Spec "A storefront upgrades with published listings": the listing
    keeps its ID and terms and nothing awaits approval."""
    published_at, upgraded_at = tmp_path / "published", tmp_path / "upgraded"
    published_at.mkdir()
    upgraded_at.mkdir()
    pools = [pool("broker-a", backing="unbacked")]

    async with publication_app(
        published_at, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
    ) as before:
        before.pools.extend(pools)
        assert (await _cycle(before))["counts"] == {"publish": 1}
        ((listing_id, published),) = (await _listings(before)).items()
    database = _database_before(upgraded_at / "storefront.db", missing)
    _copy_rows(published_at / "storefront.db", database)
    old_bytes = database.read_bytes()

    # The process's database client is created by the first startup; this test
    # starts from none and leaves none behind.
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "no-configuration"))
    monkeypatch.setenv("STOREFRONT_DB_PATH", str(database))
    app = server.build_vm_storefront_app(
        registry=build_vm_storefront_registry(build_vm_storefront_domain()),
    )
    configuration = {
        **_CONFIGURATION,
        "db_path": str(database),
        # The identities the database was written under.
        "identity": {
            **_CONFIGURATION["identity"],
            "principal": _principal(TEST_MARKETPLACE_SIGNER),
            "credential_file": credential_file(tmp_path, _HARNESS_SEED),
            "administrators": {"operator": {"principals": [_principal(HARNESS_ADMIN)]}},
        },
        "capacity.publication_approval": "operator",
    }
    with ExitStack() as stack:
        for key, value in configuration.items():
            stack.enter_context(replaced_setting(key, value))
        stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))

        with pytest.raises(IncompatibleStorefrontDatabase) as refused:
            async with app.router.lifespan_context(app):
                pass
        assert missing in str(refused.value)
        assert MIGRATION_COMMAND in str(refused.value)
        assert database.read_bytes() == old_bytes

        capsys.readouterr()
        with pytest.raises(SystemExit) as checked:
            migrate_command.main(["--check"])
        assert checked.value.code == 1
        assert missing in capsys.readouterr().out
        assert database.read_bytes() == old_bytes

        migrate_command.main([])

        async with app.router.lifespan_context(app):
            async with _admin(app, HARNESS_ADMIN, TEST_MARKETPLACE_SIGNER) as admin:
                await admin.admin_pause_lifecycle_loops()
                served = await admin.list_listings(status="open", limit=200)
                approvals = await PublicationApprovalClient(
                    admin
                ).list_publication_approvals()

    (listing,) = served.listings
    assert listing.listing_id == listing_id
    assert approvals.mode == "operator"
    assert [(site.approvals, site.awaiting) for site in approvals.sites] == [([], [])]
    assert approvals.unmatched_approvals == []

    with replaced_setting("capacity.publication_approval", "operator"):
        async with publication_app(
            upgraded_at, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
        ) as after:
            after.pools.extend(pools)
            report = await _cycle(after)
            kept = await _listings(after)

    assert _of(report, "awaiting_approval") == []
    assert not {"publish", "close", "hold"} & set(report["counts"]), report
    assert list(kept) == [listing_id]
    assert {name: kept[listing_id][name] for name in _TERMS} == {
        name: published[name] for name in _TERMS
    }
