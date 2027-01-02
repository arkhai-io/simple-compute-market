"""One provisioning service's calls, in the forms a storefront's shared code states."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any, TypeVar

import httpx
from compute_provisioning_contracts import (
    EndpointIdentity,
    FulfillmentAcceptanceResponse,
    FulfillmentRequestBody,
    FulfillmentScheduleRequest,
    FulfillmentScheduleResponse,
    FulfillmentStatusResponse,
    LeaseTermination,
    LeaseView,
)
from market_core import VersionedEnvelope
from market_identity import Signer, TrustedIdentitySet
from market_signed_http import DEFAULT_TIMEOUT_SECONDS, RefusalError
from pydantic import BaseModel

from compute_provisioning_client.generated import models
from compute_provisioning_client.signed import signed_client

_Answer = TypeVar("_Answer")
_Request = TypeVar("_Request", bound=BaseModel)

#: The refusals of a capacity request that a projection older than the site's own explains.
_TOPOLOGY_REFUSALS = frozenset({404, 409, 422})


def _stating(request: type[_Request], **members: Any) -> _Request:
    """A ``request`` stating each member that has a value."""

    return request.model_validate({name: value for name, value in members.items() if value is not None})


def _unanswered_untold(
    trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
) -> TrustedIdentitySet | Callable[[], TrustedIdentitySet]:
    """``trusted``, its failure raised as ``httpx.TransportError``."""

    if not callable(trusted):
        return trusted

    def told() -> TrustedIdentitySet:
        try:
            return trusted()
        except Exception as exc:
            raise httpx.TransportError(f"the principals to trust could not be told: {exc}") from exc

    return told


class ProvisioningSite:
    """The capacity, fulfillment and lease calls a storefront makes of the provisioning
    service at ``base_url``, each signed as the storefront, in the ``seller`` role.

    Capacity answers are mappings of the site's members, in which one the site leaves out
    reads as null where it may be null. Fulfillment and lease answers are the compute
    family's contract classes, which refuse a contract major they do not read. A refusal
    raises the client's ``RefusalError``; a service that does not answer,
    ``httpx.TransportError``; an answer that cannot be decoded, ``httpx.DecodingError``;
    and one whose members the specification does not describe, pydantic's
    ``ValidationError``. A ``trusted`` that fails raises ``httpx.TransportError`` too:
    nothing is sent to a service whose principals its caller cannot tell now, which is as
    if it had not answered.
    """

    def __init__(
        self,
        base_url: str,
        *,
        signer: Signer,
        trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = signed_client(
            base_url, signer=signer, role="seller", trusted=_unanswered_untold(trusted), transport=transport,
            timeout=timeout,
        )
        self._topology_error_handler: Callable[[], Awaitable[None]] | None = None

    async def close(self) -> None:
        await self._client.close()

    # Capacity.

    def set_topology_error_handler(self, handler: Callable[[], Awaitable[None]] | None) -> None:
        """Call ``handler`` after each verified refusal that says the caller's view of the
        site's pools and capacity may be behind the site's own, before it is raised."""

        self._topology_error_handler = handler

    async def _changing(self, call: Awaitable[_Answer]) -> _Answer:
        try:
            return await call
        except RefusalError as refusal:
            if (
                self._topology_error_handler is not None
                and refusal.unverified is None
                and refusal.status in _TOPOLOGY_REFUSALS
            ):
                await self._topology_error_handler()
            raise

    async def snapshot(self) -> list[dict[str, Any]]:
        resources: list[dict[str, Any]] = (await self._client.snapshot()).to_dict()["resources"]
        return resources

    async def resource_pool_projection_version(self) -> dict[str, Any]:
        return (await self._client.resource_pool_projection_version()).to_dict()

    async def resource_pool_projection(self) -> dict[str, Any]:
        return (await self._client.resource_pool_projection()).to_dict()

    async def capacity_bucket_projection_version(self) -> dict[str, Any]:
        return (await self._client.capacity_bucket_projection_version()).to_dict()

    async def capacity_bucket_projection(self) -> dict[str, Any]:
        return (await self._client.capacity_bucket_projection()).to_dict()

    async def probe(
        self,
        *,
        claim: Mapping[str, Any] | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        matched = await self._changing(
            self._client.probe(
                _stating(
                    models.ProbeRequest,
                    claim=dict(claim or {}),
                    lease_start_utc=lease_start_utc,
                    lease_duration_seconds=lease_duration_seconds,
                )
            )
        )
        match: dict[str, Any] | None = matched.to_dict()["match"]
        return match

    async def reserve(
        self,
        *,
        placement_key: str,
        claim: Mapping[str, Any] | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        ttl_seconds: float | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Reserve capacity for the one placement ``placement_key`` names; ``None`` where
        nothing matches the claim. A repeat under the same key answers the reservation the
        site recorded for it, as it now is."""

        placed = await self._changing(
            self._client.reserve(
                _stating(
                    models.ReserveRequest,
                    placement_key=placement_key,
                    claim=dict(claim or {}),
                    deal_ref=dict(deal_ref or {}),
                    ttl_seconds=ttl_seconds,
                    lease_start_utc=lease_start_utc,
                    lease_duration_seconds=lease_duration_seconds,
                )
            )
        )
        reservation: dict[str, Any] | None = placed.to_dict()["reservation"]
        return reservation

    async def commit(
        self,
        *,
        resource_id: str | None = None,
        capacity_reservation_id: str | None = None,
        lease_start_utc: str | None = None,
        lease_end_utc: str | None = None,
        idempotency_ref: str | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        delivery_deadline_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        """Commit a reservation; the reservation as the site recorded it, whose window is
        the first commit's whatever a repeat names."""

        if not capacity_reservation_id:
            raise ValueError("a commit names the capacity_reservation_id its reserve returned")
        committed = await self._changing(
            self._client.commit(
                capacity_reservation_id,
                _stating(
                    models.CommitRequest,
                    resource_id=resource_id,
                    lease_start_utc=lease_start_utc,
                    lease_end_utc=lease_end_utc,
                    idempotency_ref=idempotency_ref,
                    deal_ref=dict(deal_ref) if deal_ref else None,
                    delivery_deadline_seconds=delivery_deadline_seconds,
                ),
            )
        )
        reservation: dict[str, Any] | None = committed.to_dict()["reservation"]
        return reservation

    async def release(
        self,
        *,
        capacity_reservation_id: str,
        failure_reason: str | None = None,
        failure_message: str | None = None,
    ) -> dict[str, Any] | None:
        released = await self._changing(
            self._client.release(
                _stating(
                    models.ReleaseRequest,
                    capacity_reservation_id=capacity_reservation_id,
                    failure_reason=failure_reason,
                    failure_message=failure_message,
                )
            )
        )
        reservation: dict[str, Any] | None = released.to_dict()["reservation"]
        return reservation

    async def truncate_lease(
        self, *, capacity_reservation_id: str, lease_end_utc: str
    ) -> dict[str, Any] | None:
        truncated = await self._changing(
            self._client.truncate_lease(
                capacity_reservation_id, models.TruncateLeaseRequest(lease_end_utc=lease_end_utc)
            )
        )
        reservation: dict[str, Any] | None = truncated.to_dict()["reservation"]
        return reservation

    async def activate_lease(self, *, capacity_reservation_id: str) -> dict[str, Any] | None:
        activated = await self._changing(self._client.activate_lease(capacity_reservation_id))
        reservation: dict[str, Any] | None = activated.to_dict()["reservation"]
        return reservation

    async def get_reservation(self, capacity_reservation_id: str) -> dict[str, Any]:
        reservation: dict[str, Any] = (await self._client.get_reservation(capacity_reservation_id)).to_dict()[
            "reservation"
        ]
        return reservation

    async def list_reservations(
        self, *, state: str | None = None, escrow_uid: str | None = None
    ) -> list[dict[str, Any]]:
        page = await self._client.list_reservations(state=state, escrow_uid=escrow_uid)
        reservations: list[dict[str, Any]] = page.to_dict()["reservations"]
        return reservations

    async def events_after(self, after_version: int, *, limit: int = 500) -> tuple[list[dict[str, Any]], int]:
        page = (await self._client.events_after(after=after_version, limit=limit)).to_dict()
        return page["events"], page["latest_version"]

    # Fulfillment and leases.

    async def schedule_resource(self, request: FulfillmentScheduleRequest) -> FulfillmentScheduleResponse:
        scheduled = await self._client.schedule_resource(
            _stating(models.FulfillmentScheduleRequest, **request.model_dump(mode="json"))
        )
        return FulfillmentScheduleResponse.model_validate(scheduled.to_dict())

    async def begin_fulfillment(self, body: FulfillmentRequestBody) -> FulfillmentAcceptanceResponse:
        accepted = await self._client.begin_fulfillment(
            _stating(models.FulfillmentRequestBody, **body.model_dump(mode="json", exclude_none=True))
        )
        return FulfillmentAcceptanceResponse.model_validate(accepted.to_dict())

    async def begin_fulfillment_teardown(self, fulfillment_id: str) -> FulfillmentAcceptanceResponse:
        accepted = await self._client.begin_fulfillment_teardown(fulfillment_id)
        return FulfillmentAcceptanceResponse.model_validate(accepted.to_dict())

    async def get_fulfillment_status(self, fulfillment_id: str) -> FulfillmentStatusResponse:
        status = await self._client.get_fulfillment_status(fulfillment_id)
        return FulfillmentStatusResponse.model_validate(status.to_dict())

    async def get_fulfillment_result(self, fulfillment_id: str) -> VersionedEnvelope[dict[str, Any]]:
        result = await self._client.get_fulfillment_result(fulfillment_id)
        return VersionedEnvelope[dict[str, Any]].model_validate(result.to_dict())

    async def get_fulfillment_endpoint_identity(
        self, fulfillment_id: str
    ) -> VersionedEnvelope[EndpointIdentity]:
        """The host keys each endpoint of an active fulfillment presents, as a
        ``compute.endpoint-identity`` envelope.

        Refused with status 404 for a fulfillment that is unknown, not active, or
        recorded no identity: a caller requiring the record fails closed on it.
        """
        identity = await self._client.get_fulfillment_endpoint_identity(fulfillment_id)
        return VersionedEnvelope[EndpointIdentity].model_validate(identity.to_dict())

    async def get_lease(self, capacity_reservation_id: str) -> LeaseView:
        lease = await self._client.get_lease(capacity_reservation_id)
        return LeaseView.model_validate(lease.to_dict())

    async def terminate_lease(self, capacity_reservation_id: str, body: LeaseTermination) -> LeaseView:
        """End the lease. Ending one that is already ending answers it as it is."""

        ended = await self._client.terminate_lease(
            capacity_reservation_id, _stating(models.LeaseTermination, **body.model_dump(mode="json"))
        )
        return LeaseView.model_validate(ended.to_dict())
