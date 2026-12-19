"""Every loop the storefront registers is held by a pause within its bound.

The kit controller's tests prove its timer against synthetic loops. They cannot
prove that the storefront's loops use it. Every loop but the capacity-event
pollers is registered with the controller over its step, so the controller's
timer gates, runs the step through the one cycle boundary an operator's step
takes, and waits through the controller; what is left to prove here is the
registration: startup registers every loop under the name its step reports,
with the interval it is configured with, and a pause requested between cycles
reaches each one at once however long that interval is.

So the timers run the storefront's real steps over collaborators injected
through the container, with every interval set far longer than any test waits,
and the pause must report each loop `paused` well inside the controller's own
bound. Work is synchronized with events the collaborators set; nothing here
waits on time.

Capacity polling's per-site fan-out lives in `kit/capacity-publication`, so the
storefront holds no task per site; the per-site cases assert against declared
gate names, and that each site acknowledges for itself.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from functools import partial
from types import SimpleNamespace

import pytest
from market_alkahest import AlkahestChainProbe
from market_arkhai_payments import ArkhaiPaymentsConfig

import market_storefront.container as container
from market_storefront import lifecycle
from market_storefront import lifecycle_steps
from market_storefront import startup
from market_storefront.services.publication_loop import wake_publication_loop
from tests._settings_overrides import settings_overrides
from tests.fake_site import FakeProjectionSite, site_projection_state

#: Far longer than any test waits. A loop that slept this instead of waiting
#: through the controller could not be reported paused within `_PROMPTLY`.
_LONG_INTERVAL = 3600

#: Well inside the controller's own quiescence bound, so a loop that is only
#: reported paused once that bound expires fails here rather than passing late.
_PROMPTLY = 1.0

#: The timer loops startup registers on the controller while contact exchange
#: is not composed: every loop but the capacity-event pollers' fan-out.
_TIMED_LOOPS = {
    lifecycle.NEGOTIATION_WATCHDOG,
    lifecycle.DEAL_SERVICING,
    lifecycle.DELIVERY_RECOVERY,
    lifecycle.PAYMENT_RECONCILIATION,
    lifecycle.SETTLEMENT_SERVICING,
    lifecycle.SITE_PROJECTION_POLLER,
    lifecycle.PUBLICATION,
}


@pytest.fixture(autouse=True)
async def _clean_registry():
    await lifecycle.reset_for_tests()
    yield
    await lifecycle.reset_for_tests()


@pytest.fixture
def long_intervals():
    """Every configured loop interval far longer than any test waits."""
    with settings_overrides(
        negotiation_watchdog_interval=_LONG_INTERVAL,
        settlement_servicing_interval_seconds=_LONG_INTERVAL,
        fulfillment_resume_sweep_interval=_LONG_INTERVAL,
        **{
            "capacity.poll_interval": _LONG_INTERVAL,
            "capacity.publication_interval_seconds": _LONG_INTERVAL,
        },
    ):
        yield


class _Cycles:
    """The capacity runtime a publication cycle reads first, marking each cycle.

    It names no site, so a cycle goes straight to converging registries, which
    fails over the absent database; a failed cycle is recorded and its timer
    carries on to its interval, which is all these cases need.
    """

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.count = 0

    @property
    def site_ids(self) -> tuple[str, ...]:
        self.count += 1
        self.started.set()
        return ()

    #: The sites the capacity-event fan-out polls; none unless a case names some.
    sites: tuple[str, ...] = ()

    async def poll_events(self, *, interval_seconds, paused=None, wait=None, record=None):
        """The capacity-event fan-out: each site gates and waits as the kit's
        pollers do, and stays at its gate once held. It never returns."""
        gates = [paused(site) for site in self.sites]
        while True:
            if any([gate() for gate in gates]):
                await asyncio.Event().wait()
            await wait(_LONG_INTERVAL)


@pytest.fixture
def collaborators(monkeypatch):
    """The container the steps read: a projection site marking its first poll,
    a capacity runtime marking each publication cycle, and nothing else, so
    the remaining steps fail fast and wait out their intervals."""
    first_poll = asyncio.Event()

    class _Site(FakeProjectionSite):
        async def _snapshot(self, family, key):
            first_poll.set()
            return await super()._snapshot(family, key)

    site = _Site(resource_pools=[], capacity_buckets=[])
    cycles = _Cycles()
    monkeypatch.setattr(
        container, "resolved_site_projections", site_projection_state({"default": site})
    )
    monkeypatch.setattr(container, "resolved_capacity_runtime", cycles)
    monkeypatch.setattr(container, "resolved_sqlite_client", None)
    monkeypatch.setattr(container, "resolved_contact_exchange", None)
    return SimpleNamespace(site=site, first_poll=first_poll, publication=cycles)


@asynccontextmanager
async def _registered(coro_factory, name: str):
    """Run a fan-out's task under the name startup registers it as, with the
    step its route runs, as `register_vm_loops` does.

    Cancellation is how the loop ends in this test, never how a pause works:
    these loops are not cancelled in production. It is only the test's way of
    reclaiming a coroutine designed never to return.
    """
    lifecycle.register_fan_out(
        name,
        route="capacity-events",
        step=lifecycle_steps.capacity_events_step,
        run=coro_factory,
        children=lambda: (),
    )
    task = lifecycle.start_loops()[name]
    try:
        yield task
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _paused_promptly() -> dict[str, str]:
    return await asyncio.wait_for(lifecycle.controller().pause(), timeout=_PROMPTLY)


class TestStartupRegistersEveryLoopOnTheController:
    def test_startup_starts_no_loop_body_of_its_own(self):
        """Every loop, the capacity pollers' fan-out included, is registered on
        the controller and started by `start_loops`; startup starts no task."""
        source = open(startup.__file__).read()
        assert "StorefrontBackgroundTask" not in source
        assert "start_loops()" in source

    async def test_startup_registers_and_starts_every_loop(
        self, long_intervals, collaborators, monkeypatch
    ):
        """Held from the start, so no loop runs a cycle here. With an Alkahest
        section composed, the chain probe is one of the timed loops."""
        monkeypatch.setattr(
            container,
            "resolved_alkahest_chain_probe",
            AlkahestChainProbe((), interval_seconds=_LONG_INTERVAL),
        )
        lifecycle.controller().request_pause(True)
        collaborators.publication.sites = ("default",)
        # A development site URL on a reserved domain; nothing is called there.
        with settings_overrides(**{"capacity.sites": {"default": "http://site.invalid:8081"}}):
            startup._start_lifecycle_loops()
        await asyncio.wait_for(lifecycle.await_quiescence(), timeout=_PROMPTLY)

        timed = {*_TIMED_LOOPS, lifecycle.ALKAHEST_CHAIN_PROBE}
        assert set(lifecycle.registered_loop_names()) == {
            *timed,
            lifecycle.CAPACITY_EVENTS_POLLER,
        }
        snapshot = lifecycle.snapshot()
        assert {name: snapshot[name].state for name in timed} == dict.fromkeys(
            timed, "paused"
        )
        # The fan-out's task is started with the timers, and each configured
        # site's poller is declared before its first cycle.
        assert snapshot[lifecycle.CAPACITY_EVENTS_POLLER].state == "paused"
        assert lifecycle.capacity_site_loop_name("default") in snapshot
        assert all(snapshot[name].last_outcome is None for name in _TIMED_LOOPS)
        assert collaborators.site.snapshots == {"resource_pool": 0, "capacity_bucket": 0}


class TestEachLoopIsHeldWithinItsInterval:
    async def test_a_pause_during_the_idle_wait_reaches_every_gate(
        self, long_intervals, collaborators
    ):
        """The poller and publication run their first cycle on starting, the
        others are in their first interval; a pause then holds every one within
        the bound, and none runs again."""
        startup._start_lifecycle_loops()
        await asyncio.wait_for(collaborators.first_poll.wait(), timeout=_PROMPTLY)
        await asyncio.wait_for(collaborators.publication.started.wait(), timeout=_PROMPTLY)

        states = await _paused_promptly()

        assert {name: states[name] for name in _TIMED_LOOPS} == dict.fromkeys(
            _TIMED_LOOPS, "paused"
        )
        assert collaborators.site.snapshots == {"resource_pool": 1, "capacity_bucket": 1}, (
            "a held poller polled again"
        )
        assert collaborators.publication.count == 1, "a held publication loop ran again"

    async def test_a_failing_cycle_is_recorded_and_the_loop_keeps_running(
        self, long_intervals, collaborators
    ):
        """Publication's first cycle fails over the absent database; the
        controller records it in the stage it failed in and the loop runs on."""
        startup._start_lifecycle_loops()
        await asyncio.wait_for(collaborators.publication.started.wait(), timeout=_PROMPTLY)
        await _paused_promptly()

        loop = lifecycle.snapshot()[lifecycle.PUBLICATION]
        assert loop.state == "paused"
        assert loop.last_outcome is not None
        assert loop.last_outcome.trigger == "timer"
        assert not loop.last_outcome.completed
        assert loop.last_outcome.stage == "converge"

    async def test_a_projection_change_wakes_the_publication_timer(
        self, long_intervals, collaborators
    ):
        """A site's declaration change starts the next cycle without its interval."""
        startup._start_lifecycle_loops()
        await asyncio.wait_for(collaborators.publication.started.wait(), timeout=_PROMPTLY)
        collaborators.publication.started.clear()

        wake_publication_loop()
        await asyncio.wait_for(collaborators.publication.started.wait(), timeout=_PROMPTLY)

        assert collaborators.publication.count == 2


class TestCapacityEventPollers:
    async def test_capacity_events_poller(self, monkeypatch):
        """The aggregate keeps gating under its own name after starting its fan-out.

        It performs no polling itself -- the per-site pollers do that inside the
        kit -- but it stays registered so a storefront with no site configured
        still has a capacity loop to report, and so the admin advance route has
        a name to address. Its fan-out never returns, so an aggregate that
        awaited it would gate exactly once and never observe a pause.
        """
        from market_storefront.services import capacity_client as cc

        started = asyncio.Event()

        class _Runtime:
            async def poll_events(
                self, *, interval_seconds, paused=None, wait=None, record=None
            ):
                started.set()
                await asyncio.Event().wait()

        monkeypatch.setattr(container, "resolved_capacity_runtime", _Runtime())
        name = lifecycle.CAPACITY_EVENTS_POLLER
        async with _registered(partial(cc.capacity_events_poller_loop, object()), name):
            # The fan-out starts only once the aggregate has passed its first
            # gate, so being paused now requires a further gate read.
            await asyncio.wait_for(started.wait(), timeout=_PROMPTLY)
            states = await _paused_promptly()

        assert states == {name: "paused"}

    async def test_capacity_events_poller_declares_a_gate_per_site(self, monkeypatch):
        """Each site acknowledges for itself, through the wait it is given.

        The pollers fan out across configured sites. Sharing one gate between
        them means whichever site reaches its gate first satisfies the
        acknowledgement for every other, so a pause can return `paused` while a
        second site's cycle is still writing -- optimistic in the single
        direction the pause exists to rule out. Each site is a declared gate,
        which is what makes the pause wait for it.
        """
        from market_storefront.services import capacity_client as cc

        started = asyncio.Event()

        class _Runtime:
            async def poll_events(
                self, *, interval_seconds, paused=None, wait=None, record=None
            ):
                gates = [paused(site) for site in ("site-a", "site-b")]
                started.set()
                while True:
                    for gate in gates:
                        gate()
                    await wait(_LONG_INTERVAL)

        monkeypatch.setattr(container, "resolved_capacity_runtime", _Runtime())
        async with _registered(
            partial(cc.capacity_events_poller_loop, object()),
            lifecycle.CAPACITY_EVENTS_POLLER,
        ):
            await asyncio.wait_for(started.wait(), timeout=_PROMPTLY)
            states = await _paused_promptly()

        for site in ("site-a", "site-b"):
            name = lifecycle.capacity_site_loop_name(site)
            assert name in lifecycle.controller()._declared, (
                f"{site} has no declared gate, so it cannot be waited on"
            )
            assert states[name] == "paused", f"{site} did not acknowledge its own gate"

    async def test_a_second_site_still_working_is_not_reported_paused(self, monkeypatch):
        """The reason per-site gates exist.

        One site parks at its gate; the other never reaches one. A pause must
        report the capacity pollers as still stopping, because one of them is.
        """
        from market_storefront.services import capacity_client as cc

        site_a = lifecycle.capacity_site_loop_name("site-a")
        site_b = lifecycle.capacity_site_loop_name("site-b")
        declared = asyncio.Event()

        class _Runtime:
            async def poll_events(
                self, *, interval_seconds, paused=None, wait=None, record=None
            ):
                gate_a = paused("site-a")
                # site-b's gate is bound -- so it is declared and waited on --
                # but never consulted, standing in for a cycle still in flight.
                paused("site-b")
                declared.set()
                while True:
                    gate_a()
                    await wait(_LONG_INTERVAL)

        monkeypatch.setattr(container, "resolved_capacity_runtime", _Runtime())
        async with _registered(
            partial(cc.capacity_events_poller_loop, object()),
            lifecycle.CAPACITY_EVENTS_POLLER,
        ):
            await asyncio.wait_for(declared.wait(), timeout=_PROMPTLY)
            controller = lifecycle.controller()
            controller.request_pause(True)
            await asyncio.wait_for(controller._acked[site_a].wait(), timeout=_PROMPTLY)
            states = lifecycle.loop_states()

        assert states[site_a] == "paused"
        assert states[site_b] == "starting", (
            "a site that never reached its gate must not be reported as stopped "
            "on the strength of another site's acknowledgement"
        )


class TestIntroductionCustodyLoops:

    @staticmethod
    def _composed(monkeypatch, sweep_interval_seconds: float) -> None:
        section = SimpleNamespace(retention_sweep_interval_seconds=sweep_interval_seconds)
        monkeypatch.setattr(
            container,
            "resolved_contact_exchange",
            SimpleNamespace(config=lambda: section),
        )

    async def test_the_sweep_and_rekey_are_registered_while_contact_exchange_is_composed(
        self, long_intervals, collaborators, monkeypatch
    ):
        self._composed(monkeypatch, _LONG_INTERVAL)
        with settings_overrides(
            **{"introduction_custody.rekey_interval_seconds": _LONG_INTERVAL}
        ):
            lifecycle.controller().request_pause(True)
            startup._start_lifecycle_loops()
            await asyncio.wait_for(lifecycle.await_quiescence(), timeout=_PROMPTLY)

        assert set(lifecycle.registered_loop_names()) == {
            *_TIMED_LOOPS,
            lifecycle.CAPACITY_EVENTS_POLLER,
            lifecycle.INTRODUCTION_RETENTION,
            lifecycle.INTRODUCTION_REKEY,
        }
        assert lifecycle.loop_states()[lifecycle.INTRODUCTION_RETENTION] == "paused"
        assert lifecycle.loop_states()[lifecycle.INTRODUCTION_REKEY] == "paused"

    async def test_an_unusable_sweep_interval_refuses_startup_by_its_key(
        self, long_intervals, collaborators, monkeypatch
    ):
        """Checked before any loop registers, so none starts."""
        self._composed(monkeypatch, 10**11)
        with pytest.raises(ValueError, match="retention_sweep_interval_seconds"):
            startup._start_lifecycle_loops()

        assert lifecycle.registered_loop_names() == []

    @pytest.mark.parametrize("interval", [0, -5, 10**11, "soon"])
    async def test_an_unusable_rekey_interval_refuses_startup_by_its_key(
        self, long_intervals, collaborators, monkeypatch, interval
    ):
        """Checked before any loop registers, so none starts."""
        self._composed(monkeypatch, _LONG_INTERVAL)
        with settings_overrides(**{"introduction_custody.rekey_interval_seconds": interval}):
            with pytest.raises(ValueError, match="introduction_custody.rekey_interval_seconds"):
                startup._start_lifecycle_loops()

        assert lifecycle.registered_loop_names() == []


class TestFeeQuoteRetentionLoop:

    @staticmethod
    def _configured(monkeypatch, tmp_path, section: ArkhaiPaymentsConfig | None) -> None:
        sections = {"arkhai_payments": section} if section is not None else {}
        monkeypatch.setattr(
            container,
            "resolved_settlement_composition",
            SimpleNamespace(settlement_config=SimpleNamespace(mechanism_config=sections.get)),
        )
        monkeypatch.setattr(
            container, "resolved_sqlite_client", SimpleNamespace(db_path=str(tmp_path / "s.db"))
        )

    async def test_the_sweep_is_registered_while_a_payments_section_is_configured_even_disabled(
        self, long_intervals, collaborators, monkeypatch, tmp_path, caplog
    ):
        """At the section's ``fee_quote_retention_sweep_interval_seconds``,
        which startup reports for each loop it starts."""
        self._configured(
            monkeypatch,
            tmp_path,
            ArkhaiPaymentsConfig(enabled=False, fee_quote_retention_sweep_interval_seconds=1234),
        )
        caplog.set_level(logging.INFO, logger=startup.logger.name)
        lifecycle.controller().request_pause(True)
        startup._start_lifecycle_loops()
        await asyncio.wait_for(lifecycle.await_quiescence(), timeout=_PROMPTLY)

        assert (
            f"[STARTUP] {lifecycle.FEE_QUOTE_RETENTION} started (interval=1234.0s)"
            in caplog.messages
        )

        assert set(lifecycle.registered_loop_names()) == {
            *_TIMED_LOOPS,
            lifecycle.CAPACITY_EVENTS_POLLER,
            lifecycle.FEE_QUOTE_RETENTION,
        }
        assert lifecycle.loop_states()[lifecycle.FEE_QUOTE_RETENTION] == "paused"

    async def test_no_sweep_is_registered_without_a_payments_section(
        self, long_intervals, collaborators, monkeypatch, tmp_path
    ):
        self._configured(monkeypatch, tmp_path, None)
        lifecycle.controller().request_pause(True)
        startup._start_lifecycle_loops()
        await asyncio.wait_for(lifecycle.await_quiescence(), timeout=_PROMPTLY)

        assert lifecycle.FEE_QUOTE_RETENTION not in lifecycle.registered_loop_names()
