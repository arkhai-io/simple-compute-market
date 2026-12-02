"""The keyset a host composes custody with, and what each of its keys holds.

A host runs :func:`load_keyset` and :func:`check_stored_keys` at startup and
refuses to start on either's error: a keyset it cannot load, or one lacking a
key some stored ciphertext names, would leave contacts silently unreadable.
:func:`key_holdings` is what a host's status reports, so an operator retiring a
key sees when nothing is stored under it any longer.

Every stored ciphertext names its key in its prefix, which is read without
decrypting anything, so these read only the prefixes and group rows by them.
"""

from __future__ import annotations

from dataclasses import dataclass

from keyset_aead import Keyset, KeysetError
from sqlalchemy import ColumnElement, Connection, func, or_, select

from .records import KeysetConfigurationError, MissingKeysError
from .schema import KEY_PREFIX_BYTES, held_contacts, introductions


@dataclass(frozen=True, slots=True)
class KeyHoldings:
    """How many stored contacts one key holds: introduction slots and held contacts."""

    introduction_contacts: int = 0
    held_contacts: int = 0


def load_keyset(text: str | None, *, setting: str) -> Keyset:
    """Load the host's keyset from the text of its setting, named ``setting``.

    Refuses an absent setting, and a keyset the keyed-encryption component does
    not admit, with an error naming the setting and the rule broken and never
    the setting's value.
    """

    if text is None:
        raise KeysetConfigurationError(f"the introduction custody keyset {setting} is not set")
    try:
        return Keyset.load(text)
    except KeysetError as exc:
        raise KeysetConfigurationError(
            f"the introduction custody keyset {setting} is not usable: {exc}"
        ) from None


def _prefix(column: ColumnElement[bytes]) -> ColumnElement[bytes]:
    return func.substr(column, 1, KEY_PREFIX_BYTES)


def _prefix_counts(conn: Connection) -> tuple[dict[bytes, int], dict[bytes, int]]:
    """Unredacted introduction slots and held contacts, counted by key prefix."""

    slots: dict[bytes, int] = {}
    for column in (introductions.c.contact_a, introductions.c.contact_b):
        prefix = _prefix(column)
        rows = conn.execute(
            select(prefix, func.count())
            .where(introductions.c.redacted_at.is_(None))
            .group_by(prefix)
        ).all()
        for value, count in rows:
            slots[bytes(value)] = slots.get(bytes(value), 0) + int(count)
    held_prefix = _prefix(held_contacts.c.contact)
    held = {
        bytes(value): int(count)
        for value, count in conn.execute(select(held_prefix, func.count()).group_by(held_prefix)).all()
    }
    return slots, held


def key_holdings(conn: Connection, keyset: Keyset) -> dict[int, KeyHoldings]:
    """Every key some stored contact names, with how many contacts it holds.

    A key whose holdings are absent here holds nothing, and once the keyset's
    other keys have taken over its contacts it can be removed from the keyset.
    """

    slots, held = _prefix_counts(conn)
    holdings: dict[int, KeyHoldings] = {}
    for prefix, count in slots.items():
        key_id = keyset.key_id_of(prefix)
        current = holdings.get(key_id, KeyHoldings())
        holdings[key_id] = KeyHoldings(current.introduction_contacts + count, current.held_contacts)
    for prefix, count in held.items():
        key_id = keyset.key_id_of(prefix)
        current = holdings.get(key_id, KeyHoldings())
        holdings[key_id] = KeyHoldings(current.introduction_contacts, current.held_contacts + count)
    return dict(sorted(holdings.items()))


def check_stored_keys(conn: Connection, keyset: Keyset) -> None:
    """Refuse a keyset lacking a key that any stored contact names, naming the ids."""

    missing = frozenset(key_holdings(conn, keyset)) - keyset.key_ids
    if missing:
        raise MissingKeysError(missing)


def _stale_prefixes(conn: Connection, keyset: Keyset, column: ColumnElement[bytes], *where: ColumnElement[bool]) -> list[bytes]:
    prefix = _prefix(column)
    values = conn.execute(select(prefix).where(*where).group_by(prefix)).scalars().all()
    return [bytes(value) for value in values if keyset.key_id_of(bytes(value)) != keyset.primary_key_id]


def introductions_to_reencrypt(conn: Connection, keyset: Keyset, limit: int) -> list[tuple[str, str]]:
    """The oldest unredacted introductions holding a contact not under the primary key.

    Each is its reveal time and identifier, oldest first, so a caller can merge
    them with held contacts by age.
    """

    unredacted = introductions.c.redacted_at.is_(None)
    stale_a = _stale_prefixes(conn, keyset, introductions.c.contact_a, unredacted)
    stale_b = _stale_prefixes(conn, keyset, introductions.c.contact_b, unredacted)
    if not (stale_a or stale_b) or limit <= 0:
        return []
    return [
        (revealed_at, introduction_id)
        for revealed_at, introduction_id in conn.execute(
            select(introductions.c.revealed_at, introductions.c.introduction_id)
            .where(
                unredacted,
                or_(
                    _prefix(introductions.c.contact_a).in_(stale_a),
                    _prefix(introductions.c.contact_b).in_(stale_b),
                ),
            )
            .order_by(introductions.c.revealed_at, introductions.c.introduction_id)
            .limit(limit)
        )
    ]


def held_contacts_to_reencrypt(conn: Connection, keyset: Keyset, limit: int) -> list[tuple[str, str]]:
    """The oldest held contacts not under the primary key, each its hold time and identifier."""

    stale = _stale_prefixes(conn, keyset, held_contacts.c.contact)
    if not stale or limit <= 0:
        return []
    return [
        (held_at, held_id)
        for held_at, held_id in conn.execute(
            select(held_contacts.c.held_at, held_contacts.c.held_id)
            .where(_prefix(held_contacts.c.contact).in_(stale))
            .order_by(held_contacts.c.held_at, held_contacts.c.held_id)
            .limit(limit)
        )
    ]


__all__ = [
    "KeyHoldings",
    "check_stored_keys",
    "held_contacts_to_reencrypt",
    "introductions_to_reencrypt",
    "key_holdings",
    "load_keyset",
]
