"""The service with no identity: its shared key gates it, and no answer is signed.

Application integration over the service composed with no signing credential, through the
gated application's `TokensClient` in its shared-key form, each answer held to the
specification. A raw request here is one to be refused, or a probe's.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import httpx
import injected_time
import pytest
from apicredits_middleware.client import ConsumeResult, TokensClient, VerifyResult
from arkhai_apicredits.settlement import CreditsServiceClient
from arkhai_apicredits.settlement.credits_client import CreditIssuanceRequest, CreditIssuanceResult
from market_signed_http.fixtures.answer_check import rejection_test

from .composition import BASE_URL, Service, compose, credit_request, forget_modules, served

ADMIN_KEY = "shared-admin-key-fixture"


@pytest.fixture
def shared_key_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., ModuleType]]:
    """Compose the service with no identity, its shared key ``key``, or none."""

    before = injected_time.installed()

    def composed(key: str = ADMIN_KEY, *, credential: bool = False, principals: bool = False) -> ModuleType:
        monkeypatch.setenv("APICREDITS_STOREFRONT_ADMIN_KEY", key)
        return compose(tmp_path, monkeypatch, with_credential=credential, with_principals=principals)

    yield composed
    injected_time.install(before)
    forget_modules()


def _raw(main: ModuleType, key: str | None = ADMIN_KEY) -> httpx.AsyncClient:
    headers = {} if key is None else {"X-Admin-Key": key}
    return httpx.AsyncClient(transport=served(main.app), base_url=BASE_URL, headers=headers)


def _tokens_client(http: httpx.AsyncClient, key: str = ADMIN_KEY) -> TokensClient:
    return TokensClient(service_url=BASE_URL, admin_key=key, http=http)


async def _issued_key(main: ModuleType, key: str = ADMIN_KEY) -> CreditIssuanceResult:
    """A key of five credits, issued by the storefront's client in its shared-key form,
    its quota declared beneath the service: every client that declares one signs."""

    importlib.import_module("apicredits_service.container").resolved_capacity_ledger_service.register_resource(
        resource_id="svc-quota", pool_id="default", resource_type="api.credits", capacity={"units": 100}
    )
    storefront = CreditsServiceClient(BASE_URL, key, transport=served(main.app))
    return await storefront.submit_credit_issuance(
        CreditIssuanceRequest.model_validate_json(json.dumps(credit_request("neg-shared-key", 5)))
    )


async def test_the_gated_application_verifies_and_consumes_with_the_shared_key(
    shared_key_service: Callable[..., ModuleType],
) -> None:
    main = shared_key_service()
    async with _raw(main) as http:
        answers: list[httpx.Response] = []

        async def keep(answer: httpx.Response) -> None:
            answers.append(answer)

        http.event_hooks = {"response": [keep]}
        issued = await _issued_key(main)
        client = _tokens_client(http)

        verified = await client.verify(key_id=issued.key_id, secret=issued.secret)
        consumed = await client.consume(key_id=issued.key_id, amount=2)
        exhausted = await client.consume(key_id=issued.key_id, amount=4)

    assert verified == VerifyResult(True, "active", 5)
    assert consumed == ConsumeResult(ok=True, balance=3, consumed=2)
    assert exhausted == ConsumeResult(ok=False, balance=3, reason="insufficient_credits")
    assert [answer.status_code for answer in answers] == [200, 200, 402]
    assert [name for answer in answers for name in answer.headers if name.startswith("signature")] == []


@pytest.mark.parametrize("key", [None, "another-key"], ids=["no-key", "wrong-key"])
async def test_a_request_without_the_key_is_refused_and_liveness_answered(
    shared_key_service: Callable[..., ModuleType], key: str | None
) -> None:
    """Rejection path: the version probe and a verification, each without the key."""
    async with _raw(shared_key_service(), key) as http:
        await http.post(
            "/api/v1/keys/key-1/verify", json={"secret": "presented"}, extensions=rejection_test(401)
        )
        await http.get("/api/v1/system/version", extensions=rejection_test(401))
        alive = await http.get("/health")

    assert alive.status_code == 200


async def test_with_no_key_configured_the_gate_is_open(shared_key_service: Callable[..., ModuleType]) -> None:
    main = shared_key_service(key="")
    async with _raw(main, key=None) as http:
        issued = await _issued_key(main, key="")

        verified = await _tokens_client(http, key="").verify(key_id=issued.key_id, secret=issued.secret)

    assert verified == VerifyResult(True, "active", 5)


async def test_a_request_no_operation_admits_is_unroutable_without_an_identity_too(
    shared_key_service: Callable[..., ModuleType],
) -> None:
    """Rejection path: a path no operation has, another method, and the time operation of
    a wall-time service, each with the key."""
    async with _raw(shared_key_service()) as http:
        await http.get("/api/v1/unknown", extensions=rejection_test(404))
        await http.patch("/api/v1/keys/key-1", extensions=rejection_test(405))
        await http.post("/api/v1/system/time", json={"now": 1}, extensions=rejection_test(404))


@pytest.mark.parametrize(
    ("credential", "principals"), [(False, False), (True, False), (False, True)], ids=["neither", "credential", "trust"]
)
async def test_a_service_without_a_whole_identity_takes_the_shared_key_and_logs_so(
    shared_key_service: Callable[..., ModuleType], caplog: pytest.LogCaptureFixture, credential: bool, principals: bool
) -> None:
    """One trusting principals with no credential could verify a request and answer it
    unsigned, which no signing client can read."""
    with caplog.at_level("WARNING"):
        main = shared_key_service(credential=credential, principals=principals)
    async with _raw(main) as http:
        verified = await _tokens_client(http).verify(key_id="key-1", secret="presented")
        await http.get("/api/v1/system/version")

    assert verified == VerifyResult(False, None, 0)
    assert [record.getMessage() for record in caplog.records if "X-Admin-Key" in record.getMessage()]


async def test_a_service_with_an_identity_refuses_the_shared_key_and_runs_no_handler(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rejection path: a verification with the key and no signature."""
    dispatched: list[object] = []
    monkeypatch.setattr(
        service.container.resolved_keys_service, "verify", lambda **presented: dispatched.append(presented)
    )
    async with httpx.AsyncClient(transport=served(service.app)) as http:
        await http.post(
            f"{BASE_URL}/api/v1/keys/key-1/verify",
            json={"secret": "presented"},
            headers={"X-Admin-Key": ADMIN_KEY},
            extensions=rejection_test(400, "unsupported_protocol"),
        )

    assert dispatched == []
