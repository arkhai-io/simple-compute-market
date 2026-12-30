"""The harness's client of the provisioning service holds what a real server answers to the
service's API specification, and lane time and the scenarios read its status through it.

Integration across a real boundary: a loopback HTTP server answers in the service's place,
with no stack. Every key is a deterministic offline fixture, never used on a public network.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import injected_time
import pytest
from compute_provisioning_client.fixtures.service import build_answer, requested_operation
from market_identity import TrustedIdentitySet, create_signer, sign_market_response, verify_market_request
from market_signed_http.fixtures.answer_check import AnswerDisagrees

from tests.e2e.roles.helpers.lane_time import TimeReading, parties_from
from tests.helpers.loopback import answering, serving
from tests.helpers.provisioning import checked_provisioning_client, component, service_status

ADMIN_KEY = "0x" + "11" * 32
ADMIN = create_signer("eip191", ADMIN_KEY)
AUTHORITY = create_signer("eip191", "0x" + "22" * 32)
TRUSTED = TrustedIdentitySet(identities=(AUTHORITY.identity,))
SET_TO = 1_794_821_400


@pytest.fixture(autouse=True)
def ignore_ambient_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "*")


def _health(body: dict[str, Any]) -> Any:
    with (
        answering(body) as url,
        checked_provisioning_client(url, signer=ADMIN, role="admin", trusted=TRUSTED) as client,
    ):
        return client.get_health_sync()


def test_an_answer_the_specification_declares_is_read() -> None:
    assert _health({"status": "ok", "checks": {"database": "ok"}}).status == "ok"


def test_an_answer_the_specification_does_not_declare_fails_naming_its_operation() -> None:
    with pytest.raises(AnswerDisagrees, match="get_health: 200 has a body its schema refuses"):
        _health({"checks": {}})


class HeldService:
    """The service on injected time and degraded: its status, answered 503, and its time
    setting, each answer signed."""

    def __init__(self) -> None:
        self.now = SET_TO - 60

    def __call__(self, request: httpx.Request) -> httpx.Response:
        signed = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query="",
        ).request
        assert signed is not None and signed.principal == ADMIN.identity and signed.role == "admin"
        operation, _ = requested_operation(request)
        assert signed.operation == operation
        if operation == "provisioning_system_time":
            self.now = json.loads(request.content)["now"]
            status, body = 200, {"source": "injected", "now": self.now}
        else:
            assert operation == "provisioning_system_status"
            status, body = 503, build_answer(
                "SystemStatus", status="degraded", checks={"execution": "error"},
                provisioning_contract_version="3.0", provisioning_contract_supported_majors=[3],
                execution={"mocked": True, "executors": []},
                components=[{"name": "ansible", "ready": False,
                             "detail": {"kind": "ansible", "schema_version": 1, "payload": {}}}],
                time={"source": "injected", "now": self.now},
            )
        content = json.dumps(body).encode()
        answer = sign_market_response(
            signer=AUTHORITY, status=status, body=content, request=signed.binding,
            created=injected_time.now())
        return httpx.Response(status, content=content, headers={
            "content-type": "application/json", **answer.headers})


def test_a_degraded_service_s_status_is_read() -> None:
    with (
        serving(HeldService()) as url,
        checked_provisioning_client(url, signer=ADMIN, role="admin", trusted=TRUSTED) as client,
    ):
        status = service_status(client)

    ansible = component(status, "ansible")
    assert (status.status, ansible is not None and ansible.ready) == ("degraded", False)
    assert component(status, "absent") is None


def test_a_party_the_profile_names_is_set_and_read_through_its_client() -> None:
    with serving(HeldService()) as url:
        (party,) = parties_from({"parties": [{
            "name": "provisioning-party", "kind": "provisioning", "url": url,
            "admin_scheme": "eip191", "admin_credential": ADMIN_KEY,
            "authority_scheme": "eip191", "authority_identifier": AUTHORITY.identity.identifier,
        }]})
        before = party.time()
        party.set_time(SET_TO)

        assert (before, party.time()) == (
            TimeReading("injected", SET_TO - 60), TimeReading("injected", SET_TO))
