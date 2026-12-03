"""Capacity-reservation expiry watchdog.

CapacityReservationWatchdog is a thin asyncio timer that calls
CapacityLedgerService.expire_due_holds() on a configurable interval. All logic
lives in CapacityLedgerService; the watchdog only owns the scheduling, its
pause and its one-cycle step. Every reserve/commit/release call already lazily
sweeps expired holds, so this exists only to reclaim a hold left uncommitted
at an otherwise-idle site (see CapacityLedgerService.expire_due_holds's
docstring).

Started as a background task the app runtime registers. Operators and tests
hold and step it through:

    POST /api/v1/system/capacity-reservation-watchdog/{pause,resume,run-cycle}
"""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


class CapacityReservationWatchdog:
    """Periodic timer that delegates to CapacityLedgerService.expire_due_holds().

    While paused its timer holds at a gate before each cycle; ``run_cycle``
    runs the same production cycle whether or not it is paused, so a caller
    holding the watchdog decides when a hold expires.
    """

    def __init__(self, capacity_ledger_service, settings) -> None:
        self._svc = capacity_ledger_service
        self._settings = settings
        self._resume = asyncio.Event()
        self._resume.set()
        self._pause_requested = asyncio.Event()
        # Timer cycles past the gate and not yet finished. A pause stops new
        # ones at the gate; one already running finishes first.
        self._timer_cycles_in_flight = 0

    def pause(self) -> None:
        self._resume.clear()
        self._pause_requested.set()
        logger.info("[CAPACITY_RESERVATION_WATCHDOG] Paused: timer cycles hold at the gate")

    def resume(self) -> None:
        self._pause_requested.clear()
        self._resume.set()
        logger.info("[CAPACITY_RESERVATION_WATCHDOG] Resumed")

    @property
    def is_paused(self) -> bool:
        return not self._resume.is_set()

    @property
    def is_at_gate(self) -> bool:
        """Paused with no timer cycle running, so none can run until resumed."""
        return self.is_paused and self._timer_cycles_in_flight == 0

    async def run_cycle(self) -> None:
        """One production cycle, paused or not: expire every hold past its time."""
        self._svc.expire_due_holds()

    async def run(self) -> None:
        """Run the watchdog loop until cancelled.

        The interval is waited out through an event a pause sets, so a pause
        is observed at once rather than after the interval. The gate is read
        again after each wake, so a resume and a pause in quick succession
        hold the cycle back; nothing awaits between the last read and the
        count.
        """
        interval = getattr(
            self._settings, "capacity_reservation_watchdog_poll_interval_seconds", 60
        )
        logger.info("[CAPACITY_RESERVATION_WATCHDOG] Started (interval=%ds)", interval)
        while True:
            try:
                try:
                    await asyncio.wait_for(self._pause_requested.wait(), timeout=interval)
                except TimeoutError:
                    pass
                while not self._resume.is_set():
                    await self._resume.wait()
                self._timer_cycles_in_flight += 1
                try:
                    await self.run_cycle()
                finally:
                    self._timer_cycles_in_flight -= 1
            except asyncio.CancelledError:
                logger.info("[CAPACITY_RESERVATION_WATCHDOG] Cancelled, shutting down")
                break
            except Exception as exc:
                logger.exception(
                    "[CAPACITY_RESERVATION_WATCHDOG] Unhandled error in cycle: %s", exc
                )
