"""Whether any registry is recorded as having accepted a listing.

A registry's acceptance shows in core storefront's publication record as the
payload it keeps, or as a record reading ``published``. A record with no kept
payload shows it only by reading ``published``, which a failed send or close
rewrites, so the kit's migration copies such records into an acceptance record
of its own, which nothing rewrites. See
openspec/specs/storefront-publication/spec.md, "Registries converge on each
listing's local status".
"""

from __future__ import annotations

import asyncio
import sqlite3
from typing import Any, Protocol

PUBLICATION_ACCEPTANCES_TABLE = "publication_acceptances"


class AcceptanceRecords(Protocol):
    """The publication records an acceptance is read from."""

    async def load_publications(self, *, listing_id: str) -> list[dict[str, Any]]: ...

    async def load_published_payloads(
        self, *, listing_id: str
    ) -> dict[str, dict[str, Any]]: ...


class SQLitePublicationAcceptances:
    """The acceptance record over a storefront's database, and the one rule
    for whether a registry accepted a listing."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def _has_entry(self, listing_id: str) -> bool:
        conn = sqlite3.connect(self.db_path)
        try:
            row = conn.execute(
                f"SELECT 1 FROM {PUBLICATION_ACCEPTANCES_TABLE} "
                "WHERE listing_id = ? LIMIT 1",
                (listing_id,),
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    async def has_entry(self, listing_id: str) -> bool:
        """Whether the acceptance record names ``listing_id`` at any registry."""
        return await asyncio.to_thread(self._has_entry, listing_id)

    async def accepted_by_a_registry(
        self, listing_id: str, records: AcceptanceRecords
    ) -> bool:
        """Whether some registry is recorded as having accepted ``listing_id``:
        a kept payload, a ``published`` record, or an entry here. A record
        reading ``failed`` or ``unpublished`` shows nothing by itself."""
        if await records.load_published_payloads(listing_id=listing_id):
            return True
        if any(
            row.get("status") == "published"
            for row in await records.load_publications(listing_id=listing_id)
        ):
            return True
        return await self.has_entry(listing_id)


__all__ = ["AcceptanceRecords", "SQLitePublicationAcceptances"]
