"""The registry's composition of introduction custody.

The registry holds the contacts of its RFQ introductions, and each respondent's
contact before it is selected, in introduction custody, on the registry's own
database. This module composes custody for the registry: it loads and checks the
keyset, builds the three workers, runs each on its own timer, exposes their
controls, deletes one introduction for an operator, and redacts a restored
database. It reads no application setting itself -- the composition root passes
each value -- so the migration command runs restore redaction without the
application's settings.

With RFQs on, the keyset is required: a missing or unusable one refuses startup
naming its setting, and one lacking a key some stored contact names refuses it
naming the key ids, so the registry never serves RFQs over contacts it cannot
read. The three workers run then: ``introduction_retention`` (custody's sweep),
``introduction_rekey`` (custody's re-encryption) and ``rfq_deadline``.

With RFQs off the registry winds down rather than refusing anything: it reads no
keyset, starts over whatever custody still holds, and keeps running the
retention sweep and the deadline worker, which need no key, so no contact
outlives the window its parties were shown. Re-encryption, which needs the
keyset, is not composed.

Each worker's timer waits its interval in real seconds, then runs the worker's
``timer_cycle``, which holds at the worker's gate while it is paused; the cycle
itself reads the process time source, so a test moving the registry's injected
time and stepping a worker through its controls sees what the timer would do
then.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import injected_time
from market_introduction_custody import (
    IntroductionCustody,
    IntroductionNotRevealedError,
    IntroductionRekey,
    IntroductionRetentionSweep,
    KeysetConfigurationError,
    RetentionPolicy,
    check_stored_keys,
    end,
    format_timestamp,
    load_keyset,
    preview_restored,
    redact,
    redact_restored,
)
from sqlalchemy import Connection, Engine, create_engine, func, select, update

from core_registry.db.models import RfqResponse
from core_registry.rfq_deadline import RFQ_DEADLINE_LOOP, RfqDeadline

__all__ = [
    "INTRODUCTION_REKEY_INTERVAL_SECONDS",
    "INTRODUCTION_REKEY_LOOP",
    "INTRODUCTION_RETENTION_INTERVAL_SECONDS",
    "INTRODUCTION_RETENTION_LOOP",
    "LoopNotFound",
    "RegistryCustody",
    "open_registry_custody",
    "redact_restored_introductions",
]

logger = logging.getLogger(__name__)

#: The loop names the registry runs custody's workers under, and their controls' paths.
INTRODUCTION_RETENTION_LOOP = "introduction_retention"
INTRODUCTION_REKEY_LOOP = "introduction_rekey"

#: How often the retention sweep and re-encryption run, in seconds. A sweep
#: cycle redacts every introduction past the window, so an hour bounds how long
#: past it one is kept while the registry runs.
INTRODUCTION_RETENTION_INTERVAL_SECONDS = 3600
INTRODUCTION_REKEY_INTERVAL_SECONDS = 3600

_responses = RfqResponse.__table__


class Worker(Protocol):
    """What the registry runs and controls of each worker: custody's two, and its own."""

    def pause(self) -> None: ...

    def resume(self) -> None: ...

    async def timer_cycle(self) -> Mapping[str, Any]: ...

    async def run_cycle(self) -> Mapping[str, Any]: ...

    async def preview(self) -> Mapping[str, Any]: ...

    async def status(self) -> Mapping[str, Any]: ...


class LoopNotFound(LookupError):
    """No loop of that name runs on this registry."""

    def __init__(self, name: str, running: tuple[str, ...]) -> None:
        super().__init__(f"no loop {name!r} runs on this registry; it runs {', '.join(running)}")
        self.name = name
        self.running = running


@dataclass(frozen=True)
class Loop:
    """One worker the registry runs on its own timer."""

    name: str
    worker: Worker
    interval_seconds: float


def _read_keyset_file(path: str | None, *, setting: str) -> str | None:
    """The text of the keyset file ``setting`` names, or ``None`` when it names none.

    A file that cannot be read refuses as custody refuses an unusable keyset,
    naming the setting and never the file's contents.
    """

    if not path:
        return None
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise KeysetConfigurationError(
            f"the introduction custody keyset {setting} names a file that cannot be read: {exc.strerror}"
        ) from None


class RegistryCustody:
    """Custody as the registry composes it: its engine, its keyed operations
    when RFQs are on, and the loops it runs."""

    def __init__(self, engine: Engine, custody: IntroductionCustody | None, loops: tuple[Loop, ...]) -> None:
        self._engine = engine
        self._custody = custody
        self._loops = {loop.name: loop for loop in loops}

    @property
    def engine(self) -> Engine:
        return self._engine

    @property
    def custody(self) -> IntroductionCustody | None:
        """Custody's keyed operations, or ``None`` on a registry with RFQs off,
        which holds no keyset."""

        return self._custody

    @property
    def loop_names(self) -> tuple[str, ...]:
        return tuple(self._loops)

    def worker(self, name: str) -> Worker:
        try:
            return self._loops[name].worker
        except KeyError:
            raise LoopNotFound(name, self.loop_names) from None

    async def pause(self, name: str) -> dict[str, Any]:
        """Hold the loop's timer at its next cycle boundary; a cycle running finishes."""

        self.worker(name).pause()
        return {"loop": name, "paused": True}

    async def resume(self, name: str) -> dict[str, Any]:
        self.worker(name).resume()
        return {"loop": name, "paused": False}

    async def run_cycle(self, name: str) -> dict[str, Any]:
        """One cycle of the loop now, whether or not it is paused."""

        return {"loop": name, **(await self.worker(name).run_cycle())}

    async def preview(self, name: str) -> dict[str, Any]:
        """What the loop's next cycle would do now, doing none of it."""

        return {"loop": name, **(await self.worker(name).preview())}

    async def statuses(self) -> dict[str, Any]:
        """Each loop's status, read when asked."""

        return {name: dict(await loop.worker.status()) for name, loop in self._loops.items()}

    async def before_rfqs(self) -> None:
        """What runs before any RFQ route is served: the retention sweep until
        nothing is eligible, then the deadline worker until no response past its
        deadline is pending, so nothing that fell due while the registry was down
        can be read."""

        sweep = self._loops[INTRODUCTION_RETENTION_LOOP].worker
        assert isinstance(sweep, IntroductionRetentionSweep)
        drained = await sweep.drain()
        logger.info(
            "[STARTUP] Introduction retention drained: redacted %d introduction(s); oldest_overdue_seconds=%s",
            drained["redacted"],
            drained["oldest_overdue_seconds"],
        )
        deadline = self._loops[RFQ_DEADLINE_LOOP].worker
        assert isinstance(deadline, RfqDeadline)
        settled = await deadline.drain()
        logger.info("[STARTUP] RFQ deadline worker expired %d pending response(s)", settled["expired"])

    async def _timer(self, loop: Loop) -> None:
        while True:
            await asyncio.sleep(loop.interval_seconds)
            try:
                await loop.worker.timer_cycle()
            except Exception:
                # A failed cycle commits nothing of its batch; the next converges.
                logger.exception("[LIFECYCLE] %s cycle failed", loop.name)

    @contextlib.asynccontextmanager
    async def running(self) -> AsyncIterator[RegistryCustody]:
        """Run each loop on its own timer, a cycle every interval from when it
        starts, until the registry stops; then dispose of the engine."""

        tasks = [
            asyncio.create_task(self._timer(loop), name=f"registry-{loop.name}")
            for loop in self._loops.values()
        ]
        try:
            yield self
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self._engine.dispose()

    async def delete_introduction(self, introduction_id: str) -> dict[str, Any]:
        """An operator's deletion of one introduction's contacts, through custody's
        one deletion operation. A repeat converges, answering when the contacts
        were deleted; an introduction never revealed answers that nothing was."""

        def operation() -> dict[str, Any]:
            with self._engine.begin() as conn:
                redacted = redact(conn, introduction_id)
                # Custody's end converges on the introduction just redacted and
                # reads its tombstone without decrypting anything, so a registry
                # with RFQs off, holding no keyset, serves the deletion.
                try:
                    tombstone = end(conn, introduction_id)
                except IntroductionNotRevealedError:
                    redacted_at = None
                else:
                    redacted_at = format_timestamp(tombstone.redacted_at)
            return {"introduction_id": introduction_id, "redacted": redacted, "redacted_at": redacted_at}

        return await asyncio.to_thread(operation)


def open_registry_custody(
    database_url: str,
    *,
    rfqs_enabled: bool,
    keyset_file: str | None,
    keyset_setting: str,
    retention_seconds: int,
    deadline_interval_seconds: int,
    rfq_retention_seconds: int,
) -> RegistryCustody:
    """Custody on the registry's database, refusing what the registry must not start over.

    With RFQs on, the keyset file is read, the keyset loaded and every stored
    contact's key checked against it, each refusal a custody error naming
    ``keyset_setting`` or the missing key ids and never the keyset. With RFQs
    off no keyset is read and re-encryption is not composed. The engine is
    custody's own, on the registry's database, so the workers' transactions
    never share a connection with a request's.
    """

    engine = create_engine(database_url)
    try:
        custody: IntroductionCustody | None = None
        loops: list[Loop] = [
            Loop(
                INTRODUCTION_RETENTION_LOOP,
                IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=retention_seconds)),
                INTRODUCTION_RETENTION_INTERVAL_SECONDS,
            )
        ]
        if rfqs_enabled:
            keyset = load_keyset(_read_keyset_file(keyset_file, setting=keyset_setting), setting=keyset_setting)
            with engine.connect() as conn:
                check_stored_keys(conn, keyset)
            custody = IntroductionCustody(keyset)
            loops.append(
                Loop(INTRODUCTION_REKEY_LOOP, IntroductionRekey(engine, custody), INTRODUCTION_REKEY_INTERVAL_SECONDS)
            )
        loops.append(
            Loop(RFQ_DEADLINE_LOOP, RfqDeadline(engine, retention_seconds=rfq_retention_seconds), deadline_interval_seconds)
        )
    except BaseException:
        engine.dispose()
        raise
    return RegistryCustody(engine, custody, tuple(loops))


def _pending(conn: Connection) -> int:
    return int(
        conn.execute(select(func.count()).select_from(_responses).where(_responses.c.state == "pending")).scalar_one()
    )


def redact_restored_introductions(database_url: str, *, preview: bool = False) -> dict[str, int]:
    """Redact every contact a restored registry database holds, before it starts.

    A restore undoes every redaction and discard made after the backup, and the
    evidence of an end, an operator's deletion or a takedown was in the database
    that was lost, so no contact the restored database holds can be shown still
    eligible: every introduction still holding contacts is redacted and every
    held contact discarded, through custody's one deletion operation, and every
    pending response is closed as a takedown closes it, its contact being gone,
    in one transaction. ``preview`` counts them and changes nothing. Needs no
    keyset: nothing is decrypted.
    """

    engine = create_engine(database_url)
    try:
        if preview:
            with engine.connect() as conn:
                counts = preview_restored(conn)
                closed = _pending(conn)
        else:
            with engine.begin() as conn:
                counts = redact_restored(conn)
                closed = conn.execute(
                    update(_responses)
                    .where(_responses.c.state == "pending")
                    .values(state="closed", settled_at=injected_time.now_datetime().replace(tzinfo=None))
                ).rowcount
    finally:
        engine.dispose()
    return {
        "introductions": counts.introductions,
        "held_contacts": counts.held_contacts,
        "responses_closed": int(closed),
    }
