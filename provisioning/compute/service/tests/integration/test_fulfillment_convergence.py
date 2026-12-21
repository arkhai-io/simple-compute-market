"""Tests for FulfillmentConvergenceWatchdog: dispatch/converge handler
success and failure paths, and the stale-claim discard guarantee
_with_owned_record provides.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import injected_time
import pytest
from injected_time import InjectedTime
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from market_fulfillment import (
    CREATE_COMPENSATION,
    Backoff,
    FulfillmentProvider,
    FulfillmentResult,
    ProviderConfigInvalidError,
    ProviderOperationState,
    ProviderRegistry,
    ProviderStatus,
    SettlementRecordState,
    SettlementRepository,
    SettlementRequirement,
    SettlementResource,
)
from market_core import VersionedEnvelope
from market_fulfillment.db import Base, SettlementRecord
from market_core import envelope
from market_fulfillment.settlement_repository import begin_sqlite_write_transaction
from market_fulfillment.transitions import validate_transition
from market_site.db import Base as SiteBase, CapacityReservation
from market_site.ledger import CapacityConflictError
from compute_provisioning.relays import (
    Relay,
    RelayPortLease,
    fulfillment_lease_owner_is_released,
)
from compute_provisioning.relays.db import Base as RelaysBase

from compute_provisioning_service.services.fulfillment_convergence import (
    FulfillmentConvergenceWatchdog,
)


@pytest.fixture
def session_factory():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


@pytest.fixture
def repo():
    return SettlementRepository()


@pytest.fixture
def source() -> Iterator[InjectedTime]:
    """The process time source, injected at the wall instant it is installed and
    held there, so a claim's lease, which the watchdog stamps from it in whole
    seconds, is measured from the instant it was taken."""
    before = injected_time.installed()
    installed = InjectedTime()
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


def _requirement(**dimensions):
    return SettlementRequirement(
        offering_mode="vm",
        resource_kind="compute",
        dimensions=dimensions or {"units": 1},
    )


def _resource(provider="vm.ansible"):
    return SettlementResource(
        settlement_resource_id="res-1",
        pool_id="pool-1",
        offering_mode="vm",
        resource_kind="compute",
        provider=provider,
        attributes={},
    )


def _accepted_row(repo, session_factory, cr_id="cr-1"):
    with session_factory() as db:
        repo.schedule(
            db,
            capacity_reservation_id=cr_id,
            market="vms",
            scheduling_requirements=_requirement(),
            resource=_resource(),
        )
        repo.accept_fulfillment(
            db,
            capacity_reservation_id=cr_id,
            market="vms",
            fulfillment_request=envelope("vm.fulfillment_request", 1, {}),
        )
        repo.transition(
            db,
            cr_id,
            SettlementRecordState.dispatch_pending.value,
            prepared_create_operation=VersionedEnvelope(
                kind="ansible.create", schema_version=1, payload={}
            ).model_dump(mode="json"),
        )
        db.commit()


class _StubProvider(FulfillmentProvider):
    needs_host = True

    def __init__(self, *, dispatch_create_result=None, dispatch_create_error=None,
                 dispatch_teardown_result=None, dispatch_teardown_error=None,
                 status=None, resolve_result=(), resolve_error=None):
        self._dispatch_create_result = dispatch_create_result
        self._dispatch_create_error = dispatch_create_error
        self._dispatch_teardown_result = dispatch_teardown_result
        self._dispatch_teardown_error = dispatch_teardown_error
        self._status = status
        self._resolve_result = resolve_result
        self._resolve_error = resolve_error

    def prepare_create(self, *, capacity_reservation_id, request, resource, pool_config):
        raise NotImplementedError

    async def dispatch_create(self, prepared):
        if self._dispatch_create_error:
            raise self._dispatch_create_error
        return self._dispatch_create_result

    def prepare_teardown(self, settlement_result, pool_config):
        raise NotImplementedError

    async def dispatch_teardown(self, prepared):
        if self._dispatch_teardown_error:
            raise self._dispatch_teardown_error
        return self._dispatch_teardown_result

    async def get_status(self, capacity_reservation_id, resource, provider_metadata):
        return self._status

    def resolve_provisioned_resources(self, provider_metadata):
        if self._resolve_error:
            raise self._resolve_error
        return self._resolve_result

    async def fetch_credentials(self, provider_metadata, provisioned_resources):
        return VersionedEnvelope(kind="vm.fulfillment.result.v1", schema_version=1, payload={"credentials": []})


def _settings(**overrides):
    defaults = dict(
        fulfillment_convergence_batch_size=10,
        fulfillment_convergence_backoff_initial_seconds=1.0,
        fulfillment_convergence_backoff_multiplier=2.0,
        fulfillment_convergence_backoff_max_seconds=60.0,
        fulfillment_convergence_backoff_jitter_fraction=0.0,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


async def test_dispatch_pending_creates_success_transitions_to_dispatching(
    session_factory, repo
):
    _accepted_row(repo, session_factory)
    provider = _StubProvider(dispatch_create_result=FulfillmentResult(provider_metadata={"job": "1"}))
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.dispatch_pending_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.dispatching.value
        assert record.claimed_by is None
        assert record.provider_metadata == {"job": "1"}


async def test_dispatch_pending_creates_leaves_claim_intact_on_provider_exception(
    session_factory, repo
):
    _accepted_row(repo, session_factory)
    provider = _StubProvider(dispatch_create_error=RuntimeError("network blip"))
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.dispatch_pending_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        # Still dispatch_pending -- the transient failure does not
        # transition the row, only leaves it claimed for the next cycle.
        assert record.state == SettlementRecordState.dispatch_pending.value
        assert record.claimed_by == watchdog._worker_id
        assert record.attempt_count == 1


async def test_converge_creates_success_persists_resource_and_transitions_to_active(
    session_factory, repo
):
    _accepted_row(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db, "cr-1", SettlementRecordState.dispatching.value, provider_metadata={"job": "1"}
        )
        db.commit()

    provider = _StubProvider(
        status=ProviderStatus(state=ProviderOperationState.succeeded),
        resolve_result=("vm-42",),
    )
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.converge_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.active.value
        assert record.claimed_by is None
        resources = repo.list_provisioned_resources(db, "cr-1")
        assert len(resources) == 1
        assert resources[0].status == "active"


_JOB_METADATA = {
    "create_job_id": "job-1",
    "teardown_job_id": None,
    "current_job_id": "job-1",
    "operation": "create",
    "host_id": "kvm1",
    "executor_target": "tenant-0123456789abcdef01234567",
}


class _RecordingLedger:
    """Records the activation's target write, and in which session it came."""

    def __init__(
        self, *, recorded_target: str | None = None, error=None, failures: int = -1
    ) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self._recorded_target = recorded_target
        self._error = error
        # How many calls raise ``error``; -1 for every call.
        self._failures = failures

    def record_executor_target_in_session(self, db, capacity_reservation_id, executor_target):
        # Read through the session given: inside the activation's transaction
        # the record is already active, though not yet committed.
        state = db.get(SettlementRecord, capacity_reservation_id).state
        self.calls.append((state, capacity_reservation_id, executor_target))
        if self._error is not None and self._failures != 0:
            self._failures -= 1
            raise self._error
        return {"executor_target": self._recorded_target or executor_target}


def _activation_watchdog(session_factory, repo, ledger, metadata):
    _accepted_row(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db, "cr-1", SettlementRecordState.dispatching.value, provider_metadata=metadata
        )
        db.commit()
    provider = _StubProvider(
        status=ProviderStatus(state=ProviderOperationState.succeeded),
        resolve_result=(metadata.get("executor_target", "vm-42"),),
    )
    return FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
        capacity_ledger=ledger,
    )


async def _activate(session_factory, repo, ledger, metadata):
    await _activation_watchdog(session_factory, repo, ledger, metadata).converge_creates()
    with session_factory() as db:
        return repo.get(db, "cr-1").state


async def test_activation_records_the_target_in_its_own_transaction(session_factory, repo):
    """The lease's target is written through the session that marks the
    fulfillment active, never a second one, which would wait on SQLite's
    single writer slot."""
    ledger = _RecordingLedger()

    state = await _activate(session_factory, repo, ledger, _JOB_METADATA)

    assert state == SettlementRecordState.active.value
    assert ledger.calls == [
        (SettlementRecordState.active.value, "cr-1", _JOB_METADATA["executor_target"])
    ]


@pytest.mark.parametrize(
    ("ledger", "metadata"),
    [
        (
            _RecordingLedger(error=CapacityConflictError("reservation records no offering mode")),
            _JOB_METADATA,
        ),
        (_RecordingLedger(), {"job": "1"}),
        (_RecordingLedger(recorded_target="tenant-recorded-earlier"), _JOB_METADATA),
    ],
    ids=["reservation-refused", "not-job-backed", "different-target-recorded"],
)
async def test_a_target_the_data_prevents_recording_keeps_the_activation(
    session_factory, repo, ledger, metadata
):
    """The workload exists and teardown addresses the fulfillment's own
    metadata, so a target its data prevents recording is a reporting gap the
    sweep keeps trying, never a reason to hold the activation back."""
    assert await _activate(session_factory, repo, ledger, metadata) == (
        SettlementRecordState.active.value
    )


async def test_any_other_failure_leaves_the_activation_to_a_later_cycle(
    session_factory, repo
):
    """A failure the data does not explain rolls the activation back: the
    record stays dispatching, and once the claim lapses the next cycle
    activates it and records the target."""
    ledger = _RecordingLedger(error=RuntimeError("database is locked"), failures=1)
    watchdog = _activation_watchdog(session_factory, repo, ledger, _JOB_METADATA)

    await watchdog.converge_creates()
    with session_factory() as db:
        assert repo.get(db, "cr-1").state == SettlementRecordState.dispatching.value
        record = db.get(SettlementRecord, "cr-1")
        record.claim_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    await watchdog.converge_creates()

    with session_factory() as db:
        assert repo.get(db, "cr-1").state == SettlementRecordState.active.value
    assert [call[2] for call in ledger.calls] == [_JOB_METADATA["executor_target"]] * 2


async def test_converge_creates_fails_terminally_on_invalid_resource_metadata(
    session_factory, repo
):
    """ProviderConfigInvalidError from resolve_provisioned_resources
    is a non-recoverable failed transition, not an indefinite retry."""

    _accepted_row(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db, "cr-1", SettlementRecordState.dispatching.value, provider_metadata={"job": "1"}
        )
        db.commit()

    provider = _StubProvider(
        status=ProviderStatus(state=ProviderOperationState.succeeded),
        resolve_error=ProviderConfigInvalidError("missing vm_target"),
    )
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.converge_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.failed.value
        assert record.failure_reason == "invalid_provisioned_resource_metadata"
        assert record.claimed_by is None
        # Not lumped in with an ordinary provider-reported failure -- this
        # is our own resolution failure, not the provider's.
        assert record.failure_reason != "provider_reported_failure"


async def test_converge_creates_leaves_claim_intact_while_status_is_pending(
    session_factory, repo
):
    _accepted_row(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db, "cr-1", SettlementRecordState.dispatching.value, provider_metadata={"job": "1"}
        )
        db.commit()

    provider = _StubProvider(status=ProviderStatus(state=ProviderOperationState.pending))
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.converge_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.dispatching.value
        assert record.claimed_by == watchdog._worker_id


def _active_row_ready_for_teardown(repo, session_factory, cr_id="cr-1"):
    _accepted_row(repo, session_factory, cr_id)
    with session_factory() as db:
        repo.transition(
            db, cr_id, SettlementRecordState.dispatching.value, provider_metadata={"job": "1"}
        )
        repo.transition(db, cr_id, SettlementRecordState.active.value)
        repo.transition(
            db,
            cr_id,
            SettlementRecordState.teardown_dispatch_pending.value,
            prepared_teardown_operation=VersionedEnvelope(
                kind="ansible.teardown", schema_version=1, payload={}
            ).model_dump(mode="json"),
        )
        db.commit()


def _watchdog_reporting(session_factory, repo, state, detail=None, **provider):
    return FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry(
            {"vm.ansible": _StubProvider(status=ProviderStatus(state=state, detail=detail), **provider)}
        ),
        settings=_settings(),
    )


def _tearing_down_after_failed_create(repo, session_factory):
    """A create convergence failed, compensated: the row's teardown has been
    dispatched, carrying ``create_compensation`` and the create's message."""
    _accepted_row(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db, "cr-1", SettlementRecordState.dispatching.value, provider_metadata={"job": "1"}
        )
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.failed.value,
            failure_reason="provider_reported_failure",
            failure_message="create reported no delivery evidence",
        )
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.teardown_dispatch_pending.value,
            prepared_teardown_operation=VersionedEnvelope(
                kind="ansible.teardown", schema_version=1, payload={}
            ).model_dump(mode="json"),
            failure_reason=CREATE_COMPENSATION,
        )
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job": "1"},
        )
        db.commit()


def _reason_and_message(repo, session_factory):
    with session_factory() as db:
        record = repo.get(db, "cr-1")
        return record.state, record.failure_reason, record.failure_message


async def _requeue_and_redispatch(session_factory, repo):
    """Convergence's requeue of ``teardown_failed``, then its redispatch."""
    await _watchdog_reporting(
        session_factory, repo, ProviderOperationState.pending
    ).requeue_teardown_failures()
    await _watchdog_reporting(
        session_factory,
        repo,
        ProviderOperationState.pending,
        dispatch_teardown_result=FulfillmentResult(provider_metadata={"teardown_job": "1"}),
    ).dispatch_pending_teardowns()


async def test_a_compensating_teardown_that_fails_keeps_its_marker(session_factory, repo):
    _tearing_down_after_failed_create(repo, session_factory)

    await _watchdog_reporting(
        session_factory, repo, ProviderOperationState.failed, "reclaim job failed"
    ).converge_teardowns()

    assert _reason_and_message(repo, session_factory) == (
        SettlementRecordState.teardown_failed.value,
        CREATE_COMPENSATION,
        "reclaim job failed",
    )

    await _requeue_and_redispatch(session_factory, repo)
    await _watchdog_reporting(
        session_factory, repo, ProviderOperationState.succeeded
    ).converge_teardowns()

    assert _reason_and_message(repo, session_factory) == (
        SettlementRecordState.torn_down.value,
        CREATE_COMPENSATION,
        "reclaim job failed",
    )


async def test_a_delivered_teardown_that_fails_then_succeeds_never_carries_the_marker(
    session_factory, repo
):
    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job": "1"},
        )
        db.commit()

    await _watchdog_reporting(
        session_factory, repo, ProviderOperationState.failed, "teardown job failed"
    ).converge_teardowns()
    assert _reason_and_message(repo, session_factory) == (
        SettlementRecordState.teardown_failed.value,
        "provider_reported_failure",
        "teardown job failed",
    )

    await _requeue_and_redispatch(session_factory, repo)
    await _watchdog_reporting(
        session_factory, repo, ProviderOperationState.succeeded
    ).converge_teardowns()

    state, reason, _ = _reason_and_message(repo, session_factory)
    assert state == SettlementRecordState.torn_down.value
    assert reason != CREATE_COMPENSATION


async def test_dispatch_pending_teardowns_success_transitions_to_tearing_down(
    session_factory, repo
):
    _active_row_ready_for_teardown(repo, session_factory)
    provider = _StubProvider(
        dispatch_teardown_result=FulfillmentResult(provider_metadata={"teardown_job": "1"})
    )
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.dispatch_pending_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.tearing_down.value
        assert record.claimed_by is None
        assert record.teardown_provider_metadata == {"teardown_job": "1"}


async def test_dispatch_pending_teardowns_leaves_claim_intact_on_provider_exception(
    session_factory, repo
):
    _active_row_ready_for_teardown(repo, session_factory)
    provider = _StubProvider(dispatch_teardown_error=RuntimeError("network blip"))
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.dispatch_pending_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.teardown_dispatch_pending.value
        assert record.claimed_by == watchdog._worker_id


async def test_converge_teardowns_success_updates_resources_and_transitions_to_torn_down(
    session_factory, repo
):
    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.add_provisioned_resource(
            db, capacity_reservation_id="cr-1", provisioned_resource_id="provisioned-vm-42"
        )
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job": "1"},
        )
        db.commit()

    provider = _StubProvider(status=ProviderStatus(state=ProviderOperationState.succeeded))
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.converge_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.torn_down.value
        assert record.claimed_by is None
        resources = repo.list_provisioned_resources(db, "cr-1")
        # Updated in place, not re-resolved or duplicated.
        assert len(resources) == 1
        assert resources[0].provisioned_resource_id == "provisioned-vm-42"
        assert resources[0].status == "torn_down"


async def test_converge_teardowns_leaves_claim_intact_while_status_is_pending(
    session_factory, repo
):
    """The teardown twin of the create-path pending test above.

    That one existed; this one did not, and the asymmetry cost an e2e
    cycle. Stage 11b gates a provider teardown at a mock rule, lets a
    convergence cycle observe it as pending, then releases the gate and
    runs further cycles -- and those cycles could not advance the
    aggregate, because the pending poll deliberately leaves the claim in
    place and `claim_pending` excludes a row whose lease has not lapsed.

    Pinned here because it is the behaviour that makes a burst of
    convergence cycles useless and correctly-spaced ones necessary. Both
    halves are asserted: the claim survives the pending poll, and a fresh
    cycle inside the lease is a no-op rather than a second poll.
    """
    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job": "1"},
        )
        db.commit()

    provider = _StubProvider(
        status=ProviderStatus(state=ProviderOperationState.pending)
    )
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        # The pending poll's lease is the backoff's first delay, on the wall
        # clock; a minute outlasts the two cycles however loaded the run is.
        settings=_settings(fulfillment_convergence_backoff_initial_seconds=60.0),
    )
    await watchdog.converge_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.tearing_down.value
        assert record.claimed_by == watchdog._worker_id
        assert record.claim_expires_at is not None
        held_until = record.claim_expires_at
        attempts_after_first_poll = record.attempt_count

    # The provider has since succeeded, but the lease has not lapsed, so
    # another cycle must not even reach it -- no new attempt is recorded.
    provider._status = ProviderStatus(state=ProviderOperationState.succeeded)
    await watchdog.converge_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.tearing_down.value, (
            "a cycle inside the claim lease advanced the aggregate; the "
            "lease is what spaces provider polls"
        )
        assert record.attempt_count == attempts_after_first_poll
        assert record.claim_expires_at == held_until

    # Once the lease lapses the very next cycle converges it, with no
    # operator action and no change other than the passage of time.
    with session_factory() as db:
        repo.get(db, "cr-1").claim_expires_at = datetime.now(
            timezone.utc
        ) - timedelta(seconds=1)
        db.commit()

    await watchdog.converge_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.torn_down.value, (
            "a cycle after the lease lapsed should observe the completed "
            f"teardown, got {record.state}"
        )


async def test_advance_cycle_reaches_a_row_this_worker_still_holds(
    session_factory, repo
):
    """The seam that makes an explicit advance actually advance.

    `run_cycle` on its own cannot: the pending poll above leaves the claim
    in place so the lease spaces the next poll, and `claim_pending` skips a
    row whose lease is live. Asserted as the pair -- a plain cycle is a
    no-op here, the advance is not -- because the difference between them
    is the whole point of the endpoint.
    """
    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job": "1"},
        )
        db.commit()

    provider = _StubProvider(
        status=ProviderStatus(state=ProviderOperationState.pending)
    )
    # The pending poll's claim lasts the backoff's first delay of wall time; an
    # hour keeps it live however slowly the test runs, so the plain cycle below
    # meets the claim rather than a lapsed one.
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(
            fulfillment_convergence_backoff_initial_seconds=3600.0,
            fulfillment_convergence_backoff_max_seconds=3600.0,
        ),
    )
    watchdog.pause()
    await watchdog.converge_teardowns()

    provider._status = ProviderStatus(state=ProviderOperationState.succeeded)

    # The plain cycle is blocked by the lease this worker itself holds.
    await watchdog.run_cycle()
    with session_factory() as db:
        assert (
            repo.get(db, "cr-1").state
            == SettlementRecordState.tearing_down.value
        )

    # The advance releases that claim first and converges in one call.
    await watchdog.advance_cycle()
    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.torn_down.value, record.state
        assert record.claimed_by is None


async def test_advance_cycle_is_refused_while_the_timer_is_live(
    session_factory, repo
):
    """Bypassing a lease unpaused could act twice on one in-flight call.

    The timer loop shares this worker's id, so the ownership check in
    `_with_owned_record` would not catch it. Refusing is the honest answer
    rather than silently doing the unsafe thing.
    """
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": _StubProvider()}),
        settings=_settings(),
    )
    assert watchdog.is_paused is False
    with pytest.raises(RuntimeError, match="paused"):
        await watchdog.advance_cycle()

    watchdog.pause()
    assert watchdog.is_paused is True
    await watchdog.advance_cycle()  # now permitted


async def test_converge_teardowns_provider_failure_is_not_terminal(session_factory, repo):
    """teardown_failed remains eligible for dispatch_pending_teardowns
    recovery again -- it is not a dead end, per the existing db.py state
    comment and the transition table (teardown_failed ->
    teardown_dispatch_pending is valid)."""

    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job": "1"},
        )
        db.commit()

    provider = _StubProvider(
        status=ProviderStatus(state=ProviderOperationState.failed, detail="boom")
    )
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.converge_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.teardown_failed.value
        assert record.claimed_by is None
        # Confirm the transition table genuinely allows recovery from here.
        validate_transition(
            record.state, SettlementRecordState.teardown_dispatch_pending.value
        )


async def test_stale_claim_outcome_is_discarded_not_applied(session_factory, repo):
    """_with_owned_record's core guarantee: if another worker reclaims a row
    after this worker's lease expired but before this worker applies its
    outcome, the stale outcome must be silently dropped, not written."""

    _accepted_row(repo, session_factory)
    provider = _StubProvider(
        dispatch_create_result=FulfillmentResult(provider_metadata={"job": "stale"})
    )
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    # Simulate this worker having claimed the row, then losing the race:
    # another worker reclaims it (as if the lease had expired) before this
    # worker gets to apply its outcome.
    with session_factory() as db:
        record = repo.get(db, "cr-1")
        record.claimed_by = watchdog._worker_id
        record.claim_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    with session_factory() as db:
        repo.claim_pending(
            db,
            states=[SettlementRecordState.dispatch_pending.value],
            limit=10,
            lease_seconds=3600,
            worker_id="a-different-worker",
        )

    watchdog._apply_transition(
        "cr-1",
        SettlementRecordState.dispatch_pending.value,
        SettlementRecordState.dispatching.value,
        provider_metadata={"job": "stale"},
    )

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        # Still owned by the other worker, still dispatch_pending -- the
        # first worker's stale outcome was discarded, not applied, and it
        # did not clear the second worker's claim either.
        assert record.claimed_by == "a-different-worker"
        assert record.state == SettlementRecordState.dispatch_pending.value


# ----------------------------------------------------------------------
# Restart, worker-death, and transient-failure recovery proofs
# ----------------------------------------------------------------------


async def test_worker_death_leaves_a_reclaimable_row_not_a_stuck_one(session_factory, repo):
    """Commit a claim and never apply an outcome -- the same shape a
    crash between claim and provider call produces. No operator
    intervention should be required for recovery."""

    _accepted_row(repo, session_factory)
    long_ago = datetime.now(timezone.utc) - timedelta(hours=1)

    with session_factory() as db:
        repo.claim_pending(
            db,
            states=[SettlementRecordState.dispatch_pending.value],
            limit=10,
            lease_seconds=1,
            worker_id="worker-that-died",
            now=long_ago,
        )

    # While the lease is still live, a fresh claim attempt finds nothing --
    # the row is not simply abandoned to whoever asks next.
    with session_factory() as db:
        still_claimed = repo.claim_pending(
            db,
            states=[SettlementRecordState.dispatch_pending.value],
            limit=10,
            lease_seconds=1,
            worker_id="worker-b",
            now=long_ago + timedelta(milliseconds=500),
        )
        assert still_claimed == []

    # Once the lease has lapsed, no operator action is needed -- a fresh
    # claim_pending call from a live worker just picks it up.
    with session_factory() as db:
        reclaimed = repo.claim_pending(
            db,
            states=[SettlementRecordState.dispatch_pending.value],
            limit=10,
            lease_seconds=60,
            worker_id="worker-b",
        )
        assert len(reclaimed) == 1
        assert reclaimed[0].claimed_by == "worker-b"


async def test_fresh_watchdog_against_the_same_database_resumes_from_durable_state(tmp_path):
    """A fresh FulfillmentConvergenceWatchdog/session against the
    same file-backed database resumes purely from durable SettlementRecord
    state -- no dependency on the previous instance's in-memory state."""

    database = tmp_path / "restart.db"
    engine = create_engine(
        f"sqlite:///{database}",
        connect_args={"check_same_thread": False, "timeout": 5},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    repo = SettlementRepository()

    with factory() as db:
        repo.schedule(
            db,
            capacity_reservation_id="cr-1",
            market="vms",
            scheduling_requirements=_requirement(),
            resource=_resource(),
        )
        repo.accept_fulfillment(
            db,
            capacity_reservation_id="cr-1",
            market="vms",
            fulfillment_request=envelope("vm.fulfillment_request", 1, {}),
        )
        repo.transition(
            db,
            "cr-1",
            SettlementRecordState.dispatch_pending.value,
            prepared_create_operation=VersionedEnvelope(
                kind="ansible.create", schema_version=1, payload={}
            ).model_dump(mode="json"),
        )
        db.commit()

    # "Process one" claims the row and then disappears -- no further calls
    # against this watchdog instance ever happen (simulating a crash right
    # after the claim, before the provider call completes).
    watchdog_one = FulfillmentConvergenceWatchdog(
        session_factory=factory,
        repository=repo,
        provider_registry=ProviderRegistry(
            {"vm.ansible": _StubProvider(dispatch_create_error=RuntimeError("never gets here"))}
        ),
        settings=_settings(),
    )
    await watchdog_one.dispatch_pending_creates()
    with factory() as db:
        mid_crash = repo.get(db, "cr-1")
        assert mid_crash.claimed_by == watchdog_one._worker_id
        assert mid_crash.state == SettlementRecordState.dispatch_pending.value

    # "Process two" -- a brand new watchdog instance, new worker id, same
    # database file -- must not need anything from watchdog_one to recover
    # once the lease naturally expires.
    with factory() as db:
        record = repo.get(db, "cr-1")
        record.claim_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    watchdog_two = FulfillmentConvergenceWatchdog(
        session_factory=factory,
        repository=repo,
        provider_registry=ProviderRegistry(
            {"vm.ansible": _StubProvider(
                dispatch_create_result=FulfillmentResult(provider_metadata={"job": "2"})
            )}
        ),
        settings=_settings(),
    )
    assert watchdog_two._worker_id != watchdog_one._worker_id
    await watchdog_two.dispatch_pending_creates()

    with factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.dispatching.value
        assert record.claimed_by is None


async def test_fresh_watchdog_resumes_a_teardown_from_durable_state_after_restart(tmp_path):
    """Teardown-path counterpart to
    test_fresh_watchdog_against_the_same_database_resumes_from_durable_state:
    the claim/lease/resume machinery is shared between
    dispatch_pending_creates and dispatch_pending_teardowns, and this
    asserts the sharing holds for the teardown path directly rather than
    leaving it to the create path's test."""

    database = tmp_path / "restart-teardown.db"
    engine = create_engine(
        f"sqlite:///{database}",
        connect_args={"check_same_thread": False, "timeout": 5},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    repo = SettlementRepository()

    _active_row_ready_for_teardown(repo, factory)

    # "Process one" claims the row and then disappears -- no further calls
    # against this watchdog instance ever happen (simulating a crash right
    # after the claim, before the provider call completes).
    watchdog_one = FulfillmentConvergenceWatchdog(
        session_factory=factory,
        repository=repo,
        provider_registry=ProviderRegistry(
            {"vm.ansible": _StubProvider(dispatch_teardown_error=RuntimeError("never gets here"))}
        ),
        settings=_settings(),
    )
    await watchdog_one.dispatch_pending_teardowns()
    with factory() as db:
        mid_crash = repo.get(db, "cr-1")
        assert mid_crash.claimed_by == watchdog_one._worker_id
        assert mid_crash.state == SettlementRecordState.teardown_dispatch_pending.value

    # "Process two" -- a brand new watchdog instance, new worker id, same
    # database file -- must not need anything from watchdog_one to recover
    # once the lease naturally expires.
    with factory() as db:
        record = repo.get(db, "cr-1")
        record.claim_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    watchdog_two = FulfillmentConvergenceWatchdog(
        session_factory=factory,
        repository=repo,
        provider_registry=ProviderRegistry(
            {"vm.ansible": _StubProvider(
                dispatch_teardown_result=FulfillmentResult(provider_metadata={"teardown_job": "2"})
            )}
        ),
        settings=_settings(),
    )
    assert watchdog_two._worker_id != watchdog_one._worker_id
    await watchdog_two.dispatch_pending_teardowns()

    with factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.tearing_down.value
        assert record.claimed_by is None
        assert record.teardown_provider_metadata == {"teardown_job": "2"}


async def test_worker_death_leaves_a_reclaimable_teardown_row_not_a_stuck_one(
    session_factory, repo,
):
    """Teardown-path counterpart to
    test_worker_death_leaves_a_reclaimable_row_not_a_stuck_one. Commit a
    claim on a teardown_dispatch_pending row and never apply an outcome --
    the same shape a crash between claim and provider call produces. No
    operator intervention should be required for recovery."""

    _active_row_ready_for_teardown(repo, session_factory)
    long_ago = datetime.now(timezone.utc) - timedelta(hours=1)

    with session_factory() as db:
        repo.claim_pending(
            db,
            states=[SettlementRecordState.teardown_dispatch_pending.value],
            limit=10,
            lease_seconds=1,
            worker_id="worker-that-died",
            now=long_ago,
        )

    # While the lease is still live, a fresh claim attempt finds nothing --
    # the row is not simply abandoned to whoever asks next.
    with session_factory() as db:
        still_claimed = repo.claim_pending(
            db,
            states=[SettlementRecordState.teardown_dispatch_pending.value],
            limit=10,
            lease_seconds=1,
            worker_id="worker-b",
            now=long_ago + timedelta(milliseconds=500),
        )
        assert still_claimed == []

    # Once the lease has lapsed, no operator action is needed -- a fresh
    # claim_pending call from a live worker just picks it up.
    with session_factory() as db:
        reclaimed = repo.claim_pending(
            db,
            states=[SettlementRecordState.teardown_dispatch_pending.value],
            limit=10,
            lease_seconds=60,
            worker_id="worker-b",
        )
        assert len(reclaimed) == 1
        assert reclaimed[0].claimed_by == "worker-b"


async def test_transient_dispatch_failure_grows_backoff_without_reaching_a_terminal_state(
    session_factory, repo, source
):
    """Exercises the actual
    watchdog dispatch path against a failing provider (not just the claim
    primitive in isolation), and checks each lease's length against the
    instant it was claimed at -- not just that later expiries are larger,
    which a broken (constant) lease length could also satisfy."""

    _accepted_row(repo, session_factory)
    backoff = Backoff(initial_seconds=1.0, multiplier=2.0, max_seconds=60.0, jitter_fraction=0.0)
    failing_provider = _StubProvider(dispatch_create_error=RuntimeError("still down"))
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": failing_provider}),
        settings=_settings(
            fulfillment_convergence_backoff_initial_seconds=1.0,
            fulfillment_convergence_backoff_multiplier=2.0,
            fulfillment_convergence_backoff_max_seconds=60.0,
            fulfillment_convergence_backoff_jitter_fraction=0.0,
        ),
    )

    expected_deltas = [1.0, 2.0, 4.0]
    for expected_delta in expected_deltas:
        with session_factory() as db:
            record = repo.get(db, "cr-1")
            record.claim_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()

        baseline = injected_time.now_datetime().replace(tzinfo=None)
        await watchdog.dispatch_pending_creates()

        with session_factory() as db:
            record = repo.get(db, "cr-1")
            assert record.state == SettlementRecordState.dispatch_pending.value
            actual_delta = (record.claim_expires_at - baseline).total_seconds()
            # The source is held, so the lease is measured exactly.
            assert actual_delta == expected_delta, (
                f"expected {expected_delta}s lease, got {actual_delta}s"
            )

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.attempt_count == 3
        # Still not terminal -- no attempt-count ceiling exists.
        assert record.state == SettlementRecordState.dispatch_pending.value


# ----------------------------------------------------------------------
# Backoff/jitter determinism and eventual convergence
# ----------------------------------------------------------------------


async def test_eventual_convergence_after_repeated_failures_then_success(
    session_factory, repo
):
    """A row that fails N times then succeeds reaches its
    terminal state -- no row is left permanently stuck absent an explicit
    terminal provider result."""

    _accepted_row(repo, session_factory)
    failing_provider = _StubProvider(dispatch_create_error=RuntimeError("still down"))
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": failing_provider}),
        settings=_settings(),
    )

    # Fails three cycles in a row -- still not terminal after any of them.
    for _ in range(3):
        with session_factory() as db:
            record = repo.get(db, "cr-1")
            record.claim_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()
        await watchdog.dispatch_pending_creates()
        with session_factory() as db:
            record = repo.get(db, "cr-1")
            assert record.state == SettlementRecordState.dispatch_pending.value

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.attempt_count == 3

    # The underlying condition clears (e.g. the network blip resolves) --
    # the very next cycle converges, using the *same* watchdog instance and
    # *same* claim/backoff machinery that was retrying moments ago.
    with session_factory() as db:
        record = repo.get(db, "cr-1")
        record.claim_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()

    watchdog._providers = ProviderRegistry(
        {"vm.ansible": _StubProvider(
            dispatch_create_result=FulfillmentResult(provider_metadata={"job": "recovered"})
        )}
    )
    await watchdog.dispatch_pending_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.dispatching.value
        assert record.claimed_by is None
        # Now converge to a fully terminal state, closing the loop.
        record.claim_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()

    watchdog._providers = ProviderRegistry(
        {"vm.ansible": _StubProvider(
            status=ProviderStatus(state=ProviderOperationState.succeeded),
            resolve_result=("vm-1",),
        )}
    )
    await watchdog.converge_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.active.value
        assert record.claimed_by is None


# ----------------------------------------------------------------------
# Concurrent reclaim vs. outcome application
# ----------------------------------------------------------------------


def test_concurrent_reclaim_cannot_be_clobbered_by_a_stale_outcome(tmp_path):
    """A worker whose lease has already lapsed must not be able to commit
    its outcome on top of a row another worker has since legitimately
    reclaimed. A plain SELECT does not open a SQLite-level transaction on
    its own (pysqlite only begins one before a DML statement), so checking
    ownership before acquiring the write reservation would leave a window
    where a stale worker's write proceeds uncontested after the real owner
    has moved on; _with_owned_record acquires the write reservation before
    reading."""

    database = tmp_path / "reclaim_race.db"
    # No busy timeout: B meets A's held write reservation at once instead of
    # waiting it out, and A is released only once B's attempt has ended.
    engine = create_engine(
        f"sqlite:///{database}", connect_args={"check_same_thread": False, "timeout": 0}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    repo = SettlementRepository()

    with factory() as db:
        repo.schedule(
            db, capacity_reservation_id="cr-1", market="vms",
            scheduling_requirements=_requirement(), resource=_resource(),
        )
        repo.accept_fulfillment(
            db, capacity_reservation_id="cr-1", market="vms",
            fulfillment_request=envelope("vm.fulfillment_request", 1, {}),
        )
        db.commit()

    long_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    with factory() as db:
        repo.claim_pending(
            db, states=[SettlementRecordState.dispatch_pending.value],
            limit=10, lease_seconds=1, worker_id="worker-a", now=long_ago,
        )

    a_read_done = threading.Event()
    b_done = threading.Event()
    results: dict = {}

    def worker_a() -> None:
        watchdog = FulfillmentConvergenceWatchdog(
            session_factory=factory,
            repository=repo,
            provider_registry=ProviderRegistry({"vm.ansible": _StubProvider()}),
            settings=_settings(),
            worker_id="worker-a",
        )
        # Replicate _with_owned_record's shape with an injected pause
        # between acquiring the write reservation and completing, so
        # worker B has a real window to attempt a reclaim.
        with factory() as db:
            begin_sqlite_write_transaction(db)
            record = repo.get(db, "cr-1")
            results["a_owned_at_read"] = record.claimed_by == "worker-a"
            a_read_done.set()
            b_done.wait(timeout=5)
            try:
                repo.transition(
                    db, "cr-1", SettlementRecordState.dispatching.value,
                    provider_metadata={"job": "from-worker-a"},
                )
                repo.clear_claim(db, "cr-1", worker_id="worker-a")
                db.commit()
                results["a_outcome"] = "committed"
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                results["a_outcome"] = type(exc).__name__

    def worker_b() -> None:
        a_read_done.wait(timeout=5)
        try:
            with factory() as db:
                claimed = repo.claim_pending(
                    db, states=[SettlementRecordState.dispatch_pending.value],
                    limit=10, lease_seconds=3600, worker_id="worker-b",
                )
                results["b_claimed"] = len(claimed) == 1
        except Exception:  # noqa: BLE001
            results["b_claimed"] = False
        finally:
            b_done.set()

    t_a = threading.Thread(target=worker_a)
    t_b = threading.Thread(target=worker_b)
    t_a.start()
    t_b.start()
    t_a.join(timeout=10)
    t_b.join(timeout=10)

    # The two outcomes are mutually exclusive: either B's reclaim succeeded
    # (and A's stale outcome must NOT also have been committed on top of
    # it), or A's outcome committed cleanly (and B's reclaim, contending
    # for the same write reservation, did not silently succeed too).
    if results.get("b_claimed"):
        with factory() as db:
            final = repo.get(db, "cr-1")
            assert final.claimed_by == "worker-b"
            assert final.provider_metadata != {"job": "from-worker-a"}
    else:
        assert results.get("a_outcome") == "committed"
        with factory() as db:
            final = repo.get(db, "cr-1")
            assert final.provider_metadata == {"job": "from-worker-a"}
            assert final.claimed_by is None


async def test_requeue_teardown_failures_makes_teardown_failed_retryable(
    session_factory, repo
):
    """teardown_failed is retryable (db.py's state comment, spec.md):
    requeue_teardown_failures and dispatch_pending_teardowns together
    redispatch it within one cycle."""

    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db, "cr-1", SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job": "1"},
        )
        repo.transition(
            db, "cr-1", SettlementRecordState.teardown_failed.value,
            failure_reason="provider_reported_teardown_failure",
        )
        db.commit()

    provider = _StubProvider(
        dispatch_teardown_result=FulfillmentResult(provider_metadata={"teardown_job": "2"})
    )
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(),
    )

    await watchdog.requeue_teardown_failures()
    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.teardown_dispatch_pending.value
        assert record.claimed_by is None

    await watchdog.dispatch_pending_teardowns()
    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.tearing_down.value
        assert record.teardown_provider_metadata == {"teardown_job": "2"}


@pytest.mark.asyncio
async def test_run_cycle_emits_one_structured_diagnostics_event_for_multiple_rows(
    session_factory, repo, caplog
):
    for reservation_id in ("cr-log-1", "cr-log-2"):
        with session_factory() as db:
            repo.schedule(
                db,
                capacity_reservation_id=reservation_id,
                market="vms",
                scheduling_requirements=_requirement(),
                resource=_resource(),
            )
            repo.accept_fulfillment(
                db,
                capacity_reservation_id=reservation_id,
                market="vms",
                fulfillment_request=envelope("vm.fulfillment_request", 1, {}),
            )
            db.commit()

    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({}),
        settings=_settings(),
    )

    caplog.set_level("INFO")
    await watchdog.run_cycle()

    events = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "fulfillment_recovery_diagnostics"
    ]
    assert len(events) == 1
    payload = events[0].recovery_diagnostics
    assert set(payload["per_state"]) == {
        state.value
        for state in (
            SettlementRecordState.dispatch_pending,
            SettlementRecordState.dispatching,
            SettlementRecordState.teardown_dispatch_pending,
            SettlementRecordState.tearing_down,
        )
    }
    assert payload["failed_count"] == 0
    assert payload["teardown_failed_count"] == 0


@pytest.mark.asyncio
async def test_run_cycle_emits_one_zero_value_diagnostics_event_when_empty(
    session_factory, repo, caplog
):
    watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({}),
        settings=_settings(),
    )

    caplog.set_level("INFO")
    await watchdog.run_cycle()

    events = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "fulfillment_recovery_diagnostics"
    ]
    assert len(events) == 1
    payload = events[0].recovery_diagnostics
    assert all(state["total"] == 0 for state in payload["per_state"].values())
    assert all(
        state["oldest_row_age_seconds"] is None
        for state in payload["per_state"].values()
    )


# ---------------------------------------------------------------------------
# Relay port leases are not convergence's to return
#
# A port is returned with its reservation's capacity, by the site ledger's
# release effect (provisioning/compute/tests/integration/test_release.py and
# the ledger's own suite). Convergence's transitions, terminal or not, prove
# nothing about whether a guest is still bound to its tunnel, so none of them
# may release a port.
# ---------------------------------------------------------------------------


def _relay_and_lease(session_factory, *, owner_id="cr-1", port=6100):
    RelaysBase.metadata.create_all(session_factory.kw["bind"])
    with session_factory() as db:
        db.add(
            Relay(
                id="site-a",
                relay_addr="10.0.0.9",
                relay_port=7000,
                vm_port_range_start=6100,
                vm_port_range_count=100,
            )
        )
        db.add(
            RelayPortLease(
                id=f"lease-{owner_id}",
                relay_id="site-a",
                remote_port=port,
                host_id="kvm1",
                owner_kind="fulfillment",
                owner_id=owner_id,
            )
        )
        db.commit()


def _held(session_factory) -> list[int]:
    with session_factory() as db:
        return sorted(
            row.remote_port
            for row in db.query(RelayPortLease)
            .filter(RelayPortLease.released_at.is_(None))
            .all()
        )


def _watchdog(session_factory, repo, provider, **settings):
    return FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=repo,
        provider_registry=ProviderRegistry({"vm.ansible": provider}),
        settings=_settings(**settings),
    )


async def test_a_failed_create_keeps_its_relay_port(session_factory, repo):
    """A playbook that fails partway may leave a guest defined with its tunnel
    bound; the port is held, with the capacity, until an operator verifies."""
    _accepted_row(repo, session_factory)
    _relay_and_lease(session_factory)
    with session_factory() as db:
        repo.transition(db, "cr-1", SettlementRecordState.dispatching.value)
        db.commit()

    await _watchdog(
        session_factory,
        repo,
        _StubProvider(
            status=ProviderStatus(state=ProviderOperationState.failed, detail="provider said no")
        ),
    ).converge_creates()

    with session_factory() as db:
        assert repo.get(db, "cr-1").state == SettlementRecordState.failed.value
    assert _held(session_factory) == [6100]


async def test_a_created_guest_whose_identity_cannot_be_resolved_keeps_its_port(
    session_factory, repo
):
    """The provider reported the create succeeded, so a guest exists even though
    the fulfillment cannot name it and records ``failed``. Releasing here would
    hand a bound port to the next VM."""
    _accepted_row(repo, session_factory)
    _relay_and_lease(session_factory)
    with session_factory() as db:
        repo.transition(db, "cr-1", SettlementRecordState.dispatching.value)
        db.commit()

    await _watchdog(
        session_factory,
        repo,
        _StubProvider(
            status=ProviderStatus(state=ProviderOperationState.succeeded),
            resolve_error=ProviderConfigInvalidError("no resource identity"),
        ),
    ).converge_creates()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert record.state == SettlementRecordState.failed.value
        assert record.failure_reason == "invalid_provisioned_resource_metadata"
    assert _held(session_factory) == [6100]


async def test_a_successful_create_keeps_its_relay_port(session_factory, repo):
    """A created VM is live and its buyer is using that port."""
    _accepted_row(repo, session_factory)
    _relay_and_lease(session_factory)
    with session_factory() as db:
        repo.transition(db, "cr-1", SettlementRecordState.dispatching.value)
        db.commit()

    await _watchdog(
        session_factory,
        repo,
        _StubProvider(
            status=ProviderStatus(state=ProviderOperationState.succeeded),
            resolve_result=("vm-1",),
        ),
    ).converge_creates()

    with session_factory() as db:
        assert repo.get(db, "cr-1").state == SettlementRecordState.active.value
    assert _held(session_factory) == [6100]


# ---------------------------------------------------------------------------
# What reconciliation is allowed to reclaim
#
# The allocator does not decide this: the predicate the deployed worker supplies
# asks whether the lease's reservation is released, the same question the
# release effect answers, so the backstop never returns a port the release
# decision would hold.
# ---------------------------------------------------------------------------


def _released(session_factory, *, state=None):
    SiteBase.metadata.create_all(session_factory.kw["bind"])
    if state is not None:
        with session_factory() as db:
            db.add(CapacityReservation(capacity_reservation_id="cr-1", state=state))
            db.commit()
    return fulfillment_lease_owner_is_released(session_factory)


@pytest.mark.parametrize(
    "state, released",
    [
        ("reserved", False),
        ("leased", False),
        ("releasing", False),
        # Held: the release guard refused, perhaps a failed creation; an
        # operator must verify and force the release.
        ("release_failed", False),
        ("unmanaged", False),
        ("released", True),
        ("force_released", True),
    ],
)
def test_reconciliation_follows_the_reservation(session_factory, state, released):
    assert _released(session_factory, state=state)("fulfillment", "cr-1") is released


def test_a_vanished_reservation_counts_as_released(session_factory):
    """A lease whose reservation is gone is orphaned by definition, and nothing
    else will ever release it."""
    assert _released(session_factory)("fulfillment", "never") is True


def test_a_lease_of_another_kind_is_left_alone(session_factory):
    """This predicate only speaks for reservations' fulfillments. Reporting
    released for an owner kind it cannot inspect would release live tunnels."""
    assert _released(session_factory)("something-else", "x") is False


# ----------------------------------------------------------------------
# Polling a healthy pending operation is spaced by the initial interval,
# not by the failure backoff earlier claims of the row accumulated
# ----------------------------------------------------------------------

# The service's own backoff settings: 5s doubling to a 300s cap, no jitter.
_PRODUCTION_BACKOFF = dict(
    fulfillment_convergence_backoff_initial_seconds=5.0,
    fulfillment_convergence_backoff_multiplier=2.0,
    fulfillment_convergence_backoff_max_seconds=300.0,
    fulfillment_convergence_backoff_jitter_fraction=0.0,
)


class _ScriptedStatusProvider(_StubProvider):
    """Answers each status read from a script; an exception in it is raised."""

    def __init__(self, *statuses, on_read=None, **kwargs):
        super().__init__(**kwargs)
        self.statuses = list(statuses)
        self.reads = 0
        self._on_read = on_read

    async def get_status(self, capacity_reservation_id, resource, provider_metadata):
        self.reads += 1
        if self._on_read is not None:
            self._on_read()
        answer = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        if isinstance(answer, Exception):
            raise answer
        return ProviderStatus(state=answer)


def _row_after_a_long_create(repo, session_factory, state, *, attempts=9):
    """A row in ``state`` whose create took ``attempts`` claims so far.

    For ``dispatching`` the create is still running; for ``tearing_down`` it
    finished and a teardown job was dispatched.
    """
    if state == SettlementRecordState.dispatching.value:
        _accepted_row(repo, session_factory)
        with session_factory() as db:
            repo.transition(
                db, "cr-1", SettlementRecordState.dispatching.value,
                provider_metadata={"create_job_id": "job-1", "operation": "create"},
            )
            repo.get(db, "cr-1").attempt_count = attempts
            db.commit()
        return
    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.transition(
            db, "cr-1", SettlementRecordState.tearing_down.value,
            teardown_provider_metadata={"teardown_job_id": "job-2", "operation": "teardown"},
        )
        repo.get(db, "cr-1").attempt_count = attempts
        db.commit()


def _time_passes(session_factory, seconds: float) -> None:
    """Move the row's claim expiry back by ``seconds``, as if that much time passed."""
    with session_factory() as db:
        record = db.get(SettlementRecord, "cr-1")
        if record.claim_expires_at is not None:
            record.claim_expires_at -= timedelta(seconds=seconds)
        db.commit()


def _claim(session_factory, repo):
    """The row's state, owner, attempt count, and how long its claim is held
    past the process source's instant, which the watchdog stamped it from."""
    with session_factory() as db:
        record = repo.get(db, "cr-1")
        now = injected_time.now_datetime().replace(tzinfo=None)
        held = (
            None if record.claim_expires_at is None
            else (record.claim_expires_at - now).total_seconds()
        )
        return record.state, record.claimed_by, record.attempt_count, held


@pytest.mark.parametrize(
    ("state", "converge", "done"),
    [
        (SettlementRecordState.tearing_down.value, "converge_teardowns",
         SettlementRecordState.torn_down.value),
        (SettlementRecordState.dispatching.value, "converge_creates",
         SettlementRecordState.active.value),
    ],
    ids=["teardown", "create"],
)
async def test_a_healthy_pending_poll_after_a_long_create_is_repeated_within_one_cycle(
    session_factory, repo, state, converge, done, source
):
    """Nine earlier claims must not space the next poll of a healthy operation.

    The pending poll keeps its claim, so a cycle inside it still does not
    poll again, but for the initial interval and with the count of
    consecutive unproductive attempts cleared: one 30-second cycle later the
    finished operation converges, long before a 300-second grace period.
    """
    _row_after_a_long_create(repo, session_factory, state)
    provider = _ScriptedStatusProvider(
        ProviderOperationState.pending, ProviderOperationState.succeeded,
        resolve_result=("vm-42",),
    )
    watchdog = _watchdog(session_factory, repo, provider, **_PRODUCTION_BACKOFF)

    await getattr(watchdog, converge)()

    current, owner, attempts, held = _claim(session_factory, repo)
    assert (current, owner, attempts) == (state, watchdog._worker_id, 0)
    assert 0 < held <= 5.0, f"a healthy pending poll held the row for {held}s"

    await getattr(watchdog, converge)()
    assert provider.reads == 1, "a cycle inside the poll interval polled again"

    _time_passes(session_factory, 30)
    await getattr(watchdog, converge)()

    current, owner, attempts, _ = _claim(session_factory, repo)
    assert (current, owner, attempts) == (done, None, 0)
    assert provider.reads == 2


async def test_an_operation_still_pending_stays_pending_and_is_polled_each_interval(
    session_factory, repo, source
):
    _row_after_a_long_create(repo, session_factory, SettlementRecordState.tearing_down.value)
    provider = _ScriptedStatusProvider(ProviderOperationState.pending)
    watchdog = _watchdog(session_factory, repo, provider, **_PRODUCTION_BACKOFF)

    for _ in range(4):
        await watchdog.converge_teardowns()
        current, _, attempts, held = _claim(session_factory, repo)
        assert current == SettlementRecordState.tearing_down.value
        assert attempts == 0 and 0 < held <= 5.0
        _time_passes(session_factory, 30)

    assert provider.reads == 4


async def test_failed_status_reads_still_back_off_until_a_healthy_read(
    session_factory, repo, source
):
    """Consecutive failures grow the lease; the first healthy read clears the count."""
    _row_after_a_long_create(
        repo, session_factory, SettlementRecordState.tearing_down.value, attempts=0
    )
    provider = _ScriptedStatusProvider(
        RuntimeError("job store unreachable"), RuntimeError("job store unreachable"),
        ProviderOperationState.pending,
    )
    watchdog = _watchdog(session_factory, repo, provider, **_PRODUCTION_BACKOFF)

    leases = []
    for _ in range(2):
        await watchdog.converge_teardowns()
        _, owner, attempts, held = _claim(session_factory, repo)
        assert owner == watchdog._worker_id
        leases.append((attempts, round(held)))
        _time_passes(session_factory, 3600)
    assert leases == [(1, 5), (2, 10)]

    await watchdog.converge_teardowns()
    _, _, attempts, held = _claim(session_factory, repo)
    assert attempts == 0 and 0 < held <= 5.0


async def test_a_pending_read_never_touches_a_claim_another_worker_took_meanwhile(
    session_factory, repo
):
    """A worker whose lease lapsed during its status read leaves the new owner's
    claim, expiry, and attempt count exactly as that owner set them."""
    _row_after_a_long_create(repo, session_factory, SettlementRecordState.tearing_down.value)
    taken_until = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)

    def reclaimed_by_another_worker():
        with session_factory() as db:
            record = repo.get(db, "cr-1")
            record.claimed_by = "worker-b"
            record.claim_expires_at = taken_until
            record.attempt_count = 42
            db.commit()

    provider = _ScriptedStatusProvider(
        ProviderOperationState.pending, on_read=reclaimed_by_another_worker
    )
    watchdog = _watchdog(session_factory, repo, provider, **_PRODUCTION_BACKOFF)

    await watchdog.converge_teardowns()

    with session_factory() as db:
        record = repo.get(db, "cr-1")
        assert (record.claimed_by, record.claim_expires_at, record.attempt_count) == (
            "worker-b", taken_until, 42
        )
        assert record.state == SettlementRecordState.tearing_down.value


async def test_a_dispatched_teardown_starts_its_attempts_afresh(session_factory, repo, source):
    """A phase's outcome clears the count, so a teardown's first status read is
    not leased for the backoff its create accumulated."""
    _active_row_ready_for_teardown(repo, session_factory)
    with session_factory() as db:
        repo.get(db, "cr-1").attempt_count = 9
        db.commit()
    provider = _ScriptedStatusProvider(
        RuntimeError("job store unreachable"),
        dispatch_teardown_result=FulfillmentResult(
            provider_metadata={"teardown_job_id": "job-2", "operation": "teardown"}
        ),
    )
    watchdog = _watchdog(session_factory, repo, provider, **_PRODUCTION_BACKOFF)

    await watchdog.dispatch_pending_teardowns()
    current, owner, attempts, _ = _claim(session_factory, repo)
    assert (current, owner, attempts) == (SettlementRecordState.tearing_down.value, None, 0)

    await watchdog.converge_teardowns()
    _, _, attempts, held = _claim(session_factory, repo)
    assert attempts == 1 and 0 < held <= 5.0
