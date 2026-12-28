"""The migration command.

    registry-migrate [--check]
    registry-migrate --redact-restored-introductions [--preview]

Adopts a v0.3.0 database and upgrades the registry's database to its Alembic
script head, which the application refuses to start without (see
openspec/specs/deployment-state/spec.md#requirement-service-owned-migration-history).
It reads only the database URL and the log level from the registry's settings
files (``core_registry.settings_source``), so it runs with no credential file
and no other setting. Used by:

  - The Helm init container, from the application's image with its
    configuration and data volume.
  - Compose, which runs it before the application in the registry's container.
  - ``make migrate`` for local development.

Rerunning it changes nothing. ``--check`` reports what a run would find -- the
database's state and the revisions that differ -- changes nothing, and exits
successfully only for a compatible database. Either form exits unsuccessfully
naming the reason when the database is refused or the upgrade fails.

``--redact-restored-introductions`` is run on a restored database before the
registry starts on it: it redacts every introduction still holding contacts,
discards every held contact, and closes every pending response, in one
transaction, through custody's deletion and with no keyset, since a restore
undid every redaction made after the backup and the evidence of each was in
the database that was lost. It refuses a database not at the script head, so
it runs after the upgrade; with ``--preview`` it reports what it would change
and changes nothing.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from market_schema_migrations import (
    CompactionFailed,
    MigrationFailed,
    MigrationRefused,
    describe,
    refusal_message,
)
from sqlalchemy.engine import make_url

from core_registry.custody import redact_restored_introductions
from core_registry.db.migrations import (
    COMMAND,
    SERVICE,
    check_database,
    migrate_database,
)
from core_registry.settings_source import load_database_settings

logger = logging.getLogger(__name__)


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog=COMMAND,
        description=f"Apply {SERVICE}'s migrations to its database.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report the database's state and the revisions that differ; change nothing",
    )
    parser.add_argument(
        "--redact-restored-introductions",
        action="store_true",
        help=(
            "on a restored database: redact every introduction, discard every held "
            "contact and close every pending response"
        ),
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="with --redact-restored-introductions: report what it would change; change nothing",
    )
    arguments = parser.parse_args(argv)
    if arguments.check and arguments.redact_restored_introductions:
        parser.error("--check and --redact-restored-introductions are separate runs")
    if arguments.preview and not arguments.redact_restored_introductions:
        parser.error("--preview applies only to --redact-restored-introductions")
    return arguments


def _redact_restored(database_url: str, *, preview: bool) -> None:
    result = check_database(database_url)
    if not result.compatible:
        print(refusal_message(result, service=SERVICE, command=COMMAND), file=sys.stderr)
        raise SystemExit(1)
    counts = redact_restored_introductions(database_url, preview=preview)
    print(
        f"{SERVICE}: {'would redact' if preview else 'redacted'} {counts['introductions']} "
        f"introduction(s), {'would discard' if preview else 'discarded'} "
        f"{counts['held_contacts']} held contact(s) and "
        f"{'would close' if preview else 'closed'} {counts['responses_closed']} pending response(s)"
    )


def main(argv: Sequence[str] | None = None) -> None:
    arguments = _parse(argv)
    settings = load_database_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    if arguments.redact_restored_introductions:
        _redact_restored(settings.database_url, preview=arguments.preview)
        return
    if arguments.check:
        result = check_database(settings.database_url)
        print(f"{SERVICE}: {describe(result)}")
        if not result.compatible:
            print(
                refusal_message(result, service=SERVICE, command=COMMAND),
                file=sys.stderr,
            )
            raise SystemExit(1)
        return
    logger.info(
        "Applying migrations to %s ...",
        make_url(settings.database_url).render_as_string(hide_password=True),
    )
    try:
        report = migrate_database(settings.database_url)
    except (MigrationRefused, MigrationFailed, CompactionFailed) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    logger.info(
        "Migrations applied successfully (%s%s%s).",
        "adopted the v0.3.0 database; " if report.adopted else "",
        ", ".join(report.applied) if report.applied else "none pending",
        "; compacted the database" if report.compacted else "",
    )


if __name__ == "__main__":
    main()
