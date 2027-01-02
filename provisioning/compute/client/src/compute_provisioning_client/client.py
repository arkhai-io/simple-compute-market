"""Typed clients for the compute provisioning family's routes.

``ComputeProvisioningClient`` is async and ``SyncComputeProvisioningClient`` is
sync. Both describe each operation once, as a call spec, and differ only in
sending it, so their public methods are identical. Each covers the routes the
compute family owns, and the provisioning service's own system and identity
routes, and nothing else: a domain, an implementation, or another capability
served by the same service wraps ``authenticated_request`` in its own typed
client and names its route declaration there.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from compute_provisioning_contracts import (
    ConnectivityResult,
    ConvergenceCycleResponse,
    EndpointIdentity,
    EventDeliveriesResponse,
    EventDeliveryCycleResponse,
    EventDestinationResumeResponse,
    EventListResponse,
    FulfillmentAcceptanceResponse,
    FulfillmentRequestBody,
    FulfillmentScheduleRequest,
    FulfillmentScheduleResponse,
    FulfillmentStatusResponse,
    FulfillmentValidationResponse,
    HealthResponse,
    HostCreate,
    HostDefinitionsImportRequest,
    HostDefinitionsImportResponse,
    HostKeyCaptureRequest,
    HostKeyCaptureResponse,
    HostListResponse,
    HostResponse,
    HostUpdate,
    JobCredentialsResponse,
    JobListResponse,
    JobListSort,
    JobLogsResponse,
    JobStatusResponse,
    LeaseCheckResponse,
    LeaseForceRelease,
    LeaseListResponse,
    LeaseReleaseOversight,
    LeaseRetryRelease,
    LeaseState,
    LeaseTermination,
    LeaseView,
    PrincipalRotationResponse,
    ProvisioningRouteContract,
    RelayCreate,
    RelayGrantKeyActivate,
    RelayGrantKeyStage,
    RelayLeaseListResponse,
    RelayListResponse,
    RelayResponse,
    RelayStagedGrantKey,
    RelayTokenRotate,
    RelayUpdate,
    SystemStatusResponse,
    TimeSettingResponse,
    VersionResponse,
    WorkerPauseResponse,
)
from market_core import VersionedEnvelope
from market_identity import EMPTY_BODY, RotationRequest, Signer

from .base import AuthorityTrust, SigningBase
from .errors import (
    ComputeProvisioningError,
    ComputeProvisioningJobError,
    ComputeProvisioningTimeoutError,
)

Route = ProvisioningRouteContract | Mapping[str, Any]


def _same(value: Any) -> Any:
    return value


@dataclass(frozen=True)
class _Call:
    method: str
    path: str
    body: Any = EMPTY_BODY
    query: Mapping[str, Any] | None = None
    parse: Callable[[Any], Any] = _same
    accepted_statuses: Collection[int] = field(default_factory=tuple)


def _model(model: type) -> Callable[[Any], Any]:
    return model.model_validate


def _object(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ComputeProvisioningError("expected a JSON object response")
    return payload


# Fulfillment.


def _schedule(request: FulfillmentScheduleRequest) -> _Call:
    return _Call("POST", "/api/v1/fulfillment/schedule", request, parse=_model(FulfillmentScheduleResponse))


def _validate(body: FulfillmentRequestBody) -> _Call:
    return _Call("POST", "/api/v1/fulfillment/validate", body, parse=_model(FulfillmentValidationResponse))


def _begin(body: FulfillmentRequestBody) -> _Call:
    return _Call("POST", "/api/v1/fulfillment/begin", body, parse=_model(FulfillmentAcceptanceResponse))


def _teardown(fulfillment_id: str) -> _Call:
    return _Call(
        "POST",
        f"/api/v1/fulfillment/{fulfillment_id}/begin-teardown",
        {},
        parse=_model(FulfillmentAcceptanceResponse),
    )


def _status(fulfillment_id: str) -> _Call:
    return _Call("GET", f"/api/v1/fulfillment/{fulfillment_id}/status", parse=_model(FulfillmentStatusResponse))


def _result(fulfillment_id: str) -> _Call:
    return _Call(
        "GET",
        f"/api/v1/fulfillment/{fulfillment_id}/result",
        parse=VersionedEnvelope[dict[str, Any]].model_validate,
    )


def _endpoint_identity(fulfillment_id: str) -> _Call:
    return _Call(
        "GET",
        f"/api/v1/fulfillment/{fulfillment_id}/endpoint-identity",
        parse=VersionedEnvelope[EndpointIdentity].model_validate,
    )


# Leases.


def _get_lease(capacity_reservation_id: str) -> _Call:
    return _Call("GET", f"/api/v1/contract/leases/{capacity_reservation_id}", parse=_model(LeaseView))


def _list_leases(status: LeaseState | None, offering_mode: str | None) -> _Call:
    return _Call(
        "GET",
        "/api/v1/contract/leases",
        query={
            "status": status.value if status is not None else None,
            "offering_mode": offering_mode,
        },
        parse=_model(LeaseListResponse),
    )


def _lease_action(capacity_reservation_id: str, action: str, body: Any) -> _Call:
    return _Call(
        "POST",
        f"/api/v1/contract/leases/{capacity_reservation_id}/{action}",
        body,
        parse=_model(LeaseView),
    )


# Jobs.


def _list_jobs(
    status: str | None,
    offset: int,
    limit: int,
    capacity_reservation_id: str | None,
    sort: str,
) -> _Call:
    return _Call(
        "GET",
        "/api/v1/jobs/",
        query={
            "offset": offset,
            "limit": limit,
            "status": status,
            "capacity_reservation_id": capacity_reservation_id,
            "sort": sort,
        },
        parse=_model(JobListResponse),
    )


def _get_job(job_id: str) -> _Call:
    return _Call("GET", f"/api/v1/jobs/{job_id}", parse=_model(JobStatusResponse))


def _job_credentials(job_id: str) -> _Call:
    return _Call("GET", f"/api/v1/jobs/{job_id}/credentials", parse=_model(JobCredentialsResponse))


def _job_logs(job_id: str) -> _Call:
    return _Call("GET", f"/api/v1/jobs/{job_id}/logs", parse=_model(JobLogsResponse))


def _cancel_job(job_id: str) -> _Call:
    return _Call("POST", f"/api/v1/jobs/{job_id}/cancel", {}, parse=_object)


# Hosts.


def _list_hosts(search: str | None, include_disabled: bool) -> _Call:
    return _Call(
        "GET",
        "/api/v1/hosts/",
        query={"search": search or None, "include_disabled": True if include_disabled else None},
        parse=_model(HostListResponse),
    )


def _get_host(host_id: str) -> _Call:
    return _Call("GET", f"/api/v1/hosts/{host_id}", parse=_model(HostResponse))


def _register_host(body: HostCreate) -> _Call:
    return _Call("POST", "/api/v1/hosts/", body, parse=_model(HostResponse))


def _update_host(host_id: str, body: HostUpdate) -> _Call:
    # An update sends exactly the fields its caller set: an explicit
    # ``pool_id=None`` unplaces the host, so it must reach the service as
    # ``null``, where the shared serialization drops every null as unset.
    payload = body.model_dump(mode="json", exclude_unset=True)
    return _Call("PUT", f"/api/v1/hosts/{host_id}", payload, parse=_model(HostResponse))


def _set_host_enabled(host_id: str, enabled: bool) -> _Call:
    action = "enable" if enabled else "disable"
    return _Call("POST", f"/api/v1/hosts/{host_id}/{action}", {}, parse=_model(HostResponse))


def _connectivity(host_id: str) -> _Call:
    return _Call("GET", f"/api/v1/hosts/{host_id}/connectivity", parse=_model(ConnectivityResult))


def _text(payload: Any) -> str:
    # A YAML document is never JSON in block style, so the transport hands it
    # over as the text it was signed as.
    if not isinstance(payload, str):
        raise ComputeProvisioningError("expected a text response")
    return payload


def _capture_host_key(host_id: str, fingerprint: str, replace: bool) -> _Call:
    return _Call(
        "POST",
        f"/api/v1/hosts/{host_id}/host-keys/capture",
        HostKeyCaptureRequest(fingerprint=fingerprint, replace=replace),
        parse=_model(HostKeyCaptureResponse),
    )


def _export_hosts() -> _Call:
    return _Call("GET", "/api/v1/hosts/definitions/export", parse=_text)


def _host_definitions_import_response(payload: Any) -> HostDefinitionsImportResponse:
    # A refused import answers 422 with the same response under ``detail``; a
    # 422 whose detail is not that response is the service refusing the
    # request itself, and is raised.
    body = _object(payload)
    if "detail" in body:
        detail = body["detail"]
        if not isinstance(detail, dict) or "applied" not in detail:
            raise ComputeProvisioningError(str(detail), status_code=422)
        body = detail
    return HostDefinitionsImportResponse.model_validate(body)


def _import_host_definitions(yaml_text: str, validate_only: bool) -> _Call:
    return _Call(
        "POST",
        "/api/v1/hosts/definitions/import",
        HostDefinitionsImportRequest(yaml_text=yaml_text, validate_only=validate_only),
        parse=_host_definitions_import_response,
        accepted_statuses=(422,),
    )


# Relays.


def _list_relays() -> _Call:
    return _Call("GET", "/api/v1/relays/", parse=_model(RelayListResponse))


def _create_relay(body: RelayCreate) -> _Call:
    return _Call("POST", "/api/v1/relays/", body, parse=_model(RelayResponse))


def _get_relay(relay_id: str) -> _Call:
    return _Call("GET", f"/api/v1/relays/{relay_id}", parse=_model(RelayResponse))


def _update_relay(relay_id: str, body: RelayUpdate) -> _Call:
    # An update sends exactly the fields its caller set: an explicit
    # ``label=None`` clears the label, so it must reach the service as
    # ``null``, where the shared serialization drops every null as unset.
    payload = body.model_dump(mode="json", exclude_unset=True)
    return _Call("PATCH", f"/api/v1/relays/{relay_id}", payload, parse=_model(RelayResponse))


def _rotate_relay_token(relay_id: str, body: RelayTokenRotate) -> _Call:
    return _Call("POST", f"/api/v1/relays/{relay_id}/token", body, parse=_model(RelayResponse))


def _set_relay_enabled(relay_id: str, enabled: bool) -> _Call:
    action = "enable" if enabled else "disable"
    return _Call("POST", f"/api/v1/relays/{relay_id}/{action}", {}, parse=_model(RelayResponse))


def _relay_leases(relay_id: str) -> _Call:
    return _Call("GET", f"/api/v1/relays/{relay_id}/leases", parse=_model(RelayLeaseListResponse))


def _stage_relay_grant_key(relay_id: str, body: RelayGrantKeyStage) -> _Call:
    # The supplied key is a secret value, which a model serialization masks,
    # so the body is built from the value itself.
    payload: dict[str, Any] = {}
    if body.private_key is not None:
        payload["private_key"] = body.private_key.get_secret_value()
    return _Call(
        "POST",
        f"/api/v1/relays/{relay_id}/grant-keys/stage",
        payload,
        parse=_model(RelayStagedGrantKey),
    )


def _activate_relay_grant_key(relay_id: str, body: RelayGrantKeyActivate) -> _Call:
    return _Call(
        "POST",
        f"/api/v1/relays/{relay_id}/grant-keys/activate",
        body,
        parse=_model(RelayResponse),
    )


# The service's system and identity routes.


# A degraded health or status answers 503 with the same body, which a caller
# reads rather than receives as an error: it says what is degraded.
_DEGRADED = (503,)


def _system_health() -> _Call:
    return _Call(
        "GET", "/api/v1/system/health", parse=_model(HealthResponse), accepted_statuses=_DEGRADED
    )


def _system_status() -> _Call:
    return _Call(
        "GET",
        "/api/v1/system/status",
        parse=_model(SystemStatusResponse),
        accepted_statuses=_DEGRADED,
    )


def _lease_check() -> _Call:
    return _Call(
        "POST", "/api/v1/system/check-leases", {}, parse=_model(LeaseCheckResponse)
    )


def _convergence_cycle(step: str) -> _Call:
    return _Call(
        "POST", f"{_CONVERGENCE}/{step}", {}, parse=_model(ConvergenceCycleResponse)
    )


def _worker_pause(path: str) -> _Call:
    return _Call("POST", path, {}, parse=_model(WorkerPauseResponse))


def _list_events(
    kind: str | None,
    severity: str | None,
    subject: str | None,
    reference: str | None,
    after: int | None,
    limit: int,
) -> _Call:
    return _Call(
        "GET",
        "/api/v1/events",
        query={
            "kind": kind,
            "severity": severity,
            "subject": subject,
            "reference": reference,
            "after": after,
            "limit": limit,
        },
        parse=_model(EventListResponse),
    )


def _event_deliveries() -> _Call:
    return _Call("GET", "/api/v1/events/deliveries", parse=_model(EventDeliveriesResponse))


def _resume_event_destination(destination: str, consumer: str | None) -> _Call:
    return _Call(
        "POST",
        f"/api/v1/events/destinations/{destination}/resume",
        {"consumer": consumer},
        parse=_model(EventDestinationResumeResponse),
    )


def _event_delivery_cycle() -> _Call:
    return _Call(
        "POST", f"{_EVENT_DELIVERY}/run-cycle", {}, parse=_model(EventDeliveryCycleResponse)
    )


def _set_time(now: int) -> _Call:
    # ``now`` is sent as given: the service alone judges the value, refusing
    # anything but an integer instant (422 ``invalid_time``) and an instant
    # earlier than its own (409 ``time_moves_forward``).
    return _Call(
        "POST", "/api/v1/system/time", {"now": now}, parse=_model(TimeSettingResponse)
    )


def _version() -> _Call:
    return _Call("GET", "/api/v1/system/version", parse=_model(VersionResponse))


def _rotate(role: str, rotation: RotationRequest) -> _Call:
    if role not in {"admin", "seller"}:
        raise ValueError("role must be 'admin' or 'seller'")
    return _Call(
        "POST",
        f"/api/v1/identity/rotations/{role}",
        rotation,
        parse=_model(PrincipalRotationResponse),
    )


_CONVERGENCE = "/api/v1/system/fulfillment-convergence"
_LEASE_WATCHDOG = "/api/v1/system/lease-watchdog"
_EVENT_DELIVERY = "/api/v1/system/event-delivery"
_CAPACITY_RESERVATION_WATCHDOG = "/api/v1/system/capacity-reservation-watchdog"
_TERMINAL_FAILURES = frozenset({"failed", "cancelled"})


def _job_outcome(job: JobStatusResponse, job_id: str) -> bool:
    """True once the job succeeded; raises once it failed or was cancelled."""
    if job.status == "succeeded":
        return True
    if job.status in _TERMINAL_FAILURES:
        raise ComputeProvisioningJobError(
            f"job {job_id} {job.status}: {job.error or 'no error recorded'}"
        )
    return False


class ComputeProvisioningClientProtocol(Protocol):
    """What a storefront calls on the family client."""

    async def get_lease(self, capacity_reservation_id: str, *, request_id: str | None = None) -> LeaseView: ...
    async def list_leases(
        self,
        *,
        status: LeaseState | None = None,
        offering_mode: str | None = None,
        request_id: str | None = None,
    ) -> LeaseListResponse: ...
    async def terminate_lease(
        self, capacity_reservation_id: str, request: LeaseTermination, *, request_id: str | None = None
    ) -> LeaseView: ...
    async def release_lease_oversight(
        self, capacity_reservation_id: str, request: LeaseReleaseOversight, *, request_id: str | None = None
    ) -> LeaseView: ...
    async def retry_lease_release(
        self, capacity_reservation_id: str, request: LeaseRetryRelease, *, request_id: str | None = None
    ) -> LeaseView: ...
    async def force_release_lease(
        self, capacity_reservation_id: str, request: LeaseForceRelease, *, request_id: str | None = None
    ) -> LeaseView: ...
    async def rotate_trusted_principal(
        self, role: str, rotation: RotationRequest, *, request_id: str | None = None
    ) -> PrincipalRotationResponse: ...
    async def schedule_resource(
        self, request: FulfillmentScheduleRequest, *, request_id: str | None = None
    ) -> FulfillmentScheduleResponse: ...
    async def validate_fulfillment(
        self, body: FulfillmentRequestBody, *, request_id: str | None = None
    ) -> FulfillmentValidationResponse: ...
    async def begin_fulfillment(
        self, body: FulfillmentRequestBody, *, request_id: str | None = None
    ) -> FulfillmentAcceptanceResponse: ...
    async def begin_fulfillment_teardown(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> FulfillmentAcceptanceResponse: ...
    async def get_fulfillment_status(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> FulfillmentStatusResponse: ...
    async def get_fulfillment_result(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> VersionedEnvelope[dict[str, Any]]: ...
    async def get_fulfillment_endpoint_identity(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> VersionedEnvelope[EndpointIdentity]: ...


class ComputeProvisioningClient(SigningBase):
    """Authenticated async client for the compute provisioning family's routes."""

    def __init__(
        self,
        base_url: str,
        signer: Signer,
        caller_role: str,
        expected_authorities: AuthorityTrust,
        *,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        max_timestamp_skew: int = 300,
    ) -> None:
        super().__init__(
            base_url, signer, caller_role, expected_authorities, max_timestamp_skew=max_timestamp_skew
        )
        self._client = httpx.AsyncClient(base_url=self._base_url, timeout=timeout, transport=transport)

    async def __aenter__(self) -> "ComputeProvisioningClient":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    async def authenticated_request(
        self,
        method: str,
        path: str,
        body: Any = EMPTY_BODY,
        *,
        query: Mapping[str, Any] | None = None,
        files: Any = None,
        data: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        route: Route | None = None,
        accepted_statuses: Collection[int] = (),
    ) -> Any:
        """Send one signed request and return its verified response body.

        The transport other owners' typed clients wrap: ``route`` names the
        declaration of a route this client has no method for, and without it
        the path resolves against the family's own routes. A multipart request
        (``files``, ``data``) is signed over the exact bytes sent. The answer
        must verify against the request and an expected authority; a status outside 2xx and
        ``accepted_statuses`` then raises ``ComputeProvisioningError``.
        """
        signed = self.build(
            self._client.build_request,
            method,
            path,
            body,
            query=query,
            files=files,
            data=data,
            request_id=request_id,
            route=route,
        )
        response = await self._client.send(signed.request)
        return self.finish(response, signed, accepted_statuses=accepted_statuses)

    async def _run(self, call: _Call, request_id: str | None) -> Any:
        return call.parse(
            await self.authenticated_request(
                call.method,
                call.path,
                call.body,
                query=call.query,
                request_id=request_id,
                accepted_statuses=call.accepted_statuses,
            )
        )

    # Fulfillment.

    async def schedule_resource(
        self, request: FulfillmentScheduleRequest, *, request_id: str | None = None
    ) -> FulfillmentScheduleResponse:
        return await self._run(_schedule(request), request_id)

    async def validate_fulfillment(
        self, body: FulfillmentRequestBody, *, request_id: str | None = None
    ) -> FulfillmentValidationResponse:
        """Ask whether this request would be accepted, without accepting it.

        Every rejection acceptance performs still runs; nothing durable is
        written and nothing is acquired.
        """
        return await self._run(_validate(body), request_id)

    async def begin_fulfillment(
        self, body: FulfillmentRequestBody, *, request_id: str | None = None
    ) -> FulfillmentAcceptanceResponse:
        return await self._run(_begin(body), request_id)

    async def begin_fulfillment_teardown(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> FulfillmentAcceptanceResponse:
        return await self._run(_teardown(fulfillment_id), request_id)

    async def get_fulfillment_status(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> FulfillmentStatusResponse:
        return await self._run(_status(fulfillment_id), request_id)

    async def get_fulfillment_result(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> VersionedEnvelope[dict[str, Any]]:
        return await self._run(_result(fulfillment_id), request_id)

    async def get_fulfillment_endpoint_identity(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> VersionedEnvelope[EndpointIdentity]:
        """The host keys each endpoint of an active fulfillment presents, as a
        ``compute.endpoint-identity`` envelope.

        Refused with status 404 for a fulfillment that is unknown, not active, or
        recorded no identity: a caller requiring the record fails closed on it.
        """
        return await self._run(_endpoint_identity(fulfillment_id), request_id)

    # Leases.

    async def get_lease(
        self, capacity_reservation_id: str, *, request_id: str | None = None
    ) -> LeaseView:
        return await self._run(_get_lease(capacity_reservation_id), request_id)

    async def list_leases(
        self,
        *,
        status: LeaseState | None = None,
        offering_mode: str | None = None,
        request_id: str | None = None,
    ) -> LeaseListResponse:
        """Every lease at the site, filtered by status and offering mode (administrator)."""
        return await self._run(_list_leases(status, offering_mode), request_id)

    async def release_lease_oversight(
        self, capacity_reservation_id: str, request: LeaseReleaseOversight, *, request_id: str | None = None
    ) -> LeaseView:
        """Hand a leased reservation to an operator (administrator)."""
        return await self._run(
            _lease_action(capacity_reservation_id, "release-oversight", request), request_id
        )

    async def terminate_lease(
        self, capacity_reservation_id: str, request: LeaseTermination, *, request_id: str | None = None
    ) -> LeaseView:
        return await self._run(_lease_action(capacity_reservation_id, "terminate", request), request_id)

    async def retry_lease_release(
        self, capacity_reservation_id: str, request: LeaseRetryRelease, *, request_id: str | None = None
    ) -> LeaseView:
        return await self._run(_lease_action(capacity_reservation_id, "retry-release", request), request_id)

    async def force_release_lease(
        self, capacity_reservation_id: str, request: LeaseForceRelease, *, request_id: str | None = None
    ) -> LeaseView:
        return await self._run(_lease_action(capacity_reservation_id, "force-release", request), request_id)

    # Jobs.

    async def list_jobs(
        self,
        *,
        status: str | None = None,
        offset: int = 0,
        limit: int = 20,
        capacity_reservation_id: str | None = None,
        sort: JobListSort = "created_at_desc",
        request_id: str | None = None,
    ) -> JobListResponse:
        return await self._run(_list_jobs(status, offset, limit, capacity_reservation_id, sort), request_id)

    async def get_job(self, job_id: str, *, request_id: str | None = None) -> JobStatusResponse:
        return await self._run(_get_job(job_id), request_id)

    async def get_job_credentials(
        self, job_id: str, *, request_id: str | None = None
    ) -> JobCredentialsResponse:
        return await self._run(_job_credentials(job_id), request_id)

    async def get_job_logs(self, job_id: str, *, request_id: str | None = None) -> JobLogsResponse:
        return await self._run(_job_logs(job_id), request_id)

    async def cancel_job(self, job_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        return await self._run(_cancel_job(job_id), request_id)

    async def poll_until_complete(
        self, job_id: str, *, timeout: float = 600.0, poll_interval: float = 2.0
    ) -> JobStatusResponse:
        """Re-read a job until it succeeds; raise once it fails, is cancelled, or the deadline passes."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            job = await self.get_job(job_id)
            if _job_outcome(job, job_id):
                return job
            if loop.time() >= deadline:
                raise ComputeProvisioningTimeoutError(
                    f"job {job_id} did not finish within {timeout}s (status {job.status})"
                )
            await asyncio.sleep(poll_interval)

    # Hosts.

    async def list_hosts(
        self,
        *,
        search: str | None = None,
        include_disabled: bool = False,
        request_id: str | None = None,
    ) -> HostListResponse:
        return await self._run(_list_hosts(search, include_disabled), request_id)

    async def get_host(self, host_id: str, *, request_id: str | None = None) -> HostResponse:
        return await self._run(_get_host(host_id), request_id)

    async def register_host(self, body: HostCreate, *, request_id: str | None = None) -> HostResponse:
        return await self._run(_register_host(body), request_id)

    async def update_host(
        self, host_id: str, body: HostUpdate, *, request_id: str | None = None
    ) -> HostResponse:
        return await self._run(_update_host(host_id, body), request_id)

    async def enable_host(self, host_id: str, *, request_id: str | None = None) -> HostResponse:
        return await self._run(_set_host_enabled(host_id, True), request_id)

    async def disable_host(self, host_id: str, *, request_id: str | None = None) -> HostResponse:
        return await self._run(_set_host_enabled(host_id, False), request_id)

    async def check_connectivity(
        self, host_id: str, *, request_id: str | None = None
    ) -> ConnectivityResult:
        """Whether the host's connection is reachable; an unreachable host is a result, not an error."""
        return await self._run(_connectivity(host_id), request_id)

    async def capture_host_key(
        self, host_id: str, fingerprint: str, *, replace: bool = False,
        request_id: str | None = None,
    ) -> HostKeyCaptureResponse:
        """Pin the verified fingerprint observed at the registered SSH endpoint."""
        return await self._run(_capture_host_key(host_id, fingerprint, replace), request_id)

    async def export_hosts(self, *, request_id: str | None = None) -> str:
        """The registry as a host definitions document's YAML text, with no secret."""
        return await self._run(_export_hosts(), request_id)

    async def import_host_definitions(
        self, yaml_text: str, *, validate_only: bool = False, request_id: str | None = None
    ) -> HostDefinitionsImportResponse:
        """Reconcile a host definitions document, or with ``validate_only`` report
        what it would do; a refused document is a response, not an error, so its
        caller reads ``applied`` and ``problems``."""
        return await self._run(_import_host_definitions(yaml_text, validate_only), request_id)

    # Relays.

    async def list_relays(self, *, request_id: str | None = None) -> RelayListResponse:
        return await self._run(_list_relays(), request_id)

    async def create_relay(self, body: RelayCreate, *, request_id: str | None = None) -> RelayResponse:
        return await self._run(_create_relay(body), request_id)

    async def get_relay(self, relay_id: str, *, request_id: str | None = None) -> RelayResponse:
        return await self._run(_get_relay(relay_id), request_id)

    async def update_relay(
        self, relay_id: str, body: RelayUpdate, *, request_id: str | None = None
    ) -> RelayResponse:
        return await self._run(_update_relay(relay_id, body), request_id)

    async def rotate_relay_token(
        self, relay_id: str, body: RelayTokenRotate, *, request_id: str | None = None
    ) -> RelayResponse:
        """Replace a relay's admission token; separate from ``update_relay`` deliberately."""
        return await self._run(_rotate_relay_token(relay_id, body), request_id)

    async def set_relay_enabled(
        self, relay_id: str, enabled: bool, *, request_id: str | None = None
    ) -> RelayResponse:
        return await self._run(_set_relay_enabled(relay_id, enabled), request_id)

    async def list_relay_leases(
        self, relay_id: str, *, request_id: str | None = None
    ) -> RelayLeaseListResponse:
        """The ports a relay holds and has released; the administrator's alone."""
        return await self._run(_relay_leases(relay_id), request_id)

    async def stage_relay_grant_key(
        self,
        relay_id: str,
        body: RelayGrantKeyStage | None = None,
        *,
        request_id: str | None = None,
    ) -> RelayStagedGrantKey:
        """Stage a relay's next grant key, supplied or generated; it is not yet active."""
        return await self._run(
            _stage_relay_grant_key(relay_id, body or RelayGrantKeyStage()), request_id
        )

    async def activate_relay_grant_key(
        self,
        relay_id: str,
        body: RelayGrantKeyActivate,
        *,
        request_id: str | None = None,
    ) -> RelayResponse:
        """Make the staged grant key ``body.kid`` names the relay's active one,
        retiring the active one; refused while another key, or none, is staged."""
        return await self._run(_activate_relay_grant_key(relay_id, body), request_id)

    # The service's system and identity routes.

    async def get_health(self) -> HealthResponse:
        """``GET /health``: unauthenticated local liveness."""
        return HealthResponse.model_validate(
            self.unsigned_body(await self._client.get("/health"), accepted_statuses=_DEGRADED)
        )

    async def get_system_health(self, *, request_id: str | None = None) -> HealthResponse:
        return await self._run(_system_health(), request_id)

    async def get_system_status(self, *, request_id: str | None = None) -> SystemStatusResponse:
        """Operational status, including what executes jobs and each readiness component."""
        return await self._run(_system_status(), request_id)

    async def get_version(self, *, request_id: str | None = None) -> VersionResponse:
        return await self._run(_version(), request_id)

    async def check_leases(self, *, request_id: str | None = None) -> LeaseCheckResponse:
        """Run one lease lifecycle cycle now."""
        return await self._run(_lease_check(), request_id)

    async def run_fulfillment_convergence_cycle(
        self, *, request_id: str | None = None
    ) -> ConvergenceCycleResponse:
        return await self._run(_convergence_cycle("run-cycle"), request_id)

    async def advance_fulfillment_convergence_cycle(
        self, *, request_id: str | None = None
    ) -> ConvergenceCycleResponse:
        """One observable advance: the watchdog releases its own claims first; it must be paused."""
        return await self._run(_convergence_cycle("advance-cycle"), request_id)

    async def pause_fulfillment_convergence(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        """Hold convergence's timer; ``at_gate`` says whether it is held yet."""
        return await self._run(_worker_pause(f"{_CONVERGENCE}/pause"), request_id)

    async def resume_fulfillment_convergence(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        return await self._run(_worker_pause(f"{_CONVERGENCE}/resume"), request_id)

    async def pause_lease_watchdog(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        """Hold the lease watchdog's timer; ``at_gate`` says whether it is held yet."""
        return await self._run(_worker_pause(f"{_LEASE_WATCHDOG}/pause"), request_id)

    async def resume_lease_watchdog(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        return await self._run(_worker_pause(f"{_LEASE_WATCHDOG}/resume"), request_id)

    async def list_events(
        self,
        *,
        kind: str | None = None,
        severity: str | None = None,
        subject: str | None = None,
        reference: str | None = None,
        after: int | None = None,
        limit: int = 100,
        request_id: str | None = None,
    ) -> EventListResponse:
        """Recorded events in sequence order, filtered by kind, severity, subject
        or a related reference (``subject`` and ``reference`` as ``<type>:<id>``),
        past ``after``; ``next_after`` reads the next page."""
        return await self._run(
            _list_events(kind, severity, subject, reference, after, limit), request_id
        )

    async def get_event_deliveries(self, *, request_id: str | None = None) -> EventDeliveriesResponse:
        """Every consumer destination's delivery state."""
        return await self._run(_event_deliveries(), request_id)

    async def resume_event_destination(
        self, destination: str, *, consumer: str | None = None, request_id: str | None = None
    ) -> EventDestinationResumeResponse:
        """Resume a parked destination; ``consumer`` names it when two share the name."""
        return await self._run(_resume_event_destination(destination, consumer), request_id)

    async def run_event_delivery_cycle(
        self, *, request_id: str | None = None
    ) -> EventDeliveryCycleResponse:
        """Run one event delivery and pruning cycle now, paused or not."""
        return await self._run(_event_delivery_cycle(), request_id)

    async def pause_event_delivery(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        """Hold the event delivery worker's timer; ``at_gate`` says whether it is held yet."""
        return await self._run(_worker_pause(f"{_EVENT_DELIVERY}/pause"), request_id)

    async def resume_event_delivery(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        return await self._run(_worker_pause(f"{_EVENT_DELIVERY}/resume"), request_id)

    async def run_capacity_reservation_watchdog_cycle(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        """Run one capacity-reservation watchdog cycle now, paused or not: every
        hold past its expiry lapses. Answers the watchdog's pause state."""
        return await self._run(
            _worker_pause(f"{_CAPACITY_RESERVATION_WATCHDOG}/run-cycle"), request_id
        )

    async def pause_capacity_reservation_watchdog(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        """Hold the capacity-reservation watchdog's timer; ``at_gate`` says whether it is held yet."""
        return await self._run(
            _worker_pause(f"{_CAPACITY_RESERVATION_WATCHDOG}/pause"), request_id
        )

    async def resume_capacity_reservation_watchdog(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        return await self._run(
            _worker_pause(f"{_CAPACITY_RESERVATION_WATCHDOG}/resume"), request_id
        )

    async def set_time(self, now: int, *, request_id: str | None = None) -> TimeSettingResponse:
        """Set an injected service's time to ``now``, in Unix seconds.

        Signed at this process's instant, which an injected service admits
        outside the signing skew for this operation alone; a wall-time service
        mounts no such route.
        """
        return await self._run(_set_time(now), request_id)

    async def rotate_trusted_principal(
        self, role: str, rotation: RotationRequest, *, request_id: str | None = None
    ) -> PrincipalRotationResponse:
        return await self._run(_rotate(role, rotation), request_id)


class SyncComputeProvisioningClient(SigningBase):
    """Authenticated sync client for the compute provisioning family's routes."""

    def __init__(
        self,
        base_url: str,
        signer: Signer,
        caller_role: str,
        expected_authorities: AuthorityTrust,
        *,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        max_timestamp_skew: int = 300,
    ) -> None:
        super().__init__(
            base_url, signer, caller_role, expected_authorities, max_timestamp_skew=max_timestamp_skew
        )
        self._client = httpx.Client(base_url=self._base_url, timeout=timeout, transport=transport)

    def __enter__(self) -> "SyncComputeProvisioningClient":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def authenticated_request(
        self,
        method: str,
        path: str,
        body: Any = EMPTY_BODY,
        *,
        query: Mapping[str, Any] | None = None,
        files: Any = None,
        data: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        route: Route | None = None,
        accepted_statuses: Collection[int] = (),
    ) -> Any:
        """Send one signed request; see ``ComputeProvisioningClient.authenticated_request``."""
        signed = self.build(
            self._client.build_request,
            method,
            path,
            body,
            query=query,
            files=files,
            data=data,
            request_id=request_id,
            route=route,
        )
        response = self._client.send(signed.request)
        return self.finish(response, signed, accepted_statuses=accepted_statuses)

    def _run(self, call: _Call, request_id: str | None) -> Any:
        return call.parse(
            self.authenticated_request(
                call.method,
                call.path,
                call.body,
                query=call.query,
                request_id=request_id,
                accepted_statuses=call.accepted_statuses,
            )
        )

    # Fulfillment.

    def schedule_resource(
        self, request: FulfillmentScheduleRequest, *, request_id: str | None = None
    ) -> FulfillmentScheduleResponse:
        return self._run(_schedule(request), request_id)

    def validate_fulfillment(
        self, body: FulfillmentRequestBody, *, request_id: str | None = None
    ) -> FulfillmentValidationResponse:
        """Ask whether a fulfillment request would be accepted, without accepting it.

        Every rejection acceptance performs still runs; nothing durable is written
        and nothing is acquired. A rejected request is a result, not an error: it
        returns ``valid`` false with its ``issues``. A refused call raises
        ``ComputeProvisioningError``.

        See ``ComputeProvisioningClient.validate_fulfillment``.
        """
        return self._run(_validate(body), request_id)

    def begin_fulfillment(
        self, body: FulfillmentRequestBody, *, request_id: str | None = None
    ) -> FulfillmentAcceptanceResponse:
        return self._run(_begin(body), request_id)

    def begin_fulfillment_teardown(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> FulfillmentAcceptanceResponse:
        return self._run(_teardown(fulfillment_id), request_id)

    def get_fulfillment_status(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> FulfillmentStatusResponse:
        return self._run(_status(fulfillment_id), request_id)

    def get_fulfillment_result(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> VersionedEnvelope[dict[str, Any]]:
        return self._run(_result(fulfillment_id), request_id)

    def get_fulfillment_endpoint_identity(
        self, fulfillment_id: str, *, request_id: str | None = None
    ) -> VersionedEnvelope[EndpointIdentity]:
        return self._run(_endpoint_identity(fulfillment_id), request_id)

    # Leases.

    def get_lease(self, capacity_reservation_id: str, *, request_id: str | None = None) -> LeaseView:
        return self._run(_get_lease(capacity_reservation_id), request_id)

    def list_leases(
        self,
        *,
        status: LeaseState | None = None,
        offering_mode: str | None = None,
        request_id: str | None = None,
    ) -> LeaseListResponse:
        """Every lease at the site, filtered by status and offering mode (administrator)."""
        return self._run(_list_leases(status, offering_mode), request_id)

    def release_lease_oversight(
        self, capacity_reservation_id: str, request: LeaseReleaseOversight, *, request_id: str | None = None
    ) -> LeaseView:
        """Hand a leased reservation to an operator (administrator)."""
        return self._run(
            _lease_action(capacity_reservation_id, "release-oversight", request), request_id
        )

    def terminate_lease(
        self, capacity_reservation_id: str, request: LeaseTermination, *, request_id: str | None = None
    ) -> LeaseView:
        return self._run(_lease_action(capacity_reservation_id, "terminate", request), request_id)

    def retry_lease_release(
        self, capacity_reservation_id: str, request: LeaseRetryRelease, *, request_id: str | None = None
    ) -> LeaseView:
        return self._run(_lease_action(capacity_reservation_id, "retry-release", request), request_id)

    def force_release_lease(
        self, capacity_reservation_id: str, request: LeaseForceRelease, *, request_id: str | None = None
    ) -> LeaseView:
        return self._run(_lease_action(capacity_reservation_id, "force-release", request), request_id)

    # Jobs.

    def list_jobs(
        self,
        *,
        status: str | None = None,
        offset: int = 0,
        limit: int = 20,
        capacity_reservation_id: str | None = None,
        sort: JobListSort = "created_at_desc",
        request_id: str | None = None,
    ) -> JobListResponse:
        return self._run(_list_jobs(status, offset, limit, capacity_reservation_id, sort), request_id)

    def get_job(self, job_id: str, *, request_id: str | None = None) -> JobStatusResponse:
        return self._run(_get_job(job_id), request_id)

    def get_job_credentials(self, job_id: str, *, request_id: str | None = None) -> JobCredentialsResponse:
        return self._run(_job_credentials(job_id), request_id)

    def get_job_logs(self, job_id: str, *, request_id: str | None = None) -> JobLogsResponse:
        return self._run(_job_logs(job_id), request_id)

    def cancel_job(self, job_id: str, *, request_id: str | None = None) -> dict[str, Any]:
        return self._run(_cancel_job(job_id), request_id)

    def poll_until_complete(
        self, job_id: str, *, timeout: float = 600.0, poll_interval: float = 2.0
    ) -> JobStatusResponse:
        """Re-read the job every ``poll_interval`` seconds and return it once it succeeds.

        Raises ``ComputeProvisioningJobError`` once the job is ``failed`` or
        ``cancelled``, and ``ComputeProvisioningTimeoutError`` when a read at or past
        ``timeout`` seconds finds it still unfinished; a read that finds it succeeded
        returns it, even past the deadline. The call blocks the thread while it waits.

        See ``ComputeProvisioningClient.poll_until_complete``.
        """
        deadline = time.monotonic() + timeout
        while True:
            job = self.get_job(job_id)
            if _job_outcome(job, job_id):
                return job
            if time.monotonic() >= deadline:
                raise ComputeProvisioningTimeoutError(
                    f"job {job_id} did not finish within {timeout}s (status {job.status})"
                )
            time.sleep(poll_interval)

    # Hosts.

    def list_hosts(
        self,
        *,
        search: str | None = None,
        include_disabled: bool = False,
        request_id: str | None = None,
    ) -> HostListResponse:
        return self._run(_list_hosts(search, include_disabled), request_id)

    def get_host(self, host_id: str, *, request_id: str | None = None) -> HostResponse:
        return self._run(_get_host(host_id), request_id)

    def register_host(self, body: HostCreate, *, request_id: str | None = None) -> HostResponse:
        return self._run(_register_host(body), request_id)

    def update_host(self, host_id: str, body: HostUpdate, *, request_id: str | None = None) -> HostResponse:
        return self._run(_update_host(host_id, body), request_id)

    def enable_host(self, host_id: str, *, request_id: str | None = None) -> HostResponse:
        return self._run(_set_host_enabled(host_id, True), request_id)

    def disable_host(self, host_id: str, *, request_id: str | None = None) -> HostResponse:
        return self._run(_set_host_enabled(host_id, False), request_id)

    def check_connectivity(self, host_id: str, *, request_id: str | None = None) -> ConnectivityResult:
        """Probe the host's connection: whether it authenticated and ran a command.

        An unreachable host is a result, not an error: ``reachable`` is false and
        ``detail`` holds the probe's error. Raises ``ComputeProvisioningError`` for
        an unknown host (404) or a connection kind with no probe (422).

        See ``ComputeProvisioningClient.check_connectivity``.
        """
        return self._run(_connectivity(host_id), request_id)

    def capture_host_key(
        self, host_id: str, fingerprint: str, *, replace: bool = False,
        request_id: str | None = None,
    ) -> HostKeyCaptureResponse:
        """Pin the key the host's registered SSH endpoint presents, if it is ``fingerprint``.

        ``fingerprint`` is one the caller verified independently; the service scans
        the endpoint and pins its key only when the two match. Returns the endpoint
        and its pinned fingerprints. Raises ``ComputeProvisioningError``: 409 with
        ``code`` ``host_key_pinned`` (a key is pinned and ``replace`` is false, or a
        concurrent write pinned one first), ``no_host_key_presented`` or
        ``host_key_mismatch``; 409 with no ``code`` when the host's connection
        changes during the capture; 422 when its connection kind has no host-key
        probe; and 404 for an unknown host.

        See ``ComputeProvisioningClient.capture_host_key``.
        """
        return self._run(_capture_host_key(host_id, fingerprint, replace), request_id)

    def export_hosts(self, *, request_id: str | None = None) -> str:
        """Return the host registry as a host definitions document's YAML text.

        The document holds each host's public fields and no secret. Raises
        ``ComputeProvisioningError`` for a refused call or an answer that is not text.

        See ``ComputeProvisioningClient.export_hosts``.
        """
        return self._run(_export_hosts(), request_id)

    def import_host_definitions(
        self, yaml_text: str, *, validate_only: bool = False, request_id: str | None = None
    ) -> HostDefinitionsImportResponse:
        """Apply a host definitions document, or with ``validate_only`` report what it would do.

        A document with any problem applies nothing and is returned, not raised: the
        caller reads ``applied`` and ``problems``. Registered hosts it does not name
        are left as they are and listed in ``not_named``. Any other refusal, a 422
        that is not an import response included, raises ``ComputeProvisioningError``.

        See ``ComputeProvisioningClient.import_host_definitions``.
        """
        return self._run(_import_host_definitions(yaml_text, validate_only), request_id)

    # Relays.

    def list_relays(self, *, request_id: str | None = None) -> RelayListResponse:
        return self._run(_list_relays(), request_id)

    def create_relay(self, body: RelayCreate, *, request_id: str | None = None) -> RelayResponse:
        return self._run(_create_relay(body), request_id)

    def get_relay(self, relay_id: str, *, request_id: str | None = None) -> RelayResponse:
        return self._run(_get_relay(relay_id), request_id)

    def update_relay(
        self, relay_id: str, body: RelayUpdate, *, request_id: str | None = None
    ) -> RelayResponse:
        return self._run(_update_relay(relay_id, body), request_id)

    def rotate_relay_token(
        self, relay_id: str, body: RelayTokenRotate, *, request_id: str | None = None
    ) -> RelayResponse:
        """Replace a relay's admission token and return the relay.

        Separate from ``update_relay`` deliberately, and with no way to clear the
        token. Raises ``ComputeProvisioningError``: 404 for an unknown relay, 409
        while the relay holds active port leases, 422 for an empty token.

        See ``ComputeProvisioningClient.rotate_relay_token``.
        """
        return self._run(_rotate_relay_token(relay_id, body), request_id)

    def set_relay_enabled(
        self, relay_id: str, enabled: bool, *, request_id: str | None = None
    ) -> RelayResponse:
        return self._run(_set_relay_enabled(relay_id, enabled), request_id)

    def list_relay_leases(
        self, relay_id: str, *, request_id: str | None = None
    ) -> RelayLeaseListResponse:
        """List every port the relay holds or has released, the administrator's alone.

        A released row stays until its port is leased again; no row carries a
        credential. Raises ``ComputeProvisioningError`` (404) for an unknown relay.

        See ``ComputeProvisioningClient.list_relay_leases``.
        """
        return self._run(_relay_leases(relay_id), request_id)

    def stage_relay_grant_key(
        self,
        relay_id: str,
        body: RelayGrantKeyStage | None = None,
        *,
        request_id: str | None = None,
    ) -> RelayStagedGrantKey:
        """Stage a relay's next grant key: the one ``body`` supplies, or one generated.

        Replaces any key already staged; the key is not active until
        ``activate_relay_grant_key``. Returns its ``kid`` and public half. Raises
        ``ComputeProvisioningError``: 404 for an unknown relay, 422 for a malformed
        body or a key the service refuses, whose detail never quotes the key.

        See ``ComputeProvisioningClient.stage_relay_grant_key``.
        """
        return self._run(
            _stage_relay_grant_key(relay_id, body or RelayGrantKeyStage()), request_id
        )

    def activate_relay_grant_key(
        self,
        relay_id: str,
        body: RelayGrantKeyActivate,
        *,
        request_id: str | None = None,
    ) -> RelayResponse:
        """Make the staged grant key ``body.kid`` names the relay's active one.

        The key it replaces as active is retired. Returns the relay. Raises
        ``ComputeProvisioningError``: 404 for an unknown relay, 409 when ``body.kid``
        is not the staged key, another key or none being staged.

        See ``ComputeProvisioningClient.activate_relay_grant_key``.
        """
        return self._run(_activate_relay_grant_key(relay_id, body), request_id)

    # The service's system and identity routes.

    def get_health(self) -> HealthResponse:
        """``GET /health``: unauthenticated local liveness."""
        return HealthResponse.model_validate(
            self.unsigned_body(self._client.get("/health"), accepted_statuses=_DEGRADED)
        )

    def get_system_health(self, *, request_id: str | None = None) -> HealthResponse:
        return self._run(_system_health(), request_id)

    def get_system_status(self, *, request_id: str | None = None) -> SystemStatusResponse:
        """Read operational status, including what executes jobs and each component's readiness.

        A degraded status, answered 503, is returned rather than raised, with
        ``status`` ``degraded``; any other refusal raises ``ComputeProvisioningError``.

        See ``ComputeProvisioningClient.get_system_status``.
        """
        return self._run(_system_status(), request_id)

    def get_version(self, *, request_id: str | None = None) -> VersionResponse:
        return self._run(_version(), request_id)

    def check_leases(self, *, request_id: str | None = None) -> LeaseCheckResponse:
        """Run one lease lifecycle cycle now."""
        return self._run(_lease_check(), request_id)

    def run_fulfillment_convergence_cycle(
        self, *, request_id: str | None = None
    ) -> ConvergenceCycleResponse:
        return self._run(_convergence_cycle("run-cycle"), request_id)

    def advance_fulfillment_convergence_cycle(
        self, *, request_id: str | None = None
    ) -> ConvergenceCycleResponse:
        """Run one convergence cycle that reaches the rows the worker itself has claimed.

        The worker releases its own claims first, so one call is one observable
        advance. Returns the convergence diagnostics before and after the cycle.
        Raises ``ComputeProvisioningError``: 409 unless the convergence timer is
        paused, 503 while the worker is not composed.

        See ``ComputeProvisioningClient.advance_fulfillment_convergence_cycle``.
        """
        return self._run(_convergence_cycle("advance-cycle"), request_id)

    def pause_fulfillment_convergence(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        """Hold fulfillment convergence's timer and return the worker's pause state.

        Explicit cycles still run while it is held. A timer cycle already running
        finishes first, so ``at_gate`` stays false until it has; a caller that needs
        the worker held repeats the pause until ``at_gate`` is true. Raises
        ``ComputeProvisioningError`` (503) while the worker is not composed.

        See ``ComputeProvisioningClient.pause_fulfillment_convergence``.
        """
        return self._run(_worker_pause(f"{_CONVERGENCE}/pause"), request_id)

    def resume_fulfillment_convergence(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        return self._run(_worker_pause(f"{_CONVERGENCE}/resume"), request_id)

    def pause_lease_watchdog(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        """Hold the lease watchdog's timer and return the worker's pause state.

        ``check_leases`` still runs a cycle while it is held. A timer cycle already
        running finishes first, so ``at_gate`` stays false until it has; a caller
        that needs the watchdog held repeats the pause until ``at_gate`` is true.
        Raises ``ComputeProvisioningError`` (503) while the watchdog is not composed.

        See ``ComputeProvisioningClient.pause_lease_watchdog``.
        """
        return self._run(_worker_pause(f"{_LEASE_WATCHDOG}/pause"), request_id)

    def resume_lease_watchdog(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        return self._run(_worker_pause(f"{_LEASE_WATCHDOG}/resume"), request_id)

    def list_events(
        self,
        *,
        kind: str | None = None,
        severity: str | None = None,
        subject: str | None = None,
        reference: str | None = None,
        after: int | None = None,
        limit: int = 100,
        request_id: str | None = None,
    ) -> EventListResponse:
        """Recorded events in sequence order, filtered by kind, severity, subject
        or a related reference (``subject`` and ``reference`` as ``<type>:<id>``),
        past ``after``; ``next_after`` reads the next page."""
        return self._run(
            _list_events(kind, severity, subject, reference, after, limit), request_id
        )

    def get_event_deliveries(self, *, request_id: str | None = None) -> EventDeliveriesResponse:
        """Every consumer destination's delivery state."""
        return self._run(_event_deliveries(), request_id)

    def resume_event_destination(
        self, destination: str, *, consumer: str | None = None, request_id: str | None = None
    ) -> EventDestinationResumeResponse:
        """Resume a parked destination; ``consumer`` names it when two share the name."""
        return self._run(_resume_event_destination(destination, consumer), request_id)

    def run_event_delivery_cycle(
        self, *, request_id: str | None = None
    ) -> EventDeliveryCycleResponse:
        """Run one event delivery and pruning cycle now, paused or not."""
        return self._run(_event_delivery_cycle(), request_id)

    def pause_event_delivery(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        """Hold the event delivery worker's timer; ``at_gate`` says whether it is held yet."""
        return self._run(_worker_pause(f"{_EVENT_DELIVERY}/pause"), request_id)

    def resume_event_delivery(self, *, request_id: str | None = None) -> WorkerPauseResponse:
        return self._run(_worker_pause(f"{_EVENT_DELIVERY}/resume"), request_id)

    def run_capacity_reservation_watchdog_cycle(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        """Run one capacity-reservation watchdog cycle now, paused or not.

        Every hold past its expiry lapses. Returns the watchdog's pause state, not
        what the cycle did. Raises ``ComputeProvisioningError`` (503) while the
        watchdog is not composed.

        See ``ComputeProvisioningClient.run_capacity_reservation_watchdog_cycle``.
        """
        return self._run(
            _worker_pause(f"{_CAPACITY_RESERVATION_WATCHDOG}/run-cycle"), request_id
        )

    def pause_capacity_reservation_watchdog(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        """Hold the capacity-reservation watchdog's timer and return its pause state.

        ``run_capacity_reservation_watchdog_cycle`` still runs a cycle while it is
        held. A timer cycle already running finishes first, so ``at_gate`` stays
        false until it has; a caller that needs the watchdog held repeats the pause
        until ``at_gate`` is true. Raises ``ComputeProvisioningError`` (503) while
        the watchdog is not composed.

        See ``ComputeProvisioningClient.pause_capacity_reservation_watchdog``.
        """
        return self._run(
            _worker_pause(f"{_CAPACITY_RESERVATION_WATCHDOG}/pause"), request_id
        )

    def resume_capacity_reservation_watchdog(
        self, *, request_id: str | None = None
    ) -> WorkerPauseResponse:
        return self._run(
            _worker_pause(f"{_CAPACITY_RESERVATION_WATCHDOG}/resume"), request_id
        )

    def set_time(self, now: int, *, request_id: str | None = None) -> TimeSettingResponse:
        """Set an injected service's time to ``now``, in Unix seconds, and return it.

        Signed at this process's instant, which an injected service admits outside
        the signing skew for this operation alone. Raises ``ComputeProvisioningError``:
        422 ``invalid_time`` for a value that is not an integer instant, 409
        ``time_moves_forward`` for one earlier than the service's own, and 404 from a
        wall-time service, which mounts no such route.

        See ``ComputeProvisioningClient.set_time``.
        """
        return self._run(_set_time(now), request_id)

    def rotate_trusted_principal(
        self, role: str, rotation: RotationRequest, *, request_id: str | None = None
    ) -> PrincipalRotationResponse:
        return self._run(_rotate(role, rotation), request_id)


__all__ = [
    "ComputeProvisioningClient",
    "ComputeProvisioningClientProtocol",
    "SyncComputeProvisioningClient",
]
