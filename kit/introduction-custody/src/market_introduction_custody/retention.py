"""Retention: one running window over every introduction, its disclosure, and the sweep.

The window is an aggregate policy read from the host's running configuration,
never recorded per introduction, so a shortened window applies to
introductions already revealed, and configuring a finite window is the
operator's consent to delete past it. An introduction becomes eligible once
the time since its reveal, read from the process time source, reaches the
window. See openspec/specs/introduction-custody/spec.md, "Retention is one
running policy".
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import injected_time
from sqlalchemy import Connection, Engine, func, select

from .schema import introductions
from .store import format_timestamp, parse_timestamp, redact
from .workers import LifecycleWorker

#: The window's literal for "never delete". A sentinel rather than a null,
#: since TOML, which hosts are configured in, has no null.
INDEFINITE_RETENTION = "indefinite"

#: The disclosure states the window as current policy, which the operator may
#: change or act ahead of at any time, rather than a commitment.
DISCLOSURE_BASIS = "current_policy"
#: The disclosure governs the custody record only: not copies either party's
#: tooling or delivery sinks already hold.
DISCLOSURE_SCOPE = "introduction_record"

#: How many introductions one sweep cycle redacts at most. A backlog larger
#: than this drains over successive cycles; the bound keeps one cycle, and the
#: preview describing it, a bounded amount of work.
SWEEP_BATCH_LIMIT = 1000


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """The effective window, in seconds; ``None`` is indefinite and deletes nothing."""

    window_seconds: int | None

    def __post_init__(self) -> None:
        window = self.window_seconds
        if window is not None and (isinstance(window, bool) or not isinstance(window, int) or window <= 0):
            raise ValueError("a finite retention window must be a positive number of seconds")

    @classmethod
    def from_window(cls, window: int | str) -> RetentionPolicy:
        """The policy for a configured window: seconds, or ``"indefinite"``."""

        if window == INDEFINITE_RETENTION:
            return cls(window_seconds=None)
        if isinstance(window, str):
            raise ValueError(
                f"a retention window is a positive number of seconds or {INDEFINITE_RETENTION!r}"
            )
        return cls(window_seconds=window)

    def cutoff(self, now: datetime) -> datetime | None:
        """The latest reveal time already past the window, or ``None`` if indefinite."""

        if self.window_seconds is None:
            return None
        return now - timedelta(seconds=self.window_seconds)


def retention_disclosure(policy: RetentionPolicy) -> dict[str, Any]:
    """The one machine-readable disclosure of the effective window.

    A host serves the same value before a party commits a contact and in the
    projection carrying a reveal, from one running configuration, so the two
    cannot disagree. Enumerated ``basis`` and ``scope`` carry what the window
    means without prose that could drift between hosts.
    """

    return {
        "window_seconds": policy.window_seconds,
        "basis": DISCLOSURE_BASIS,
        "scope": DISCLOSURE_SCOPE,
    }


def select_eligible(conn: Connection, cutoff: datetime, limit: int) -> list[str]:
    """The oldest unredacted introductions revealed at or before ``cutoff``.

    Oldest first, so a bounded sweep drains a backlog in reveal order, and a
    preview's introductions stay in the next cycle's batch while they are
    unredacted, whatever became eligible since.
    """

    return list(
        conn.execute(
            select(introductions.c.introduction_id)
            .where(
                introductions.c.redacted_at.is_(None),
                introductions.c.revealed_at <= format_timestamp(cutoff),
            )
            .order_by(introductions.c.revealed_at, introductions.c.introduction_id)
            .limit(limit)
        ).scalars()
    )


def oldest_overdue_seconds(conn: Connection, policy: RetentionPolicy, now: datetime) -> int | None:
    """How long past the window the oldest unredacted introduction is, or ``None``.

    ``None`` when the window is indefinite or no unredacted introduction has
    reached it; zero for one that reached it this second.
    """

    if policy.window_seconds is None:
        return None
    oldest = conn.execute(
        select(func.min(introductions.c.revealed_at)).where(introductions.c.redacted_at.is_(None))
    ).scalar_one()
    if oldest is None:
        return None
    overdue = now - parse_timestamp(oldest) - timedelta(seconds=policy.window_seconds)
    return int(overdue.total_seconds()) if overdue >= timedelta(0) else None


class IntroductionRetentionSweep(LifecycleWorker):
    """The sweep: each cycle redacts eligible introductions, oldest first, in one batch.

    Every redaction goes through the one deletion operation. A cycle that fails
    part-way commits nothing of its batch, and the next converges.
    """

    def __init__(self, engine: Engine, policy: RetentionPolicy, *, batch_limit: int = SWEEP_BATCH_LIMIT) -> None:
        if batch_limit <= 0:
            raise ValueError("a retention sweep requires a positive batch limit")
        super().__init__()
        self._engine = engine
        self._policy = policy
        self._batch_limit = batch_limit

    @property
    def policy(self) -> RetentionPolicy:
        return self._policy

    def disclosure(self) -> dict[str, Any]:
        return retention_disclosure(self._policy)

    def _eligible(self, conn: Connection) -> list[str]:
        cutoff = self._policy.cutoff(injected_time.now_datetime())
        if cutoff is None:
            return []
        return select_eligible(conn, cutoff, self._batch_limit)

    def _cycle(self) -> dict[str, Any]:
        with self._engine.begin() as conn:
            redacted = sum(1 for introduction_id in self._eligible(conn) if redact(conn, introduction_id))
        return {"redacted": redacted}

    def _preview(self) -> dict[str, Any]:
        with self._engine.connect() as conn:
            eligible = self._eligible(conn)
        return {"dry_run": True, "eligible": eligible, "eligible_count": len(eligible)}

    async def preview(self) -> dict[str, Any]:
        """The introductions the next cycle would redact if it ran now, redacting nothing.

        A snapshot: eligibility only grows with time, so the next cycle redacts
        every introduction reported here that is still unredacted, and may also
        redact introductions that became eligible since.
        """

        return await asyncio.to_thread(self._preview)

    def _overdue(self) -> int | None:
        with self._engine.connect() as conn:
            return oldest_overdue_seconds(conn, self._policy, injected_time.now_datetime())

    async def status(self) -> dict[str, Any]:
        """The sweep's bounded status: its gate, window, overdue age and last cycle."""

        return {
            **self._gate_status(),
            "window_seconds": self._policy.window_seconds,
            "oldest_overdue_seconds": await asyncio.to_thread(self._overdue),
        }

    async def drain(self) -> dict[str, Any]:
        """Run cycles until no eligible introduction remains: a host's startup sweep.

        A host runs it after its keyset checks and before it serves
        introductions, so a host that was down past the window deletes what fell
        due meanwhile before any of it can be read. Reports how far past the
        window the oldest introduction was before the drain, which the host logs,
        and how many introductions the drain redacted.
        """

        overdue = await asyncio.to_thread(self._overdue)
        redacted = 0
        while True:
            report = await self.run_cycle()
            redacted += report["redacted"]
            if report["redacted"] < self._batch_limit:
                break
        return {"redacted": redacted, "oldest_overdue_seconds": overdue}


__all__ = [
    "DISCLOSURE_BASIS",
    "DISCLOSURE_SCOPE",
    "INDEFINITE_RETENTION",
    "SWEEP_BATCH_LIMIT",
    "IntroductionRetentionSweep",
    "RetentionPolicy",
    "oldest_overdue_seconds",
    "retention_disclosure",
    "select_eligible",
]
