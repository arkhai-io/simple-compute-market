"""The harness's clients of each storefront and of the API-credit service hold what a real
server answers to each one's API specification, and lane time reaches each party through its
own.

Integration across a real boundary: a loopback HTTP server answers in each one's place, with
no stack. Every key is a deterministic offline fixture, never used on a public network.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import injected_time
import pytest
from market_identity import TrustedIdentitySet, create_signer, sign_market_response, verify_market_request
from market_signed_http.fixtures.answer_check import AnswerDisagrees

from tests.e2e.roles.helpers.lane_time import TimeReading, parties_from
from tests.helpers.apicredits import checked_credits_service_client, checked_credits_storefront_client
from tests.helpers.loopback import answering, serving
from tests.helpers.storefront import checked_bare_metal_storefront_client, checked_storefront_client

ADMIN_KEY = "0x" + "11" * 32
ADMIN = create_signer("eip191", ADMIN_KEY)
AUTHORITY = create_signer("eip191", "0x" + "22" * 32)
SET_TO = 1_794_821_400

CLIENTS = pytest.mark.parametrize(
    "client_of",
    [checked_storefront_client, checked_bare_metal_storefront_client,
     checked_credits_storefront_client, checked_credits_service_client],
    ids=["vm-storefront", "bare-metal-storefront", "credits-storefront", "credits-service"])

#: What the bare-metal storefront's health and status must both say beside what every service's
#: does.
BARE_METAL_READINESS: dict[str, Any] = {
    "paused": False, "principal": AUTHORITY.identity.model_dump(mode="json"), "sites": [],
    "site_projections": {}, "disclosures": {},
}

#: How every storefront is reached, and what each one's status must say.
STOREFRONT: dict[str, Any] = {
    "status_operation": "admin_system_status", "time_path": "/api/v1/admin/time",
    "time_operation": "admin_time",
    "status": {"status": "ok", "checks": {}, "paused": False, "lifecycle": None,
               "settlement": None, "identity": {"inactive_configured": []}},
}
BARE_METAL_STOREFRONT: dict[str, Any] = {
    **STOREFRONT,
    "status": {**STOREFRONT["status"], **BARE_METAL_READINESS, "provisioning_contract_version": "1.0.0",
               "lifecycle": {}, "publication_derivation": {}, "unserviceable_deals": []},
}


@pytest.fixture(autouse=True)
def ignore_ambient_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "*")


def _health(client_of: Callable[..., Any], body: dict[str, Any]) -> Any:
    trusted = TrustedIdentitySet(identities=(ADMIN.identity,))
    with (
        answering(body) as url,
        client_of(url, signer=ADMIN, role="admin", trusted=trusted) as client,
    ):
        return client.get_system_health_sync()


@CLIENTS
def test_an_answer_the_specification_declares_is_read(client_of) -> None:
    health = {**BARE_METAL_READINESS, "status": "ok", "checks": {"db": "ok"}}

    assert _health(client_of, health).status == "ok"


@CLIENTS
def test_an_answer_the_specification_does_not_declare_fails_naming_its_operation(client_of) -> None:
    with pytest.raises(AnswerDisagrees, match="get_system_health: 200 has a body its schema refuses"):
        _health(client_of, {"checks": {}})


class HeldService:
    """A party on injected time: its status and its time setting, answered signed.

    It verifies each request's signature and operation, and holds no request to an instant.
    """

    def __init__(self, *, status_operation: str, time_path: str, time_operation: str,
                 status: dict[str, Any]) -> None:
        self.now = SET_TO - 60
        self._status = status
        self._status_operation, self._time_operation = status_operation, time_operation
        self._time_path = time_path

    def __call__(self, request: httpx.Request) -> httpx.Response:
        query = "?" + request.url.query.decode("ascii") if request.url.query else ""
        signed = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=query,
        ).request
        assert signed is not None and signed.principal == ADMIN.identity and signed.role == "admin"
        setting = {"source": "injected", "now": self.now}
        if (request.method, request.url.path) == ("POST", self._time_path):
            assert signed.operation == self._time_operation
            self.now = setting["now"] = json.loads(request.content)["now"]
            body = setting
        else:
            assert (request.method, request.url.path) == ("GET", "/api/v1/system/status")
            assert signed.operation == self._status_operation
            body = {**self._status, "time": setting}
        content = json.dumps(body).encode()
        answer = sign_market_response(
            signer=AUTHORITY, status=200, body=content, request=signed.binding,
            created=injected_time.now())
        return httpx.Response(200, content=content, headers={
            "content-type": "application/json", **answer.headers})


@pytest.mark.parametrize(
    ("kind", "pin", "service"),
    [
        ("vm-storefront", "publisher", STOREFRONT),
        ("bare-metal-storefront", "publisher", BARE_METAL_STOREFRONT),
        ("credits-storefront", "publisher", STOREFRONT),
        ("credits", "authority", dict(
            status_operation="credits_system_status", time_path="/api/v1/system/time",
            time_operation="credits_system_time", status={})),
    ],
    ids=["vm-storefront", "bare-metal-storefront", "credits-storefront", "credits-service"],
)
def test_a_party_the_profile_names_is_set_and_read_through_its_client(
    kind: str, pin: str, service: dict[str, Any]
) -> None:
    with serving(HeldService(**service)) as url:
        (party,) = parties_from({"parties": [{
            "name": "the-party", "kind": kind, "url": url,
            "admin_scheme": "eip191", "admin_credential": ADMIN_KEY,
            f"{pin}_scheme": "eip191", f"{pin}_identifier": AUTHORITY.identity.identifier,
        }]})
        before = party.time()
        party.set_time(SET_TO)

        assert (before, party.time()) == (
            TimeReading("injected", SET_TO - 60), TimeReading("injected", SET_TO))
