"""The RFQ deadline worker: discards the contacts of responses whose RFQ's deadline
passed, and purges ended RFQs once their retention has passed.

A response's contact is held in introduction custody while the response is
pending. A response whose RFQ's deadline has passed cannot be selected, so each
cycle discards the held contact of every pending response whose RFQ's
``respond_by`` has passed by the process time source, and marks the response
``expired``, in one transaction per batch: a contact is gone at the next cycle
after the deadline, whether or not anyone reads the RFQ again. A response reads
``expired`` from the moment the deadline passes, however long before the cycle
marks it.

Each cycle also purges, a batch at a time, each RFQ that ended -- closed, taken
down, or expired at its deadline -- once ``REGISTRY_RFQ_RETENTION_SECONDS`` have
passed since it ended, with its responses, its records and its search values,
provided every introduction it authorizes is redacted or deleted and no response
to it is still pending, and not before: the parties keep their terminal history
that long, no introduction custody still holds is left without the RFQ it came
from, and no held contact is left without its response. While custody's
retention sweep is paused, an RFQ whose introduction is still live therefore
stays, and is purged once the sweep has redacted it. An RFQ retained after the one it named as its
replacement is purged names no replacement from then on, so no reference is left
dangling.

The worker keeps the controls custody's own workers keep, so the registry runs
and controls all three alike: a gate (``pause``, ``resume``, ``is_at_gate``) that
holds the timer at a cycle boundary and never cancels a cycle; ``run_cycle``
under the worker's lock, which both the timer's ``timer_cycle`` and an operator's
step run, so the two never run together; ``preview``, which writes nothing; and
a bounded ``status``. A cycle's database work runs on a worker thread, off the
event loop, on a connection of its own from the worker's engine.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

import injected_time
from market_introduction_custody import discard, format_timestamp, is_unredacted
from sqlalchemy import Connection, Engine, and_, delete, exists, func, or_, select, update

from core_registry.db.models import Rfq, RfqConsentRecord, RfqResponse, RfqSearchValue, RfqWriteRecord

#: The loop name the registry runs the worker under, and its controls' path.
RFQ_DEADLINE_LOOP = "rfq_deadline"

#: How many responses one cycle settles at most, in one transaction.
DEADLINE_BATCH_LIMIT = 500

_responses = RfqResponse.__table__
_rfqs = Rfq.__table__
_consents = RfqConsentRecord.__table__
_records = RfqWriteRecord.__table__
_search_values = RfqSearchValue.__table__


def settle_responses(conn: Connection, response_ids: Sequence[str], *, state: str, now: datetime) -> int:
    """Settle each of ``response_ids`` still pending as ``state``, discarding its
    held contact, in the caller's transaction, which has locked their RFQs:
    every write settling pending responses settles them through this one step.
    Answers how many it settled."""

    for response_id in response_ids:
        discard(conn, response_id)
    if not response_ids:
        return 0
    return conn.execute(
        update(_responses)
        .where(_responses.c.response_id.in_(response_ids), _responses.c.state == "pending")
        .values(state=state, settled_at=now)
    ).rowcount


def _now() -> datetime:
    """The process time source's instant as the RFQ tables store times: naive UTC."""

    return injected_time.now_datetime().replace(tzinfo=None)


def _past_deadline(now: datetime):
    """Pending responses whose RFQ's deadline has passed at ``now``."""

    return (
        _responses.c.state == "pending",
        _responses.c.rfq_id == _rfqs.c.rfq_id,
        _rfqs.c.respond_by <= now,
    )


def _purgeable(now: datetime, retention_seconds: int):
    """RFQs the retention has passed since they ended, at ``now``, whose every
    introduction is redacted or deleted and none of whose responses is pending."""

    cutoff = now - timedelta(seconds=retention_seconds)
    # An RFQ expired at its deadline records no end; it ended at ``respond_by``.
    ended = func.coalesce(_rfqs.c.ended_at, _rfqs.c.respond_by)
    live_introduction = exists(
        select(_responses.c.response_id).where(
            _responses.c.rfq_id == _rfqs.c.rfq_id, is_unredacted(_responses.c.introduction_id)
        )
    )
    # A response the deadline settles in a later batch still holds its contact.
    pending = exists(
        select(_responses.c.response_id).where(_responses.c.rfq_id == _rfqs.c.rfq_id, _responses.c.state == "pending")
    )
    return and_(
        or_(_rfqs.c.closed_at.is_not(None), _rfqs.c.taken_down_at.is_not(None), _rfqs.c.respond_by <= now),
        ended <= cutoff,
        ~live_introduction,
        ~pending,
    )


def _purge(conn: Connection, rfq_ids: Sequence[str]) -> int:
    """Delete the RFQs, their responses, their records and their search values,
    and the replacement any retained RFQ names among them. Each child is deleted
    here rather than by a declared cascade, which the registry's SQLite
    connections, enforcing no foreign key, would not apply."""

    if not rfq_ids:
        return 0
    conn.execute(update(_rfqs).where(_rfqs.c.replacement_rfq_id.in_(rfq_ids)).values(replacement_rfq_id=None))
    responses = select(_responses.c.response_id).where(_responses.c.rfq_id.in_(rfq_ids))
    conn.execute(delete(_consents).where(_consents.c.response_id.in_(responses)))
    conn.execute(delete(_responses).where(_responses.c.rfq_id.in_(rfq_ids)))
    conn.execute(delete(_records).where(_records.c.rfq_id.in_(rfq_ids)))
    conn.execute(delete(_search_values).where(_search_values.c.rfq_id.in_(rfq_ids)))
    return conn.execute(delete(_rfqs).where(_rfqs.c.rfq_id.in_(rfq_ids))).rowcount


class RfqDeadline:
    """The worker; each cycle settles one batch of responses past their deadline
    and purges one batch of RFQs past their retention."""

    def __init__(self, engine: Engine, *, retention_seconds: int) -> None:
        self._engine = engine
        self._retention_seconds = retention_seconds
        self._resume = asyncio.Event()
        self._resume.set()
        # Timer cycles past the gate and not yet finished: a pause stops new
        # ones at the gate, and one already running finishes first.
        self._timer_cycles_in_flight = 0
        self._lock = asyncio.Lock()
        self._last_cycle: dict[str, Any] | None = None

    # -- the gate ------------------------------------------------------------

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
        """Paused with no timer cycle running, so none can run until resumed;
        an operator's step is the operator's own and does not count."""

        return self.is_paused and self._timer_cycles_in_flight == 0

    @property
    def last_cycle(self) -> Mapping[str, Any] | None:
        return self._last_cycle

    # -- cycles --------------------------------------------------------------

    async def timer_cycle(self) -> Mapping[str, Any]:
        """The timer's cycle: holds at the gate while paused, then runs one cycle.

        The gate is read again after each wake, since a resume and a pause in
        quick succession wake the waiter with the worker paused again; nothing
        awaits between the last read and the count.
        """

        while not self._resume.is_set():
            await self._resume.wait()
        self._timer_cycles_in_flight += 1
        try:
            return await self.run_cycle()
        finally:
            self._timer_cycles_in_flight -= 1

    async def run_cycle(self) -> Mapping[str, Any]:
        """One cycle under the worker's lock: the timer's cycle and an operator's step."""

        async with self._lock:
            report = await asyncio.to_thread(self._cycle)
            self._last_cycle = {**report, "finished_at": format_timestamp(injected_time.now_datetime())}
            return report

    async def drain(self) -> Mapping[str, Any]:
        """Run cycles until a cycle settles less than a full batch: the registry's
        startup step before it serves any RFQ route."""

        expired = 0
        while True:
            report = await self.run_cycle()
            expired += report["expired"]
            if report["expired"] < DEADLINE_BATCH_LIMIT:
                return {"expired": expired}

    def _due(self, conn: Connection, now: datetime) -> list[str]:
        return list(
            conn.execute(
                select(_responses.c.response_id)
                .where(*_past_deadline(now))
                .order_by(_responses.c.created_at, _responses.c.response_id)
                .limit(DEADLINE_BATCH_LIMIT)
            ).scalars()
        )

    def _cycle(self) -> dict[str, Any]:
        now = _now()
        with self._engine.begin() as conn:
            # Lock each RFQ past its deadline that holds a pending response, as
            # every RFQ write locks its RFQ before reading its deadline: a move of
            # the deadline committed first is read here, and one waiting reads the
            # RFQ expired. Responses are read only once their RFQs are locked.
            conn.execute(
                update(_rfqs)
                .where(
                    _rfqs.c.respond_by <= now,
                    _rfqs.c.rfq_id.in_(select(_responses.c.rfq_id).where(_responses.c.state == "pending")),
                )
                .values(version=_rfqs.c.version)
            )
            expired = settle_responses(conn, self._due(conn, now), state="expired", now=now)
            # Needs no lock: an ended RFQ never opens again, and an introduction
            # is never made from it nor unredacted, so what makes an RFQ
            # purgeable stays true until it is purged.
            purged = _purge(conn, self._purgeable(conn, now))
        return {"expired": expired, "purged": purged}

    def _purgeable(self, conn: Connection, now: datetime) -> list[str]:
        return list(
            conn.execute(
                select(_rfqs.c.rfq_id)
                .where(_purgeable(now, self._retention_seconds))
                .order_by(_rfqs.c.created_at, _rfqs.c.rfq_id)
                .limit(DEADLINE_BATCH_LIMIT)
            ).scalars()
        )

    def _preview(self) -> dict[str, Any]:
        now = _now()
        with self._engine.connect() as conn:
            due = self._due(conn, now)
            purgeable = self._purgeable(conn, now)
        return {
            "dry_run": True,
            "eligible": due,
            "eligible_count": len(due),
            "purgeable": purgeable,
            "purgeable_count": len(purgeable),
        }

    async def preview(self) -> dict[str, Any]:
        """The responses the next cycle would settle and the RFQs it would purge
        if it ran now, changing nothing."""

        return await asyncio.to_thread(self._preview)

    def _pending_past_deadline(self) -> int:
        with self._engine.connect() as conn:
            return int(
                conn.execute(
                    select(func.count()).select_from(_responses.join(_rfqs)).where(*_past_deadline(_now()))
                ).scalar_one()
            )

    async def status(self) -> dict[str, Any]:
        """The worker's bounded status: its gate, last cycle, and how many pending
        responses are past their RFQ's deadline and not yet settled."""

        return {
            "paused": self.is_paused,
            "at_gate": self.is_at_gate,
            "last_cycle": self._last_cycle,
            "pending_past_deadline": await asyncio.to_thread(self._pending_past_deadline),
        }


__all__ = ["DEADLINE_BATCH_LIMIT", "RFQ_DEADLINE_LOOP", "RfqDeadline", "settle_responses"]
