"""What the provisioning service's client adds to its generated class: its signing and its
timeout, whoever owns the operation called.

Over an in-memory transport.
"""

from __future__ import annotations

import asyncio
import inspect
import json

import pytest
from compute_provisioning_client import (
    ComputeProvisioningClient,
    PathValueRefused,
    RefusalError,
    Unverified,
    request_identity,
    specification,
)
from compute_provisioning_client.generated.models import PolicyTags
from market_identity import verify_market_request
from market_identity.fixtures.messages import development_signer
from provisioning_double import AUTHORITY, CALLER, ProvisioningDouble

POOL = {
    "id": "pool-1",
    "label": "Pool",
    "provider": "vm.ansible",
    "enabled": True,
    "policy_tags": {"advertisable_modes": ["vm"], "deliverable_modes": ["vm"], "capacity_backing": "backed"},
    "provider_config": {},
    "created_at": "2027-01-01T00:00:00Z",
    "updated_at": "2027-01-01T00:00:00Z",
}


def test_each_owners_operation_is_signed_as_the_specification_declares_it() -> None:
    """The family's relay, the site's definitions import, the pools' read and a domain's mock
    rule."""

    service = ProvisioningDouble(
        {
            "provisioning_relays_list": {"relays": [], "total": 0},
            "provisioning_pool_get": POOL,
            "provisioning_capacity_definitions_import": {
                "applied": True,
                "diff": {"created": ["host-1"], "updated": [], "unchanged": []},
                "problems": [],
            },
            "provisioning_test_rule_add": {"rule_id": "rule-1", "status": "added"},
        }
    )
    with service.client() as client:
        assert client.list_relays_sync().relays == []
        assert client.get_pool_sync("pool-1").id == "pool-1"
        assert client.import_capacity_definitions_sync({"yaml_text": "resources: []"}).diff.created == ["host-1"]
        assert client.add_vm_mock_rule_sync({"match": {}}).rule_id == "rule-1"

    signed = []
    for request in service.sent:
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=""
        ).request
        assert verified is not None
        assert (verified.principal, verified.audience) == (CALLER.identity, (AUTHORITY.identity,))
        signed.append((request.url.path, verified.operation, verified.resource, verified.role))
    assert signed == [
        ("/api/v1/relays", "provisioning_relays_list", None, "admin"),
        ("/api/v1/pools/pool-1", "provisioning_pool_get", "pool-1", "admin"),
        ("/api/v1/capacity/definitions/import", "provisioning_capacity_definitions_import", None, "admin"),
        ("/test/mock-rules", "provisioning_test_rule_add", None, "admin"),
    ]


def test_an_exact_retry_repeats_the_identity_of_the_request_it_repeats() -> None:
    service = ProvisioningDouble({"provisioning_vm_start": {"job_id": "job-1", "status": "queued"}}, status=202)
    with service.client() as client:
        started = client.start_vm_sync(
            "host-1", "vm-1", {}, _headers=request_identity(request_id="request-one", origin=123)
        )

    (request,) = service.sent
    assert started.job_id == "job-1"
    assert request.headers["Market-Resource"] == "host-1/vm-1"
    assert (request.headers["Market-Request-ID"], request.headers["Market-Request-Origin"]) == ("request-one", "123")


def test_an_export_is_the_document_the_service_wrote() -> None:
    hosts, pools = "hosts: []\n", "pools:\n- id: pool-1\n"
    service = ProvisioningDouble({"provisioning_host_definitions_export": hosts, "provisioning_pools_export": pools})

    with service.client() as client:
        assert client.export_hosts_sync() == hosts
        assert client.export_pools_yaml_sync() == pools


def test_a_refusal_carries_its_status_body_and_code() -> None:
    body = {"detail": {"code": "pool_exists", "message": "the pool exists"}}
    service = ProvisioningDouble({"provisioning_pool_create": body}, status=409)
    with service.client() as client, pytest.raises(RefusalError) as refused:
        client.create_pool_sync({name: POOL[name] for name in ("id", "label", "provider", "policy_tags")})

    assert (refused.value.status, refused.value.code, refused.value.body) == (409, "pool_exists", body)
    assert refused.value.unverified is None


def test_an_answer_signed_by_another_principal_is_refused_in_both_forms() -> None:
    service = ProvisioningDouble({"capacity_snapshot": {"resources": []}}, signer=development_signer("ed25519", index=7))

    async def asynchronous() -> None:
        async with service.client() as client:
            await client.snapshot()

    with service.client() as client, pytest.raises(RefusalError) as refused:
        client.snapshot_sync()
    assert refused.value.unverified is Unverified.PROOF_FAILED
    with pytest.raises(RefusalError) as refused:
        asyncio.run(asynchronous())
    assert refused.value.unverified is Unverified.PROOF_FAILED


def test_a_call_waits_as_long_as_its_client_is_told_or_as_it_says_itself() -> None:
    service = ProvisioningDouble({"capacity_snapshot": {"resources": []}})
    with service.client(timeout=2.5) as client:
        client.snapshot_sync()
        client.snapshot_sync(_request_timeout=1.0)

    assert [request.extensions["timeout"]["read"] for request in service.sent] == [2.5, 1.0]


def test_a_held_request_waits_its_clients_timeout_past_the_hold() -> None:
    service = ProvisioningDouble(
        {
            "provisioning_test_jobs_drain": {"drained": True, "counts": {}},
            "provisioning_test_job_wait": {"job_id": "job-1", "status": "succeeded", "result": None, "error": None},
        }
    )
    with service.client(timeout=2.5) as client:
        client.drain_jobs_sync(timeout=60)
        client.drain_jobs_sync()
        client.wait_for_job_sync("job-1", timeout=5)
        client.wait_for_job_sync("job-1")

    assert [request.extensions["timeout"]["read"] for request in service.sent] == [62.5, 32.5, 7.5, 12.5]


@pytest.mark.parametrize("vm_name", ["", ".", "..", "a/b"])
def test_a_name_that_is_not_one_path_segment_signs_and_sends_nothing(vm_name: str) -> None:
    service = ProvisioningDouble({})
    with service.client() as client, pytest.raises(PathValueRefused, match="vm_name must be one path segment"):
        client.start_vm_sync("host-1", vm_name, {})

    assert service.sent == []


def test_a_pool_tag_of_a_markets_own_reaches_the_service() -> None:
    service = ProvisioningDouble({"provisioning_pool_create": POOL})
    tags = PolicyTags.from_dict({**POOL["policy_tags"], "publication": {"region": "eu"}})
    with service.client() as client:
        client.create_pool_sync({"id": "pool-1", "label": "Pool", "provider": "vm.ansible", "policy_tags": tags})

    sent = json.loads(service.sent[0].content)["policy_tags"]
    assert sent["publication"] == {"region": "eu"}
    assert sent["advertisable_modes"] == ["vm"]


def test_each_operation_has_a_method_in_both_forms_taking_the_same_values() -> None:
    operations = {
        operation["operationId"]
        for path in specification()["paths"].values()
        for operation in path.values()
        if "operationId" in operation
    }

    assert operations
    for name in operations:
        asynchronous = getattr(ComputeProvisioningClient, name)
        synchronous = getattr(ComputeProvisioningClient, f"{name}_sync")
        assert inspect.iscoroutinefunction(asynchronous) and not inspect.iscoroutinefunction(synchronous)
        taken = [(p.name, p.kind) for p in inspect.signature(asynchronous).parameters.values()]
        assert taken == [(p.name, p.kind) for p in inspect.signature(synchronous).parameters.values()], name
