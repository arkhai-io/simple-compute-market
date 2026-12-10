"""The registry client's administrator calls -- its status, its time, its lifecycle
loops, an introduction's deletion, and an RFQ's takedown and read: bearer-keyed
and unsigned."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet

from registry_client import RegistryClient, RegistryClientError, SyncRegistryClient

_SIGNER = Ed25519Signer(bytes(range(32)))
_REGISTRY = Ed25519Signer(bytes(range(1, 33)))
_KEY = "admin-token"  # A development fixture; never a deployment's key.


def _registry(seen: list[httpx.Request], status: int, body: dict) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


def _arguments(transport) -> dict:
    return {
        "signer": _SIGNER,
        "caller_role": "seller",
        "expected_registries": TrustedIdentitySet(identities=(_REGISTRY.identity,)),
        "registry_authority": "registry",
        "transport": transport,
        # A read key the client carries for discovery; the administrator call
        # sends the administrator key in its place.
        "api_key": "read-key",
    }


def test_set_time_posts_the_instant_with_the_administrator_key_alone():
    seen: list[httpx.Request] = []
    transport = _registry(seen, 200, {"source": "injected", "now": 1794822300})

    async def run():
        async with RegistryClient("http://registry", **_arguments(transport)) as client:
            return await client.set_time(1794822300, admin_key=_KEY)

    answer = asyncio.run(run())

    assert (answer.source, answer.now) == ("injected", 1794822300)
    (request,) = seen
    assert (request.method, request.url.path) == ("POST", "/admin/time")
    assert request.headers["Authorization"] == f"Bearer {_KEY}"
    assert json.loads(request.content) == {"now": 1794822300}
    assert "X-Market-Signature" not in request.headers


def test_the_sync_client_reads_the_status_and_sets_the_time():
    seen: list[httpx.Request] = []
    status_transport = _registry(seen, 200, {"time": {"source": "wall"}})
    setting_transport = _registry(seen, 200, {"source": "injected", "now": 7})

    with SyncRegistryClient("http://registry", **_arguments(status_transport)) as client:
        status = client.get_admin_status(admin_key=_KEY)
    with SyncRegistryClient("http://registry", **_arguments(setting_transport)) as client:
        answer = client.set_time(7, admin_key=_KEY)

    assert status.time == {"source": "wall"}
    assert (answer.source, answer.now) == ("injected", 7)
    assert [(request.method, request.url.path) for request in seen] == [
        ("GET", "/admin/status"),
        ("POST", "/admin/time"),
    ]
    assert all(request.headers["Authorization"] == f"Bearer {_KEY}" for request in seen)


def test_a_refused_setting_raises_with_the_registry_s_status_and_body():
    transport = _registry([], 409, {"code": "time_moves_forward", "detail": "earlier"})

    async def run():
        async with RegistryClient("http://registry", **_arguments(transport)) as client:
            await client.set_time(1, admin_key=_KEY)

    with pytest.raises(RegistryClientError) as refused:
        asyncio.run(run())

    assert refused.value.status_code == 409
    assert "time_moves_forward" in refused.value.body


def test_the_status_carries_each_loop_s_status():
    loops = {"rfq_deadline": {"paused": True, "last_cycle": {"expired": 1}}}
    transport = _registry([], 200, {"time": {"source": "wall"}, "loops": loops})

    with SyncRegistryClient("http://registry", **_arguments(transport)) as client:
        status = client.get_admin_status(admin_key=_KEY)

    assert status.loops == loops


@pytest.mark.parametrize(
    ("call", "action"),
    [
        ("pause_loop", "pause"),
        ("resume_loop", "resume"),
        ("run_loop_cycle", "run-cycle"),
        ("preview_loop", "preview"),
    ],
)
def test_each_lifecycle_control_posts_to_the_loop_s_path(call, action):
    seen: list[httpx.Request] = []
    async_transport = _registry(seen, 200, {"loop": "rfq_deadline"})
    sync_transport = _registry(seen, 200, {"loop": "rfq_deadline"})

    async def run():
        async with RegistryClient("http://registry", **_arguments(async_transport)) as client:
            return await getattr(client, call)("rfq_deadline", admin_key=_KEY)

    async_answer = asyncio.run(run())
    with SyncRegistryClient("http://registry", **_arguments(sync_transport)) as client:
        sync_answer = getattr(client, call)("rfq_deadline", admin_key=_KEY)

    assert async_answer == sync_answer == {"loop": "rfq_deadline"}
    assert [(request.method, request.url.path) for request in seen] == [
        ("POST", f"/admin/lifecycle/rfq_deadline/{action}")
    ] * 2
    assert all(request.headers["Authorization"] == f"Bearer {_KEY}" for request in seen)
    assert all("X-Market-Signature" not in request.headers for request in seen)


def test_an_unknown_loop_raises_with_the_registry_s_status():
    transport = _registry([], 404, {"code": "loop_not_found", "detail": "no loop"})

    with SyncRegistryClient("http://registry", **_arguments(transport)) as client:
        with pytest.raises(RegistryClientError) as refused:
            client.pause_loop("introduction_rekey", admin_key=_KEY)

    assert refused.value.status_code == 404
    assert "loop_not_found" in refused.value.body


def test_an_introduction_s_deletion_deletes_with_the_administrator_key():
    seen: list[httpx.Request] = []
    body = {"introduction_id": "intro-1", "redacted": True, "redacted_at": "2026-12-09T00:00:00.000000Z"}
    transport = _registry(seen, 200, body)

    async def run():
        async with RegistryClient("http://registry", **_arguments(transport)) as client:
            return await client.delete_introduction("intro-1", admin_key=_KEY)

    answer = asyncio.run(run())

    assert (answer.introduction_id, answer.redacted, answer.redacted_at) == (
        "intro-1",
        True,
        "2026-12-09T00:00:00.000000Z",
    )
    (request,) = seen
    assert (request.method, request.url.path) == ("DELETE", "/admin/introductions/intro-1")
    assert request.headers["Authorization"] == f"Bearer {_KEY}"


_ADMIN_RFQ = {
    "rfq_id": "r-1",
    "state": "taken_down",
    "version": 3,
    "owner_principal": "ed25519:owner",
    "buyer_reference": "br_0123",
    "created_at": "2026-12-09T13:05:00Z",
    "respond_by": "2027-01-08T13:05:00Z",
    "latest_respond_by": "2027-03-09T13:05:00Z",
    "closed_at": None,
    "taken_down_at": "2026-12-10T09:00:00Z",
    "ended_at": "2026-12-10T09:00:00Z",
    "replacement": None,
    "body": "{}",
    "request": {},
    "create_record": {"request_id": "req-1"},
    "responses": [
        {
            "response_id": "resp-1",
            "respondent_principal": "ed25519:respondent",
            "respondent_reference": "rp_0456",
            "state": "selected",
            "node_count": None,
            "created_at": "2026-12-09T14:00:00Z",
            "settled_at": "2026-12-09T15:00:00Z",
            "introduction_id": "i-1",
            "consents": [
                {
                    "kind": "respond",
                    "principal": "ed25519:respondent",
                    "account_issuer": None,
                    "account_subject": None,
                    "request_id": "req-2",
                    "signed_at": 1_797_000_000,
                    "counterparty": "br_0123",
                    "disclosed": {"retention": {"window_seconds": 2_592_000}},
                    "consent": True,
                }
            ],
        }
    ],
}


@pytest.mark.parametrize(
    ("call", "method", "path"),
    [
        (lambda client: client.take_down_rfq("r-1", admin_key=_KEY), "POST", "/admin/rfqs/r-1/takedown"),
        (lambda client: client.get_admin_rfq("r-1", admin_key=_KEY), "GET", "/admin/rfqs/r-1"),
    ],
    ids=["takedown", "read"],
)
@pytest.mark.parametrize("kind", ["async", "sync"])
def test_an_rfq_s_takedown_and_read_send_the_administrator_key_and_read_the_rfq(kind, call, method, path) -> None:
    seen: list[httpx.Request] = []
    transport = _registry(seen, 200, _ADMIN_RFQ)

    if kind == "sync":
        with SyncRegistryClient("http://registry", **_arguments(transport)) as client:
            answer = call(client)
    else:

        async def run():
            async with RegistryClient("http://registry", **_arguments(transport)) as client:
                return await call(client)

        answer = asyncio.run(run())

    assert (answer.state, answer.create_record, answer.body) == ("taken_down", {"request_id": "req-1"}, "{}")
    (response,) = answer.responses
    assert (response.respondent_principal, response.state, response.introduction_id) == (
        "ed25519:respondent",
        "selected",
        "i-1",
    )
    assert response.consents[0].request_id == "req-2"
    (request,) = seen
    assert (request.method, request.url.path) == (method, path)
    assert request.headers["Authorization"] == f"Bearer {_KEY}"
    assert not any(name.lower().startswith("market-") for name in request.headers)


def test_an_unknown_rfq_s_takedown_raises_with_its_status() -> None:
    transport = _registry([], 404, {"code": "rfq_not_found", "detail": "No such RFQ"})

    with SyncRegistryClient("http://registry", **_arguments(transport)) as client:
        with pytest.raises(RegistryClientError) as refused:
            client.take_down_rfq("r-9", admin_key=_KEY)

    assert refused.value.status_code == 404
