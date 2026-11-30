"""Deal heartbeat endpoint: the buyer's signed request, its exact retry, and binding.

Each request is signed here under the version 3 profile and sent raw, which is
deferred debt: the buyer's heartbeat sender (``arkhai_vms_buyer.service_cli.
send_heartbeat``) takes a URL and no transport or request-ID seam, so it cannot
drive the route in process. Its send time is the request's signed origin, which
an exact retry repeats under a fresh signature.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator

import httpx
import injected_time
import pytest
import pytest_asyncio
from fastapi import FastAPI
from market_authenticated_requests import REPLAY_TABLE
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    RequestBinding,
    TrustedIdentitySet,
    sign_market_request,
    verify_market_response,
)
from request_replay.harness import DoubleDispatchCase, run_double_dispatch, sqlite_snapshot

import market_storefront.container as _container
from market_storefront.admission import install_admission
from market_storefront.domain_runtime import build_vm_storefront_domain, build_vm_storefront_registry
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient

BUYER = Ed25519Signer(b"\x31" * 32)
OTHER = Ed25519Signer(b"\x32" * 32)
SELLER = Ed25519Signer(b"\x33" * 32)
STOREFRONT = TrustedIdentitySet(identities=(SELLER.identity,))
ESCROW_UID = "0x" + "ee" * 32
START = 1_800_000_000


def _body(*, buyer=BUYER, payload=None) -> dict:
    return {
        "buyer_principal": buyer.identity.model_dump(mode="json"),
        "seller_principal": SELLER.identity.model_dump(mode="json"),
        "payload": {} if payload is None else payload,
    }


def _signed(
    *,
    signer,
    body: dict,
    resource: str = ESCROW_UID,
    request_id: str,
    origin: int | None = None,
) -> tuple[bytes, dict[str, str]]:
    """The body as sent and the headers signing it now, under ``origin``, the
    heartbeat's send time, which defaults to now."""
    now = injected_time.now()
    content = json.dumps(body).encode()
    signed = sign_market_request(
        signer=signer,
        request=MarketRequest(
            method="POST",
            role="buyer",
            operation="deal_heartbeat",
            resource=resource,
            request_id=request_id,
            origin=now if origin is None else origin,
        ),
        body=content,
        created=now,
        audience=STOREFRONT,
    )
    return content, {**signed.headers, "Content-Type": "application/json"}


async def _send(c, *, signer=BUYER, body=None, resource=ESCROW_UID, request_id, origin=None):
    content, headers = _signed(
        signer=signer, body=_body() if body is None else body, resource=resource,
        request_id=request_id, origin=origin,
    )
    return await c.post(f"/api/v1/deals/{resource}/heartbeat", content=content, headers=headers)


def _verified(response: httpx.Response, request_id: str) -> bool:
    return verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=RequestBinding(
            method="POST", operation="deal_heartbeat", resource=ESCROW_UID, request_id=request_id,
        ),
        expected_principals=STOREFRONT,
        now=injected_time.now(),
        max_skew=300,
    ).verified


@pytest.fixture(autouse=True)
def injected_clock() -> Iterator[injected_time.InjectedTime]:
    previous = injected_time.installed()
    source = injected_time.install(injected_time.InjectedTime(START))
    yield source
    injected_time.install(previous)


@pytest_asyncio.fixture
async def client(tmp_path):
    migrate_storefront_database(tmp_path / "deals-test.db")
    db = SQLiteClient(db_path=str(tmp_path / "deals-test.db"), registry=build_vm_storefront_registry(build_vm_storefront_domain()))
    await db.create_negotiation_thread(
        negotiation_id="neg-hb-1",
        our_listing_id="lst-1",
        their_listing_id="",
        our_agent_id=SELLER.identity.identifier,
        their_agent_id=BUYER.identity.identifier,
        buyer_principal=BUYER.identity,
        seller_principal=SELLER.identity,
        owner_id=SELLER.identity.identifier,
    )
    await db.insert_escrow(
        escrow_uid=ESCROW_UID,
        negotiation_id="neg-hb-1",
        chain_name=None,
        escrow_address=None,
        status="ready",
    )
    _container.resolved_sqlite_client = db
    _container.resolved_marketplace_signer = SELLER

    from market_storefront.controllers.deals_controller import router

    app = FastAPI()
    app.include_router(router)
    app = install_admission(app)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c, db
    _container.resolved_marketplace_signer = None


async def _commit_plan(db, *, service_terms: dict) -> None:
    await db.commit_settlement_plan(
        negotiation_id="neg-hb-1",
        settlement_plan={
            "obligations": [],
            "buyer_principal": BUYER.identity.model_dump(mode="json"),
            "seller_principal": SELLER.identity.model_dump(mode="json"),
            "service_terms": service_terms,
        },
        buyer_principal=BUYER.identity,
        seller_principal=SELLER.identity,
    )


@pytest.mark.asyncio
async def test_ed25519_heartbeat_round_trip(client):
    c, db = client
    # The cadence the deal was accepted under, not the storefront's setting.
    await _commit_plan(
        db,
        service_terms={"heartbeat": {"schema": "vms.heartbeat.v1", "interval_seconds": 45}},
    )
    response = await _send(c, request_id="heartbeat-round-trip")

    assert response.status_code == 200, response.text
    assert _verified(response, "heartbeat-round-trip")
    timestamp = START
    payload = response.json()
    assert payload["deal_ref"] == ESCROW_UID
    assert payload["buyer_principal"] == BUYER.identity.model_dump(mode="json")
    assert payload["seller_principal"] == SELLER.identity.model_dump(mode="json")
    assert payload["heartbeat_count"] == 1
    assert payload["sent_at_unix"] == float(timestamp)
    assert payload["next_expected_by_unix"] == float(timestamp) + 45

    stored = await db.latest_heartbeat(ESCROW_UID)
    assert stored["buyer_principal"] == BUYER.identity.model_dump(mode="json")
    assert stored["seller_principal"] == SELLER.identity.model_dump(mode="json")
    assert stored["payload"]["schema"] == "vms.heartbeat.v1"
    assert stored["payload"]["status"] == "healthy"


@pytest.mark.asyncio
async def test_a_deal_whose_plan_has_no_heartbeat_term_expects_none(client):
    """A deal that is not oracle-gated records the heartbeat and expects none."""
    c, db = client
    await _commit_plan(db, service_terms={})
    response = await _send(c, request_id="heartbeat-no-term")

    assert response.status_code == 200, response.text
    assert response.json()["heartbeat_count"] == 1
    assert response.json()["next_expected_by_unix"] is None


@pytest.mark.asyncio
async def test_an_exact_retry_is_answered_as_recorded_and_a_changed_reuse_refused(client):
    """An exact retry re-runs, and its heartbeat, already stored, is answered
    as recorded with nothing stored again; the same request ID with another
    body is changed reuse, refused before dispatch."""
    c, db = client
    first = await _send(c, request_id="heartbeat-replay")
    assert first.status_code == 200

    retry = await _send(c, request_id="heartbeat-replay", origin=START)
    assert retry.status_code == 200 and retry.json() == first.json()
    assert _verified(retry, "heartbeat-replay")
    assert await db.count_heartbeats(ESCROW_UID) == 1

    changed = await _send(
        c, body=_body(payload={"status": "mutated"}), request_id="heartbeat-replay", origin=START,
    )
    # A rejection path: its status and its signature only.
    assert changed.status_code == 409 and _verified(changed, "heartbeat-replay")
    assert await db.count_heartbeats(ESCROW_UID) == 1


@pytest.mark.asyncio
async def test_an_accepted_heartbeat_retried_outside_the_skew_is_answered_as_recorded(
    client, injected_clock
):
    """settlement-servicing "An accepted heartbeat is retried": a heartbeat
    whose send time has left the skew window, retried after a newer one landed,
    is answered as it was recorded rather than as stale or not newer."""
    c, db = client
    first = await _send(c, request_id="heartbeat-early")
    assert first.status_code == 200
    injected_clock.set(START + 600)
    newer = await _send(c, request_id="heartbeat-later")
    assert newer.status_code == 200 and newer.json()["heartbeat_count"] == 2

    retry = await _send(c, request_id="heartbeat-early", origin=START)

    assert retry.status_code == 200, retry.text
    assert retry.json()["sent_at_unix"] == START
    assert _verified(retry, "heartbeat-early")
    assert await db.count_heartbeats(ESCROW_UID) == 2


@pytest.mark.asyncio
async def test_proof_by_another_principal_is_rejected(client):
    c, _db = client
    response = await _send(
        c, signer=OTHER, body=_body(), resource=ESCROW_UID, request_id="heartbeat-wrong-proof",
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_wrong_durable_buyer_binding_is_rejected(client):
    c, _db = client
    response = await _send(
        c, signer=OTHER, body=_body(buyer=OTHER), resource=ESCROW_UID, request_id="heartbeat-wrong-buyer",
    )
    assert response.status_code == 403
    assert "buyer" in response.json()["detail"]


@pytest.mark.asyncio
async def test_unknown_deal_is_404(client):
    c, _db = client
    uid = "0x" + "55" * 32
    response = await _send(
        c, signer=BUYER, body=_body(), resource=uid, request_id="heartbeat-unknown-deal",
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_bad_payload_schema_is_400(client):
    c, _db = client
    response = await _send(
        c, signer=BUYER, body=_body(payload={"schema": "bogus.v9"}), resource=ESCROW_UID, request_id="heartbeat-bad-schema",
    )
    assert response.status_code == 400


def _snapshot(db) -> dict:
    with sqlite3.connect(db.db_path) as conn:
        return sqlite_snapshot(conn, exclude={REPLAY_TABLE, "stage_events"})


@pytest.mark.asyncio
async def test_a_heartbeat_retried_after_a_newer_one_changes_nothing(client, injected_clock):
    """The heartbeat's double-dispatch case: its exact retry after a newer
    heartbeat leaves the deal's heartbeats as the newer one left them, and is
    answered as the route answers that send time now."""
    c, db = client

    async def later_write():
        injected_clock.set(START + 60)
        assert (await _send(c, request_id="heartbeat-newer")).status_code == 200

    await run_double_dispatch(
        DoubleDispatchCase(
            operation="deal_heartbeat",
            request=lambda: _answer(_send(c, request_id="heartbeat-first")),
            later_write=later_write,
            exact_retry=lambda: _answer(_send(c, request_id="heartbeat-first", origin=START)),
            current_answer=lambda: _answer(_send(c, request_id="heartbeat-again", origin=START)),
        ),
        snapshot=lambda: _snapshot(db),
    )


async def _answer(sent) -> tuple[int, dict]:
    response = await sent
    return response.status_code, response.json()
