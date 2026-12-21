"""The fee quotes a storefront recorded, in its own SQLite database.

A storefront records a quote here once it has verified, before the acceptance
it governs is recorded, so every recorded acceptance has its quote. Acceptance
is several commits, so one that fails after its quote was recorded leaves a
row that records no acceptance. Such a row establishes no accepted checkout:
an acceptance's quote is the row matching an acceptance the negotiation
recorded, and nothing reads a row as an acceptance. The table is this kit's
(:mod:`market_arkhai_payments.migrations`); the store never reads or writes a
negotiation's ``settlement_data``.

Each operation opens its own connection on a worker thread and commits before
it answers, so a caller on the event loop never blocks on the database.
"""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import injected_time

from .migrations import FEE_QUOTE_TABLE


class FeeQuoteConflict(Exception):
    """A different quote is already recorded for a negotiation and terms hash.

    The first quote recorded is the evidence of the fee the acceptance rests on,
    so a later one never replaces it and is never taken for it.
    """


@dataclass(frozen=True, slots=True)
class RecordedFeeQuote:
    """One verified fee quote as the storefront recorded it.

    ``signed_quote`` is the signed quote as read from the payments service.
    ``deadline`` is its ``expires`` and ``recorded_at`` when it was recorded,
    both in Unix seconds.
    """

    negotiation_id: str
    terms_hash: str
    transaction_id: str
    signed_quote: str
    deadline: int
    recorded_at: int


class SQLiteFeeQuoteStore:
    """The recorded fee quotes in one storefront's migrated SQLite database."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def _record(
        self,
        negotiation_id: str,
        terms_hash: str,
        transaction_id: str,
        signed_quote: str,
        deadline: int,
    ) -> None:
        conn = self._connect()
        try:
            # An identical quote request answers the quote first issued, so a
            # second record under one key holds the same quote: the first row
            # stands, with when it was first recorded. A second record that
            # differs from it is a different quote, which is refused.
            conn.execute(
                f"INSERT INTO {FEE_QUOTE_TABLE} "
                "(negotiation_id, terms_hash, transaction_id, signed_quote, deadline, recorded_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (negotiation_id, terms_hash) DO NOTHING",
                (
                    negotiation_id, terms_hash, transaction_id, signed_quote, deadline,
                    injected_time.now(),
                ),
            )
            conn.commit()
            stored = self._select(conn, negotiation_id, terms_hash)
        finally:
            conn.close()
        if stored is None or (stored.transaction_id, stored.signed_quote, stored.deadline) != (
            transaction_id, signed_quote, deadline,
        ):
            raise FeeQuoteConflict(
                "a different fee quote is already recorded for this negotiation and terms"
            )

    @staticmethod
    def _select(
        conn: sqlite3.Connection, negotiation_id: str, terms_hash: str
    ) -> RecordedFeeQuote | None:
        row = conn.execute(
            "SELECT negotiation_id, terms_hash, transaction_id, signed_quote, deadline, recorded_at "
            f"FROM {FEE_QUOTE_TABLE} WHERE negotiation_id = ? AND terms_hash = ?",
            (negotiation_id, terms_hash),
        ).fetchone()
        if row is None:
            return None
        return RecordedFeeQuote(
            negotiation_id=str(row[0]),
            terms_hash=str(row[1]),
            transaction_id=str(row[2]),
            signed_quote=str(row[3]),
            deadline=int(row[4]),
            recorded_at=int(row[5]),
        )

    def _read(self, negotiation_id: str, terms_hash: str) -> RecordedFeeQuote | None:
        conn = self._connect()
        try:
            return self._select(conn, negotiation_id, terms_hash)
        finally:
            conn.close()

    def _count_deadlines_before(self, cutoff: int) -> int:
        conn = self._connect()
        try:
            row = conn.execute(
                f"SELECT COUNT(*) FROM {FEE_QUOTE_TABLE} WHERE deadline < ?", (cutoff,)
            ).fetchone()
            return int(row[0])
        finally:
            conn.close()

    def _delete_deadlines_before(self, cutoff: int) -> int:
        conn = self._connect()
        try:
            cursor = conn.execute(
                f"DELETE FROM {FEE_QUOTE_TABLE} WHERE deadline < ?", (cutoff,)
            )
            conn.commit()
            return int(cursor.rowcount)
        finally:
            conn.close()

    async def record(
        self,
        *,
        negotiation_id: str,
        terms_hash: str,
        transaction_id: str,
        signed_quote: str,
        deadline: int,
    ) -> None:
        """Record a verified quote, committed before it answers."""

        await asyncio.to_thread(
            self._record, negotiation_id, terms_hash, transaction_id, signed_quote, deadline
        )

    async def read(self, negotiation_id: str, terms_hash: str) -> RecordedFeeQuote | None:
        """The quote recorded for a negotiation and terms hash, if any."""

        return await asyncio.to_thread(self._read, negotiation_id, terms_hash)

    async def count_deadlines_before(self, cutoff: int) -> int:
        """How many recorded quotes have a deadline before ``cutoff``, in Unix seconds."""

        return await asyncio.to_thread(self._count_deadlines_before, cutoff)

    async def delete_deadlines_before(self, cutoff: int) -> int:
        """Delete every recorded quote whose deadline is before ``cutoff``; how many."""

        return await asyncio.to_thread(self._delete_deadlines_before, cutoff)


__all__ = ["FeeQuoteConflict", "RecordedFeeQuote", "SQLiteFeeQuoteStore"]
