"""Re-encryption: moving retained contacts under the keyset's primary key.

An operator rotates by adding a key to the keyset and promoting it, with
Tinkey, then updating the setting the host reads it from. This worker then
re-encrypts, oldest first in bounded batches, every unredacted introduction and
held contact not under the primary key, through custody's one re-encryption
operation, which writes only a replacement that decrypts to the stored value.
Its status reports what each key still holds, so the operator removes the old
key once it holds nothing.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import Connection, Engine

from .keys import held_contacts_to_reencrypt, introductions_to_reencrypt, key_holdings
from .store import IntroductionCustody
from .workers import LifecycleWorker

#: How many introductions and held contacts one re-encryption cycle rewrites at
#: most. Each is its own transaction, so a cycle holds no write lock for long.
REKEY_BATCH_LIMIT = 100


class IntroductionRekey(LifecycleWorker):
    """The re-encryption worker, with the sweep's gate, cycle, preview and status.

    A cycle that meets a contact it cannot read fails, naming where it is
    stored, and re-encrypts nothing after it; the contacts it already
    re-encrypted stay committed.
    """

    def __init__(self, engine: Engine, custody: IntroductionCustody, *, batch_limit: int = REKEY_BATCH_LIMIT) -> None:
        if batch_limit <= 0:
            raise ValueError("a re-encryption worker requires a positive batch limit")
        super().__init__()
        self._engine = engine
        self._custody = custody
        self._batch_limit = batch_limit

    def _batch(self, conn: Connection) -> tuple[list[str], list[str]]:
        keyset = self._custody.keyset
        introduction_ids = introductions_to_reencrypt(conn, keyset, self._batch_limit)
        held_ids = held_contacts_to_reencrypt(conn, keyset, self._batch_limit - len(introduction_ids))
        return introduction_ids, held_ids

    def _cycle(self) -> dict[str, Any]:
        with self._engine.connect() as conn:
            introduction_ids, held_ids = self._batch(conn)
        reencrypted = 0
        for introduction_id in introduction_ids:
            with self._engine.begin() as conn:
                reencrypted += self._custody.reencrypt(conn, introduction_id)
        held_reencrypted = 0
        for held_id in held_ids:
            with self._engine.begin() as conn:
                held_reencrypted += self._custody.reencrypt_held(conn, held_id)
        return {"reencrypted": reencrypted, "held_reencrypted": held_reencrypted}

    def _preview(self) -> dict[str, Any]:
        with self._engine.connect() as conn:
            introduction_ids, held_ids = self._batch(conn)
        return {
            "dry_run": True,
            "introductions": introduction_ids,
            "held_contacts": held_ids,
        }

    async def preview(self) -> dict[str, Any]:
        """What the next cycle would re-encrypt if it ran now, writing nothing."""

        return await asyncio.to_thread(self._preview)

    def _keys(self) -> list[dict[str, int]]:
        with self._engine.connect() as conn:
            holdings = key_holdings(conn, self._custody.keyset)
        return [
            {
                "key_id": key_id,
                "introduction_contacts": held.introduction_contacts,
                "held_contacts": held.held_contacts,
            }
            for key_id, held in holdings.items()
        ]

    async def status(self) -> dict[str, Any]:
        """The worker's bounded status: its gate, the primary key, and what each key holds.

        A key absent from ``keys`` holds no stored contact.
        """

        return {
            **self._gate_status(),
            "primary_key_id": self._custody.keyset.primary_key_id,
            "keys": await asyncio.to_thread(self._keys),
        }


__all__ = ["REKEY_BATCH_LIMIT", "IntroductionRekey"]
