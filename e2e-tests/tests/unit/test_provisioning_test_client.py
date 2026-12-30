"""The provisioning test client reaches each domain's mock rules through that domain's
operations, and gives the wait for the service's jobs longer than it asks the service for."""

from __future__ import annotations

import json
from typing import Any

import httpx
import injected_time
import pytest
from compute_provisioning_client import signed_client
from compute_provisioning_client.fixtures.service import requested_operation
from compute_provisioning_contracts import MockRuleCreate
from e2e_harness.provisioning_test_client import ProvisioningTestClient
from market_identity import Ed25519Signer, TrustedIdentitySet, sign_market_response, verify_market_request

# Deterministic development keys; never used on a public network.
_ADMIN = Ed25519Signer(b"\x41" * 32)
_SERVICE = Ed25519Signer(b"\x42" * 32)

_RULE = {
    "rule_id": "gate", "match": {}, "pause_before_result": True, "fail_with": None,
    "failure_record": False, "result_stdout": False, "paused": True, "waiting": 1,
}
_EVALUATION = {
    "params_valid": True, "host_exists": True, "rule_matched": "gate", "would_pause": True, "errors": [],
}


class _Service:
    """Answers each signed operation with the body ``answers`` gives it."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.sent: list[tuple[str, str | None, Any]] = []
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        query = request.url.query.decode("ascii")
        signed = verify_market_request(
            method=request.method, headers=request.headers, body=request.content,
            query="?" + query if query else "",
        ).request
        assert signed is not None and signed.role == "admin"
        operation, resource = requested_operation(request)
        assert (signed.operation, signed.resource) == (operation, resource)
        self.requests.append(request)
        self.sent.append((operation, resource, json.loads(request.content) if request.content else None))
        content = json.dumps(self.answers[operation]).encode()
        answer = sign_market_response(
            signer=_SERVICE, status=200, body=content, request=signed.binding, created=injected_time.now())
        return httpx.Response(200, content=content, headers={
            "content-type": "application/json", **answer.headers})

    def client(self) -> Any:
        return signed_client(
            "http://provisioning.test:8081", signer=_ADMIN, role="admin",
            trusted=TrustedIdentitySet(identities=(_SERVICE.identity,)),
            transport=httpx.MockTransport(self),
        )


@pytest.mark.parametrize(
    ("domain", "prefix", "job"),
    [
        ("vm_rules", "provisioning_test",
         {"host": "host-a", "vm_target": "guest", "vm_action": "create"}),
        ("bare_metal_rules", "provisioning_test_bare_metal",
         {"host": "host-a", "action": "node_grant_access"}),
    ],
)
def test_each_domain_s_rules_are_its_own_operations(
    domain: str, prefix: str, job: dict[str, str]
) -> None:
    service = _Service({
        f"{prefix}_rule_add": {"rule_id": "gate", "status": "added"},
        f"{prefix}_rules_list": [_RULE],
        f"{prefix}_rule_resume": {"rule_id": "gate", "resumed": True},
        f"{prefix}_rule_delete": {"rule_id": "gate", "deleted": True},
        f"{prefix}_job_evaluate": _EVALUATION,
    })
    with service.client() as client:
        rules = getattr(ProvisioningTestClient(client), domain)
        rules.add_rule(MockRuleCreate(rule_id="gate", pause_before_result=True))
        listed = rules.list_rules()
        rules.resume_rule("gate")
        rules.delete_rule("gate")
        evaluated = rules.evaluate_job(job)

    assert [(rule.rule_id, rule.waiting) for rule in listed] == [("gate", 1)]
    assert (evaluated.rule_matched, evaluated.would_pause) == ("gate", True)
    assert service.sent == [
        (f"{prefix}_rule_add", None, {"rule_id": "gate", "pause_before_result": True}),
        (f"{prefix}_rules_list", None, None),
        (f"{prefix}_rule_resume", "gate", None),
        (f"{prefix}_rule_delete", "gate", None),
        (f"{prefix}_job_evaluate", None, job),
    ]


def test_the_wait_for_the_jobs_outlasts_the_service_s_own() -> None:
    service = _Service({"provisioning_test_jobs_drain": {"drained": True, "counts": {}}})
    with service.client() as client:
        ProvisioningTestClient(client).drain(timeout=60)

    (request,) = service.requests
    assert request.url.params["timeout"] == "60"
    assert request.extensions["timeout"]["read"] == 65
