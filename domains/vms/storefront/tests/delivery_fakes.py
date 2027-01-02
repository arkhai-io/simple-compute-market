"""A site and a provisioning service at the delivery path's external boundary.

``DeliverySite`` is an aggregate capacity client over one site's reservation
ledger, and serves as that site's own client inside a capacity runtime:
placement-keyed reserve replay, commit, activation, release and the
reservation listing, an acknowledgement that can be lost after its effect, as
the site does, and a reserve that fails before its effect while the site is
unreachable.
``DeliveryProvisioning`` schedules and begins one fulfillment per reservation
and reports it active with a VM access delivery.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import httpx
from compute_delivery import ProbeObservation
from compute_provisioning_contracts import (
    ENDPOINT_IDENTITY_KIND,
    ENDPOINT_IDENTITY_SCHEMA_VERSION,
    EndpointIdentity,
    FulfillmentAcceptanceResponse,
    FulfillmentScheduleResponse,
    FulfillmentStatusResponse,
    IdentifiedEndpoint,
    LeaseView,
)
from compute_provisioning_contracts.contracts import lease_state_for_reservation_state
from market_core import VersionedEnvelope
from market_signed_http import RefusalError

from tests.fulfillment_fixtures import vm_fulfillment_result


#: The host key a delivered guest presents, as an endpoint identity binds it: an
#: ed25519 public-key line over a fixed blob.
GUEST_HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEB"


def site_refusal(status: int, detail: str) -> RefusalError:
    """The error a site's client raises for a verified refusal."""

    return RefusalError(
        f"refused with HTTP {status}", operation_id="site_call", status=status, body={"detail": detail},
    )


class LostAcknowledgement(httpx.ReadError):
    """The site applied the effect and its answer never arrived."""


class DeliverySite:
    """A site's capacity ledger; ``clock``, wall time unless given, stamps each
    lease's activation, as the site's own clock does."""

    def __init__(self, site_id: str, *, clock: Callable[[], int] | None = None) -> None:
        self.site_id = site_id
        self.clock = clock
        self.site_names = (site_id,)
        self.rows: dict[str, dict[str, Any]] = {}
        self.keys: dict[str, tuple[str, dict[str, Any]]] = {}
        self.lose: dict[str, int] = {}
        #: Each commit's requested window, as sent.
        self.commits: list[tuple[str, str | None, str | None]] = []
        #: On: a reserve fails before its effect, as an unreachable site's does.
        self.unreachable = False

    def _answer(self, operation: str, row: dict[str, Any]) -> dict[str, Any]:
        if self.lose.get(operation, 0) > 0:
            self.lose[operation] -= 1
            raise LostAcknowledgement(f"{operation} acknowledgement lost")
        return {**row, "site": self.site_id}

    def hold(self, reservation_id: str, *, placement_key: str, request: dict[str, Any]) -> None:
        """A hold placed at acceptance, as the site recorded it."""
        self.rows[reservation_id] = {
            "capacity_reservation_id": reservation_id, "state": "reserved", "deal_ref": {},
            "placement_key": placement_key, "lease_start_utc": None, "lease_end_utc": None, "activated_at_utc": None,
        }
        self.keys[placement_key] = (reservation_id, request)

    async def reserve(self, *, placement_key, claim, deal_ref, ttl_seconds=None, lease_start_utc=None,
                      lease_duration_seconds=None, site=None):
        if self.unreachable:
            raise httpx.ConnectError("site unreachable")
        key = placement_key
        request = {"claim": dict(claim), "start": lease_start_utc, "duration": lease_duration_seconds}
        if key in self.keys:
            reservation_id, recorded = self.keys[key]
            if recorded != request:
                raise site_refusal(409, "placement replay changes the request")
            return self._answer("reserve", self.rows[reservation_id])
        reservation_id = f"res-{len(self.rows) + 1}"
        self.rows[reservation_id] = {
            "capacity_reservation_id": reservation_id, "state": "reserved", "deal_ref": dict(deal_ref or {}),
            "placement_key": key,
            "lease_start_utc": None, "lease_end_utc": None, "activated_at_utc": None,
        }
        self.keys[key] = (reservation_id, request)
        return self._answer("reserve", self.rows[reservation_id])

    async def commit(self, *, resource_id, capacity_reservation_id, lease_start_utc=None,
                     lease_end_utc=None, idempotency_ref=None, deal_ref=None,
                     delivery_deadline_seconds=None, site_id=None):
        self.commits.append((capacity_reservation_id, lease_start_utc, lease_end_utc))
        row = self.rows.get(capacity_reservation_id)
        if row is None:
            raise site_refusal(404, "unknown reservation")
        if row["state"] not in ("reserved", "leased"):
            raise site_refusal(409, f"reservation is {row['state']}")
        if row["state"] == "reserved":
            row.update(state="leased", lease_start_utc=lease_start_utc, lease_end_utc=lease_end_utc)
        return self._answer("commit", row)

    async def release(self, *, capacity_reservation_id, failure_reason=None,
                      failure_message=None, site_id=None):
        row = self.rows[capacity_reservation_id]
        row["state"] = "released"
        return self._answer("release", row)

    async def list_reservations(self, *, state=None, escrow_uid=None, request_id=None):
        """The reservations the site holds, filtered as its listing filters them."""
        return [
            {**row, "site": self.site_id} for row in self.rows.values()
            if (state is None or row["state"] == state)
            and (escrow_uid is None or row["deal_ref"].get("escrow_uid") == escrow_uid)
        ]

    async def truncate_lease(self, *, capacity_reservation_id, lease_end_utc, site_id=None):
        row = self.rows[capacity_reservation_id]
        row["lease_end_utc"] = lease_end_utc
        return {**row, "site": self.site_id}

    async def activate_lease(self, *, capacity_reservation_id, site_id=None):
        row = self.rows.get(capacity_reservation_id)
        if row is None:
            raise site_refusal(404, "unknown reservation")
        if row["state"] != "leased":
            raise site_refusal(409, f"reservation is {row['state']}")
        if row["activated_at_utc"] is None:
            now = (
                datetime.fromtimestamp(self.clock(), timezone.utc) if self.clock is not None
                else datetime.now(timezone.utc)
            )
            row["activated_at_utc"] = now.replace(microsecond=0).isoformat()
        return self._answer("activate", row)


class AccessProbeDouble:
    """The delivery check's access probe: what it answers is the test's to set."""

    def __init__(self, *, pinned: bool = True, answer: str = "accepted") -> None:
        self.pinned = pinned
        self.answer = answer
        self.asked: list[dict[str, Any]] = []

    async def probe(self, **question: Any) -> ProbeObservation:
        self.asked.append(question)
        return ProbeObservation(
            server_key_fingerprint="SHA256:guest", pinned=self.pinned, answer=self.answer,
        )


class DeliveryProvisioning:
    """The provisioning service's per-site fulfillment surface."""

    def __init__(self, site: DeliverySite) -> None:
        self.site = site
        self.scheduled: list[str] = []
        self.by_reservation: dict[str, str] = {}
        self.begins: list[Any] = []
        #: Each early teardown requested, by reservation and the reason given.
        self.terminations: list[tuple[str, str | None]] = []
        self.credentials = ({"role": "tenant", "password": "tenant-pw", "key_type": "generated"},)
        #: The delivered endpoint's host keys the endpoint identity binds; none serves a 404.
        self.identity_host_keys: tuple[str, ...] | None = None

    async def get_fulfillment_endpoint_identity(self, fulfillment_id, *, site_id=None):
        if self.identity_host_keys is None:
            raise RuntimeError("404 endpoint_identity_not_recorded")
        reservation = next(
            reservation for reservation, known in self.by_reservation.items() if known == fulfillment_id
        )
        return VersionedEnvelope(
            kind=ENDPOINT_IDENTITY_KIND, schema_version=ENDPOINT_IDENTITY_SCHEMA_VERSION,
            payload=EndpointIdentity(
                fulfillment_id=fulfillment_id, capacity_reservation_id=reservation,
                endpoints=(IdentifiedEndpoint(
                    protocol="ssh", host="203.0.113.10", port=2222, user="tenant1",
                    host_keys=self.identity_host_keys, source="guest_generated_at_create",
                ),),
                recorded_at="2030-01-01T00:00:00+00:00",
            ),
        )

    async def schedule_resource(self, request, *, site_id=None):
        self.scheduled.append(request.capacity_reservation_id)
        return FulfillmentScheduleResponse(
            settlement_resource_id=f"vm-resource-{request.capacity_reservation_id}",
            pool_id="pool", resource_kind="vm", provider="mock",
        )

    async def begin_fulfillment(self, body, *, site_id=None):
        self.begins.append(body)
        reservation_id = body.capacity_reservation_id
        fulfillment_id = self.by_reservation.setdefault(reservation_id, f"ful-{len(self.by_reservation) + 1}")
        return FulfillmentAcceptanceResponse(
            fulfillment_id=fulfillment_id, capacity_reservation_id=reservation_id, state="dispatch_pending",
        )

    async def get_fulfillment_status(self, fulfillment_id, *, capacity_reservation_id=None, site_id=None):
        return FulfillmentStatusResponse(
            fulfillment_id=fulfillment_id, capacity_reservation_id=capacity_reservation_id, state="active",
        )

    async def get_fulfillment_result(self, fulfillment_id, *, capacity_reservation_id=None, site_id=None):
        return vm_fulfillment_result(
            fulfillment_id=fulfillment_id, capacity_reservation_id=capacity_reservation_id,
            credentials=self.credentials,
        )

    async def terminate_lease(self, capacity_reservation_id, *, site_id, reason=None):
        """Accept the teardown request and answer the lease as still leased: the
        site begins tearing it down and confirms its capacity's return later."""
        self.terminations.append((capacity_reservation_id, reason))
        return await self.get_lease(capacity_reservation_id, site_id=site_id)

    async def get_lease(self, capacity_reservation_id, *, site_id):
        row = self.site.rows[capacity_reservation_id]
        return LeaseView(
            capacity_reservation_id=capacity_reservation_id, deal_ref=row["deal_ref"], offering_mode="vm",
            executor_target="host-1", lease_start_utc=row["lease_start_utc"],
            lease_end_utc=row["lease_end_utc"], status=lease_state_for_reservation_state(row["state"]),
        )
