"""The migration engine: chains, the startup check, and applying a chain.

A chain begins with baseline migrations, whose fixed DDL reproduces the schema
of the release the chain is supported from -- its floor -- followed by every
later migration in order. Every chain declares its floor, a :class:`Floor`
naming that release and the IDs its chain recorded; a chain with no earlier
history declares ``Floor("0.0.0")``, recording nothing, and adopts no
database.

A database recording every ID of the floor and none of the baselines is one
the floor release ran on, and is adopted whatever else it records: in one
transaction, without running the baselines, every recorded ID the chain does
not list is forgotten -- the floor's and any an earlier release wrote -- and
the baselines are recorded; the later migrations then apply. That is sound
because no image of this engine leaves a ledger without the baselines, so an
extra record beside the floor's was written by the floor release or before it,
never by a newer image. A database recording some of the floor's IDs but not
all is older than the floor, or another service's sharing its history, and
upgrades through the floor release first; one recording none of them is not
the chain's.

Each migration runs in its own transaction with its record, so a failure
leaves the migrations before it recorded and no trace of itself.
Compatibility is the exact set of recorded IDs.

A migration runs inside the engine's transaction, where SQLite ignores
``PRAGMA foreign_keys``: a migration that rebuilds a referenced table cannot
switch enforcement off around the rebuild.
See openspec/specs/deployment-state/spec.md.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Iterable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Generic, Protocol, TypeVar

from market_schema_migrations.result import (
    CheckResult,
    CheckState,
    UnsupportedCause,
    refusal_message,
)

logger = logging.getLogger(__name__)

LEDGER_TABLE = "schema_migrations"
"""The table recording each applied migration's ID; the engine owns it."""

LEDGER_DDL = (
    f"CREATE TABLE IF NOT EXISTS {LEDGER_TABLE} ("
    "id VARCHAR(255) PRIMARY KEY, "
    "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
)
"""The ledger a fresh database gets. A database whose ledger an earlier engine
created keeps that table: the engine reads and writes only its ``id`` column,
and every earlier ledger defaults its other column."""

C = TypeVar("C")
C_co = TypeVar("C_co", covariant=True)


@dataclass(frozen=True)
class Migration(Generic[C]):
    """One step of a chain: its ID, recorded once applied, and its body.

    The body takes only the connection: no migration reads a service's
    configuration, so one database migrates to one schema and one set of rows
    under any configuration. A migration that drops what a database held, such
    as a table, declares ``frees_space``: SQLite keeps a dropped table's pages in
    its file, so applying one records the database as owed a compaction, which
    the run performs after the chain, or a later run if it fails.
    """

    id: str
    apply: Callable[[C], None]
    frees_space: bool = False


class MigrationConnection(Protocol[C_co]):
    """What the engine needs of a database connection.

    Each adapter wraps one kind of connection, and ``native`` is the connection
    a migration's body receives. Every method other than ``transaction`` runs
    inside a transaction it opened.
    """

    @property
    def native(self) -> C_co: ...

    def transaction(self) -> AbstractContextManager[None]:
        """Begin a transaction; commit it on success, roll it back on an error."""
        ...

    def table_names(self) -> set[str]: ...

    def recorded_ids(self) -> list[str]:
        """Every ID the ledger records; only called when the ledger exists."""
        ...

    def create_ledger(self) -> None: ...

    def record(self, ids: Iterable[str]) -> None: ...

    def forget(self, ids: Iterable[str]) -> None: ...

    def owe_compaction(self) -> None:
        """Record, in the transaction applying a migration that frees space, that
        the database is owed a compaction."""
        ...

    def compaction_owed(self) -> bool:
        """Whether a compaction recorded as owed has not yet run."""
        ...

    def compact(self) -> None:
        """Return the space dropped data held to the file system, and clear the
        compaction owed.

        Runs outside any transaction, after the chain. A database that returns
        the space when the data is dropped owes no compaction.
        """
        ...


@dataclass(frozen=True)
class Floor:
    """The release a chain is supported from, and the IDs its chain recorded.

    ``release`` is the whole name every refusal of an older database gives --
    the product and its version, since the engine names no product -- or
    ``"0.0.0"`` for a chain with no earlier history. ``recorded`` lists the IDs
    that release's chain recorded on every database it built; with none, the
    chain adopts no database and refuses every non-empty one it did not build.
    """

    release: str
    recorded: tuple[str, ...] = ()


@dataclass(frozen=True)
class Chain(Generic[C]):
    """A service's migrations, in the order they apply.

    ``service`` and ``command`` name the service and its migration command in
    every refusal. ``baselines`` begin the chain and ``migrations`` follow them.
    ``floor`` is required, so no chain can be built without declaring the
    release it is supported from.
    """

    service: str
    command: str
    baselines: tuple[Migration[C], ...]
    migrations: tuple[Migration[C], ...] = ()
    floor: Floor = field(kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.floor, Floor):
            raise TypeError(f"{self.service}'s chain declares no Floor")
        if not self.baselines:
            raise ValueError(f"{self.service}'s chain names no baseline migration")
        ids = self.ids
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(
                f"{self.service}'s chain lists migrations more than once: "
                + ", ".join(duplicates)
            )
        recorded = self.floor.recorded
        floor_duplicates = sorted({i for i in recorded if recorded.count(i) > 1})
        if floor_duplicates:
            raise ValueError(
                f"{self.service}'s floor lists migrations more than once: "
                + ", ".join(floor_duplicates)
            )
        overlap = sorted(set(recorded) & set(ids))
        if overlap:
            # A floor ID is deleted at adoption; one the chain also lists would
            # be forgotten and never run.
            raise ValueError(
                f"{self.service}'s floor names migrations its chain lists: "
                + ", ".join(overlap)
            )

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(m.id for m in (*self.baselines, *self.migrations))

    @property
    def baseline_ids(self) -> tuple[str, ...]:
        return tuple(m.id for m in self.baselines)


@dataclass(frozen=True)
class MigrateReport:
    """What one run did: whether it adopted the database, the records earlier
    releases wrote that the adoption forgot beyond the floor's, what it applied,
    and whether it compacted the database after a migration that frees space."""

    adopted: bool
    applied: tuple[str, ...]
    set_aside: tuple[str, ...] = ()
    compacted: bool = False


class MigrationRefused(RuntimeError):
    """The database is ahead or unsupported, so the run applied nothing."""

    def __init__(self, result: CheckResult, *, service: str, command: str) -> None:
        super().__init__(refusal_message(result, service=service, command=command))
        self.result = result


class CompactionFailed(RuntimeError):
    """The run's migrations are recorded, but compacting the database after them
    failed; the compaction stays owed, and the next run performs it."""

    def __init__(self, *, service: str, command: str, cause: BaseException) -> None:
        super().__init__(
            f"{service}'s migrations are applied, but compacting its database failed: "
            f"{cause}. Run `{command}` again to compact it, with free space of about "
            "the database's size."
        )


class MigrationFailed(RuntimeError):
    """A migration raised; it left no trace, and the ones before it stay recorded."""

    def __init__(self, *, service: str, migration_id: str, cause: BaseException) -> None:
        super().__init__(f"{service}'s migration {migration_id} failed: {cause}")
        self.migration_id = migration_id


def classify(
    chain: Chain[C],
    *,
    tables: Collection[str] | None,
    recorded: Sequence[str] | None,
) -> CheckResult:
    """Judge a database from its tables and the IDs its ledger records.

    ``tables`` is ``None`` when there is no database file; ``recorded`` is
    ``None`` when the database has no ledger. A database records the chain once
    it records any baseline: then an ID the chain does not list is unknown and
    makes it ahead, whatever else it lacks. A database recording no baseline
    but every floor ID is behind, its adoption pending, and every other ID it
    records that the chain does not list is set aside. A ledger recording some
    of the floor's IDs is older than the floor, or another service's; anything
    else holding tables or records is not the chain's.
    """

    floor = chain.floor
    if not recorded:
        if not set(tables or ()) - {LEDGER_TABLE}:
            return CheckResult(CheckState.ABSENT, floor=floor.release)
        return CheckResult(
            CheckState.UNSUPPORTED,
            floor=floor.release,
            cause=UnsupportedCause.NOT_THIS_CHAIN,
        )

    known = set(recorded)
    ids = chain.ids
    if known & set(chain.baseline_ids):
        unknown = tuple(sorted(known - set(ids)))
        pending = tuple(i for i in ids if i not in known)
        current = next((i for i in reversed(ids) if i in known), None)
        if unknown:
            return CheckResult(
                CheckState.AHEAD,
                pending=pending,
                unknown=unknown,
                current=current,
                floor=floor.release,
            )
        if pending:
            return CheckResult(
                CheckState.BEHIND, pending=pending, current=current, floor=floor.release
            )
        return CheckResult(CheckState.COMPATIBLE, current=current, floor=floor.release)

    floor_ids = set(floor.recorded)
    if floor_ids and floor_ids <= known:
        return CheckResult(
            CheckState.BEHIND,
            pending=tuple(m.id for m in chain.migrations if m.id not in known),
            adopting=chain.baseline_ids,
            set_aside=tuple(sorted(known - floor_ids - set(ids))),
            floor=floor.release,
        )
    if floor_ids & known:
        return CheckResult(
            CheckState.UNSUPPORTED,
            missing=tuple(i for i in floor.recorded if i not in known),
            floor=floor.release,
            cause=UnsupportedCause.OLDER_OR_SHARED,
        )
    return CheckResult(
        CheckState.UNSUPPORTED,
        floor=floor.release,
        cause=UnsupportedCause.NOT_THIS_CHAIN,
    )


def check(chain: Chain[Any], connection: MigrationConnection[Any]) -> CheckResult:
    """Read the database's state without changing it.

    Issues no DDL and writes nothing, so a startup may call it on a connection
    it opened read-only. It runs no migration, so the connection need not be
    the kind the chain's migrations take: it reads only tables and the ledger.
    """

    with connection.transaction():
        tables = connection.table_names()
        recorded = connection.recorded_ids() if LEDGER_TABLE in tables else None
    return classify(chain, tables=tables, recorded=recorded)


def migrate(chain: Chain[C], connection: MigrationConnection[C]) -> MigrateReport:
    """Bring the database to the chain's head, or refuse it applying nothing.

    An ahead database is refused, since applying pending migrations over
    unknown ones deepens a divergence only the image that wrote them can
    judge; an unsupported one is refused, since no chain step reaches it.
    Adopting a floor database forgets every record the chain does not list,
    so the adopted database records exactly the chain's IDs.
    """

    # The state is read, and a floor database adopted, in one transaction, so
    # the records adoption forgets are the ones the check found.
    with connection.transaction():
        tables = connection.table_names()
        recorded = connection.recorded_ids() if LEDGER_TABLE in tables else None
        result = classify(chain, tables=tables, recorded=recorded)
        if result.state in (CheckState.AHEAD, CheckState.UNSUPPORTED):
            raise MigrationRefused(result, service=chain.service, command=chain.command)
        if result.state is CheckState.ABSENT:
            connection.create_ledger()
        if result.adoption_pending:
            connection.forget((*chain.floor.recorded, *result.set_aside))
            connection.record(chain.baseline_ids)
    if result.state is CheckState.COMPATIBLE:
        return MigrateReport(adopted=False, applied=(), compacted=_compact_if_owed(chain, connection))

    if result.adoption_pending:
        logger.info(
            "%s: adopted the supported baseline (%s), replacing the records of %s%s",
            chain.service,
            ", ".join(chain.baseline_ids),
            chain.floor.release,
            "; set aside records earlier releases wrote: " + ", ".join(result.set_aside)
            if result.set_aside
            else "",
        )

    pending = set(chain.ids if result.state is CheckState.ABSENT else result.pending)
    applied: list[str] = []
    for migration in (*chain.baselines, *chain.migrations):
        if migration.id not in pending:
            continue
        try:
            with connection.transaction():
                migration.apply(connection.native)
                connection.record((migration.id,))
                if migration.frees_space:
                    connection.owe_compaction()
        except Exception as exc:
            raise MigrationFailed(
                service=chain.service, migration_id=migration.id, cause=exc
            ) from exc
        applied.append(migration.id)
        logger.info("%s: applied migration %s", chain.service, migration.id)
    return MigrateReport(
        adopted=result.adoption_pending,
        applied=tuple(applied),
        set_aside=result.set_aside,
        compacted=_compact_if_owed(chain, connection),
    )


def _compact_if_owed(chain: Chain[C], connection: MigrationConnection[C]) -> bool:
    """Compact the database once, after every migration of the run, if a
    migration that frees space is owed it -- this run's, or one an earlier run
    applied whose compaction failed."""

    if not connection.compaction_owed():
        return False
    try:
        connection.compact()
    except Exception as exc:
        raise CompactionFailed(service=chain.service, command=chain.command, cause=exc) from exc
    logger.info("%s: compacted the database", chain.service)
    return True
