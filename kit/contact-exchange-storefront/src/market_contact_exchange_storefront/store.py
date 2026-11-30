"""Seller-dispatch claims, persisted in a storefront's SQLite database.

The claim table is this kit's, beside introduction custody, so the asynchronous
access a storefront needs over it does too: each claim opens its own
connection on a worker thread, runs the row function, and commits, so no
composing storefront carries a copy of the same wrapper.
"""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

from .migrations import claim_seller_dispatch


class SQLiteSellerDispatchClaims:
    """Asynchronous claims of seller-side delivery, in one SQLite database.

    The claim is taken on the storefront's own SQLite connection, not on
    custody's engine: one connection per claim, on a worker thread, committed
    before it answers.
    """

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)

    def _claim(self, obligation_ref: str) -> bool:
        conn = sqlite3.connect(self._db_path)
        try:
            claimed = claim_seller_dispatch(conn, obligation_ref)
            conn.commit()
            return claimed
        finally:
            conn.close()

    async def claim(self, obligation_ref: str) -> bool:
        """Claim one introduction's seller-side delivery; ``True`` for the one winner."""

        return await asyncio.to_thread(self._claim, obligation_ref)


__all__ = ["SQLiteSellerDispatchClaims"]
