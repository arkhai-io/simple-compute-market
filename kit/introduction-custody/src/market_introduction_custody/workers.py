"""The gate, lock and cycle custody's two workers share.

The base is custody's own and is not part of its published interface: a host
uses the workers, never this base.

A custody worker is framework-free: a host runs its timer and binds its
controls behind its own administrator authentication. The timer runs
:meth:`LifecycleWorker.timer_cycle`, which holds at the gate while the worker is
paused; an operator's step runs :meth:`LifecycleWorker.run_cycle`, which runs
whether or not the worker is paused, so an operator can pause a worker, preview
it and step it. Both run the one cycle under the worker's lock, so a timer
cycle and a step never run together. A pause holds the worker at a cycle
boundary and never cancels a cycle: one that passed the gate before the pause
finishes first, and :attr:`LifecycleWorker.is_at_gate` turns true only once it
has.

A cycle's database work runs on a worker thread, off the host's event loop,
each transaction on a connection of its own from the host's engine.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

import injected_time

from .store import format_timestamp


class LifecycleWorker(ABC):
    """A worker whose one cycle a timer and an operator both run."""

    def __init__(self) -> None:
        self._resume = asyncio.Event()
        self._resume.set()
        # Timer cycles past the gate and not yet finished. A pause stops new
        # ones at the gate; one already running finishes first.
        self._timer_cycles_in_flight = 0
        self._lock = asyncio.Lock()
        self._last_cycle: dict[str, Any] | None = None

    def pause(self) -> None:
        """Hold the timer at its next cycle boundary."""

        self._resume.clear()

    def resume(self) -> None:
        """Release the timer."""

        self._resume.set()

    @property
    def is_paused(self) -> bool:
        return not self._resume.is_set()

    @property
    def is_at_gate(self) -> bool:
        """Paused with no timer cycle running, so none can run until resumed.

        An operator's step is the operator's own and does not count.
        """

        return self.is_paused and self._timer_cycles_in_flight == 0

    @property
    def last_cycle(self) -> Mapping[str, Any] | None:
        """The last cycle's report and when it finished, or ``None`` before the first."""

        return self._last_cycle

    async def timer_cycle(self) -> Mapping[str, Any]:
        """The timer's cycle: holds at the gate while paused, then runs one cycle.

        The gate is read again after each wake, since a resume and a pause in
        quick succession wake the waiter with the worker paused again. Nothing
        awaits between the last read and the count, so no pause can read the
        gate in between.
        """

        while not self._resume.is_set():
            await self._resume.wait()
        self._timer_cycles_in_flight += 1
        try:
            return await self.run_cycle()
        finally:
            self._timer_cycles_in_flight -= 1

    async def run_cycle(self) -> Mapping[str, Any]:
        """Run one cycle under the worker's lock: the timer's cycle and an operator's step."""

        async with self._lock:
            report = await asyncio.to_thread(self._cycle)
            self._last_cycle = {
                **report,
                "finished_at": format_timestamp(injected_time.now_datetime()),
            }
            return report

    def _gate_status(self) -> dict[str, Any]:
        return {
            "paused": self.is_paused,
            "at_gate": self.is_at_gate,
            "last_cycle": self._last_cycle,
        }

    @abstractmethod
    def _cycle(self) -> dict[str, Any]:
        """One cycle's work, run on a worker thread under the lock."""


__all__: list[str] = []
