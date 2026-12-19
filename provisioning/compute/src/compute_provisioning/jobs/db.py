"""The job authority's persistence: one row per job, one per credential it produced.

The tables keep their names, ``ansible_jobs`` and ``credentials``. A job row
holds its identity, state, route key (``offering_mode`` and ``executor_action``),
``host_id``, its opaque parameters, retry bookkeeping, the contract identity it
was submitted under if any, the opaque cancellation handle its executor
reported, when its execution started and when it finished, its logs, its
result as a ``ResultEnvelope``, its latest failed attempt's classified
failure as a ``ProvisioningErrorEnvelope``, and a successful create's endpoint
identity as an ``EndpointIdentityReport``. A credential row
holds one ``CredentialEnvelope``. Nothing here interprets a parameter, a
handle, a result, an identity, or a credential.
"""

from __future__ import annotations

import enum
import uuid

import injected_time
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Session, declarative_base, relationship
from sqlalchemy.sql import func

Base = declarative_base()


class JobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


TERMINAL_JOB_STATUSES = frozenset(
    {JobStatus.succeeded.value, JobStatus.failed.value, JobStatus.cancelled.value}
)


class JobRecord(Base):
    __tablename__ = "ansible_jobs"
    __table_args__ = (
        UniqueConstraint(
            "capacity_reservation_id",
            "action_kind",
            "idempotency_key",
            name="uq_ansible_jobs_contract_idempotency",
        ),
    )

    id = Column(String, primary_key=True)
    status = Column(String, nullable=False)
    params = Column(JSON, nullable=False)
    host_id = Column(String, nullable=True, index=True)
    # A ResultEnvelope, as the job's executor reported it.
    result = Column(JSON, nullable=True)
    logs = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    # The latest failed attempt's ProvisioningErrorEnvelope — its class,
    # message, whether it is retryable, and redacted details — beside
    # ``error``, which carries its text. Null while no attempt has failed, once
    # an attempt succeeds, and on a job that failed before failures were kept;
    # a cancellation leaves it, so a job cancelled after a failed attempt keeps
    # that attempt's failure.
    failure = Column(JSON, nullable=True)
    # The endpoint identity a successful create reported, an
    # ``EndpointIdentityReport``, written in the transition to ``succeeded`` and
    # never after; null on every other job and on a create whose run reported
    # none, the migration adding the column leaving every existing row null.
    endpoint_identity = Column(JSON, nullable=True)
    # The opaque cancellation handle the executor reported, returned to it as is.
    execution_handle = Column(JSON, nullable=True)
    # When an executor first reported that the job's execution was starting,
    # committed before it starts anything that can act on the host; a retry
    # keeps the first instant. A failed, uncancelled job recording
    # ``finished_at`` but neither this nor a handle never started an execution.
    # A job with no ``finished_at`` is never so classified, whatever this
    # column holds: its null start is not evidence. See the
    # physical-provisioning specification, "A job records that its execution
    # is starting before it starts".
    execution_started_at = Column(DateTime(timezone=True), nullable=True)
    # When the job reached a terminal status, from the process's time source.
    # A terminal job is never transitioned again, so it is written once. Null
    # on a job not yet finished, or on one whose finish was never recorded.
    finished_at = Column(DateTime(timezone=True), nullable=True)
    retry_count = Column(Integer, default=0, nullable=False)
    max_retries = Column(Integer, default=3, nullable=False)
    next_retry_at = Column(DateTime(timezone=True), nullable=True)
    capacity_reservation_id = Column(String, nullable=True, index=True)
    offering_mode = Column(String, nullable=True)
    # The contract action this job was submitted under, part of its contract
    # identity; for a job submitted without a contract, the action it runs.
    action_kind = Column(String, nullable=True)
    # The action the job's executor runs, which the job is routed by. A
    # contract action may run as a different executor action (a VM teardown
    # runs ``destroy``).
    executor_action = Column(String, nullable=True)
    idempotency_key = Column(String, nullable=True)
    # Jobs are listed in creation order, so creation is stamped from the
    # process's time source rather than the database's clock; `updated_at` is
    # audit-only and keeps the database default.
    created_at = Column(
        DateTime(timezone=True),
        default=injected_time.now_datetime,
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    credentials = relationship(
        "JobCredential", back_populates="job", cascade="all, delete-orphan"
    )


class JobCredential(Base):
    __tablename__ = "credentials"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    job_id = Column(String, ForeignKey("ansible_jobs.id"), nullable=False, index=True)
    # A CredentialEnvelope, as the job's executor reported it.
    envelope = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    job = relationship("JobRecord", back_populates="credentials")


def job_bound_to_reservation(db: Session, capacity_reservation_id: str) -> bool:
    """Whether any job was submitted for this capacity reservation.

    Fulfillment is the only path that binds a job to a reservation, so a
    reservation with none had nothing dispatched for it. Reads through the
    caller's session, so a caller already holding a write transaction asks
    inside it rather than contending for SQLite's writer slot.
    """
    return (
        db.query(JobRecord.id)
        .filter(JobRecord.capacity_reservation_id == capacity_reservation_id)
        .first()
        is not None
    )


__all__ = [
    "Base",
    "JobCredential",
    "JobRecord",
    "JobStatus",
    "TERMINAL_JOB_STATUSES",
    "job_bound_to_reservation",
]
