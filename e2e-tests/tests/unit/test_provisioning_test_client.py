"""The provisioning test client reaches each domain's mock routes through the
family's mock-rule client, at the mount that domain states, and signs its own
job observations under the version 3 profile, verifying each answer."""

from __future__ import annotations

import json

import httpx
import injected_time
import pytest
from compute_provisioning_contracts import MockRouteMount, MockRuleCreate
from e2e_harness.provisioning_test_client import (
    BARE_METAL_MOCK_ROUTE_MOUNT,
    ProvisioningTestClient,
    ProvisioningTestClientError,
)
from market_identity import (
    Ed25519Signer,
    Signer,
    TrustedIdentitySet,
    VerifiedRequest,
    sign_market_response,
    verify_market_request,
)
from vm_provisioning_operator import VM_MOCK_ROUTE_MOUNT

# Deterministic development keys; never used on a public network.
_ADMIN = Ed25519Signer(b"\x41" * 32)
_SERVICE = Ed25519Signer(b"\x42" * 32)


class _Refused(Exception):
    """Raised by the recording transport, so no response needs a proof."""


def _recording_client(requests: list[httpx.Request]) -> ProvisioningTestClient:
    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise _Refused(request.url.path)

    return ProvisioningTestClient(
        "http://provisioning.test:8081",
        signer=_ADMIN,
        expected_authorities=TrustedIdentitySet(identities=(_SERVICE.identity,)),
        transport=httpx.MockTransport(handle),
    )


@pytest.mark.parametrize(
    ("domain", "prefix"),
    [("vm_rules", "/test"), ("bare_metal_rules", "/test/bare-metal")],
)
def test_each_domains_rules_are_reached_at_its_own_mount(domain: str, prefix: str) -> None:
    requests: list[httpx.Request] = []
    with _recording_client(requests) as client:
        rules = getattr(client, domain)
        calls = (
            lambda: rules.add_rule(MockRuleCreate(rule_id="gate")),
            lambda: rules.list_rules(),
            lambda: rules.resume_rule("gate"),
            lambda: rules.delete_rule("gate"),
            lambda: rules.evaluate_job({"host": "host-a"}),
        )
        for call in calls:
            with pytest.raises(_Refused):
                call()

    assert [(r.method, r.url.path) for r in requests] == [
        ("POST", f"{prefix}/mock-rules"),
        ("GET", f"{prefix}/mock-rules"),
        ("POST", f"{prefix}/mock-rules/gate/resume"),
        ("DELETE", f"{prefix}/mock-rules/gate"),
        ("POST", f"{prefix}/evaluate-job"),
    ]
    # Each request is signed in the administrator role the routes require.
    assert {r.headers["Market-Role"] for r in requests} == {"admin"}


def test_each_domains_mount_names_its_signed_operations() -> None:
    """A request is signed for its mount's operation names, which the paths
    above do not show: each mount is the one the domain's adapter binds."""
    assert VM_MOCK_ROUTE_MOUNT == MockRouteMount("/test", "provisioning_test")
    assert BARE_METAL_MOCK_ROUTE_MOUNT == MockRouteMount(
        "/test/bare-metal", "provisioning_test_bare_metal"
    )


class _JobsService:
    """The service's job observation routes: each request verified under the
    version 3 profile over the raw query received, and answered signed as
    ``signer`` over it."""

    def __init__(self, signer: Signer) -> None:
        self.signer = signer
        self.verified: list[VerifiedRequest] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        query = request.url.query.decode("ascii")
        verification = verify_market_request(
            method=request.method,
            headers=request.headers,
            body=request.content,
            query="?" + query if query else "",
        )
        verified = verification.request
        assert verified is not None, verification.code
        self.verified.append(verified)
        content = json.dumps({"job_id": "job-1", "status": "succeeded"}).encode()
        signature = sign_market_response(
            signer=self.signer,
            status=200,
            body=content,
            request=verified.binding,
            created=injected_time.now(),
        )
        return httpx.Response(
            200, content=content, headers={"content-type": "application/json", **signature.headers}
        )


def _observing_client(service: _JobsService) -> ProvisioningTestClient:
    return ProvisioningTestClient(
        "http://provisioning.test:8081",
        signer=_ADMIN,
        expected_authorities=TrustedIdentitySet(identities=(_SERVICE.identity,)),
        transport=httpx.MockTransport(service.handle),
    )


def test_a_job_wait_is_signed_for_its_route_and_query_and_its_answer_verified() -> None:
    service = _JobsService(_SERVICE)
    with _observing_client(service) as client:
        job = client.wait_for_job("job-1", timeout=5)

    assert job == {"job_id": "job-1", "status": "succeeded"}
    (request,) = service.verified
    assert request.principal == _ADMIN.identity
    assert (request.role, request.operation, request.resource) == (
        "admin", "provisioning_test_job_wait", "job-1",
    )
    assert request.query == "?timeout=5"
    assert request.addressed_to(_SERVICE.identity)


def test_a_summary_states_no_resource() -> None:
    service = _JobsService(_SERVICE)
    with _observing_client(service) as client:
        client.job_summary()

    (request,) = service.verified
    assert (request.operation, request.resource) == ("provisioning_test_jobs_summary", None)


def test_an_answer_from_an_unexpected_principal_is_refused() -> None:
    service = _JobsService(Ed25519Signer(b"\x43" * 32))
    with _observing_client(service) as client:
        with pytest.raises(ProvisioningTestClientError, match="wrong_principal"):
            client.drain(timeout=1)
