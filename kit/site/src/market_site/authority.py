"""Executor-neutral site authority port and ledger adapter."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from eventing import EventDraft

from .lease_observation import LeaseObservation


class SiteAuthorityPort(Protocol):
    """Reservation lifecycle facts consumed by compute orchestration."""

    def list_reservations(self, *, state: str | None = None) -> list[dict[str, Any]]: ...

    def list_time_bounded_reservations_due(self, now: datetime) -> list[dict[str, Any]]: ...

    def get_reservation(self, capacity_reservation_id: str) -> dict[str, Any] | None: ...

    # The lifecycle writes below are conditional transitions: each returns
    # ``None``, having written nothing, when the reservation's current state does
    # not allow it, so a lifecycle acting on a stale read re-reads instead of
    # undoing what an operator or a completed release recorded. ``observed``,
    # what the due read saw of a lease the lifecycle moves out of ``leased``,
    # refuses the transition the same way where the lease differs from it.

    def begin_release(
        self,
        capacity_reservation_id: str,
        *,
        end_context: dict[str, Any] | None = None,
        release_job_id: str,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None: ...

    def record_release_failure(
        self,
        capacity_reservation_id: str,
        *,
        reason: str,
        message: str | None = None,
        release_job_id: str | None = None,
        end_context: dict[str, Any] | None = None,
        event: EventDraft | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None: ...

    def record_release_success(
        self,
        capacity_reservation_id: str,
        *,
        forced: bool = False,
        end_context: dict[str, Any] | None = None,
        reason: str | None = None,
        message: str | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None: ...

    def record_unmanaged(
        self, capacity_reservation_id: str, *, reason: str, message: str | None = None
    ) -> dict[str, Any] | None: ...

    def capacity_events_after(
        self, after_version: int, *, limit: int = 500
    ) -> tuple[list[dict[str, Any]], int]: ...


class SiteAuthorityLedger(Protocol):
    """Persistence operations supplied by the site ledger."""

    def list_reservations(self, *, state: str | None = None) -> list[dict[str, Any]]: ...

    def list_lease_due(self, now: datetime) -> list[dict[str, Any]]: ...

    def get_reservation(self, capacity_reservation_id: str) -> dict[str, Any] | None: ...

    def begin_releasing(
        self,
        capacity_reservation_id: str,
        *,
        end_context: dict[str, Any] | None = None,
        release_job_id: str | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None: ...

    def record_release_failed(
        self,
        capacity_reservation_id: str,
        *,
        reason: str,
        message: str | None = None,
        release_job_id: str | None = None,
        end_context: dict[str, Any] | None = None,
        event: EventDraft | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None: ...

    def release(
        self,
        *,
        capacity_reservation_id: str,
        forced: bool = False,
        end_context: dict[str, Any] | None = None,
        failure_reason: str | None = None,
        failure_message: str | None = None,
        lease_lifecycle: bool = False,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None: ...

    def record_unmanaged(
        self, capacity_reservation_id: str, *, reason: str, message: str | None = None
    ) -> dict[str, Any] | None: ...

    def events_after(
        self, after_version: int, *, limit: int = 500
    ) -> tuple[list[dict[str, Any]], int]: ...


class LedgerSiteAuthority:
    """Adapt the transactional site ledger to :class:`SiteAuthorityPort`."""

    def __init__(self, ledger: SiteAuthorityLedger) -> None:
        self._ledger = ledger

    def list_reservations(self, *, state: str | None = None) -> list[dict[str, Any]]:
        return self._ledger.list_reservations(state=state)

    def list_time_bounded_reservations_due(self, now: datetime) -> list[dict[str, Any]]:
        return self._ledger.list_lease_due(now)

    def get_reservation(self, capacity_reservation_id: str) -> dict[str, Any] | None:
        return self._ledger.get_reservation(capacity_reservation_id)

    def begin_release(
        self,
        capacity_reservation_id: str,
        *,
        end_context: dict[str, Any] | None = None,
        release_job_id: str,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None:
        return self._ledger.begin_releasing(
            capacity_reservation_id,
            release_job_id=release_job_id,
            end_context=end_context,
            observed=observed,
        )

    def record_release_failure(
        self,
        capacity_reservation_id: str,
        *,
        reason: str,
        message: str | None = None,
        release_job_id: str | None = None,
        end_context: dict[str, Any] | None = None,
        event: EventDraft | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None:
        """Record a failed release; refused once an operator or a release won.

        ``event``, the caller's prepared event, is recorded with an accepted
        failure in its transaction, and not at all with a refused one.
        """
        return self._ledger.record_release_failed(
            capacity_reservation_id,
            reason=reason,
            message=message,
            release_job_id=release_job_id,
            end_context=end_context,
            event=event,
            observed=observed,
        )

    def record_release_success(
        self,
        capacity_reservation_id: str,
        *,
        forced: bool = False,
        end_context: dict[str, Any] | None = None,
        reason: str | None = None,
        message: str | None = None,
        observed: LeaseObservation | None = None,
    ) -> dict[str, Any] | None:
        """Free the reservation's capacity; ``None`` if the release guard refuses.

        A forced release is the operator's override and is not guarded.
        """
        return self._ledger.release(
            capacity_reservation_id=capacity_reservation_id,
            forced=forced, end_context=end_context,
            failure_reason=reason,
            failure_message=message,
            lease_lifecycle=True,
            observed=observed,
        )

    def record_unmanaged(
        self, capacity_reservation_id: str, *, reason: str, message: str | None = None
    ) -> dict[str, Any] | None:
        """Hand a ``leased`` reservation to an operator; refused in any other state."""
        return self._ledger.record_unmanaged(
            capacity_reservation_id, reason=reason, message=message
        )

    def capacity_events_after(
        self, after_version: int, *, limit: int = 500
    ) -> tuple[list[dict[str, Any]], int]:
        return self._ledger.events_after(after_version, limit=limit)
