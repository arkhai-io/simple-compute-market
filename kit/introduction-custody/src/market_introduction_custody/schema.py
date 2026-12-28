"""Custody's tables, as statements keyed by database dialect.

Custody owns its schema in every dialect it supports, and each host's
migration chain creates it from these statements, so no host carries a copy of
the tables or of the triggers that make redaction one-way. A dialect custody
does not yet support is refused rather than approximated: the triggers are the
database's half of the one-way guarantee, and a dialect without them would hold
contacts with only the service's half.

The guarantee is stated over decrypted contacts. The database enforces what it
can observe without the keyset — which columns change, that a redacted contact
is never restored, that an unredacted introduction is never removed, and that a
re-encryption writes ciphertexts under another key — and custody's own code
enforces what it cannot: that a re-encrypted or promoted contact decrypts to
the value it replaces. See openspec/specs/introduction-custody/spec.md, "A
revealed introduction's contacts change at most once, by redaction".
"""

from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import Column, LargeBinary, MetaData, Table, Text

#: Every timestamp custody stores: UTC, second precision, one fixed width, so
#: eligibility compares timestamps as text, which an index serves.
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

#: The length of the prefix every stored ciphertext begins with, which names
#: the key that wrote it: arkhai-keyset-aead's published ciphertext layout.
#: Custody groups stored ciphertexts by it to count what each key holds, and the
#: triggers below compare the same five bytes, written into their text, to tell
#: a re-encryption under another key from a rewrite.
KEY_PREFIX_BYTES = 5

metadata = MetaData()

introductions = Table(
    "custody_introductions",
    metadata,
    Column("introduction_id", Text, primary_key=True),
    Column("role_a", Text, nullable=False),
    Column("contact_a", LargeBinary),
    Column("role_b", Text, nullable=False),
    Column("contact_b", LargeBinary),
    Column("context", Text, nullable=False),
    Column("revealed_at", Text, nullable=False),
    Column("redacted_at", Text),
    Column("promoted_from", Text),
    Column("promoted_slot", Text),
)
"""One revealed introduction: two slots, each a role label and a ciphertext."""

held_contacts = Table(
    "custody_held_contacts",
    metadata,
    Column("held_id", Text, primary_key=True),
    Column("role", Text, nullable=False),
    Column("contact", LargeBinary, nullable=False),
    Column("held_at", Text, nullable=False),
)
"""One party's contact, held before any introduction exists."""

CUSTODY_TABLES: frozenset[str] = frozenset({introductions.name, held_contacts.name})
"""The tables custody's statements create."""

_SQLITE: tuple[str, ...] = (
    # A row is revealed when it is persisted, with both contacts, or written as
    # a tombstone with neither: an unredacted row never lacks a contact. A
    # promoted row records both the held contact it came from and the slot that
    # contact filled, since once the held contact is gone nothing else tells a
    # repeated promotion from one naming the other slot; a row revealed
    # directly records neither.
    """
    CREATE TABLE custody_introductions (
        introduction_id TEXT PRIMARY KEY NOT NULL,
        role_a TEXT NOT NULL,
        contact_a BLOB,
        role_b TEXT NOT NULL,
        contact_b BLOB,
        context TEXT NOT NULL,
        revealed_at TEXT NOT NULL,
        redacted_at TEXT,
        promoted_from TEXT,
        promoted_slot TEXT,
        CHECK (
            (redacted_at IS NULL AND contact_a IS NOT NULL AND contact_b IS NOT NULL)
            OR (redacted_at IS NOT NULL AND redacted_at <> ''
                AND contact_a IS NULL AND contact_b IS NULL)
        ),
        CHECK (
            (promoted_from IS NULL AND promoted_slot IS NULL)
            OR (promoted_from IS NOT NULL AND promoted_slot IS NOT NULL
                AND promoted_slot IN ('a', 'b'))
        )
    )
    """,
    # An introduction changes only by its one redaction — both contacts gone
    # and the time set in one statement — or, while unredacted, by a
    # re-encryption writing both contacts under another key. The identifier,
    # roles, context, reveal time, promotion source and promoted slot never
    # change, and a redacted row never changes at all, so no code path restores
    # a contact or clears a tombstone and lets the introduction be revealed
    # again.
    """
    CREATE TRIGGER custody_introductions_one_way
    BEFORE UPDATE ON custody_introductions
    WHEN NOT (
        OLD.redacted_at IS NULL
        AND NEW.introduction_id IS OLD.introduction_id
        AND NEW.role_a IS OLD.role_a
        AND NEW.role_b IS OLD.role_b
        AND NEW.context IS OLD.context
        AND NEW.revealed_at IS OLD.revealed_at
        AND NEW.promoted_from IS OLD.promoted_from
        AND NEW.promoted_slot IS OLD.promoted_slot
        AND (
            (
                NEW.redacted_at IS NOT NULL
                AND NEW.contact_a IS NULL
                AND NEW.contact_b IS NULL
            )
            OR (
                NEW.redacted_at IS NULL
                AND NEW.contact_a IS NOT NULL
                AND NEW.contact_b IS NOT NULL
                AND substr(NEW.contact_a, 1, 5) IS NOT substr(OLD.contact_a, 1, 5)
                AND substr(NEW.contact_b, 1, 5) IS NOT substr(OLD.contact_b, 1, 5)
            )
        )
    )
    BEGIN
        SELECT RAISE(
            ABORT,
            'a custody introduction changes only by one-way redaction or re-encryption'
        );
    END
    """,
    # Removing an unredacted row would erase its contacts and the fact that it
    # was revealed, so a later reveal could reveal it again. A tombstone may be
    # removed.
    """
    CREATE TRIGGER custody_introductions_keep_unredacted
    BEFORE DELETE ON custody_introductions
    WHEN OLD.redacted_at IS NULL
    BEGIN
        SELECT RAISE(ABORT, 'an unredacted custody introduction cannot be removed');
    END
    """,
    "CREATE INDEX custody_introductions_unredacted"
    " ON custody_introductions (revealed_at) WHERE redacted_at IS NULL",
    """
    CREATE TABLE custody_held_contacts (
        held_id TEXT PRIMARY KEY NOT NULL,
        role TEXT NOT NULL,
        contact BLOB NOT NULL,
        held_at TEXT NOT NULL
    )
    """,
    # A held contact was never revealed, so it may be deleted, but while it is
    # held it changes only by a re-encryption under another key.
    """
    CREATE TRIGGER custody_held_contacts_reencryption_only
    BEFORE UPDATE ON custody_held_contacts
    WHEN NOT (
        NEW.held_id IS OLD.held_id
        AND NEW.role IS OLD.role
        AND NEW.held_at IS OLD.held_at
        AND substr(NEW.contact, 1, 5) IS NOT substr(OLD.contact, 1, 5)
    )
    BEGIN
        SELECT RAISE(ABORT, 'a held contact changes only by re-encryption');
    END
    """,
)

#: How a PostgreSQL trigger function refuses: a raised exception carrying the
#: integrity-violation condition, so a driver reports a trigger's refusal as it
#: reports a check constraint's, as SQLite's ``RAISE(ABORT, ...)`` is reported.
_PG_REFUSE = "RAISE EXCEPTION '{message}' USING ERRCODE = 'integrity_constraint_violation'"

# The same tables, checks, index and rules as SQLite's, each SQLite trigger a
# PL/pgSQL trigger function of the same name run before each row's change.
# ``IS NOT DISTINCT FROM`` is SQLite's ``IS``, and ``substr`` reads a ``bytea``'s
# leading bytes as SQLite's reads a ``BLOB``'s. No statement holds a colon, so a
# host's migration may pass each through SQLAlchemy's ``text`` unchanged.
_POSTGRESQL: tuple[str, ...] = (
    """
    CREATE TABLE custody_introductions (
        introduction_id TEXT PRIMARY KEY NOT NULL,
        role_a TEXT NOT NULL,
        contact_a BYTEA,
        role_b TEXT NOT NULL,
        contact_b BYTEA,
        context TEXT NOT NULL,
        revealed_at TEXT NOT NULL,
        redacted_at TEXT,
        promoted_from TEXT,
        promoted_slot TEXT,
        CHECK (
            (redacted_at IS NULL AND contact_a IS NOT NULL AND contact_b IS NOT NULL)
            OR (redacted_at IS NOT NULL AND redacted_at <> ''
                AND contact_a IS NULL AND contact_b IS NULL)
        ),
        CHECK (
            (promoted_from IS NULL AND promoted_slot IS NULL)
            OR (promoted_from IS NOT NULL AND promoted_slot IS NOT NULL
                AND promoted_slot IN ('a', 'b'))
        )
    )
    """,
    f"""
    CREATE FUNCTION custody_introductions_one_way() RETURNS trigger
    LANGUAGE plpgsql AS $body$
    BEGIN
        IF NOT (
            OLD.redacted_at IS NULL
            AND NEW.introduction_id IS NOT DISTINCT FROM OLD.introduction_id
            AND NEW.role_a IS NOT DISTINCT FROM OLD.role_a
            AND NEW.role_b IS NOT DISTINCT FROM OLD.role_b
            AND NEW.context IS NOT DISTINCT FROM OLD.context
            AND NEW.revealed_at IS NOT DISTINCT FROM OLD.revealed_at
            AND NEW.promoted_from IS NOT DISTINCT FROM OLD.promoted_from
            AND NEW.promoted_slot IS NOT DISTINCT FROM OLD.promoted_slot
            AND (
                (
                    NEW.redacted_at IS NOT NULL
                    AND NEW.contact_a IS NULL
                    AND NEW.contact_b IS NULL
                )
                OR (
                    NEW.redacted_at IS NULL
                    AND NEW.contact_a IS NOT NULL
                    AND NEW.contact_b IS NOT NULL
                    AND substr(NEW.contact_a, 1, 5) IS DISTINCT FROM substr(OLD.contact_a, 1, 5)
                    AND substr(NEW.contact_b, 1, 5) IS DISTINCT FROM substr(OLD.contact_b, 1, 5)
                )
            )
        ) THEN
            {_PG_REFUSE.format(message="a custody introduction changes only by one-way redaction or re-encryption")};
        END IF;
        RETURN NEW;
    END
    $body$
    """,
    """
    CREATE TRIGGER custody_introductions_one_way
    BEFORE UPDATE ON custody_introductions
    FOR EACH ROW EXECUTE FUNCTION custody_introductions_one_way()
    """,
    f"""
    CREATE FUNCTION custody_introductions_keep_unredacted() RETURNS trigger
    LANGUAGE plpgsql AS $body$
    BEGIN
        IF OLD.redacted_at IS NULL THEN
            {_PG_REFUSE.format(message="an unredacted custody introduction cannot be removed")};
        END IF;
        RETURN OLD;
    END
    $body$
    """,
    """
    CREATE TRIGGER custody_introductions_keep_unredacted
    BEFORE DELETE ON custody_introductions
    FOR EACH ROW EXECUTE FUNCTION custody_introductions_keep_unredacted()
    """,
    "CREATE INDEX custody_introductions_unredacted"
    " ON custody_introductions (revealed_at) WHERE redacted_at IS NULL",
    """
    CREATE TABLE custody_held_contacts (
        held_id TEXT PRIMARY KEY NOT NULL,
        role TEXT NOT NULL,
        contact BYTEA NOT NULL,
        held_at TEXT NOT NULL
    )
    """,
    f"""
    CREATE FUNCTION custody_held_contacts_reencryption_only() RETURNS trigger
    LANGUAGE plpgsql AS $body$
    BEGIN
        IF NOT (
            NEW.held_id IS NOT DISTINCT FROM OLD.held_id
            AND NEW.role IS NOT DISTINCT FROM OLD.role
            AND NEW.held_at IS NOT DISTINCT FROM OLD.held_at
            AND substr(NEW.contact, 1, 5) IS DISTINCT FROM substr(OLD.contact, 1, 5)
        ) THEN
            {_PG_REFUSE.format(message="a held contact changes only by re-encryption")};
        END IF;
        RETURN NEW;
    END
    $body$
    """,
    """
    CREATE TRIGGER custody_held_contacts_reencryption_only
    BEFORE UPDATE ON custody_held_contacts
    FOR EACH ROW EXECUTE FUNCTION custody_held_contacts_reencryption_only()
    """,
)

SCHEMA_STATEMENTS: Mapping[str, tuple[str, ...]] = {"postgresql": _POSTGRESQL, "sqlite": _SQLITE}
"""Custody's schema, by SQLAlchemy dialect name, in the order a chain runs it."""


def schema_statements(dialect: str) -> tuple[str, ...]:
    """The statements creating custody's schema in ``dialect``, in order."""

    try:
        return SCHEMA_STATEMENTS[dialect]
    except KeyError:
        supported = ", ".join(sorted(SCHEMA_STATEMENTS))
        raise ValueError(
            f"introduction custody has no schema for the {dialect!r} dialect; "
            f"it supports {supported}"
        ) from None


__all__ = [
    "CUSTODY_TABLES",
    "KEY_PREFIX_BYTES",
    "SCHEMA_STATEMENTS",
    "TIMESTAMP_FORMAT",
    "held_contacts",
    "introductions",
    "metadata",
    "schema_statements",
]
