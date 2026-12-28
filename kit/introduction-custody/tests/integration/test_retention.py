"""Retention: the running window, its disclosure, and the sweep worker driven through its controls.

Requirements "Retention is one running policy", "The sweep is an
operator-controlled worker" and "A host sweeps before serving after downtime and
reports overdue contacts"; the disclosure value is ``tests/unit/test_policy.py``'s.
Time is the injected process source; the worker is
driven only through its gate, cycle, preview, status and drain, never by a timer.
"""

from __future__ import annotations

import asyncio
import threading

from injected_time import InjectedTime
from market_introduction_custody import (
    IntroductionCustody,
    IntroductionRetentionSweep,
    RedactedIntroduction,
    RetentionPolicy,
    RevealedIntroduction,
)
from sqlalchemy import Engine, event

from .values import BUYER, CONTEXT, SELLER, START

WINDOW = 3600


def reveal_at(engine: Engine, custody: IntroductionCustody, clock: InjectedTime, at: int, *introduction_ids: str) -> None:
    clock.set(at)
    with engine.begin() as conn:
        for introduction_id in introduction_ids:
            custody.reveal(conn, introduction_id, BUYER, SELLER, CONTEXT)


def redacted(engine: Engine, custody: IntroductionCustody, *introduction_ids: str) -> list[bool]:
    with engine.connect() as conn:
        return [isinstance(custody.read(conn, i), RedactedIntroduction) for i in introduction_ids]


class TestEligibility:
    async def test_an_introduction_is_eligible_once_its_age_reaches_the_window(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal_at(engine, custody, clock, START, "intro-1")
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW))
        clock.set(START + WINDOW - 1)
        assert await sweep.run_cycle() == {"redacted": 0}
        clock.set(START + WINDOW)
        assert await sweep.run_cycle() == {"redacted": 1}
        assert redacted(engine, custody, "intro-1") == [True]

    async def test_a_window_shortened_at_a_restart_applies_to_introductions_already_revealed(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal_at(engine, custody, clock, START, "intro-1")
        clock.set(START + 600)
        before = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW))
        assert await before.run_cycle() == {"redacted": 0}
        restarted = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=300))
        assert await restarted.run_cycle() == {"redacted": 1}

    async def test_an_indefinite_window_deletes_nothing(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal_at(engine, custody, clock, START, "intro-1")
        clock.set(START + 10 * 365 * 86400)
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=None))
        assert await sweep.preview() == {"dry_run": True, "eligible": [], "eligible_count": 0}
        assert await sweep.run_cycle() == {"redacted": 0}
        assert await sweep.drain() == {"redacted": 0, "oldest_overdue_seconds": None}
        assert redacted(engine, custody, "intro-1") == [False]


class TestOperatorControls:
    async def test_an_operator_pauses_previews_and_steps_the_sweep(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal_at(engine, custody, clock, START, "oldest")
        reveal_at(engine, custody, clock, START + 10, "older")
        reveal_at(engine, custody, clock, START + 20, "newer")
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW))
        sweep.pause()
        assert sweep.is_at_gate
        clock.set(START + WINDOW + 10)
        assert await sweep.preview() == {"dry_run": True, "eligible": ["oldest", "older"], "eligible_count": 2}
        assert redacted(engine, custody, "oldest", "older", "newer") == [False, False, False]
        # One more falls due between the preview and the step; the step deletes
        # every previewed introduction and may delete it too.
        clock.set(START + WINDOW + 20)
        assert await sweep.run_cycle() == {"redacted": 3}
        assert redacted(engine, custody, "oldest", "older", "newer") == [True, True, True]
        sweep.resume()

    async def test_a_cycle_redacts_oldest_first_in_one_bounded_batch(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        for offset, introduction_id in enumerate(["first", "second", "third"]):
            reveal_at(engine, custody, clock, START + offset, introduction_id)
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW), batch_limit=2)
        clock.set(START + WINDOW + 10)
        assert (await sweep.preview())["eligible"] == ["first", "second"]
        assert await sweep.run_cycle() == {"redacted": 2}
        assert redacted(engine, custody, "first", "second", "third") == [True, True, False]
        assert await sweep.run_cycle() == {"redacted": 1}

    async def test_a_paused_timer_holds_at_its_gate_while_an_operators_step_still_runs(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal_at(engine, custody, clock, START, "intro-1")
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW))
        clock.set(START + WINDOW)
        sweep.pause()
        timer = asyncio.create_task(sweep.timer_cycle())
        # One turn of the loop runs the timer's cycle up to the gate, where it waits.
        await asyncio.sleep(0)
        assert not timer.done() and sweep.is_at_gate
        assert redacted(engine, custody, "intro-1") == [False]
        assert await sweep.run_cycle() == {"redacted": 1}
        assert sweep.is_at_gate
        sweep.resume()
        assert await asyncio.wait_for(timer, timeout=5) == {"redacted": 0}

    async def test_a_pause_never_cancels_a_cycle_already_past_the_gate(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal_at(engine, custody, clock, START, "intro-1")
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW))
        clock.set(START + WINDOW)
        # Holds the cycle in its database work until the pause has been made: its
        # worker thread could otherwise finish it before the loop's next turn.
        paused = threading.Event()
        event.listen(engine, "begin", lambda conn: paused.wait(timeout=5))
        timer = asyncio.create_task(sweep.timer_cycle())
        # One turn of the loop takes the timer's cycle past the gate.
        await asyncio.sleep(0)
        sweep.pause()
        assert sweep.is_paused and not sweep.is_at_gate
        paused.set()
        assert await asyncio.wait_for(timer, timeout=5) == {"redacted": 1}
        assert sweep.is_at_gate
        sweep.resume()

    async def test_the_status_is_bounded_and_reports_the_overdue_age_and_the_last_cycle(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        reveal_at(engine, custody, clock, START, "intro-1")
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW))
        clock.set(START + WINDOW - 1)
        assert await sweep.status() == {
            "paused": False,
            "at_gate": False,
            "last_cycle": None,
            "window_seconds": WINDOW,
            "oldest_overdue_seconds": None,
        }
        clock.set(START + WINDOW + 90)
        assert (await sweep.status())["oldest_overdue_seconds"] == 90
        await sweep.run_cycle()
        status = await sweep.status()
        assert status["last_cycle"] == {"redacted": 1, "finished_at": "2026-11-16T10:31:30Z"}
        assert status["oldest_overdue_seconds"] is None


class TestStartupDrain:
    async def test_a_host_restarting_after_downtime_redacts_everything_overdue_before_it_serves(
        self, engine: Engine, custody: IntroductionCustody, clock: InjectedTime
    ) -> None:
        for offset in range(5):
            reveal_at(engine, custody, clock, START + offset, f"intro-{offset}")
        reveal_at(engine, custody, clock, START + WINDOW, "recent")
        clock.set(START + WINDOW + 600)
        sweep = IntroductionRetentionSweep(engine, RetentionPolicy(window_seconds=WINDOW), batch_limit=2)
        assert await sweep.drain() == {"redacted": 5, "oldest_overdue_seconds": 600}
        assert redacted(engine, custody, *(f"intro-{offset}" for offset in range(5))) == [True] * 5
        with engine.connect() as conn:
            assert isinstance(custody.read(conn, "recent"), RevealedIntroduction)
        assert (await sweep.status())["oldest_overdue_seconds"] is None
