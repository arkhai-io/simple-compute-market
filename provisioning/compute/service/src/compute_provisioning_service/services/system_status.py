"""The provisioning service's health, status, and version.

Health is the local liveness a Kubernetes probe can afford: the database and
the job processor, with no outbound call. Status is the operator's view: the
storefront's reachability and authentication, whether the lease watchdog,
event delivery and the capacity-reservation watchdog are paused, the
storefront-to-provisioning contract this service speaks, what executes jobs,
and every readiness component composition contributed. Neither discloses a
database URL or a credential.

Framework-free: the system controller binds it.
"""

from __future__ import annotations

import asyncio
import logging
import os
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import httpx
import injected_time

from compute_provisioning import JobExecutorTable
from compute_provisioning_contracts import (
    COMPUTE_PROVISIONING_CONTRACT_VERSION,
    SUPPORTED_COMPUTE_PROVISIONING_MAJOR_VERSIONS,
    ExecutionStatus,
    ExecutorStatus,
    HealthResponse,
    SystemStatusComponent,
    SystemStatusResponse,
    VersionResponse,
)
from market_core import envelope
from market_identity import TrustedIdentitySet
from sqlalchemy import text
from vm_storefront_client import RefusalError, signed_client, unsigned_client

#: The kind of the detail a component carries when its provider failed.
COMPONENT_FAILURE_KIND = "compute_provisioning.status.component_failure"


@dataclass(frozen=True)
class StatusComponentProvider:
    """A readiness component, registered under the name it reports.

    ``collect`` is called on each status read, in a worker thread, because a
    component may run a subprocess or read files. The status service owns the
    boundary around it: a provider that raises, or reports a component under
    another name, is reported as its registered component, not ready, so one
    defective diagnostic degrades status rather than failing it.
    """

    name: str
    collect: Callable[[], SystemStatusComponent]

logger = logging.getLogger(__name__)

_PACKAGE = "arkhai-compute-provisioning-service"


def _read_version() -> str:
    """The installed package's version, else the source tree's, else ``unknown``."""
    try:
        return version(_PACKAGE)
    except PackageNotFoundError:
        pass
    try:
        pyproject = Path(__file__).resolve().parents[3] / "pyproject.toml"
        return str(tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "unknown"


SERVICE_VERSION: str = _read_version()


def _active_profiles() -> list[str]:
    raw = os.environ.get("ACTIVE_PROFILES", "")
    return [profile.strip() for profile in raw.split(",") if profile.strip()]


# What each check's healthy values are. ``unconfigured`` is not a failure: the
# service is simply not pointed at a storefront. A paused or disabled worker is
# an operator's or a test's intent, not a degradation.
_HEALTHY_CHECK_VALUES: dict[str, frozenset[str]] = {
    "storefront": frozenset({"ok", "unconfigured"}),
    "storefront_auth": frozenset({"ok", "unconfigured"}),
    "lease_watchdog": frozenset({"running", "paused", "disabled"}),
    "event_delivery": frozenset({"running", "paused"}),
    "capacity_reservation_watchdog": frozenset({"running", "paused", "disabled"}),
}


def _pause_check(worker: Any) -> str:
    return "paused" if worker.is_paused else "running"


class SystemStatusService:
    """Health, status, and version over the service's composed collaborators.

    ``job_queue_provider`` raises or returns ``None`` before the queue exists.
    ``identity_resolver`` resolves the service's signer and the storefront
    principal it trusts, raising ``RuntimeError`` when they are misconfigured.
    ``components`` are the readiness components composition contributed.
    ``event_delivery`` and ``capacity_reservation_watchdog`` report whether
    each worker's timer is paused. ``storefront_transport`` replaces the network
    to the storefront for a test.
    """

    def __init__(
        self,
        *,
        settings: Any,
        session_factory: Callable[[], Any],
        job_queue_provider: Callable[[], Any],
        lease_lifecycle: Any,
        job_executors: JobExecutorTable,
        components: Sequence[StatusComponentProvider],
        identity_resolver: Callable[[], Any],
        event_delivery: Any,
        capacity_reservation_watchdog: Any,
        storefront_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._job_queue_provider = job_queue_provider
        self._lease_lifecycle = lease_lifecycle
        self._event_delivery = event_delivery
        self._capacity_reservation_watchdog = capacity_reservation_watchdog
        self._job_executors = job_executors
        self._components = tuple(components)
        self._identity_resolver = identity_resolver
        self._storefront_transport = storefront_transport

    def version(self) -> VersionResponse:
        """The service version and the configuration profiles it loaded."""
        return VersionResponse(version=SERVICE_VERSION, active_profiles=_active_profiles())

    def health(self) -> HealthResponse:
        """Local checks only, so a probe never depends on another service."""
        checks: dict[str, str] = {"api": "ok"}
        try:
            with self._session_factory() as db:
                db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error: {type(exc).__name__}"
        try:
            job_queue = self._job_queue_provider()
            alive = job_queue is not None and job_queue.is_alive()
        except Exception:
            alive = False
        checks["job_processor"] = "ok" if alive else "degraded"
        status = "ok" if all(value == "ok" for value in checks.values()) else "degraded"
        return HealthResponse(status=status, checks=checks)

    def execution(self) -> ExecutionStatus:
        """What executes jobs, from the executors composition registered.

        Execution counts as mocked only when executors are composed and every
        one of them is the mock, so a deployment that would run real work
        never reports itself mocked.
        """
        mocked = self._job_executors.mocked_by_offering_mode()
        return ExecutionStatus(
            mocked=bool(mocked) and all(mocked.values()),
            executors=[
                ExecutorStatus(offering_mode=mode, mocked=is_mocked)
                for mode, is_mocked in mocked.items()
            ],
        )

    async def status(self) -> SystemStatusResponse:
        """The operator's view; heavier than health, and never a probe."""
        checks = await self._storefront_checks()
        checks["lease_watchdog"] = self._lease_watchdog_check()
        checks["event_delivery"] = _pause_check(self._event_delivery)
        checks["capacity_reservation_watchdog"] = (
            _pause_check(self._capacity_reservation_watchdog)
            if getattr(self._settings, "capacity_reservation_watchdog_enabled", True)
            else "disabled"
        )
        components = [await self._collect(provider) for provider in self._components]
        checks["execution"] = (
            "ok" if all(component.ready for component in components) else "degraded"
        )
        healthy = all(
            value in _HEALTHY_CHECK_VALUES.get(name, frozenset({"ok"}))
            for name, value in checks.items()
        )
        return SystemStatusResponse(
            status="ok" if healthy else "degraded",
            checks=checks,
            # Reported rather than negotiated, so a fleet can be checked for
            # skew before mutations resume; the service still refuses an
            # unsupported major on each contract route itself.
            provisioning_contract_version=COMPUTE_PROVISIONING_CONTRACT_VERSION,
            provisioning_contract_supported_majors=sorted(
                SUPPORTED_COMPUTE_PROVISIONING_MAJOR_VERSIONS
            ),
            execution=self.execution(),
            components=components,
            time=injected_time.TimeRouteService(injected_time.installed()).status(),
        )

    @staticmethod
    async def _collect(provider: StatusComponentProvider) -> SystemStatusComponent:
        """One component, or its registered name reported failed.

        The failure detail names only the exception's type: a message may carry
        a path or a credential reference, which status must not disclose. The
        full exception is logged.
        """
        try:
            component = await asyncio.to_thread(provider.collect)
        except Exception as exc:
            logger.exception("Readiness component %r failed", provider.name)
            return _failed_component(provider.name, error=type(exc).__name__)
        if component.name != provider.name:
            logger.error(
                "Readiness component %r reported itself as %r",
                provider.name,
                component.name,
            )
            return _failed_component(
                provider.name, error=f"reported as {component.name!r}"
            )
        return component

    def _lease_watchdog_check(self) -> str:
        if not getattr(self._settings, "lease_watchdog_enabled", True):
            return "disabled"
        return "paused" if self._lease_lifecycle.is_paused else "running"

    async def _storefront_checks(self) -> dict[str, str]:
        """The storefront's reachability, then whether this service authenticates to it.

        Authentication uses the service's own signer under the ``service``
        role and verifies the response against the storefront principal this
        service pins. Both reads go through the VM storefront's client, for a
        bare-metal storefront too: neither answer is read into the VM's class.
        """
        storefront_url = str(getattr(self._settings, "storefront_url", "") or "").rstrip("/")
        if not storefront_url:
            return {"storefront": "unconfigured", "storefront_auth": "unconfigured"}

        try:
            async with unsigned_client(
                storefront_url, transport=self._storefront_transport
            ) as storefront:
                health = await storefront.get_health_without_preload_content()
                health.json()  # A 200 that is not JSON is some other server's.
            reachable = "ok"
        except RefusalError as exc:
            reachable = f"http_{exc.status}"
        except Exception as exc:
            reachable = _transport_failure(exc)
        if reachable != "ok":
            return {"storefront": reachable, "storefront_auth": reachable}

        try:
            identity = self._identity_resolver()
        except RuntimeError:
            return {"storefront": "ok", "storefront_auth": "configuration_error"}
        try:
            async with signed_client(
                storefront_url,
                signer=identity.signer,
                role="service",
                trusted=TrustedIdentitySet(identities=(identity.storefront_principal,)),
                transport=self._storefront_transport,
            ) as storefront:
                await storefront.get_system_status_without_preload_content()
            authenticated = "ok"
        except RefusalError as exc:
            authenticated = "unauthorized" if exc.status in (401, 403) else f"http_{exc.status}"
        except Exception as exc:
            authenticated = f"error: {type(exc).__name__}"
        return {"storefront": "ok", "storefront_auth": authenticated}


def _failed_component(name: str, *, error: str) -> SystemStatusComponent:
    return SystemStatusComponent(
        name=name,
        ready=False,
        detail=envelope(COMPONENT_FAILURE_KIND, 1, {"error": error}),
    )


def _transport_failure(exc: Exception) -> str:
    name = type(exc).__name__
    if "Connect" in name or "connection" in str(exc).lower():
        return "unreachable"
    if "Timeout" in name or "timeout" in str(exc).lower():
        return "timeout"
    return f"error: {name}"


__all__ = [
    "COMPONENT_FAILURE_KIND",
    "SERVICE_VERSION",
    "StatusComponentProvider",
    "SystemStatusService",
]
