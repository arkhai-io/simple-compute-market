"""The lease lifecycle over fake ports: what it does with each release decision.

The release executor's decision (teardown, free, create in flight, unreleasable)
and the status port's progress are scripted, and the site authority's guard is
a switch, so each path is driven without a database. The decisions themselves,
by aggregate state, are ``test_release.py``'s.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from compute_provisioning.lease_lifecycle import (
    InvalidLeaseStateError,
    LeaseLifecycleService,
)
from compute_provisioning.release import (
    ReleaseAction,
    ReleaseDecision,
    ReleaseProgress,
    ReleaseStatus,
    TeardownRefused,
)

_PAST = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
_FUTURE = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()


class FakeSiteAuthority:
    """A site whose release guard is a switch: ``permit_release``."""

    def __init__(self, *, state="leased", lease_end=_PAST):
        self.reservations = {
            "alloc-1": {
                "capacity_reservation_id": "alloc-1",
                "offering_mode": "bare_metal",
                "state": state,
                "lease_end_utc": lease_end,
            }
        }
        self.permit_release = True
        self.due = []
        #: The end context each transition was handed, in order.
        self.end_contexts = []

    def get_reservation(self, capacity_reservation_id):
        return self.reservations.get(capacity_reservation_id)

    def list_reservations(self, *, state=None):
        """Copies, as the site returns: a cycle works from what it read."""
        return [
            dict(r) for r in self.reservations.values() if state is None or r["state"] == state
        ]

    def list_time_bounded_reservations_due(self, now):
        return self.due

    # The ledger's conditional transitions: each write is refused, returning
    # None and writing nothing, from a state it may not leave.

    def begin_release(self, capacity_reservation_id, *, release_job_id, end_context=None, observed=None):
        """Entering ``releasing`` records when it began."""
        self.end_contexts.append(end_context)
        reservation = self.reservations[capacity_reservation_id]
        if reservation["state"] == "releasing":
            if reservation.get("release_job_id") not in (None, release_job_id):
                return None
            return reservation
        if reservation["state"] not in {"reserved", "leased", "release_failed"}:
            return None
        reservation["release_requested_at"] = datetime.now(timezone.utc).isoformat()
        reservation.update(state="releasing", release_job_id=release_job_id)
        return reservation

    def record_release_failure(
        self, capacity_reservation_id, *, reason, message=None, release_job_id=None, end_context=None,
        event=None, observed=None,
    ):
        self.end_contexts.append(end_context)
        reservation = self.reservations[capacity_reservation_id]
        if reservation["state"] not in {"reserved", "leased", "releasing"}:
            return None
        if (
            reservation["state"] == "releasing"
            and release_job_id is not None
            and reservation.get("release_job_id") != release_job_id
        ):
            return None
        reservation.update(state="release_failed", failure_reason=reason, failure_message=message)
        return reservation

    def record_release_success(
        self, capacity_reservation_id, *, forced=False, reason=None, message=None, end_context=None,
        observed=None,
    ):
        self.end_contexts.append(end_context)
        if not forced and (
            not self.permit_release
            or self.reservations[capacity_reservation_id]["state"] == "unmanaged"
        ):
            return None
        reservation = self.reservations[capacity_reservation_id]
        reservation.update(state="force_released" if forced else "released", failure_reason=reason)
        return reservation

    def record_unmanaged(self, capacity_reservation_id, *, reason, message=None):
        reservation = self.reservations[capacity_reservation_id]
        if reservation["state"] != "leased":
            return None
        reservation.update(state="unmanaged", failure_reason=reason)
        return reservation


class ScriptedExecutor:
    """Returns its decisions in turn, repeating the last; records teardowns
    begun, and the reservation's state at each, which shows whether the
    release was recorded first. ``teardown_fails`` makes beginning one raise;
    ``refusal`` makes it refuse; ``before_refusal`` runs first, on the site's
    reservation."""

    def __init__(
        self,
        *decisions: ReleaseDecision,
        site=None,
        teardown_fails: bool = False,
        refusal: TeardownRefused | None = None,
        before_refusal=None,
    ):
        self.decisions = list(decisions)
        self.asked = 0
        self.teardowns: list[str] = []
        self.states_at_teardown: list[str] = []
        self.site = site
        self.teardown_fails = teardown_fails
        self.refusal = refusal
        self.before_refusal = before_refusal

    async def submit_release(self, reservation):
        decision = self.decisions[min(self.asked, len(self.decisions) - 1)]
        self.asked += 1
        return decision

    async def begin_teardown(self, fulfillment_id):
        if self.site is not None:
            self.states_at_teardown.append(self.site.reservations["alloc-1"]["state"])
        if self.teardown_fails:
            raise ConnectionError("fulfillment unreachable")
        if self.refusal is not None:
            if self.before_refusal is not None:
                self.before_refusal(self.site.reservations["alloc-1"])
            raise self.refusal
        self.teardowns.append(fulfillment_id)
        return fulfillment_id


class ScriptedStatus:
    def __init__(self, status: ReleaseStatus | None = None):
        self.status = status or ReleaseStatus(ReleaseProgress.TEARING_DOWN)

    def get_status(self, fulfillment_id):
        return self.status


class RecordingDelivery:
    """Stands in for the event delivery worker: records, at each call, the
    state of every reservation, so a test sees what had committed when the
    lifecycle asked for its events to be delivered."""

    def __init__(self, site):
        self._site = site
        self.calls: list[dict[str, str]] = []

    async def __call__(self):
        self.calls.append(
            {rid: str(row["state"]) for rid, row in self._site.reservations.items()}
        )


def _lifecycle(site, executor, status=None, delivery=None, grace=300):
    return LeaseLifecycleService(
        SimpleNamespace(lease_watchdog_grace_period_seconds=grace),
        site,
        release_executor=executor,
        release_status=status or ScriptedStatus(),
        deliver_events=delivery,
    )


def _decision(action: ReleaseAction, fulfillment_id: str | None = "f-1", **fields):
    return ReleaseDecision(action, fulfillment_id=fulfillment_id, **fields)


@pytest.mark.asyncio
async def test_terminate_records_the_release_before_beginning_teardown():
    site = FakeSiteAuthority(lease_end=_FUTURE)
    executor = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN), site=site)
    lifecycle = _lifecycle(site, executor)

    lease = await lifecycle.terminate_lease("alloc-1")

    assert (lease["state"], lease["release_job_id"]) == ("releasing", "f-1")
    assert executor.teardowns == ["f-1"]
    assert executor.states_at_teardown == ["releasing"]


@pytest.mark.asyncio
async def test_a_teardown_that_fails_to_begin_leaves_the_release_for_the_next_cycle():
    """The release is durable before teardown is asked for: a failure there
    still answers ``releasing``, and the releasing pass begins the teardown
    when the aggregate still reads ``active``."""
    site = FakeSiteAuthority(lease_end=_FUTURE)
    failing = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN), site=site, teardown_fails=True)

    lease = await _lifecycle(site, failing).terminate_lease("alloc-1")

    assert (lease["state"], lease["release_job_id"]) == ("releasing", "f-1")
    executor = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN))
    status = ScriptedStatus(ReleaseStatus(ReleaseProgress.READY_FOR_TEARDOWN))
    await _lifecycle(site, executor, status).check_leases()
    assert executor.teardowns == ["f-1"]


def _refused():
    return TeardownRefused("compensation_refused", "create job job-1 was not found")


@pytest.mark.asyncio
async def test_a_refused_compensation_fails_the_release_under_the_handle_just_recorded():
    """The lease was read ``leased``, with no handle; the refusal is recorded
    under the fulfillment the release just recorded, and capacity stays held."""
    site = FakeSiteAuthority(lease_end=_FUTURE)
    executor = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN), site=site, refusal=_refused())
    recorded = []
    original = site.record_release_failure

    def recording(capacity_reservation_id, **fields):
        recorded.append(fields["release_job_id"])
        return original(capacity_reservation_id, **fields)

    site.record_release_failure = recording

    lease = await _lifecycle(site, executor).terminate_lease("alloc-1")

    assert recorded == ["f-1"]
    assert (lease["state"], lease["failure_reason"]) == ("release_failed", "compensation_refused")
    assert lease["failure_message"] == "create job job-1 was not found"
    assert lease["release_job_id"] == "f-1"


@pytest.mark.asyncio
async def test_a_refusal_for_a_release_another_has_replaced_is_left_to_that_release():
    """Between recording ``releasing`` and the refusal, another release took
    the reservation under its own handle. The site refuses the failure, and the
    other release is left as it is."""
    site = FakeSiteAuthority(lease_end=_FUTURE)
    executor = ScriptedExecutor(
        _decision(ReleaseAction.TEARDOWN),
        site=site,
        refusal=_refused(),
        before_refusal=lambda reservation: reservation.update(release_job_id="f-2"),
    )

    lease = await _lifecycle(site, executor).terminate_lease("alloc-1")

    assert (lease["state"], lease["release_job_id"]) == ("releasing", "f-2")
    assert "failure_reason" not in lease


@pytest.mark.asyncio
async def test_the_releasing_pass_records_a_refused_compensation():
    """A create in flight at termination then failed compensably; the status
    reads ready, and the compensation is refused when it begins."""
    site = FakeSiteAuthority(state="releasing")
    site.reservations["alloc-1"]["release_job_id"] = "f-1"
    executor = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN), site=site, refusal=_refused())
    status = ScriptedStatus(ReleaseStatus(ReleaseProgress.READY_FOR_TEARDOWN))

    summary = await _lifecycle(site, executor, status).check_leases()

    assert summary["release_failed"] == 1
    assert site.reservations["alloc-1"]["state"] == "release_failed"
    assert site.reservations["alloc-1"]["failure_reason"] == "compensation_refused"


@pytest.mark.asyncio
async def test_a_transient_failure_to_begin_in_the_releasing_pass_is_retried_within_the_grace():
    """Within the grace a failed begin leaves the lease releasing for the next
    cycle; once the grace has passed, a begin that still fails times it out."""
    site = FakeSiteAuthority(state="releasing")
    reservation = site.reservations["alloc-1"]
    reservation["release_job_id"] = "f-1"
    reservation["release_requested_at"] = datetime.now(timezone.utc).isoformat()
    executor = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN), teardown_fails=True)
    status = ScriptedStatus(ReleaseStatus(ReleaseProgress.READY_FOR_TEARDOWN))
    lifecycle = _lifecycle(site, executor, status, grace=300)

    summary = await lifecycle.check_leases()

    assert summary["skipped"] == 1
    assert reservation["state"] == "releasing"

    reservation["release_requested_at"] = (
        datetime.now(timezone.utc) - timedelta(seconds=301)
    ).isoformat()
    summary = await lifecycle.check_leases()

    assert summary["release_failed"] == 1
    assert (reservation["state"], reservation["failure_reason"]) == (
        "release_failed",
        "teardown_timeout",
    )


@pytest.mark.asyncio
async def test_a_lease_nothing_was_delivered_against_is_released_directly_and_delivered():
    """The cycle that released the lease asks for its events to be delivered
    once, after the release committed."""
    site = FakeSiteAuthority()
    delivery = RecordingDelivery(site)
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.FREE)), delivery=delivery)
    site.due = [site.reservations["alloc-1"]]

    result = await lifecycle.check_leases()

    assert result["released"] == 1
    assert site.reservations["alloc-1"]["state"] == "released"
    assert delivery.calls == [{"alloc-1": "released"}]


@pytest.mark.asyncio
async def test_a_cycle_that_changes_nothing_delivers_nothing():
    site = FakeSiteAuthority(lease_end=_FUTURE)
    delivery = RecordingDelivery(site)
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.FREE)), delivery=delivery)

    result = await lifecycle.check_leases()

    assert (result["checked"], result["released"], result["release_failed"]) == (0, 0, 0)
    assert delivery.calls == []


@pytest.mark.asyncio
async def test_a_delivery_that_fails_leaves_the_committed_release():
    """The release is committed before delivery is asked for; a failure to
    deliver is the event delivery worker's to retry and fails nothing."""
    site = FakeSiteAuthority()

    async def failing():
        raise ConnectionError("storefront down")

    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.FREE)), delivery=failing)
    site.due = [site.reservations["alloc-1"]]

    result = await lifecycle.check_leases()

    assert result["released"] == 1
    assert site.reservations["alloc-1"]["state"] == "released"


@pytest.mark.asyncio
async def test_a_refused_direct_release_follows_the_aggregate_s_new_state():
    """The guard refuses because a dispatch won the race; asked again, the
    executor sees the create in flight, and the lease waits for it."""
    site = FakeSiteAuthority()
    site.permit_release = False
    executor = ScriptedExecutor(
        _decision(ReleaseAction.FREE), _decision(ReleaseAction.CREATE_IN_FLIGHT)
    )
    lifecycle = _lifecycle(site, executor)

    await lifecycle.terminate_lease("alloc-1")

    assert executor.asked == 2
    assert (site.reservations["alloc-1"]["state"], site.reservations["alloc-1"]["release_job_id"]) == (
        "releasing",
        "f-1",
    )


@pytest.mark.asyncio
async def test_a_direct_release_refused_twice_is_left_for_an_operator():
    site = FakeSiteAuthority()
    site.permit_release = False
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.FREE)))

    await lifecycle.terminate_lease("alloc-1")

    reservation = site.reservations["alloc-1"]
    assert (reservation["state"], reservation["failure_reason"]) == (
        "release_failed",
        "release_unproven",
    )


@pytest.mark.asyncio
async def test_an_unreleasable_lease_records_the_fulfillment_s_reason():
    site = FakeSiteAuthority()
    lifecycle = _lifecycle(
        site,
        ScriptedExecutor(
            _decision(ReleaseAction.UNRELEASABLE, reason="fulfillment_failed", message="boom")
        ),
    )

    await lifecycle.terminate_lease("alloc-1")

    reservation = site.reservations["alloc-1"]
    assert (reservation["state"], reservation["failure_reason"], reservation["failure_message"]) == (
        "release_failed",
        "fulfillment_failed",
        "boom",
    )


@pytest.mark.asyncio
async def test_a_release_waiting_on_a_create_survives_a_restarted_lifecycle():
    """The wait is the reservation's ``releasing`` state and its handle, both
    durable: a new lifecycle over the same site resumes it, and begins
    teardown once the create settles."""
    site = FakeSiteAuthority()
    await _lifecycle(
        site, ScriptedExecutor(_decision(ReleaseAction.CREATE_IN_FLIGHT))
    ).terminate_lease("alloc-1")

    status = ScriptedStatus(ReleaseStatus(ReleaseProgress.CREATE_IN_FLIGHT))
    executor = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN))
    restarted = _lifecycle(site, executor, status, grace=0)

    waiting = await restarted.check_leases()
    status.status = ReleaseStatus(ReleaseProgress.READY_FOR_TEARDOWN)
    began = await restarted.check_leases()

    assert waiting["release_failed"] == 0
    assert began["release_failed"] == 0
    assert executor.teardowns == ["f-1"]
    assert site.reservations["alloc-1"]["state"] == "releasing"


@pytest.mark.asyncio
async def test_a_terminated_lease_s_teardown_is_timed_from_its_release_not_its_end():
    """A lease terminated long before its end times out when its teardown
    stalls past the grace period from the release, not past the far end."""
    site = FakeSiteAuthority(state="releasing", lease_end=_FUTURE)
    site.reservations["alloc-1"]["release_job_id"] = "f-1"
    site.reservations["alloc-1"]["release_requested_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=10)
    ).isoformat()
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)), grace=300)

    await lifecycle.check_leases()

    assert site.reservations["alloc-1"]["failure_reason"] == "teardown_timeout"


@pytest.mark.asyncio
async def test_a_long_expired_lease_is_not_timed_out_as_its_teardown_begins():
    """A lease whose end is far behind (the watchdog was down, say) gets the
    full grace period from its release."""
    long_ago = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    site = FakeSiteAuthority(lease_end=long_ago)
    site.due = [site.reservations["alloc-1"]]
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)), grace=300)

    await lifecycle.check_leases()

    assert site.reservations["alloc-1"]["state"] == "releasing"
    assert site.reservations["alloc-1"].get("failure_reason") is None


@pytest.mark.asyncio
async def test_no_grace_timeout_runs_while_the_create_is_in_flight():
    site = FakeSiteAuthority(state="releasing")
    site.reservations["alloc-1"]["release_job_id"] = "f-1"
    status = ScriptedStatus(ReleaseStatus(ReleaseProgress.CREATE_IN_FLIGHT))
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)), status, grace=0)

    await lifecycle.check_leases()

    assert site.reservations["alloc-1"]["state"] == "releasing"

    status.status = ReleaseStatus(ReleaseProgress.TEARING_DOWN)
    await lifecycle.check_leases()

    assert site.reservations["alloc-1"]["failure_reason"] == "teardown_timeout"


@pytest.mark.asyncio
async def test_a_torn_down_fulfillment_releases_the_lease():
    site = FakeSiteAuthority(state="releasing")
    site.reservations["alloc-1"]["release_job_id"] = "f-1"
    delivery = RecordingDelivery(site)
    lifecycle = _lifecycle(
        site,
        ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)),
        ScriptedStatus(ReleaseStatus(ReleaseProgress.TORN_DOWN)),
        delivery,
    )

    result = await lifecycle.check_leases()

    assert result["released"] == 1
    assert delivery.calls == [{"alloc-1": "released"}]


@pytest.mark.asyncio
async def test_a_failed_teardown_waits_for_an_operator_whose_retry_adopts_it():
    """``teardown_failed`` ends the lease in ``release_failed`` while
    convergence keeps retrying; once the aggregate is torn down, the operator's
    retry-release adopts it and the capacity returns."""
    site = FakeSiteAuthority(state="releasing")
    site.reservations["alloc-1"]["release_job_id"] = "f-1"
    status = ScriptedStatus(
        ReleaseStatus(ReleaseProgress.FAILED, reason="teardown_failed", error="unreachable")
    )
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.FREE)), status)

    await lifecycle.check_leases()
    assert site.reservations["alloc-1"]["failure_reason"] == "teardown_failed"

    lease = await lifecycle.retry_release("alloc-1")

    assert lease["state"] == "released"


@pytest.mark.asyncio
async def test_terminate_refuses_a_lease_an_operator_must_repair():
    site = FakeSiteAuthority(state="release_failed")
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)))

    with pytest.raises(InvalidLeaseStateError):
        await lifecycle.terminate_lease("alloc-1")


@pytest.mark.asyncio
async def test_force_release_is_the_operator_s_override_whatever_the_guard_says():
    site = FakeSiteAuthority(state="release_failed")
    site.permit_release = False
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)))

    released = await lifecycle.force_release(
        "alloc-1", SimpleNamespace(reason="host verified empty", evidence="console")
    )

    assert released["state"] == "force_released"


@pytest.mark.asyncio
async def test_each_command_delivers_after_its_transition_commits():
    """Terminating, retrying and force-releasing each ask once for the events
    their transitions recorded to be delivered, after those transitions."""
    site = FakeSiteAuthority(lease_end=_FUTURE)
    delivery = RecordingDelivery(site)
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)), delivery=delivery)
    await lifecycle.terminate_lease("alloc-1")
    assert delivery.calls == [{"alloc-1": "releasing"}]

    failed = FakeSiteAuthority(state="release_failed")
    delivery = RecordingDelivery(failed)
    lifecycle = _lifecycle(failed, ScriptedExecutor(_decision(ReleaseAction.FREE)), delivery=delivery)
    await lifecycle.retry_release("alloc-1")
    assert delivery.calls == [{"alloc-1": "released"}]

    held = FakeSiteAuthority(state="release_failed")
    delivery = RecordingDelivery(held)
    lifecycle = _lifecycle(held, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)), delivery=delivery)
    await lifecycle.force_release(
        "alloc-1", SimpleNamespace(reason="host verified empty", evidence="console")
    )
    assert delivery.calls == [{"alloc-1": "force_released"}]


class _OperatorActsDuring:
    """A collaborator whose call lets an operator act on the lease first, so
    the lifecycle's next write rests on a read that is now stale."""

    def __init__(self, inner, site, act):
        self._inner = inner
        self._site = site
        self._act = act

    async def submit_release(self, reservation):
        decision = await self._inner.submit_release(reservation)
        self._act(self._site.reservations["alloc-1"])
        return decision

    async def begin_teardown(self, fulfillment_id):
        return await self._inner.begin_teardown(fulfillment_id)

    def get_status(self, fulfillment_id):
        status = self._inner.get_status(fulfillment_id)
        self._act(self._site.reservations["alloc-1"])
        return status


@pytest.mark.asyncio
async def test_a_stale_cycle_does_not_take_back_a_lease_an_operator_took_over():
    """The cycle read the lease as due; before it recorded ``releasing``, an
    operator took it over. The site refuses the transition, nothing is torn
    down, and the lease stays the operator's."""
    site = FakeSiteAuthority()
    site.due = [dict(site.reservations["alloc-1"])]
    inner = ScriptedExecutor(_decision(ReleaseAction.TEARDOWN))
    executor = _OperatorActsDuring(inner, site, lambda r: r.update(state="unmanaged"))

    summary = await _lifecycle(site, executor).check_leases()

    assert site.reservations["alloc-1"]["state"] == "unmanaged"
    assert inner.teardowns == []
    assert summary["skipped"] == 1


@pytest.mark.asyncio
async def test_a_stale_teardown_failure_does_not_undo_a_force_release():
    """The cycle read the lease releasing and its teardown failed; meanwhile an
    operator force-released it. The failure is refused, and the capacity the
    force-release freed stays free."""
    site = FakeSiteAuthority(state="releasing")
    site.reservations["alloc-1"]["release_job_id"] = "f-1"
    status = _OperatorActsDuring(
        ScriptedStatus(ReleaseStatus(ReleaseProgress.FAILED, reason="teardown_failed")),
        site,
        lambda r: r.update(state="force_released"),
    )

    summary = await _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)), status).check_leases()

    assert site.reservations["alloc-1"]["state"] == "force_released"
    assert summary["release_failed"] == 0


@pytest.mark.asyncio
async def test_a_failure_for_another_release_attempt_is_refused():
    """A failure observed under one handle cannot land on a release now
    running under another."""
    site = FakeSiteAuthority(state="releasing")
    site.reservations["alloc-1"]["release_job_id"] = "f-1"
    status = _OperatorActsDuring(
        ScriptedStatus(ReleaseStatus(ReleaseProgress.FAILED, reason="teardown_failed")),
        site,
        lambda r: r.update(release_job_id="f-2"),
    )

    await _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)), status).check_leases()

    assert site.reservations["alloc-1"]["state"] == "releasing"


@pytest.mark.asyncio
async def test_oversight_of_a_lease_the_lifecycle_began_releasing_is_a_conflict():
    site = FakeSiteAuthority(lease_end=_FUTURE)
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.TEARDOWN)))
    original_get = site.get_reservation

    def read_then_lose_the_race(capacity_reservation_id):
        snapshot = dict(original_get(capacity_reservation_id))
        site.reservations["alloc-1"].update(state="releasing", release_job_id="f-1")
        return snapshot

    site.get_reservation = read_then_lose_the_race
    with pytest.raises(InvalidLeaseStateError):
        lifecycle.release_oversight("alloc-1", SimpleNamespace(reason="manual"))

    assert site.reservations["alloc-1"]["state"] == "releasing"


class _GatedExecutor(ScriptedExecutor):
    """Holds each release decision until ``release`` is set; ``waiting`` is set
    once a cycle is waiting on it."""

    def __init__(self, *decisions: ReleaseDecision) -> None:
        super().__init__(*decisions)
        self.waiting = asyncio.Event()
        self.release = asyncio.Event()

    async def submit_release(self, reservation):
        self.waiting.set()
        await self.release.wait()
        return await super().submit_release(reservation)


@pytest.mark.asyncio
async def test_an_idle_watchdog_is_at_its_gate_once_paused():
    lifecycle = _lifecycle(FakeSiteAuthority(), ScriptedExecutor(_decision(ReleaseAction.FREE)))

    assert (lifecycle.is_paused, lifecycle.is_at_gate) == (False, False)
    lifecycle.pause()
    assert (lifecycle.is_paused, lifecycle.is_at_gate) == (True, True)
    lifecycle.resume()
    assert (lifecycle.is_paused, lifecycle.is_at_gate) == (False, False)


@pytest.mark.asyncio
async def test_a_timer_cycle_in_flight_keeps_a_paused_watchdog_off_its_gate():
    """A pause stops the next timer cycle, not one already running: until that
    one ends the watchdog is paused but not held. An explicit check is the
    caller's own and never counts."""
    site = FakeSiteAuthority()
    site.due = [site.reservations["alloc-1"]]
    executor = _GatedExecutor(_decision(ReleaseAction.FREE))
    lifecycle = _lifecycle(site, executor)

    cycle = asyncio.create_task(lifecycle.check_leases())
    await asyncio.wait_for(executor.waiting.wait(), timeout=1)
    lifecycle.pause()
    assert (lifecycle.is_paused, lifecycle.is_at_gate) == (True, False)
    executor.release.set()
    await asyncio.wait_for(cycle, timeout=1)
    assert lifecycle.is_at_gate is True

    site.reservations["alloc-1"]["state"] = "leased"
    executor.waiting.clear()
    executor.release.clear()
    explicit = asyncio.create_task(lifecycle.force_check_leases())
    await asyncio.wait_for(executor.waiting.wait(), timeout=1)
    assert lifecycle.is_at_gate is True
    executor.release.set()
    await asyncio.wait_for(explicit, timeout=1)


@pytest.mark.asyncio
async def test_a_pause_straight_after_a_resume_holds_the_cycle_the_resume_woke():
    """A resume wakes the timer cycle waiting at the gate; a pause before that
    cycle runs answers "at the gate", so the woken cycle must wait again rather
    than run inside the hold."""
    site = FakeSiteAuthority()
    site.due = [site.reservations["alloc-1"]]
    executor = _GatedExecutor(_decision(ReleaseAction.FREE))
    lifecycle = _lifecycle(site, executor)
    lifecycle.pause()
    cycle = asyncio.create_task(lifecycle.check_leases())
    await asyncio.sleep(0)

    lifecycle.resume()
    lifecycle.pause()
    assert lifecycle.is_at_gate is True
    for _ in range(5):
        await asyncio.sleep(0)

    assert not executor.waiting.is_set()
    assert not cycle.done()
    assert lifecycle.is_at_gate is True
    lifecycle.resume()
    await asyncio.wait_for(executor.waiting.wait(), timeout=1)
    executor.release.set()
    await asyncio.wait_for(cycle, timeout=1)


_NOW = datetime.now(timezone.utc)


def _instant(seconds_from_now: int) -> str:
    return (_NOW + timedelta(seconds=seconds_from_now)).isoformat()


def _stamp(seconds_from_now: int) -> int:
    return int((_NOW + timedelta(seconds=seconds_from_now)).timestamp())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        pytest.param(
            {"lease_end_utc": _instant(3600), "activation_deadline_utc": _instant(-60)},
            {"cause": "activation_lapsed", "effective_at": _stamp(-60),
             "claimed_deadline": _stamp(-60), "deadline_phase": "activation"},
            id="unactivated-past-its-deadline",
        ),
        pytest.param(
            {"lease_end_utc": _instant(-60), "activation_deadline_utc": _instant(-600),
             "activated_at_utc": _instant(-900)},
            {"cause": "expiry", "effective_at": _stamp(-60),
             "claimed_deadline": _stamp(-60), "deadline_phase": "lease"},
            id="activated-past-its-end",
        ),
        pytest.param(
            {"lease_end_utc": _instant(-600), "activation_deadline_utc": _instant(-60)},
            {"cause": "expiry", "effective_at": _stamp(-600),
             "claimed_deadline": _stamp(-600), "deadline_phase": "lease"},
            id="deadline-after-its-end",
        ),
        pytest.param(
            {"lease_end_utc": _instant(-60), "activation_deadline_utc": _instant(-60)},
            {"cause": "expiry", "effective_at": _stamp(-60),
             "claimed_deadline": _stamp(-60), "deadline_phase": "lease"},
            id="deadline-at-its-end",
        ),
        pytest.param(
            {"lease_end_utc": _instant(3600)},
            {"cause": "release"},
            id="neither-passed",
        ),
    ],
)
async def test_the_end_context_names_what_made_the_lease_due(fields, expected):
    site = FakeSiteAuthority()
    site.reservations["alloc-1"].update(fields)
    site.due = [dict(site.reservations["alloc-1"])]
    lifecycle = _lifecycle(site, ScriptedExecutor(_decision(ReleaseAction.FREE)))

    await lifecycle.force_check_leases()

    assert site.end_contexts == [expected]
