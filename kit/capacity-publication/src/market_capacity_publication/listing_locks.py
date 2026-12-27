"""The two locks a storefront holds for each listing.

The **send turn** orders one listing's requests to registries: whichever path
asks -- a cycle, convergence, the sweep, a capacity event, or a seller's
create, resume, reopen or close -- sends and records after the one before it.
The **state lock** makes a local check of a listing and the write that rests on
it one step.

A turn takes the state lock to read the listing it builds from and releases it
before its first request. Nothing holding a state lock waits for a turn, which
:meth:`ListingLocks.send_turn` refuses, so the two cannot deadlock and a slow
registry delays no local write.

Both are held in the process, so they rest on a storefront being one process
and the one writer of its database. A storefront's composition root builds one
instance and passes it to every publication runtime it constructs. See
openspec/specs/storefront-publication/spec.md, "Registries converge on each
listing's local status".
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager


class _PerKey:
    """One ``asyncio.Lock`` per key, kept only while something holds or waits."""

    def __init__(self) -> None:
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    def __len__(self) -> int:
        return len(self._locks)

    @asynccontextmanager
    async def hold(self, key: str) -> AsyncIterator[None]:
        lock, users = self._locks.get(key) or (asyncio.Lock(), 0)
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                yield
        finally:
            lock, users = self._locks[key]
            if users == 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, users - 1)


class ListingLocks:
    """A storefront's send turns and state locks, one of each per listing."""

    def __init__(self) -> None:
        self._turns = _PerKey()
        self._states = _PerKey()
        # The tasks holding a state lock, which may not wait for a send turn.
        self._in_state: set[asyncio.Task] = set()

    @property
    def held(self) -> int:
        """How many turns and state locks something holds or waits for."""
        return len(self._turns) + len(self._states)

    @asynccontextmanager
    async def send_turn(self, listing_id: str) -> AsyncIterator[None]:
        """Hold ``listing_id``'s send turn.

        Refused with ``RuntimeError`` to a task holding a state lock: a turn
        takes the state lock, so the reverse order could deadlock.
        """
        if asyncio.current_task() in self._in_state:
            raise RuntimeError("a send turn is never waited for under a state lock")
        async with self._turns.hold(listing_id):
            yield

    @asynccontextmanager
    async def state(self, listing_id: str) -> AsyncIterator[None]:
        """Hold ``listing_id``'s state lock, for local reads and writes only:
        never across a request to another service. One at a time per task."""
        task = asyncio.current_task()
        assert task is not None
        if task in self._in_state:
            raise RuntimeError("a task holds one state lock at a time")
        async with self._states.hold(listing_id):
            self._in_state.add(task)
            try:
                yield
            finally:
                self._in_state.discard(task)


__all__ = ["ListingLocks"]
