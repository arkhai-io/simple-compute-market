"""The handlers of the job operations, over the job authority's route services: the
operator's, and those a test observes jobs with under the mock profile."""

from __future__ import annotations

from typing import Any

from compute_provisioning.jobs.route_service import JobRouteService, JobTestRouteService
from compute_provisioning.route_errors import require_composed
from compute_provisioning_contracts import (
    JobCredentialsResponse,
    JobListResponse,
    JobLogsResponse,
    JobStatusResponse,
)
from fastapi import Query

from compute_provisioning_service import container as _container_module


def _engine() -> Any:
    return require_composed(lambda: _container_module.resolved_job_engine, "the job engine")


def _service() -> JobRouteService:
    return JobRouteService(_engine())


def _test_service() -> JobTestRouteService:
    return JobTestRouteService(_engine())


def list_jobs(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    status: str | None = None,
    sort: str = "created_at_desc",
    capacity_reservation_id: str | None = None,
) -> JobListResponse:
    return _service().list_jobs(
        offset=offset,
        limit=limit,
        status=status,
        sort=sort,
        capacity_reservation_id=capacity_reservation_id,
    )


def get_job(job_id: str) -> JobStatusResponse:
    return _service().get_job(job_id)


def get_job_credentials(job_id: str) -> JobCredentialsResponse:
    return _service().get_credentials(job_id)


def get_job_logs(job_id: str) -> JobLogsResponse:
    return _service().get_logs(job_id)


async def cancel_job(job_id: str) -> dict[str, Any]:
    return await _service().cancel_job(job_id)


def get_job_summary() -> dict[str, Any]:
    return _test_service().summary()


async def drain_jobs(timeout: float = 30.0) -> dict[str, Any]:
    return await _test_service().drain(timeout)


async def wait_for_job(job_id: str, timeout: float = 10.0) -> dict[str, Any]:
    return await _test_service().wait(job_id, timeout)
