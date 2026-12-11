"""Custody's store: every operation on introductions and held contacts.

Every operation takes the caller's connection and neither begins nor commits a
transaction, so it joins the host's: a host that ends an introduction and
records its own state change commits or rolls back both together. Operations
that need no key — redaction, ending, discarding, restore redaction — are
functions of the connection alone, so a migration command runs them with no
keyset mounted; reading, revealing, holding, promoting and re-encrypting go
through :class:`IntroductionCustody`, which holds the keyset.

Every contact is stored as a ciphertext bound to where it is stored. An
introduction slot's associated data names the protocol, the introduction, the
slot and its role label; a held contact's names the held identifier, its role
and the held stage. A ciphertext copied to another record or slot therefore
fails to decrypt whatever labels the host supplied, two parties sharing one
label included, and nothing that changes — a retention window, an expiry — is
bound, so a changed policy never makes a contact unreadable.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

import injected_time
from keyset_aead import DecryptionError, Keyset, ReencryptionError
from market_introduction_custody_contracts import (
    canonical_json,
    validate_contact_payload,
    validate_context,
    validate_role,
)
from sqlalchemy import ColumnElement, Connection, Row, delete, exists, func, insert, select, update

from .records import (
    ContactNotHeldError,
    ContactUnreadableError,
    ContactVerificationError,
    HeldContact,
    HeldContactConflictError,
    IntroductionConflictError,
    IntroductionNotRevealedError,
    IntroductionRedactedError,
    Party,
    RedactedIntroduction,
    RestoreRedaction,
    RevealedIntroduction,
    Slot,
)
from .schema import TIMESTAMP_FORMAT, held_contacts, introductions

#: Names the layout of every associated datum custody binds, so a ciphertext
#: written under another layout never decrypts under this one.
PROTOCOL = "arkhai.introduction-custody.v1"

_SLOTS: tuple[Slot, ...] = ("a", "b")


def format_timestamp(value: datetime) -> str:
    """Render an aware instant in custody's stored timestamp form."""

    if value.tzinfo is None:
        raise ValueError("custody timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).strftime(TIMESTAMP_FORMAT)


def parse_timestamp(text: str) -> datetime:
    """Read one of custody's stored timestamps as an aware UTC instant."""

    return datetime.strptime(text, TIMESTAMP_FORMAT).replace(tzinfo=timezone.utc)


def _now() -> str:
    # Reveal, hold and redaction times are the process time source's, never the
    # database's: retention compares them with a cutoff read from that source.
    return format_timestamp(injected_time.now_datetime())


def slot_associated_data(introduction_id: str, slot: Slot, role: str) -> bytes:
    """The associated data binding a contact to one introduction slot."""

    return canonical_json(
        {"protocol": PROTOCOL, "introduction_id": introduction_id, "slot": slot, "role": role}
    )


def held_associated_data(held_id: str, role: str) -> bytes:
    """The associated data binding a contact to one held contact."""

    return canonical_json({"protocol": PROTOCOL, "held_id": held_id, "role": role, "stage": "held"})


def _load_row(conn: Connection, introduction_id: str) -> Row[Any] | None:
    return conn.execute(
        select(introductions).where(introductions.c.introduction_id == introduction_id)
    ).first()


def _load_held_row(conn: Connection, held_id: str) -> Row[Any] | None:
    return conn.execute(select(held_contacts).where(held_contacts.c.held_id == held_id)).first()


def _tombstone(row: Row[Any]) -> RedactedIntroduction:
    return RedactedIntroduction(
        introduction_id=row.introduction_id,
        role_a=row.role_a,
        role_b=row.role_b,
        context=_decode_context(row.context),
        revealed_at=parse_timestamp(row.revealed_at),
        redacted_at=parse_timestamp(row.redacted_at),
        promoted_from=row.promoted_from,
    )


def _decode_context(text: str) -> dict[str, Any]:
    value: dict[str, Any] = json.loads(text)
    return value


def is_unredacted(introduction_id: ColumnElement[Any]) -> ColumnElement[bool]:
    """A condition true where ``introduction_id``, a column or expression of the
    host's, names an introduction custody holds with its contacts.

    An introduction redacted or never revealed, or one whose tombstone was
    deleted, makes it false, so a host keeping a record that authorizes an
    introduction can tell, in its own query and transaction, whether custody
    still holds contacts it authorizes. Needs no keyset."""

    return exists(
        select(introductions.c.introduction_id).where(
            introductions.c.introduction_id == introduction_id, introductions.c.redacted_at.is_(None)
        )
    )


def redact(conn: Connection, introduction_id: str) -> bool:
    """Delete one introduction's contacts, once: the one deletion operation.

    The sweep, a participant's end, an operator's deletion and restore
    redaction all redact through this. Both contacts go and the redaction time
    is set in one statement, so a concurrent read sees the whole introduction or
    the tombstone and never one contact. Returns ``True`` when this call
    redacted, and ``False`` for an introduction already redacted or an
    identifier never revealed, so a repeated deletion converges.
    """

    result = conn.execute(
        update(introductions)
        .where(
            introductions.c.introduction_id == introduction_id,
            introductions.c.redacted_at.is_(None),
        )
        .values(contact_a=None, contact_b=None, redacted_at=_now())
    )
    return result.rowcount > 0


def end(conn: Connection, introduction_id: str) -> RedactedIntroduction:
    """End an introduction's contact access for both parties, through :func:`redact`.

    Converges on an introduction already redacted, returning its tombstone. An
    identifier never revealed is refused as not revealed and nothing is written,
    so a later reveal is not prevented. Authorizing the caller as a participant
    is the host's.
    """

    redact(conn, introduction_id)
    row = _load_row(conn, introduction_id)
    if row is None:
        raise IntroductionNotRevealedError(introduction_id)
    return _tombstone(row)


def discard(conn: Connection, held_id: str) -> bool:
    """Delete one held contact. It was never revealed, so it leaves no tombstone.

    Returns ``False`` when it is already gone, so a repeated discard converges.
    """

    result = conn.execute(delete(held_contacts).where(held_contacts.c.held_id == held_id))
    return result.rowcount > 0


def preview_restored(conn: Connection) -> RestoreRedaction:
    """What :func:`redact_restored` would redact and discard now, writing nothing."""

    unredacted = conn.execute(
        select(func.count()).select_from(introductions).where(introductions.c.redacted_at.is_(None))
    ).scalar_one()
    held = conn.execute(select(func.count()).select_from(held_contacts)).scalar_one()
    return RestoreRedaction(introductions=int(unredacted), held_contacts=int(held))


def redact_restored(conn: Connection) -> RestoreRedaction:
    """Redact every unredacted introduction and discard every held contact.

    A restored backup lacks every redaction and discard made after it was taken,
    and the evidence of each — an early end, an operator's deletion — was in the
    database that was lost, so no contact the restored database holds can be
    shown still eligible. Each goes through the one deletion operation, in the
    caller's transaction, which a host may extend with its own changes. Needs no
    key. Expiries need nothing here: the host's first sweep applies its current
    window.
    """

    introduction_ids = conn.execute(
        select(introductions.c.introduction_id).where(introductions.c.redacted_at.is_(None))
    ).scalars().all()
    held_ids = conn.execute(select(held_contacts.c.held_id)).scalars().all()
    redacted = sum(1 for introduction_id in introduction_ids if redact(conn, introduction_id))
    discarded = sum(1 for held_id in held_ids if discard(conn, held_id))
    return RestoreRedaction(introductions=redacted, held_contacts=discarded)


def _validated_party(party: Party) -> Party:
    return Party(role=validate_role(party.role), contact=validate_contact_payload(party.contact))


class IntroductionCustody:
    """The keyed operations over custody's tables, under one keyset.

    A host constructs it once, at startup, with the keyset it loaded and checked
    (:func:`~market_introduction_custody.keys.load_keyset`,
    :func:`~market_introduction_custody.keys.check_stored_keys`).
    """

    def __init__(self, keyset: Keyset) -> None:
        self._keyset = keyset

    @property
    def keyset(self) -> Keyset:
        return self._keyset

    # ------------------------------------------------------------------
    # Encryption
    # ------------------------------------------------------------------

    def _encrypt(self, contact: Mapping[str, str], associated_data: bytes) -> bytes:
        return self._keyset.encrypt(canonical_json(dict(contact)), associated_data)

    def _decrypt(self, ciphertext: bytes, associated_data: bytes, where: str) -> dict[str, str]:
        try:
            plaintext = self._keyset.decrypt(ciphertext, associated_data)
        except DecryptionError:
            raise ContactUnreadableError(f"the contact stored in {where} could not be decrypted") from None
        contact: dict[str, str] = json.loads(plaintext)
        return contact

    def _revealed(self, row: Row[Any]) -> RevealedIntroduction:
        introduction_id = row.introduction_id
        contact_a = self._decrypt(
            row.contact_a,
            slot_associated_data(introduction_id, "a", row.role_a),
            f"slot a of introduction {introduction_id!r}",
        )
        contact_b = self._decrypt(
            row.contact_b,
            slot_associated_data(introduction_id, "b", row.role_b),
            f"slot b of introduction {introduction_id!r}",
        )
        return RevealedIntroduction(
            introduction_id=introduction_id,
            a=Party(role=row.role_a, contact=contact_a),
            b=Party(role=row.role_b, contact=contact_b),
            context=_decode_context(row.context),
            revealed_at=parse_timestamp(row.revealed_at),
            promoted_from=row.promoted_from,
        )

    def _insert(
        self,
        conn: Connection,
        introduction_id: str,
        ciphertexts: tuple[bytes, bytes],
        parties: tuple[Party, Party],
        context: dict[str, Any],
        promoted_from: str | None,
        promoted_slot: Slot | None,
    ) -> RevealedIntroduction:
        revealed_at = _now()
        conn.execute(
            insert(introductions).values(
                introduction_id=introduction_id,
                role_a=parties[0].role,
                contact_a=ciphertexts[0],
                role_b=parties[1].role,
                contact_b=ciphertexts[1],
                context=canonical_json(context).decode("utf-8"),
                revealed_at=revealed_at,
                redacted_at=None,
                promoted_from=promoted_from,
                promoted_slot=promoted_slot,
            )
        )
        return RevealedIntroduction(
            introduction_id=introduction_id,
            a=parties[0],
            b=parties[1],
            context=context,
            revealed_at=parse_timestamp(revealed_at),
            promoted_from=promoted_from,
        )

    # ------------------------------------------------------------------
    # Introductions
    # ------------------------------------------------------------------

    def read(
        self, conn: Connection, introduction_id: str
    ) -> RevealedIntroduction | RedactedIntroduction | None:
        """One introduction: ``None`` if never revealed, its tombstone if redacted.

        One row holds both contacts and is redacted in one statement, so a read
        concurrent with a redaction returns the whole introduction or the
        tombstone, never one contact.
        """

        row = _load_row(conn, introduction_id)
        if row is None:
            return None
        if row.redacted_at is not None:
            return _tombstone(row)
        return self._revealed(row)

    def reveal(
        self,
        conn: Connection,
        introduction_id: str,
        a: Party,
        b: Party,
        context: Mapping[str, Any] | None = None,
    ) -> RevealedIntroduction:
        """Persist an introduction once, with both parties' contacts, as it is revealed.

        A repeat with identical roles, contacts and context returns the stored
        introduction and writes nothing; one that differs is refused
        (:class:`IntroductionConflictError`), and a reveal of a redacted
        introduction answers the deleted outcome
        (:class:`IntroductionRedactedError`): storing a fresh pair would reveal
        it again. Ciphertexts are randomized, so a repeat is compared after
        decryption.
        """

        parties = (_validated_party(a), _validated_party(b))
        value = validate_context(context)
        row = _load_row(conn, introduction_id)
        if row is not None:
            if row.redacted_at is not None:
                raise IntroductionRedactedError(_tombstone(row))
            existing = self._revealed(row)
            if (existing.a, existing.b, existing.context) != (*parties, value):
                raise IntroductionConflictError(
                    f"introduction {introduction_id!r} was already revealed with other contacts"
                )
            return existing
        ciphertexts = (
            self._encrypt(parties[0].contact, slot_associated_data(introduction_id, "a", parties[0].role)),
            self._encrypt(parties[1].contact, slot_associated_data(introduction_id, "b", parties[1].role)),
        )
        return self._insert(conn, introduction_id, ciphertexts, parties, value, None, None)

    # ------------------------------------------------------------------
    # Held contacts
    # ------------------------------------------------------------------

    def read_held(self, conn: Connection, held_id: str) -> HeldContact | None:
        """One held contact, or ``None`` when nothing is held under ``held_id``."""

        row = _load_held_row(conn, held_id)
        if row is None:
            return None
        contact = self._decrypt(
            row.contact, held_associated_data(held_id, row.role), f"held contact {held_id!r}"
        )
        return HeldContact(held_id=held_id, role=row.role, contact=contact, held_at=parse_timestamp(row.held_at))

    def hold(self, conn: Connection, held_id: str, role: str, contact: Mapping[str, str]) -> HeldContact:
        """Hold one party's contact before any introduction exists.

        A repeat with the same role and contact returns the held contact and
        writes nothing; a different role or contact under the same identifier is
        refused (:class:`HeldContactConflictError`) and the held contact is
        unchanged. When a contact is held, discarded or promoted is the host's
        decision.
        """

        role = validate_role(role)
        value = validate_contact_payload(contact)
        existing = self.read_held(conn, held_id)
        if existing is not None:
            if (existing.role, existing.contact) != (role, value):
                raise HeldContactConflictError(f"another contact is already held under {held_id!r}")
            return existing
        held_at = _now()
        conn.execute(
            insert(held_contacts).values(
                held_id=held_id,
                role=role,
                contact=self._encrypt(value, held_associated_data(held_id, role)),
                held_at=held_at,
            )
        )
        return HeldContact(held_id=held_id, role=role, contact=value, held_at=parse_timestamp(held_at))

    def promote(
        self,
        conn: Connection,
        *,
        held_id: str,
        introduction_id: str,
        held_slot: Slot,
        other_role: str,
        other_contact: Mapping[str, str],
        context: Mapping[str, Any] | None = None,
    ) -> RevealedIntroduction:
        """Reveal an introduction from a held contact and the other party's contact.

        In the caller's transaction, the held contact is re-encrypted into
        ``held_slot`` under that slot's associated data, beside the other party's
        contact in the other slot; the introduction records ``held_id`` as the
        held contact it was promoted from and ``held_slot`` as the slot it
        filled; and the held contact is deleted. The promoted contact is
        written only once it decrypts to the held value.

        Its repeats follow a reveal's. With the held contact gone, a promotion
        returns the introduction promoted from the same ``held_id`` when it is
        unredacted, the held contact filled the same ``held_slot``, and it
        holds the same other party's contact, role and context; answers the
        deleted outcome when that introduction is redacted; is refused as
        conflicting when the introduction was revealed directly, promoted from
        another held contact, or differs; and is refused as not
        held when no introduction exists either. With the held contact still
        held, an existing introduction is refused. A promotion is recognised by
        the held contact it names rather than by the other party's contact, which
        every party answering one request may share.
        """

        if held_slot not in _SLOTS:
            raise ValueError(f"a held contact is promoted into slot 'a' or 'b', not {held_slot!r}")
        other = _validated_party(Party(role=other_role, contact=dict(other_contact)))
        value = validate_context(context)
        held = _load_held_row(conn, held_id)
        existing = _load_row(conn, introduction_id)
        if held is None:
            if existing is None:
                raise ContactNotHeldError(held_id)
            if existing.promoted_from != held_id:
                raise IntroductionConflictError(
                    f"introduction {introduction_id!r} was not promoted from {held_id!r}"
                )
            if existing.redacted_at is not None:
                raise IntroductionRedactedError(_tombstone(existing))
            if existing.promoted_slot != held_slot:
                raise IntroductionConflictError(
                    f"introduction {introduction_id!r} was promoted with the held contact"
                    f" in slot {existing.promoted_slot!r}"
                )
            introduction = self._revealed(existing)
            stored_other = introduction.b if held_slot == "a" else introduction.a
            if (stored_other, introduction.context) != (other, value):
                raise IntroductionConflictError(
                    f"introduction {introduction_id!r} was promoted with another party's contact"
                )
            return introduction
        if existing is not None:
            raise IntroductionConflictError(f"introduction {introduction_id!r} already exists")

        held_party = Party(
            role=held.role,
            contact=self._decrypt(
                held.contact, held_associated_data(held_id, held.role), f"held contact {held_id!r}"
            ),
        )
        other_slot: Slot = "b" if held_slot == "a" else "a"
        held_plaintext = canonical_json(held_party.contact)
        held_data = slot_associated_data(introduction_id, held_slot, held_party.role)
        promoted = self._keyset.encrypt(held_plaintext, held_data)
        try:
            verified = self._keyset.decrypt(promoted, held_data) == held_plaintext
        except DecryptionError:
            verified = False
        if not verified:
            raise ContactVerificationError(
                f"the contact promoted from {held_id!r} does not decrypt to the held value"
            )
        other_ciphertext = self._encrypt(
            other.contact, slot_associated_data(introduction_id, other_slot, other.role)
        )
        if held_slot == "a":
            parties, ciphertexts = (held_party, other), (promoted, other_ciphertext)
        else:
            parties, ciphertexts = (other, held_party), (other_ciphertext, promoted)
        introduction = self._insert(
            conn, introduction_id, ciphertexts, parties, value, held_id, held_slot
        )
        discard(conn, held_id)
        return introduction

    # ------------------------------------------------------------------
    # Re-encryption
    # ------------------------------------------------------------------

    def _reencrypt(self, ciphertext: bytes, associated_data: bytes, where: str) -> bytes | None:
        try:
            return self._keyset.reencrypt(ciphertext, associated_data)
        except DecryptionError:
            raise ContactUnreadableError(f"the contact stored in {where} could not be decrypted") from None
        except ReencryptionError:
            raise ContactVerificationError(
                f"the contact stored in {where} did not re-encrypt to the same value"
            ) from None

    def reencrypt(self, conn: Connection, introduction_id: str) -> bool:
        """Move an unredacted introduction's contacts under the primary key.

        The single re-encryption of an introduction: each replacement is the
        component's verified re-encryption, which decrypts to the stored value,
        and is written only over the ciphertexts it was made from, so a
        redaction committed meanwhile wins. Returns ``True`` when it wrote, and
        ``False`` when the contacts were already under the primary key, the
        introduction was redacted, or it was never revealed.
        """

        row = _load_row(conn, introduction_id)
        if row is None or row.redacted_at is not None:
            return False
        replacements = [
            self._reencrypt(
                ciphertext,
                slot_associated_data(introduction_id, slot, role),
                f"slot {slot} of introduction {introduction_id!r}",
            )
            for slot, role, ciphertext in (
                ("a", row.role_a, row.contact_a),
                ("b", row.role_b, row.contact_b),
            )
        ]
        if replacements == [None, None]:
            return False
        result = conn.execute(
            update(introductions)
            .where(
                introductions.c.introduction_id == introduction_id,
                introductions.c.redacted_at.is_(None),
                introductions.c.contact_a == row.contact_a,
                introductions.c.contact_b == row.contact_b,
            )
            .values(
                contact_a=row.contact_a if replacements[0] is None else replacements[0],
                contact_b=row.contact_b if replacements[1] is None else replacements[1],
            )
        )
        return result.rowcount > 0

    def reencrypt_held(self, conn: Connection, held_id: str) -> bool:
        """Move one held contact under the primary key, as :meth:`reencrypt` does."""

        row = _load_held_row(conn, held_id)
        if row is None:
            return False
        replacement = self._reencrypt(
            row.contact, held_associated_data(held_id, row.role), f"held contact {held_id!r}"
        )
        if replacement is None:
            return False
        result = conn.execute(
            update(held_contacts)
            .where(held_contacts.c.held_id == held_id, held_contacts.c.contact == row.contact)
            .values(contact=replacement)
        )
        return result.rowcount > 0


__all__ = [
    "PROTOCOL",
    "IntroductionCustody",
    "discard",
    "end",
    "format_timestamp",
    "held_associated_data",
    "parse_timestamp",
    "preview_restored",
    "redact",
    "redact_restored",
    "slot_associated_data",
]
