"""The calls a storefront's shared code states, over the provisioning service's client: what
each sends, the form its answer takes, and when a refusal is a sign of drift.

Over an in-memory transport.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx
import pytest
from compute_provisioning_client import ProvisioningSite, RefusalError
from compute_provisioning_contracts import (
    FulfillmentRequestBody,
    FulfillmentScheduleRequest,
    LeaseState,
    LeaseTermination,
)
from market_core import VersionedEnvelope
from market_identity import TrustedIdentitySet
from provisioning_double import BASE_URL, CALLER, TRUSTED, ProvisioningDouble
from pydantic import ValidationError

RESERVATION: dict[str, Any] = {
    "capacity_reservation_id": "reservation-1",
    "pool_id": "pool-1",
    "host_id": "host-1",
    "executor_target": None,
    "create_job_id": None,
    "release_job_id": None,
    "release_requested_at": None,
    "settlement_resource_id": "host-1",
    "units": 1,
    "dimensions": {"gpu_count": 1},
    "state": "leased",
    "deal_ref": {"negotiation_id": "negotiation-1"},
    "escrow_uid": None,
    "hold_expires_at": None,
    "offering_mode": "vm",
    "lease_start_utc": "2027-01-01T00:00:00Z",
    "lease_end_utc": "2027-01-02T00:00:00Z",
    "claim_attributes": None,
    "failure_reason": None,
    "failure_message": None,
    "released_at": None,
    "activated_at_utc": None,
    "activation_deadline_utc": None,
}
PLACED: dict[str, Any] = {
    "capacity_reservation_id": "reservation-1",
    "settlement_resource_id": "host-1",
    "state": "reserved",
    "hold_expires_at": None,
    "offering_mode": "vm",
    "dimensions": {"gpu_count": 1},
    "allocated_gpu_count": 1,
}
LEASE: dict[str, Any] = {
    "contract_version": "3.0",
    "capacity_reservation_id": "reservation-1",
    "deal_ref": {},
    "offering_mode": "vm",
    "executor_target": "vm-1",
    "lease_start_utc": None,
    "lease_end_utc": "2027-01-02T00:00:00Z",
    "activated_at_utc": None,
    "activation_deadline_utc": None,
    "create_job_id": "job-1",
    "status": "releasing",
    "release_job_id": None,
    "failure_reason": None,
    "failure_message": None,
    "end_reports": [
        {
            "payload": base64.b64encode(b"{}").decode(),
            "signer": CALLER.identity.model_dump(mode="json"),
            "proof": {"scheme": "ed25519", "value": base64.urlsafe_b64encode(bytes(64)).decode().rstrip("=")},
        }
    ],
}


async def test_a_reserve_states_what_its_caller_does_and_answers_what_the_site_placed() -> None:
    service = ProvisioningDouble({"capacity_reserve": {"reservation": PLACED}})
    site = service.site()

    placed = await site.reserve(placement_key="deal-1", claim={"offering_mode": "vm", "units": 1, "region": None})

    assert placed == PLACED
    assert service.body() == {
        "placement_key": "deal-1",
        "claim": {"offering_mode": "vm", "units": 1, "region": None},
        "deal_ref": {},
    }


async def test_a_claim_nothing_matches_places_and_matches_nothing() -> None:
    service = ProvisioningDouble({"capacity_reserve": {"reservation": None}, "capacity_probe": {"match": None}})
    site = service.site()

    assert await site.reserve(placement_key="deal-1") is None
    assert await site.probe(claim={"units": 9}) is None


async def test_a_commit_answers_the_reservation_as_recorded_and_names_one() -> None:
    service = ProvisioningDouble({"capacity_commit": {"reservation": RESERVATION}})
    site = service.site()

    committed = await site.commit(capacity_reservation_id="reservation-1", delivery_deadline_seconds=600)

    assert committed == RESERVATION
    assert service.body() == {"delivery_deadline_seconds": 600}
    with pytest.raises(ValueError, match="capacity_reservation_id"):
        await site.commit(idempotency_ref="0x1")
    assert len(service.sent) == 1


async def test_a_lease_is_truncated_activated_and_released_by_its_reservation() -> None:
    changed = {"reservation": RESERVATION}
    service = ProvisioningDouble(
        {"capacity_truncate_lease": changed, "capacity_activate_lease": changed, "capacity_release": changed}
    )
    site = service.site()

    assert await site.truncate_lease(
        capacity_reservation_id="reservation-1", lease_end_utc="2027-01-01T12:00:00Z"
    ) == RESERVATION
    assert await site.activate_lease(capacity_reservation_id="reservation-1") == RESERVATION
    assert await site.release(capacity_reservation_id="reservation-1", failure_reason="lost") == RESERVATION

    assert service.body(0) == {"lease_end_utc": "2027-01-01T12:00:00Z"}
    assert service.sent[1].content == b""
    assert service.body(2) == {"capacity_reservation_id": "reservation-1", "failure_reason": "lost"}


async def test_reservations_are_read_by_id_and_by_what_they_hold() -> None:
    service = ProvisioningDouble(
        {
            "capacity_reservation_get": {"reservation": RESERVATION},
            "capacity_reservations_list": {"reservations": [RESERVATION], "total": 1},
        }
    )
    site = service.site()

    assert await site.get_reservation("reservation-1") == RESERVATION
    assert await site.list_reservations(state="leased", escrow_uid="0x1") == [RESERVATION]
    assert await site.list_reservations() == [RESERVATION]

    assert service.sent[0].url.path.endswith("/capacity/reservations/reservation-1")
    assert dict(service.sent[1].url.params) == {"state": "leased", "escrow_uid": "0x1"}
    assert dict(service.sent[2].url.params) == {}


async def test_events_are_read_after_a_version_with_the_newest() -> None:
    event = {"version": 4, "kind": "released", "resource_id": None, "dimensions": None, "occurred_at": None}
    service = ProvisioningDouble({"capacity_events": {"events": [event], "latest_version": 7}})

    assert await service.site().events_after(3, limit=5) == ([event], 7)
    assert dict(service.sent[0].url.params) == {"after": "3", "limit": "5"}


@pytest.mark.parametrize(("status", "drift"), [(404, True), (409, True), (422, True), (403, False), (503, False)])
async def test_a_refusal_the_sites_topology_explains_is_reported_before_it_is_raised(
    status: int, drift: bool
) -> None:
    service = ProvisioningDouble({"capacity_reserve": {"detail": "refused"}}, status=status)
    site = service.site()
    checks: list[str] = []

    async def check() -> None:
        checks.append("checked")

    site.set_topology_error_handler(check)
    with pytest.raises(RefusalError) as refused:
        await site.reserve(placement_key="deal-1")

    assert refused.value.status == status
    assert checks == (["checked"] if drift else [])


async def test_an_answer_that_proves_nothing_reports_no_drift() -> None:
    checks: list[str] = []

    async def check() -> None:
        checks.append("checked")

    site = ProvisioningSite(
        BASE_URL, signer=CALLER, trusted=TRUSTED, transport=httpx.MockTransport(lambda _: httpx.Response(409))
    )
    site.set_topology_error_handler(check)
    with pytest.raises(RefusalError):
        await site.reserve(placement_key="deal-1")

    assert checks == []


async def test_a_schedule_and_a_begin_name_no_resource_unless_their_caller_does() -> None:
    accepted = {
        "contract_version": "3.0",
        "fulfillment_id": "fulfillment-1",
        "capacity_reservation_id": "reservation-1",
        "state": "dispatching",
    }
    service = ProvisioningDouble(
        {
            "provisioning_fulfillment_schedule": {
                "contract_version": "3.0",
                "settlement_resource_id": "host-1",
                "pool_id": "pool-1",
                "resource_kind": "compute.gpu",
                "provider": "ansible",
                "attributes": {},
            },
            "provisioning_fulfillment_begin": accepted,
        }
    )
    site = service.site()
    payload = {"vm_ram": 8192, "vm_gpu_count": None}

    scheduled = await site.schedule_resource(
        FulfillmentScheduleRequest(capacity_reservation_id="reservation-1", market="compute.vm")
    )
    begun = await site.begin_fulfillment(
        FulfillmentRequestBody(
            capacity_reservation_id="reservation-1",
            market="compute.vm",
            fulfillment_request=VersionedEnvelope(kind="vm.fulfillment.request", schema_version=1, payload=payload),
        )
    )

    assert (scheduled.settlement_resource_id, scheduled.host_id) == ("host-1", None)
    assert begun.fulfillment_id == "fulfillment-1"
    assert service.body(0) == {
        "contract_version": "3.0",
        "capacity_reservation_id": "reservation-1",
        "market": "compute.vm",
        "requirements": {},
    }
    assert service.body(1) == {
        "contract_version": "3.0",
        "capacity_reservation_id": "reservation-1",
        "market": "compute.vm",
        "fulfillment_request": {"kind": "vm.fulfillment.request", "schema_version": 1, "payload": payload},
    }


async def test_an_answer_of_another_contract_major_is_refused_by_its_version() -> None:
    service = ProvisioningDouble(
        {
            "provisioning_fulfillment_schedule": {
                "contract_version": "2.0",
                "settlement_resource_id": "host-1",
                "pool_id": "pool-1",
                "resource_kind": "compute.gpu",
                "provider": "ansible",
                "attributes": {},
            }
        }
    )

    with pytest.raises(ValueError, match="supported majors: 3"):
        await service.site().schedule_resource(
            FulfillmentScheduleRequest(capacity_reservation_id="reservation-1", market="compute.vm")
        )


async def test_a_lease_carries_the_signed_reports_of_its_end() -> None:
    service = ProvisioningDouble({"provisioning_lease_get": LEASE, "provisioning_lease_terminate": LEASE})
    site = service.site()

    lease = await site.get_lease("reservation-1")
    ended = await site.terminate_lease("reservation-1", LeaseTermination(reason="surrendered"))

    assert lease == ended
    assert lease.status is LeaseState.RELEASING
    assert [report.model_dump(mode="json") for report in lease.end_reports] == LEASE["end_reports"]
    assert service.body() == {"contract_version": "3.0", "reason": "surrendered"}


async def test_a_fulfillment_is_read_and_taken_down_by_its_id() -> None:
    accepted = {
        "contract_version": "3.0",
        "fulfillment_id": "fulfillment-1",
        "capacity_reservation_id": "reservation-1",
        "state": "tearing_down",
    }
    result = {"kind": "vm.fulfillment.result", "schema_version": 1, "payload": {"host": "host-1", "port": None}}
    service = ProvisioningDouble(
        {
            "provisioning_fulfillment_status": {**accepted, "failure_reason": None, "failure_message": None},
            "provisioning_fulfillment_result": result,
            "provisioning_fulfillment_teardown": accepted,
        }
    )
    site = service.site()

    assert (await site.get_fulfillment_status("fulfillment-1")).state == "tearing_down"
    assert (await site.get_fulfillment_result("fulfillment-1")).model_dump(mode="json") == result
    assert (await site.begin_fulfillment_teardown("fulfillment-1")).state == "tearing_down"


async def test_a_site_whose_principals_cannot_be_told_is_unanswered_and_sent_nothing() -> None:
    told: list[TrustedIdentitySet] = []

    def trusted() -> TrustedIdentitySet:
        if not told:
            raise RuntimeError("the trust is not loaded")
        return told[-1]

    service = ProvisioningDouble({"capacity_reserve": {"reservation": PLACED}})
    site = service.site(trusted)

    with pytest.raises(httpx.TransportError, match="the trust is not loaded"):
        await site.reserve(placement_key="deal-1")
    assert service.sent == []

    told.append(TRUSTED)
    assert await site.reserve(placement_key="deal-1") == PLACED


async def test_an_answer_that_is_not_the_services_is_told_by_what_is_wrong_with_it() -> None:
    def broken_gateway(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, headers={"content-encoding": "gzip"}, stream=httpx.ByteStream(b"no gzip"))

    unreadable = ProvisioningSite(
        BASE_URL, signer=CALLER, trusted=TRUSTED, transport=httpx.MockTransport(broken_gateway)
    )
    undescribed = ProvisioningDouble({"capacity_reserve": {"reservation": {"units": "many"}}}).site()

    with pytest.raises(httpx.DecodingError):
        await unreadable.reserve(placement_key="deal-1")
    with pytest.raises(ValidationError):
        await undescribed.reserve(placement_key="deal-1")
