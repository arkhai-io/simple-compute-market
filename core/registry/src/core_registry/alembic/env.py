"""The registry's Alembic environment.

The migration command hands Alembic the connection it opened, as the
``connection`` attribute of the Alembic configuration, so its adoption and
upgrade run on one connection. Run any other way, such as ``alembic revision``
during development, the environment opens its own from the database URL the
registry's settings name, read without any other setting
(:func:`core_registry.settings_source.load_database_settings`).

On PostgreSQL the version table is made wide enough for the registry's
revision ids before any revision runs (:func:`_version_table_fits`).
"""

from logging.config import fileConfig

from alembic import context
from market_introduction_custody import CUSTODY_TABLES
from sqlalchemy import Connection, create_engine, inspect, pool

from core_registry.db.migrations import VERSION_TABLE
from core_registry.db.models import Base
from core_registry.settings_source import load_database_settings

config = context.config
target_metadata = Base.metadata

# Only the Alembic command line reads alembic.ini, and only it takes logging
# from there; the migration command has configured logging already.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _database_url() -> str:
    return config.get_main_option("sqlalchemy.url") or (
        load_database_settings().database_url
    )


#: The width of the version table's column. Alembic creates it as
#: ``VARCHAR(32)``, shorter than the registry's dated revision ids: SQLite ignores
#: the bound, and PostgreSQL refuses to record a longer id.
VERSION_COLUMN_LENGTH = 255


def _version_table_fits(connection: Connection) -> None:
    """On PostgreSQL, create the version table at ``VERSION_COLUMN_LENGTH``, or
    widen a narrower one, in the transaction the revisions run in.

    Alembic finds the table present and creates none of its own. A database a
    narrower table held could never record a revision after the baseline, so
    widening it is all that one owes.
    """

    if connection.dialect.name != "postgresql":
        return
    inspector = inspect(connection)
    if not inspector.has_table(VERSION_TABLE):
        connection.exec_driver_sql(
            f"CREATE TABLE {VERSION_TABLE} (version_num VARCHAR({VERSION_COLUMN_LENGTH}) NOT NULL, "
            f"CONSTRAINT {VERSION_TABLE}_pkc PRIMARY KEY (version_num))"
        )
        return
    (column,) = [c for c in inspector.get_columns(VERSION_TABLE) if c["name"] == "version_num"]
    if (column["type"].length or VERSION_COLUMN_LENGTH) < VERSION_COLUMN_LENGTH:
        connection.exec_driver_sql(
            f"ALTER TABLE {VERSION_TABLE} ALTER COLUMN version_num TYPE VARCHAR({VERSION_COLUMN_LENGTH})"
        )


def _registry_object(obj, name, type_, reflected, compare_to) -> bool:
    """Introduction custody's tables are custody's, created from its statements,
    so a revision the registry's models generate neither creates nor drops them."""

    return not (type_ == "table" and name in CUSTODY_TABLES)


def _run_online(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=target_metadata, include_object=_registry_object
    )
    with context.begin_transaction():
        _version_table_fits(connection)
        context.run_migrations()


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        include_object=_registry_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run_online(connection)
        return
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        _run_online(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
