"""A quota-backed storefront's loops, their steps, and its startup tasks.

See openspec/specs/market-composition/spec.md, "Storefront timer loops are held and
stepped through one kit controller".
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from core_storefront.domain_registry import (
    StorefrontDomainBindingError,
    StorefrontDomainRegistryError,
)
from market_capacity_publication import (
    CapacityBindingError,
    CapacityConfigurationError,
    CapacityRuntime,
    SiteEventCycle,
    run_capacity_event_pollers,
)
from market_policy.identity import Identity as PolicyIdentity
from market_policy.negotiation_thread import get_thread_store
from market_storefront_kit import (
    LifecycleRouteError,
    NegotiationWatchdogPolicy,
    StorefrontLoopController,
    sweep_stale_negotiations,
)

from arkhai_api_selling.capacity import QuotaCapacity
from arkhai_api_selling.derivation import ListingDerivation

logger = logging.getLogger(__name__)

NEGOTIATION_WATCHDOG = "negotiation_watchdog"
SETTLEMENT_SERVICING = "settlement_servicing"
CAPACITY_EVENTS_POLLER = "capacity_events_poller"
LISTING_DERIVATION = "listing_derivation"
LISTING_DERIVATION_ROUTE = "listing-derivation"

#: The errors whose messages a recorded cycle outcome may carry: their text names
#: only public configuration and identifiers. Any other error is reported by type.
DISCLOSED_CYCLE_ERRORS: tuple[type[BaseException], ...] = (
    CapacityBindingError,
    CapacityConfigurationError,
    StorefrontDomainBindingError,
    StorefrontDomainRegistryError,
)


def loop_controller(**options: Any) -> StorefrontLoopController:
    """The loop controller for one storefront process, disclosing only ``DISCLOSED_CYCLE_ERRORS``."""
    options.setdefault("logger", logger)
    return StorefrontLoopController(disclosed_errors=DISCLOSED_CYCLE_ERRORS, **options)


def capacity_site_loop_name(site: str) -> str:
    """One site's poller name, so one site at its gate cannot answer for another still writing."""
    return f"{CAPACITY_EVENTS_POLLER}:{site}"


def capacity_site_gate(loops: StorefrontLoopController, site: str) -> Callable[[], bool]:
    """Declare one site's poller as a child of the aggregate loop and bind its gate."""
    return loops.declare(capacity_site_loop_name(site), parent=CAPACITY_EVENTS_POLLER)


def capacity_site_cycle_recorder(
    loops: StorefrontLoopController, site: str
) -> Callable[[SiteEventCycle], None]:
    """Record each of one site's timer cycles under the site's declared name."""
    record = loops.cycle_recorder(capacity_site_loop_name(site))

    def report(cycle: SiteEventCycle) -> None:
        record(cycle.exception)

    return report


@dataclass(frozen=True)
class LoopSettings:
    """Each loop's configured timing, read when the loops are registered or stepped."""

    watchdog: Callable[[], NegotiationWatchdogPolicy]
    settlement_servicing_interval: Callable[[], float]
    capacity_poll_interval: Callable[[], float]


@dataclass(frozen=True)
class ContributedLoop:
    """A timer loop a composed mechanism adds, registered and stepped like the storefront's own."""

    name: str
    route: str
    step: Callable[[], Awaitable[Mapping[str, Any]]]
    interval_seconds: float
    # None delays the first cycle one interval, as the storefront's own sweeps.
    initial_delay_seconds: float | None = None


class StorefrontLoops:
    """The storefront's steps and loops; each collaborator is read when a step runs."""

    def __init__(
        self,
        *,
        sqlite_client: Callable[[], Any | None],
        settlement_worker: Callable[[], Any | None],
        capacity: QuotaCapacity,
        settings: LoopSettings,
        stage_event: Callable[..., Any],
        contributed_loops: Callable[[], Sequence[ContributedLoop]] = tuple,
        derivation: Callable[[], ListingDerivation | None] = lambda: None,
    ) -> None:
        self._sqlite_client = sqlite_client
        self._settlement_worker = settlement_worker
        self._capacity = capacity
        self._settings = settings
        self._stage_event = stage_event
        self._contributed_loops = contributed_loops
        self._derivation = derivation

    def _db(self) -> Any:
        db = self._sqlite_client()
        if db is None:
            raise LifecycleRouteError(503, "storefront persistence is not initialized")
        return db

    async def negotiation_watchdog_step(self) -> Mapping[str, Any]:
        policy = self._settings.watchdog()
        abandoned = await sweep_stale_negotiations(
            self._db(),
            policy,
            emit_stage_event=self._stage_event,
            logger=logger,
        )
        if abandoned:
            logger.info(
                "[WATCHDOG] marked %d stale thread(s) as %s", abandoned, policy.terminal_state
            )
        return {"loop": NEGOTIATION_WATCHDOG, "abandoned": int(abandoned)}

    async def listing_derivation_step(self) -> Mapping[str, Any]:
        """One derivation pass: poll the authority's projections, then derive.

        A pass waits, deciding nothing, while the authority cannot be read,
        and holds a listing whose offer uses a mechanism not yet reached; its
        report says which.
        """
        derivation = self._derivation()
        if derivation is None:
            raise LifecycleRouteError(503, "listing derivation is not composed")
        report = await derivation.step(self._db())
        return {"loop": LISTING_DERIVATION, **report}

    async def settlement_servicing_step(self) -> Mapping[str, Any]:
        worker = self._settlement_worker()
        if worker is None:
            raise LifecycleRouteError(503, "settlement servicing worker is not initialized")
        processed = await worker.run_once()
        return {"loop": SETTLEMENT_SERVICING, "processed": int(processed)}

    def _capacity_runtime(self) -> CapacityRuntime:
        db = self._db()
        try:
            return self._capacity.runtime(lambda: db)
        except RuntimeError as exc:
            raise LifecycleRouteError(503, str(exc)) from exc

    async def capacity_events_step(self) -> Mapping[str, Any]:
        """One cycle of each site's quota capacity-event feed, at the poller's cursor."""
        runtime = self._capacity_runtime()
        sites = [
            (await runtime.drain_events_once(site_id)).to_dict() for site_id in runtime.site_ids
        ]
        return {
            "loop": CAPACITY_EVENTS_POLLER,
            "sites": sites,
            "applied_count": sum(int(site["applied_count"]) for site in sites),
        }

    async def capacity_events_preview(self) -> Mapping[str, Any]:
        """Each site's pending events, reported without applying them or moving a cursor."""
        runtime = self._capacity_runtime()
        sites = [
            (await runtime.preview_events_once(site_id)).to_dict()
            for site_id in runtime.site_ids
        ]
        return {
            "loop": CAPACITY_EVENTS_POLLER,
            "dry_run": True,
            "sites": sites,
            "pending_count": sum(int(site["pending_count"]) for site in sites),
        }

    async def capacity_events_poller_loop(
        self, loops: StorefrontLoopController, *, runtime: CapacityRuntime | None = None
    ) -> None:
        """Tail every quota authority's capacity-event feed, each site under its own gated name."""
        interval = self._settings.capacity_poll_interval()
        if runtime is None:
            runtime = self._capacity.runtime(self._sqlite_client)
        await run_capacity_event_pollers(
            functools.partial(runtime.poll_events, interval_seconds=interval),
            gate=loops.loop_gate(CAPACITY_EVENTS_POLLER),
            site_gate=functools.partial(capacity_site_gate, loops),
            wait=loops.idle,
            record_site_cycle=functools.partial(capacity_site_cycle_recorder, loops),
        )

    def register_steps(self, loops: StorefrontLoopController) -> None:
        """Register every loop's step, so each lifecycle route can run one."""
        loops.register_step(
            NEGOTIATION_WATCHDOG,
            route="negotiation-watchdog",
            step=self.negotiation_watchdog_step,
        )
        loops.register_step(
            SETTLEMENT_SERVICING,
            route="settlement-servicing",
            step=self.settlement_servicing_step,
        )
        for contributed in self._contributed_loops():
            loops.register_step(contributed.name, route=contributed.route, step=contributed.step)
        loops.register_step(
            LISTING_DERIVATION, route=LISTING_DERIVATION_ROUTE, step=self.listing_derivation_step
        )
        loops.register_step(
            CAPACITY_EVENTS_POLLER,
            route="capacity-events",
            step=self.capacity_events_step,
            preview=self.capacity_events_preview,
        )

    def _capacity_site_names(self, runtime: CapacityRuntime | None) -> tuple[str, ...]:
        """Each site's poller name, declared before the fan-out starts."""
        if runtime is not None:
            sites = tuple(runtime.site_ids)
        else:
            try:
                sites = self._capacity.configured_site_ids()
            except RuntimeError:
                sites = ()
        return tuple(capacity_site_loop_name(site) for site in sites)

    def register_loops(
        self,
        loops: StorefrontLoopController,
        *,
        capacity_runtime: CapacityRuntime | None = None,
    ) -> dict[str, float]:
        """Register each sweep's timer and the capacity-event fan-out; return each loop's interval.

        A sweep's first cycle is due one interval after its timer starts, so an operator can
        hold the loops at startup; a contributed loop may start at once. Listing
        derivation runs its first pass as its timer starts, then at the capacity
        poll's interval, beside the passes capacity events run.
        """
        intervals = {
            NEGOTIATION_WATCHDOG: self._settings.watchdog().interval_seconds,
            SETTLEMENT_SERVICING: self._settings.settlement_servicing_interval(),
        }
        steps = {
            NEGOTIATION_WATCHDOG: ("negotiation-watchdog", self.negotiation_watchdog_step),
            SETTLEMENT_SERVICING: ("settlement-servicing", self.settlement_servicing_step),
        }
        delays = dict(intervals)
        for contributed in self._contributed_loops():
            intervals[contributed.name] = contributed.interval_seconds
            steps[contributed.name] = (contributed.route, contributed.step)
            delays[contributed.name] = (
                contributed.interval_seconds
                if contributed.initial_delay_seconds is None
                else contributed.initial_delay_seconds
            )
        for name, (route, step) in steps.items():
            loops.register_loop(
                name,
                route=route,
                step=step,
                interval_seconds=intervals[name],
                initial_delay_seconds=delays[name],
            )
        intervals[LISTING_DERIVATION] = self._settings.capacity_poll_interval()
        loops.register_loop(
            LISTING_DERIVATION,
            route=LISTING_DERIVATION_ROUTE,
            step=self.listing_derivation_step,
            interval_seconds=intervals[LISTING_DERIVATION],
            initial_delay_seconds=0.0,
        )
        loops.register_fan_out(
            CAPACITY_EVENTS_POLLER,
            route="capacity-events",
            step=self.capacity_events_step,
            preview=self.capacity_events_preview,
            run=functools.partial(
                self.capacity_events_poller_loop, loops, runtime=capacity_runtime
            ),
            children=functools.partial(self._capacity_site_names, capacity_runtime),
        )
        intervals[CAPACITY_EVENTS_POLLER] = self._settings.capacity_poll_interval()
        return intervals


async def start_background_tasks(
    storefront_loops: StorefrontLoops,
    loops: StorefrontLoopController,
    *,
    sqlite_client: Any,
    storefront_url: str,
    startup_steps: Sequence[Callable[[], Awaitable[None]]] = (),
    capacity_runtime: CapacityRuntime | None = None,
    open_thread_store: Callable[..., Any] = get_thread_store,
) -> None:
    """Initialize the thread store, run the composed startup steps, then start every loop.

    The loops start last, so a sweep never runs before a startup step its work depends on.
    Nothing waits for the authority to answer: listings are derived by their loop's step,
    never here, which waits while the authority or a mechanism an offer uses cannot be
    reached.
    """
    open_thread_store(
        sqlite_client=sqlite_client,
        identity=PolicyIdentity(agent_url=storefront_url),
    )
    logger.info(
        "[STARTUP] Negotiation thread store initialized (storefront_url=%s)",
        storefront_url,
    )
    for step in startup_steps:
        await step()
    intervals = storefront_loops.register_loops(loops, capacity_runtime=capacity_runtime)
    loops.start_loops(task_logger=logger)
    for name, interval in intervals.items():
        logger.info("[STARTUP] %s loop started (interval=%ss)", name, interval)


async def stop_background_tasks(loops: StorefrontLoopController | None) -> None:
    """Stop every loop and wait for it to end, before shutdown clears what the loops read.

    A cancelled loop may still be unwinding across an await, so cancelling alone is
    not enough. ``loops`` is None when the storefront never started them.
    """
    if loops is not None:
        await loops.stop_loops()
