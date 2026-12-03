"""The storefront's admission core over a real migrated storefront database.

A minimal application with storefront routes admitting through the core, its
replay rows in the storefront's own database. The first cases sign through
``kit/identity``'s version 3 profile; the typed-client cases drive the same
application through ``StorefrontClient``, as a storefront's callers do.
"""

from __future__ import annotations

import json
import sqlite3
import uuid

import httpx
import injected_time
import pytest
from fastapi import Depends, FastAPI
from market_authenticated_requests import (
    Admitted,
    AuthenticatedRequestsSettings,
    RouteAdmission,
    RouteInventoryError,
    SignedOutcome,
    Unauthenticated,
    install,
    path_resource,
)
from market_identity import (
    CapturedEnvelope,
    Ed25519Signer,
    ExactRetry,
    MarketRequest,
    RequestRecord,
    ResponseRecord,
    TrustedIdentitySet,
    VerificationCode,
    sign_market_request,
    verify_market_response,
    verify_request_evidence,
    verify_response_evidence,
)
from market_identity.fixtures.accounts import build_account_certificate
from storefront_client import StorefrontClient, StorefrontClientError

from core_database import core_database
from core_storefront.admission import (
    ADMIN_ROLE,
    BUYER_ROLE,
    STOREFRONT_UNAUTHENTICATED_PATHS,
    AnyVerifiedPrincipal,
    SignedOutcomeCaptures,
    storefront_admission_core,
)

# Development keys, never used on a public network.
STOREFRONT = Ed25519Signer(b"\x41" * 32)
ADMINISTRATOR = Ed25519Signer(b"\x42" * 32)
BUYER = Ed25519Signer(b"\x43" * 32)
NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def _time():
    before = injected_time.installed()
    injected_time.install(injected_time.InjectedTime(start=NOW))
    yield
    injected_time.install(before)


def _trust(role: str):
    if role == ADMIN_ROLE:
        return TrustedIdentitySet(identities=(ADMINISTRATOR.identity,))
    return AnyVerifiedPrincipal()


def _storefront(tmp_path, captured: list[SignedOutcome]):
    database = core_database(tmp_path / "storefront.db")
    captures = SignedOutcomeCaptures()
    captures.register(["listing_pause", "negotiate_new"], captured.append)
    core = storefront_admission_core(
        signer=lambda: STOREFRONT,
        trust=_trust,
        database_path=lambda: database,
        settings=AuthenticatedRequestsSettings(),
        captures=captures,
    )
    app = FastAPI()
    calls: list[str] = []

    @app.post("/api/v1/admin/listings/{listing_id}/pause")
    async def pause(
        listing_id: str,
        admitted: Admitted = Depends(
            RouteAdmission(
                core,
                operation="listing_pause",
                roles={ADMIN_ROLE},
                exact_retry=ExactRetry.RECORDED,
                resource=path_resource("listing_id"),
            )
        ),
    ) -> dict:
        calls.append(listing_id)
        return {"listing_id": listing_id, "paused": len(calls)}

    @app.get("/api/v1/negotiations/{negotiation_id}/fails")
    async def fails(
        negotiation_id: str,
        admitted: Admitted = Depends(
            RouteAdmission(
                core,
                operation="negotiation_fails",
                roles={BUYER_ROLE},
                exact_retry=ExactRetry.RERUN,
                resource=path_resource("negotiation_id"),
            )
        ),
    ) -> dict:
        raise RuntimeError("the handler failed")

    @app.post("/api/v1/listings/{listing_id}/negotiate/new")
    async def negotiate_new(
        listing_id: str,
        admitted: Admitted = Depends(
            RouteAdmission(
                core,
                operation="negotiate_new",
                roles={BUYER_ROLE},
                exact_retry=ExactRetry.RECORDED,
                resource=path_resource("listing_id"),
            )
        ),
    ) -> dict:
        return {"listing_id": listing_id, "action": "counter"}

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    wrapped = install(app, core, unauthenticated=Unauthenticated.of(*STOREFRONT_UNAUTHENTICATED_PATHS))
    return wrapped, database, calls


def _signed(signer, *, role, method, operation, resource, request_id=None, account=None):
    request = MarketRequest(
        method=method,
        role=role,
        operation=operation,
        resource=resource,
        request_id=request_id or uuid.uuid4().hex,
        origin=NOW,
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=b"",
        created=NOW,
        audience=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
        account=account,
    )
    return request, signed


def _verified(response: httpx.Response, request: MarketRequest) -> bool:
    result = verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=request.binding,
        expected_principals=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
        now=NOW,
        max_skew=300,
    )
    return result.code == VerificationCode.VERIFIED


async def test_a_recorded_route_is_admitted_once_and_its_retry_answered_from_the_database(
    tmp_path,
) -> None:
    captured: list[SignedOutcome] = []
    app, database, calls = _storefront(tmp_path, captured)
    request, signed = _signed(
        ADMINISTRATOR,
        role=ADMIN_ROLE,
        method="POST",
        operation="listing_pause",
        resource="lst-1",
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sf") as http:
        first = await http.post("/api/v1/admin/listings/lst-1/pause", headers=signed.headers)
        _, resigned = _signed(
            ADMINISTRATOR,
            role=ADMIN_ROLE,
            method="POST",
            operation="listing_pause",
            resource="lst-1",
            request_id=request.request_id,
        )
        retry = await http.post("/api/v1/admin/listings/lst-1/pause", headers=resigned.headers)

    assert first.status_code == retry.status_code == 200
    assert json.loads(first.content) == json.loads(retry.content) == {"listing_id": "lst-1", "paused": 1}
    assert calls == ["lst-1"]
    assert _verified(first, request) and _verified(retry, request)
    with sqlite3.connect(database) as connection:
        assert connection.execute(
            "SELECT request_id, outcome_status FROM authenticated_request_replay"
        ).fetchall() == [(request.request_id, 200)]
    # Each signed answer reached the capture as both records with their bodies,
    # each verifying offline.
    assert len(captured) == 2
    outcome = captured[0]
    assert verify_request_evidence(
        outcome.request,
        body=outcome.request_body,
        trusted=TrustedIdentitySet(identities=(ADMINISTRATOR.identity,)),
    ).code == VerificationCode.VERIFIED
    assert verify_response_evidence(
        outcome.response,
        body=outcome.response_body,
        trusted=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
    ).code == VerificationCode.VERIFIED


async def test_an_untrusted_administrator_is_refused_signed(tmp_path) -> None:
    app, _, calls = _storefront(tmp_path, [])
    request, signed = _signed(
        BUYER,
        role=ADMIN_ROLE,
        method="POST",
        operation="listing_pause",
        resource="lst-1",
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sf") as http:
        response = await http.post("/api/v1/admin/listings/lst-1/pause", headers=signed.headers)

    assert response.status_code == 403
    assert _verified(response, request)
    assert calls == []


async def test_a_route_raising_after_authentication_is_answered_with_a_signed_500(tmp_path) -> None:
    app, _, _ = _storefront(tmp_path, [])
    request, signed = _signed(
        BUYER,
        role=BUYER_ROLE,
        method="GET",
        operation="negotiation_fails",
        resource="neg-1",
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sf") as http:
        response = await http.get("/api/v1/negotiations/neg-1/fails", headers=signed.headers)

    assert response.status_code == 500
    assert _verified(response, request)
    assert "the handler failed" not in response.text


async def test_a_storefront_trusting_no_issuer_refuses_a_valid_certificate_signed(tmp_path) -> None:
    """marketplace-identity, "An authority trusting no issuer receives a certificate".

    A rejection-path test: no storefront client carries a certificate, since no
    storefront publishes a descriptor listing an issuer, so the request is signed
    through the identity kit's profile, and its refusal verified as the typed client
    verifies every answer. The certificate is valid, from the identity kit's
    development issuer, and bound to the administrator's key.
    """

    app, database, calls = _storefront(tmp_path, [])
    certificate = build_account_certificate(ADMINISTRATOR.identity, now=NOW)
    request, signed = _signed(
        ADMINISTRATOR,
        role=ADMIN_ROLE,
        method="POST",
        operation="listing_pause",
        resource="lst-1",
        account=certificate,
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sf") as http:
        response = await http.post("/api/v1/admin/listings/lst-1/pause", headers=signed.headers)

    assert response.status_code == 401
    assert response.json() == {"code": "account_certificate_refused", "check": "issuer_not_trusted"}
    assert _verified(response, request)
    assert calls == []
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM authenticated_request_replay").fetchone() == (0,)


async def test_health_is_served_unauthenticated(tmp_path) -> None:
    app, _, _ = _storefront(tmp_path, [])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sf") as http:
        response = await http.get("/health")

    assert response.status_code == 200
    assert "signature" not in response.headers


def test_a_storefront_with_an_undeclared_route_refuses_to_start_naming_it(tmp_path) -> None:
    database = core_database(tmp_path / "storefront.db")
    core = storefront_admission_core(
        signer=lambda: STOREFRONT,
        trust=_trust,
        database_path=lambda: database,
        settings=AuthenticatedRequestsSettings(),
    )
    app = FastAPI()

    @app.post("/api/v1/admin/forgotten")
    async def forgotten() -> None: ...

    with pytest.raises(RouteInventoryError, match="POST /api/v1/admin/forgotten"):
        install(app, core, unauthenticated=Unauthenticated.of(*STOREFRONT_UNAUTHENTICATED_PATHS))


def _client(app, signer, role: str, capture=None) -> StorefrontClient:
    return StorefrontClient(
        "http://sf",
        signer=signer,
        caller_role=role,
        expected_publishers=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
        transport=httpx.ASGITransport(app=app),
        capture=capture,
    )


async def test_a_route_raising_after_authentication_answers_a_500_the_typed_client_verifies(
    tmp_path,
) -> None:
    """marketplace-identity, "A storefront route raises after authentication":
    the client verifies the signed 500 before raising for its status, so it
    raises the status error rather than an unauthenticated-answer error."""
    app, _, _ = _storefront(tmp_path, [])
    verified: list[CapturedEnvelope] = []
    client = _client(app, BUYER, BUYER_ROLE, capture=verified.append)
    try:
        with pytest.raises(StorefrontClientError) as failed:
            await client.authenticated_request(
                "GET",
                "/api/v1/negotiations/neg-1/fails",
                role=BUYER_ROLE,
                operation="negotiation_fails",
                resource="neg-1",
            )
    finally:
        await client.close()

    assert failed.value.status_code == 500
    assert "returned 500" in str(failed.value)
    responses = [item.envelope for item in verified if isinstance(item.envelope, ResponseRecord)]
    assert [(record.status, record.principal) for record in responses] == [
        (500, f"{STOREFRONT.identity.scheme.value}:{STOREFRONT.identity.identifier}")
    ]


async def test_a_negotiation_message_sent_through_the_typed_client_is_captured_as_records(
    tmp_path,
) -> None:
    """The storefront keeps the buyer's signed opening and its own signed answer
    as records with their exact bodies, each verifying offline."""
    captured: list[SignedOutcome] = []
    app, _, _ = _storefront(tmp_path, captured)
    client = _client(app, BUYER, BUYER_ROLE)
    try:
        answer = await client.authenticated_request(
            "POST",
            "/api/v1/listings/lst-1/negotiate/new",
            role=BUYER_ROLE,
            operation="negotiate_new",
            resource="lst-1",
            body={"listing_id": "lst-1", "proposal": {"amount": "10"}},
        )
    finally:
        await client.close()

    assert answer == {"listing_id": "lst-1", "action": "counter"}
    (outcome,) = captured
    assert isinstance(outcome.request, RequestRecord)
    assert outcome.request.operation == "negotiate_new"
    assert outcome.request.resource == "lst-1"
    assert json.loads(outcome.request_body) == {"listing_id": "lst-1", "proposal": {"amount": "10"}}
    request = verify_request_evidence(
        outcome.request,
        body=outcome.request_body,
        trusted=TrustedIdentitySet(identities=(BUYER.identity,)),
    )
    response = verify_response_evidence(
        outcome.response,
        body=outcome.response_body,
        trusted=TrustedIdentitySet(identities=(STOREFRONT.identity,)),
    )
    assert request.code == VerificationCode.VERIFIED
    assert response.code == VerificationCode.VERIFIED
    assert json.loads(outcome.response_body) == answer
