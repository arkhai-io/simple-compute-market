"""One quota site's calls, through the credits service's client."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
from apicredits_service_client import CreditsServiceClient, signed_client
from market_identity import Signer, TrustedIdentitySet


def _stated(**members: Any) -> dict[str, Any]:
    return {name: value for name, value in members.items() if value is not None}


class QuotaSite:
    """The capacity calls of the credits service at ``base_url``, each signed as the
    storefront, in the ``seller`` role. A refusal raises the client's ``RefusalError``, and
    a service that does not answer ``httpx.TransportError``."""

    def __init__(
        self,
        base_url: str,
        *,
        signer: Signer,
        trusted: TrustedIdentitySet,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url
        self._client: CreditsServiceClient = signed_client(
            base_url, signer=signer, role="seller", trusted=trusted, transport=transport
        )

    async def snapshot(self) -> list[dict[str, Any]]:
        return (await self._client.snapshot()).to_dict()["resources"]

    async def resource_pool_projection(self) -> dict[str, Any]:
        """The site's resource pools, and the resources in each."""

        return (await self._client.resource_pool_projection()).to_dict()

    async def register_resource(
        self, resource_id: str, *, pool_id: str, resource_type: str, capacity: Mapping[str, int]
    ) -> None:
        """Declare a quota resource. A declaration sent again replaces the one before it."""

        await self._client.register_resource(
            resource_id, {"pool_id": pool_id, "resource_type": resource_type, "capacity": dict(capacity)}
        )

    async def probe(
        self,
        *,
        claim: Mapping[str, Any] | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
    ) -> dict[str, Any] | None:
        matched = await self._client.probe(
            _stated(
                claim=dict(claim or {}),
                lease_start_utc=lease_start_utc,
                lease_duration_seconds=lease_duration_seconds,
            )
        )
        return matched.to_dict()["match"]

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
        placed = await self._client.reserve(
            _stated(
                placement_key=placement_key,
                claim=dict(claim or {}),
                deal_ref=dict(deal_ref or {}),
                ttl_seconds=ttl_seconds,
                lease_start_utc=lease_start_utc,
                lease_duration_seconds=lease_duration_seconds,
            )
        )
        return placed.to_dict()["reservation"]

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
        if not capacity_reservation_id:
            raise ValueError("a commit names the capacity_reservation_id its reserve returned")
        committed = await self._client.commit(
            capacity_reservation_id,
            _stated(
                resource_id=resource_id,
                lease_start_utc=lease_start_utc,
                lease_end_utc=lease_end_utc,
                idempotency_ref=idempotency_ref,
                deal_ref=dict(deal_ref) if deal_ref else None,
                delivery_deadline_seconds=delivery_deadline_seconds,
            ),
        )
        return committed.to_dict()["reservation"]

    async def release(
        self,
        *,
        capacity_reservation_id: str,
        failure_reason: str | None = None,
        failure_message: str | None = None,
    ) -> dict[str, Any] | None:
        released = await self._client.release(
            _stated(
                capacity_reservation_id=capacity_reservation_id,
                failure_reason=failure_reason,
                failure_message=failure_message,
            )
        )
        return released.to_dict()["reservation"]

    async def truncate_lease(
        self, *, capacity_reservation_id: str, lease_end_utc: str
    ) -> dict[str, Any] | None:
        truncated = await self._client.truncate_lease(
            capacity_reservation_id, {"lease_end_utc": lease_end_utc}
        )
        return truncated.to_dict()["reservation"]

    async def activate_lease(self, *, capacity_reservation_id: str) -> dict[str, Any] | None:
        return (await self._client.activate_lease(capacity_reservation_id)).to_dict()["reservation"]

    async def events_after(self, after_version: int, *, limit: int = 500) -> tuple[list[dict[str, Any]], int]:
        page = (await self._client.events_after(after=after_version, limit=limit)).to_dict()
        return page["events"], page["latest_version"]

    async def close(self) -> None:
        await self._client.close()
