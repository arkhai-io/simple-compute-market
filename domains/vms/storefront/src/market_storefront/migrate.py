"""The migration command.

    market-storefront-migrate [--check | --redact-restored-introductions [--preview]]

Applies the VM storefront's migration chain to its configured database, which
``market-storefront serve`` refuses to start without (see
openspec/specs/deployment-state/spec.md#requirement-service-owned-migration-history).
It reads only the database path and the log level, from the layered settings
before any of them is resolved, so it runs without the storefront's chains,
identity, or network: the migrations take the connection alone. A chart runs
it as the storefront's init container, Compose before ``serve`` in the
storefront's container, and ``make migrate`` for local development.

Rerunning it changes nothing: applied migrations are recorded in
``schema_migrations``. ``--check`` reports what a run would find — the
database's state and the migration IDs that differ — changes nothing, and
exits successfully only for a compatible database. Either form exits
unsuccessfully naming the reason when the database is refused or a migration
fails.

``--redact-restored-introductions`` is run on a database restored from a backup,
after ``--check`` and before the storefront starts: it redacts every
introduction contact the database holds and discards every held contact, and
``--preview`` prints those counts and changes nothing. A restore undoes every
redaction made after the backup was taken, and the evidence of an early end or
an operator's deletion was in the database that was lost, so no contact the
restored database holds can be shown still eligible (see
openspec/specs/introduction-custody/spec.md, "A restored backup can be redacted
before the host starts"). It decrypts nothing and so needs no key. It runs only
on a database exactly at the chain, migrating nothing: one behind is migrated
by the command first, so the redaction always meets the tables this image
holds introductions in.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from market_contact_exchange_storefront import redact_restored_introductions
from market_schema_migrations import (
    MigrationFailed,
    MigrationRefused,
    describe,
    refusal_message,
)

from market_storefront.settings_source import settings_source
from market_storefront.utils.migrations import (
    CHAIN,
    check_storefront_database,
    migrate_storefront_database,
)

logger = logging.getLogger(__name__)


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog=CHAIN.command,
        description=f"Apply {CHAIN.service}'s migration chain to its database.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check",
        action="store_true",
        help="report the database's state and the migrations that differ; change nothing",
    )
    mode.add_argument(
        "--redact-restored-introductions",
        action="store_true",
        help=(
            "redact every introduction contact a restored database holds and discard "
            "every held contact, before the storefront starts; the database must be "
            "at the chain"
        ),
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="with --redact-restored-introductions, print its counts and change nothing",
    )
    arguments = parser.parse_args(argv)
    if arguments.preview and not arguments.redact_restored_introductions:
        parser.error("--preview applies only to --redact-restored-introductions")
    return arguments


def _redact_restored(db_path: str, *, preview: bool) -> None:
    """Redact the contacts a restored database holds, or print what would be.

    Refuses, changing nothing, a database not exactly at the chain.
    """
    result = check_storefront_database(db_path)
    if not result.compatible:
        print(
            f"{CHAIN.service}'s restore redaction runs only on a database at its "
            "migrations, and changed nothing.",
            file=sys.stderr,
        )
        print(
            refusal_message(result, service=CHAIN.service, command=CHAIN.command),
            file=sys.stderr,
        )
        raise SystemExit(1)
    counts = redact_restored_introductions(db_path, preview=preview)
    if preview:
        print(
            f"{CHAIN.service}: restore redaction would redact {counts.introductions} "
            f"introduction(s) and discard {counts.held_contacts} held contact(s); "
            "nothing was changed."
        )
        return
    print(
        f"{CHAIN.service}: restore redaction redacted {counts.introductions} "
        f"introduction(s) and discarded {counts.held_contacts} held contact(s)."
    )


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _parse(argv)
    source = settings_source()
    db_path = str(source.get("db_path") or "")
    if not db_path:
        print(f"{CHAIN.service}'s configuration names no db_path.", file=sys.stderr)
        raise SystemExit(1)
    logging.basicConfig(
        level=getattr(logging, str(source.get("log_level", "INFO")).upper(), logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    if arguments.check:
        result = check_storefront_database(db_path)
        print(f"{CHAIN.service}: {describe(result)}")
        if not result.compatible:
            print(
                refusal_message(result, service=CHAIN.service, command=CHAIN.command),
                file=sys.stderr,
            )
            raise SystemExit(1)
        return
    if arguments.redact_restored_introductions:
        _redact_restored(db_path, preview=arguments.preview)
        return
    logger.info("Applying migrations to %s ...", db_path)
    try:
        report = migrate_storefront_database(db_path)
    except (MigrationRefused, MigrationFailed) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    logger.info(
        "Migrations applied successfully (%s).",
        ", ".join(report.applied) if report.applied else "none pending",
    )


if __name__ == "__main__":
    main()
