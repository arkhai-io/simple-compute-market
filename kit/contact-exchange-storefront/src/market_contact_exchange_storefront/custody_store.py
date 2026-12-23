"""Contact exchange's introductions held in introduction custody.

Custody holds each introduction under its obligation ref, the buyer's contact
in slot ``a`` under the role ``buyer`` and the seller's in slot ``b`` under
``seller``, with the agreed introduction package as its context. This adapter
runs custody's synchronous store on a SQLAlchemy engine off the event loop, one
transaction per operation, and projects custody's records onto
:class:`IntroductionRecord`, so the reveal and its wire form read as they do
for any introduction. Custody records no agreement: a caller holding the
agreement names its reference. See
openspec/specs/contact-exchange-settlement/spec.md, "A storefront holds its
introductions in introduction custody".
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from market_introduction_custody import (
    IntroductionConflictError,
    IntroductionCustody,
    IntroductionRedactedError,
    Party,
    RedactedIntroduction,
    RestoreRedaction,
    RevealedIntroduction,
    check_stored_keys,
    end,
    format_timestamp,
    load_keyset,
    preview_restored,
    redact,
    redact_restored,
)
from market_introduction_custody import (
    IntroductionNotRevealedError as CustodyNotRevealedError,
)
from market_schema_migrations import connect_read_only
from sqlalchemy import Connection, Engine, create_engine
from sqlalchemy.pool import NullPool

from .introduction_routes import (
    IntroductionNotRevealedError,
    IntroductionPayloadsDeletedError,
    IntroductionRecord,
)

#: The role labels custody holds the two parties under: the buyer in slot
#: ``a``, the seller in slot ``b``.
BUYER_ROLE = "buyer"
SELLER_ROLE = "seller"

#: The setting a storefront reads custody's keyset from, in its Secret overlay,
#: as every keyset refusal names it.
KEYSET_SETTING = "[introduction_custody] keyset"

_T = TypeVar("_T")


def introduction_record(
    introduction: RevealedIntroduction | RedactedIntroduction,
    *,
    agreement_ref: str,
) -> IntroductionRecord:
    """Custody's introduction as contact exchange's record.

    A redacted introduction becomes the tombstone record: empty contacts and
    its redaction time in the record's timestamp form.
    """

    if isinstance(introduction, RedactedIntroduction):
        return IntroductionRecord(
            obligation_ref=introduction.introduction_id,
            agreement_ref=agreement_ref,
            buyer_contact={},
            seller_contact={},
            introduction_package=dict(introduction.context),
            payloads_deleted_at=format_timestamp(introduction.redacted_at),
        )
    return IntroductionRecord(
        obligation_ref=introduction.introduction_id,
        agreement_ref=agreement_ref,
        buyer_contact=dict(introduction.a.contact),
        seller_contact=dict(introduction.b.contact),
        introduction_package=dict(introduction.context),
    )


def _redaction_time(introduction: RedactedIntroduction) -> str:
    return format_timestamp(introduction.redacted_at)


class CustodyIntroductionStore:
    """Asynchronous access to a storefront's introductions in custody."""

    def __init__(self, engine: Engine, custody: IntroductionCustody) -> None:
        self._engine = engine
        self._custody = custody

    @property
    def engine(self) -> Engine:
        return self._engine

    @property
    def custody(self) -> IntroductionCustody:
        return self._custody

    def dispose(self) -> None:
        """Close the engine's pooled connections; a later operation opens new ones."""

        self._engine.dispose()

    async def _write(self, operation: Callable[[Connection], _T]) -> _T:
        def run() -> _T:
            with self._engine.begin() as conn:
                return operation(conn)

        return await asyncio.to_thread(run)

    async def _read(self, operation: Callable[[Connection], _T]) -> _T:
        def run() -> _T:
            with self._engine.connect() as conn:
                return operation(conn)

        return await asyncio.to_thread(run)

    async def reveal(self, record: IntroductionRecord) -> IntroductionRecord:
        """Persist one revealed introduction once; an identical repeat returns it.

        A repeat with other contacts or another package is refused, and an
        introduction already redacted answers the deleted outcome: storing a
        fresh pair would reveal it again.
        """

        def operation(conn: Connection) -> RevealedIntroduction:
            return self._custody.reveal(
                conn,
                record.obligation_ref,
                Party(BUYER_ROLE, dict(record.buyer_contact)),
                Party(SELLER_ROLE, dict(record.seller_contact)),
                context=record.introduction_package,
            )

        try:
            revealed = await self._write(operation)
        except IntroductionRedactedError as exc:
            raise IntroductionPayloadsDeletedError(_redaction_time(exc.introduction)) from exc
        except IntroductionConflictError as exc:
            raise ValueError(
                "introduction already revealed with different contact payloads"
            ) from exc
        return introduction_record(revealed, agreement_ref=record.agreement_ref)

    async def read(
        self, obligation_ref: str, *, agreement_ref: str
    ) -> IntroductionRecord | None:
        """One introduction, its tombstone once redacted, or ``None`` if never revealed."""

        introduction = await self._read(lambda conn: self._custody.read(conn, obligation_ref))
        if introduction is None:
            return None
        return introduction_record(introduction, agreement_ref=agreement_ref)

    async def redact(self, obligation_ref: str) -> tuple[bool, str | None]:
        """Delete one introduction's contacts through custody's one deletion operation.

        Returns whether this call redacted, and when the contacts were deleted,
        by this call or an earlier one, or ``None`` for an introduction never
        revealed, so a repeated deletion converges.
        """

        def operation(conn: Connection) -> tuple[bool, str | None]:
            redacted = redact(conn, obligation_ref)
            # A redacted introduction is read without decrypting anything.
            introduction = self._custody.read(conn, obligation_ref)
            if isinstance(introduction, RedactedIntroduction):
                return redacted, _redaction_time(introduction)
            return redacted, None

        return await self._write(operation)

    async def end(self, obligation_ref: str) -> str:
        """End one introduction for both parties; when its contacts were deleted.

        Converges on an introduction already redacted. One never revealed raises
        :class:`IntroductionNotRevealedError` and nothing is written.
        """

        try:
            tombstone = await self._write(lambda conn: end(conn, obligation_ref))
        except CustodyNotRevealedError as exc:
            raise IntroductionNotRevealedError(obligation_ref) from exc
        return _redaction_time(tombstone)


def open_custody_store(db_path: str | Path, keyset_text: str | None) -> CustodyIntroductionStore:
    """A storefront's introductions in custody, in its SQLite database at ``db_path``.

    The checks a storefront composing custody runs before it serves: the keyset
    text, ``[introduction_custody] keyset`` from the Secret overlay, is refused
    when absent or not a keyset custody admits, and a keyset lacking a key any
    stored contact names is refused naming the key ids, so a storefront never
    starts with contacts it cannot read. Each refusal is a custody error whose
    message names the setting or the ids and never the keyset. The engine is
    custody's alone, over the storefront's existing file; its own tables stay
    on ``sqlite3``. A file engine pools connections across the threads the
    store runs custody on.
    """

    keyset = load_keyset(keyset_text, setting=KEYSET_SETTING)
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.connect() as conn:
            check_stored_keys(conn, keyset)
    except BaseException:
        engine.dispose()
        raise
    return CustodyIntroductionStore(engine, IntroductionCustody(keyset))


def check_custody_keys(db_path: str | Path, keyset_text: str | None) -> None:
    """The keyset refusals of :func:`open_custody_store`, without opening custody.

    The database is opened read-only, so neither it nor its directory changes,
    and a database that does not exist is not created. A preflight run apart
    from the storefront reads this.
    """

    keyset = load_keyset(keyset_text, setting=KEYSET_SETTING)
    engine = create_engine(
        "sqlite://", creator=lambda: connect_read_only(db_path), poolclass=NullPool
    )
    try:
        with engine.connect() as conn:
            check_stored_keys(conn, keyset)
    finally:
        engine.dispose()


def redact_restored_introductions(
    db_path: str | Path, *, preview: bool = False
) -> RestoreRedaction:
    """Redact every contact a restored storefront database holds, before it starts.

    A restore undoes every redaction made after the backup, and the evidence of
    an early end or an operator's deletion was in the database that was lost,
    so every introduction still holding contacts is redacted, through custody's
    one deletion operation, and every held contact discarded, in one
    transaction; ``preview`` counts them and changes nothing. Needs no keyset:
    nothing is decrypted.
    """

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        if preview:
            with engine.connect() as conn:
                return preview_restored(conn)
        with engine.begin() as conn:
            return redact_restored(conn)
    finally:
        engine.dispose()


__all__ = [
    "BUYER_ROLE",
    "KEYSET_SETTING",
    "SELLER_ROLE",
    "CustodyIntroductionStore",
    "introduction_record",
    "open_custody_store",
    "redact_restored_introductions",
]
