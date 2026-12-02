"""Site-authority ledger tables.

Extracted from the VM provisioning service as the shared site-authority
scaffold (docs/development/ARCHITECTURE.md, "Site
authority"): any service hosting a site ledger mounts these tables on
its own engine. The tables' schema is ``market_site.migrations``, which a
migration chain holding the ledger composes, so these mappings are read against
that schema and a column added here needs a migration there.
"""

from __future__ import annotations

import enum
import uuid

import injected_time
from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import declarative_base
from sqlalchemy.sql import func

Base = declarative_base()


class ReservationState(str, enum.Enum):
    """Lifecycle states for a capacity reservation.

    The reservation row is the merged ledger entry the capacity design doc
    calls for: the storefront's hold (``reserved → leased``) and the lease's
    temporal tail (``releasing → released``) are one row, so release happens
    in a local transaction with no cross-service sync. Every state here is
    one a lifecycle transition writes; none is set directly.

    reserved     — capacity held for a deal, not yet committed. May carry
                   a TTL (``hold_expires_at``) for two-phase reserve.
    leased       — committed into an active lease (``lease_end_utc`` set).
    releasing    — lease ended; teardown in flight under ``release_job_id``.
    released             — teardown succeeded and capacity returned to the pool.
    release_failed       — teardown failed/timed out; capacity remains held.
    unmanaged            — lifecycle oversight released; capacity remains held until admin repair.
    force_released       — admin asserted capacity is safe to resell without teardown proof.
    """

    reserved = "reserved"
    leased = "leased"
    releasing = "releasing"
    released = "released"
    release_failed = "release_failed"
    unmanaged = "unmanaged"
    force_released = "force_released"


# States that consume capacity. ``releasing`` still holds the units — the
# workload may not be torn down yet.
HELD_RESERVATION_STATES = (
    ReservationState.reserved.value,
    ReservationState.leased.value,
    ReservationState.releasing.value,
    ReservationState.release_failed.value,
    ReservationState.unmanaged.value,
)



class LeaseEndedEvent(Base):
    """Immutable intended-end events; acknowledgements belong to a separate outbox."""

    __tablename__ = "site_lease_ended_events"
    __table_args__ = (UniqueConstraint("capacity_reservation_id", "transition_key"),)

    event_id = Column(String, primary_key=True)
    capacity_reservation_id = Column(String, nullable=False, index=True)
    transition_key = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)


class CapacityBucket(Base):
    """Provisioning-private per-declaration capacity accounting boundary.

    A bucket carries the currently reservable multidimensional balance for one
    capacity declaration, keyed by its backing resource, whether or not that
    declaration names a host.  Its opaque identity and debit mappings never
    cross the storefront reservation contract.
    """

    __tablename__ = "capacity_buckets"
    __table_args__ = (
        UniqueConstraint("backing_resource_id", name="uq_capacity_buckets_backing_resource"),
    )

    capacity_bucket_id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    backing_resource_id = Column(
        String, nullable=False, index=True,
    )
    pool_id = Column(String, nullable=True, index=True)
    # The host this capacity is delivered through, when there is one. Opaque
    # to the ledger: it is stored and copied into a reservation's
    # ``executor_ref``, never resolved. Unique because one host carries one
    # declaration — a second would sell the same connection twice. Null for
    # capacity with no host, such as logical quota.
    host_id = Column(String, nullable=True, unique=True)
    resource_type = Column(String, nullable=False, default="compute.gpu")
    resource_subtype = Column(String, nullable=True)
    # Mirror of the composition's mirror dimension; null when the
    # declaration does not name that dimension.
    total_units = Column(Integer, nullable=True)
    capacity = Column(JSON, nullable=False, default=dict)
    attributes = Column(JSON, nullable=False, default=dict)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Declarations are listed in the order they last changed, so the change is
    # stamped from the process's time source rather than the database's clock;
    # `created_at` is audit-only and keeps the database default.
    updated_at = Column(
        DateTime(timezone=True),
        default=injected_time.now_datetime,
        onupdate=injected_time.now_datetime,
        server_default=func.now(),
        nullable=False,
    )


class CapacityReservation(Base):
    """A capacity hold and its lease tail, as one ledger row.

    The hold and the lease it becomes are one record, so the lease watchdog
    releases an expired lease by updating this row and emitting events; the
    owning storefront learns of the release from those events.

    deal_ref is the opaque mapping the storefront passed at reserve time
    (listing_id, escrow_uid, owner callback) — the ledger never interprets
    it beyond routing deal-scoped events back to the owning storefront.
    Timestamps are ISO-8601 TEXT; the reservation count per site is small
    enough to compare in Python.
    """

    __tablename__ = "capacity_reservations"

    capacity_reservation_id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    # Null until scheduling persists a concrete assignment. The initial
    # capacity-accounting choice is private to CapacityReservationDebit.
    settlement_resource_id = Column(String, nullable=True, index=True)
    units = Column(Integer, nullable=False, default=1)
    # units mirrors the composition's mirror dimension in ``dimensions`` for
    # payload/caller compatibility; when ``dimensions`` is null the held
    # quantity is ``{<mirror>: units}``.
    dimensions = Column(JSON, nullable=True)
    # The categorical half of the claim this reservation was admitted
    # against, as matched at reserve time. Ledger-owned, never
    # caller-supplied: `deal_ref` is the caller's dict, and a caller that
    # could restate its own constraints here could also relax them.
    #
    # `dimensions` records how much was committed; this records what kind
    # of resource was sold. Without it, scheduling can re-place a deal on
    # any resource with room, because the only constraints surviving
    # admission were the quantitative ones. NULL means a row predating
    # this column, which is a different answer from `{}` ("admitted
    # against no categorical constraint").
    claim_attributes = Column(JSON, nullable=True)
    state = Column(
        String, nullable=False, default=ReservationState.reserved.value, index=True
    )
    deal_ref = Column(JSON, nullable=True)
    escrow_uid = Column(String, nullable=True, index=True)  # lifted from deal_ref
    # The placement key reserve recorded: the placement, under which an exact
    # replay of the reserve returns this row in whatever state it has
    # reached. Unique, because a replay must find one recorded reservation;
    # null for a row no reserve admitted under a key: a resize's replacement,
    # or one recorded before this column.
    placement_key = Column(String, nullable=True, unique=True, index=True)
    # The reserve request a placement key was admitted for — claim, offering
    # mode and lease window as asked — against which a replay is compared.
    # Kept apart from the row's own window, which commit and truncation move
    # after admission, so a replay is judged against what was asked rather
    # than what the lease has since become. Null with no placement key.
    placement_request = Column(JSON, nullable=True)
    hold_expires_at = Column(String, nullable=True)  # TTL soft hold (two-phase reserve)
    offering_mode = Column(String, nullable=True)
    executor_target = Column(String, nullable=True)
    release_job_id = Column(String, nullable=True)
    executor_ref = Column(JSON, nullable=True)
    lease_start_utc = Column(String, nullable=True)
    lease_end_utc = Column(String, nullable=True)
    create_job_id = Column(String, nullable=True)
    failure_reason = Column(String, nullable=True)
    failure_message = Column(Text, nullable=True)
    released_at = Column(String, nullable=True)
    # When the reservation last entered ``releasing``: the start of the release
    # attempt a stalled teardown is timed from, whatever the lease's end.
    release_requested_at = Column(String, nullable=True)
    # When the site recorded that the lease began running against a provisioned
    # resource. Written only by activation, once, from the site's clock; whether
    # a lease is activated is derived from it and stored nowhere else. Null means
    # only that no activation is recorded: a reservation stored before the
    # column existed records none, and that says nothing about delivery.
    activated_at_utc = Column(String, nullable=True)
    # The instant on the site's clock by which an unactivated lease is due,
    # recorded once by its first commit and never rewritten. Null where the
    # commit recorded none: a commit naming no lease end, one carrying no
    # accepted deadline to a pool that resolves none, and every reservation
    # committed before the column existed.
    activation_deadline_utc = Column(String, nullable=True)
    # Reservations are listed, and an escrow's latest held reservation found,
    # in creation order, so creation is stamped from the process's time source;
    # `updated_at` is audit-only.
    created_at = Column(
        DateTime(timezone=True),
        default=injected_time.now_datetime,
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CapacityReservationDebit(Base):
    """Current provisioning-private debit backing one capacity reservation."""

    __tablename__ = "capacity_reservation_debits"
    __table_args__ = (
        UniqueConstraint(
            "capacity_reservation_id", name="uq_capacity_reservation_debits_reservation"
        ),
    )

    capacity_reservation_id = Column(
        String,
        ForeignKey("capacity_reservations.capacity_reservation_id", ondelete="CASCADE"),
        primary_key=True,
    )
    capacity_bucket_id = Column(
        String, ForeignKey("capacity_buckets.capacity_bucket_id", ondelete="RESTRICT"),
        nullable=False, index=True,
    )
    dimensions = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CapacityEvent(Base):
    """Anonymous, versioned capacity-change feed (pull model).

    One row per availability change; ``version`` is the table's
    monotonically increasing rowid, so subscribers detect gaps and resync
    from a snapshot. Rows carry *that* availability changed and where —
    never whose deal caused it (deal context is delivered point-to-point
    to the owning storefront, not broadcast).
    """

    __tablename__ = "capacity_events"

    version = Column(Integer, primary_key=True, autoincrement=True)
    kind = Column(String, nullable=False)  # "reserved"|"committed"|"released"|"lease_truncated"|"capacity_changed"
    resource_id = Column(String, nullable=True, index=True)
    # Signed per-dimension delta, e.g. {"gpu_count": -1, "vcpu": -4} for a
    # reserve, {"gpu_count": 1, "vcpu": 4} for a release.
    # Null for events that don't change held capacity (e.g. "committed",
    # "lease_truncated") or when no dimensional delta is recorded.
    dimensions = Column(JSON, nullable=True)
    # The categorical half of the claim this reservation was admitted
    # against, as matched at reserve time. Ledger-owned, never
    # caller-supplied: `deal_ref` is the caller's dict, and a caller that
    # could restate its own constraints here could also relax them.
    #
    # `dimensions` records how much was committed; this records what kind
    # of resource was sold. Without it, scheduling can re-place a deal on
    # any resource with room, because the only constraints surviving
    # admission were the quantitative ones. NULL means a row predating
    # this column, which is a different answer from `{}` ("admitted
    # against no categorical constraint").
    claim_attributes = Column(JSON, nullable=True)
    # Sent to subscribers on the capacity feed, so the process source's instant
    # rather than the database's clock.
    occurred_at = Column(
        DateTime(timezone=True),
        default=injected_time.now_datetime,
        server_default=func.now(),
        nullable=False,
    )
