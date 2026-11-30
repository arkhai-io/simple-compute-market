"""Opaque fulfillment boundary, exercised against a mock transport.

Covers `ComputeProvisioningClient` -- the client class this same package
defines -- proving `schedule_resource`/`begin_fulfillment` never *send* a
placement field. Lives here, not in `kit/site-client`, because fulfillment
scheduling is a physical-resource-domain concept (VM, bare-metal today),
not a universal one that package should know about. See the companion
`SiteCapacityClient` test in
`kit/site-client/tests/unit/test_opacity.py` for
the capacity-reservation half of this same boundary, and that test's
docstring for why the two were split apart.

What this test does *not* prove: that a real server actually implements
this contract correctly end to end. That is a genuine two-real-services
proof and belongs in the e2e suite.
"""

from __future__ import annotations

from typing import Any

import json

from doubled_authority import Admission, DoubledAuthority
from market_identity import Ed25519Signer, TrustedIdentitySet
import pytest

from compute_provisioning_client import ComputeProvisioningClient
from compute_provisioning_contracts import (
    FulfillmentAcceptanceResponse,
    FulfillmentRequestBody,
    FulfillmentScheduleRequest,
    FulfillmentScheduleResponse,
)
from market_core import VersionedEnvelope

_CAPACITY_RESERVATION_ID = "resv-mock-001"
_SETTLEMENT_RESOURCE_ID = "settlement-resource-mock-001"
_FULFILLMENT_ID = "fulfillment-mock-001"
_CALLER = Ed25519Signer(b"\x11" * 32)
_AUTHORITY = Ed25519Signer(b"\x12" * 32)


def _answer(admission: Admission) -> dict[str, Any]:
    """The service's answer to a schedule or a begin."""

    if admission.verified.operation == "provisioning_fulfillment_schedule":
        return FulfillmentScheduleResponse(
            settlement_resource_id=_SETTLEMENT_RESOURCE_ID,
            pool_id="pool-mock",
            resource_kind="compute.gpu",
            provider="ansible",
        ).model_dump(mode="json")
    assert admission.verified.operation == "provisioning_fulfillment_begin"
    return FulfillmentAcceptanceResponse(
        fulfillment_id=_FULFILLMENT_ID,
        capacity_reservation_id=_CAPACITY_RESERVATION_ID,
        state="dispatching",
    ).model_dump(mode="json")


def _fulfillment_request(**overrides: Any) -> dict[str, Any]:
    payload = {
        "vm_target": "caller-value-is-not-placement",
        "vm_ram": 8192,
        "vm_vcpus": 4,
        "vm_disk_size": "80G",
        "vm_os_variant": "ubuntu22.04",
        "ssh_pubkey": "ssh-ed25519 AAAAtest",
    }
    payload.update(overrides)
    return {"kind": "vm.fulfillment.request", "schema_version": 1, "payload": payload}


@pytest.mark.asyncio
async def test_a_schedule_answer_of_another_major_is_refused_and_nothing_begun() -> None:
    """A storefront calls a service that has not been upgraded: the signed
    major-2 answer names no host, and the client refuses it by its version,
    naming the major it supports, so its caller begins nothing."""
    service = DoubledAuthority(
        _AUTHORITY,
        _CALLER,
        answer={
            "contract_version": "2.0",
            "settlement_resource_id": _SETTLEMENT_RESOURCE_ID,
            "pool_id": "pool-mock",
            "resource_kind": "compute.gpu",
            "provider": "ansible",
            "attributes": {},
        },
    )

    provisioning = ComputeProvisioningClient(
        "http://provisioning.test",
        signer=_CALLER,
        caller_role="seller",
        expected_authorities=TrustedIdentitySet(identities=(_AUTHORITY.identity,)),
        transport=service.transport,
    )
    try:
        with pytest.raises(ValueError, match="supported majors: 3"):
            await provisioning.schedule_resource(
                FulfillmentScheduleRequest(
                    capacity_reservation_id=_CAPACITY_RESERVATION_ID, market="vms"
                )
            )
    finally:
        await provisioning.close()

    assert [admission.request.url.path for admission in service.admitted] == [
        "/api/v1/fulfillment/schedule"
    ]


@pytest.mark.asyncio
async def test_schedule_begin_send_no_placement_fields() -> None:
    """`ComputeProvisioningClient` never sends `resource_id` as a required
    or populated field across schedule/begin -- proved from the client's
    own request bodies against a mock, since the point is what the client
    actually transmits, not just what it receives back."""
    service = DoubledAuthority(_AUTHORITY, _CALLER, answer=_answer)

    provisioning = ComputeProvisioningClient(
        "http://provisioning.test",
        signer=_CALLER,
        caller_role="seller",
        expected_authorities=TrustedIdentitySet(
            identities=(_AUTHORITY.identity,)
        ),
        transport=service.transport,
    )
    scheduled = await provisioning.schedule_resource(
        FulfillmentScheduleRequest(
            capacity_reservation_id=_CAPACITY_RESERVATION_ID,
            market="vms",
            requirements={},
            resource_id=None,
        )
    )
    assert scheduled.settlement_resource_id == _SETTLEMENT_RESOURCE_ID

    accepted = await provisioning.begin_fulfillment(
        FulfillmentRequestBody(
            capacity_reservation_id=_CAPACITY_RESERVATION_ID,
            market="vms",
            fulfillment_request=VersionedEnvelope[Any].model_validate(
                _fulfillment_request()
            ),
        )
    )
    assert accepted.fulfillment_id == _FULFILLMENT_ID
    assert accepted.state == "dispatching"

    # Both routes bind the reservation the body names, and nothing else of it.
    assert [admission.verified.resource for admission in service.admitted] == [
        _CAPACITY_RESERVATION_ID,
        _CAPACITY_RESERVATION_ID,
    ]
    for sent in (admission.request for admission in service.admitted):
        if sent.content:
            body = json.loads(sent.content)
            assert body.get("resource_id") in (None, ""), (
                f"{sent.url.path} sent a non-null resource_id: {body}"
            )

    await provisioning.close()
