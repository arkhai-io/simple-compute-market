"""Deal heartbeat endpoint: the buyer's signed request, its exact retry, and binding.

Application integration: the storefront's application over a real store, called through its
client, which verifies each answer, with the answer check beneath. A heartbeat's send time is
its request's signed origin, which an exact retry repeats with the request's ID.
"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Iterator
from typing import Any

import injected_time
import pytest
import pytest_asyncio
from arkhai_vms_buyer.service_cli import send_heartbeat
from market_authenticated_requests import REPLAY_TABLE
from market_identity import Ed25519Signer, TrustedIdentitySet
from request_replay.harness import DoubleDispatchCase, run_double_dispatch, sqlite_snapshot
from vm_storefront_client import RefusalError, request_identity
from vm_storefront_client.generated import HeartbeatRecorded

import market_storefront.container as _container
from market_storefront.domain_runtime import build_vm_storefront_domain, build_vm_storefront_registry
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient
from tests.admission import BASE_URL, application, client_of, served
from tests.buyer_transport import buying_through

BUYER = Ed25519Signer(b"\x31" * 32)
OTHER = Ed25519Signer(b"\x32" * 32)
SELLER = Ed25519Signer(b"\x33" * 32)
ESCROW_UID = "0x" + "ee" * 32
START = 1_800_000_000


def _body(*, buyer=BUYER, payload=None) -> dict:
    return {
        "buyer_principal": buyer.identity.model_dump(mode="json"),
        "seller_principal": SELLER.identity.model_dump(mode="json"),
        **({} if payload is None else {"payload": payload}),
    }


async def _send(
    app: Any, *, signer=BUYER, body=None, resource=ESCROW_UID, request_id: str, origin: int | None = None
) -> HeartbeatRecorded:
    """The answer to a heartbeat sent now under ``request_id`` and ``origin``, its send
    time, which defaults to now."""

    async with client_of(app, signer, "buyer", publisher=SELLER.identity) as client:
        return await client.record_heartbeat(
            resource,
            _body() if body is None else body,
            _headers=request_identity(
                request_id=request_id, origin=injected_time.now() if origin is None else origin
            ),
        )


async def _refused(app: Any, **request: Any) -> RefusalError:
    with pytest.raises(RefusalError) as refused:
        await _send(app, **request)
    assert refused.value.unverified is None
    return refused.value


@pytest.fixture(autouse=True)
def injected_clock() -> Iterator[injected_time.InjectedTime]:
    previous = injected_time.installed()
    source = injected_time.install(injected_time.InjectedTime(START))
    yield source
    injected_time.install(previous)


@pytest_asyncio.fixture
async def storefront(tmp_path):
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

    yield application(), db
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
async def test_ed25519_heartbeat_round_trip(storefront):
    app, db = storefront
    # The cadence the deal was accepted under, not the storefront's setting.
    await _commit_plan(
        db,
        service_terms={"heartbeat": {"schema": "vms.heartbeat.v1", "interval_seconds": 45}},
    )
    recorded = (await _send(app, request_id="heartbeat-round-trip")).to_dict()

    assert recorded["deal_ref"] == ESCROW_UID
    assert recorded["buyer_principal"] == BUYER.identity.model_dump(mode="json")
    assert recorded["seller_principal"] == SELLER.identity.model_dump(mode="json")
    assert recorded["heartbeat_count"] == 1
    assert recorded["sent_at_unix"] == START
    assert recorded["next_expected_by_unix"] == START + 45

    stored = await db.latest_heartbeat(ESCROW_UID)
    assert stored["buyer_principal"] == BUYER.identity.model_dump(mode="json")
    assert stored["seller_principal"] == SELLER.identity.model_dump(mode="json")
    assert stored["payload"]["schema"] == "vms.heartbeat.v1"
    assert stored["payload"]["status"] == "healthy"


@pytest.mark.asyncio
async def test_the_buyer_s_service_command_records_a_heartbeat(storefront):
    app, db = storefront

    def beat():
        return send_heartbeat(
            seller_url=BASE_URL, deal_ref=ESCROW_UID, principal=BUYER.identity, signer=BUYER,
            seller_principal=SELLER.identity,
            resolve_seller_principals=lambda: TrustedIdentitySet(identities=(SELLER.identity,)),
        )

    with buying_through(served(app)):
        acknowledged = await asyncio.to_thread(beat)

    assert (acknowledged.deal_ref, acknowledged.heartbeat_count) == (ESCROW_UID, 1)
    stored = await db.latest_heartbeat(ESCROW_UID)
    assert stored["payload"] == {"schema": "vms.heartbeat.v1", "status": "healthy"}


@pytest.mark.asyncio
async def test_a_deal_whose_plan_has_no_heartbeat_term_expects_none(storefront):
    """A deal that is not oracle-gated records the heartbeat and expects none."""
    app, db = storefront
    await _commit_plan(db, service_terms={})
    recorded = await _send(app, request_id="heartbeat-no-term")

    assert recorded.heartbeat_count == 1
    assert recorded.next_expected_by_unix is None


@pytest.mark.asyncio
async def test_an_exact_retry_is_answered_as_recorded_and_a_changed_reuse_refused(storefront):
    """An exact retry re-runs, and its heartbeat, already stored, is answered
    as recorded with nothing stored again; the same request ID with another
    body is changed reuse, refused before dispatch."""
    app, db = storefront
    first = await _send(app, request_id="heartbeat-replay")

    retry = await _send(app, request_id="heartbeat-replay", origin=START)
    assert retry == first
    assert await db.count_heartbeats(ESCROW_UID) == 1

    changed = await _refused(
        app, body=_body(payload={"status": "mutated"}), request_id="heartbeat-replay", origin=START,
    )
    assert changed.status == 409
    assert await db.count_heartbeats(ESCROW_UID) == 1


@pytest.mark.asyncio
async def test_an_accepted_heartbeat_retried_outside_the_skew_is_answered_as_recorded(
    storefront, injected_clock
):
    """settlement-servicing "An accepted heartbeat is retried": a heartbeat
    whose send time has left the skew window, retried after a newer one landed,
    is answered as it was recorded rather than as stale or not newer."""
    app, db = storefront
    await _send(app, request_id="heartbeat-early")
    injected_clock.set(START + 600)
    newer = await _send(app, request_id="heartbeat-later")
    assert newer.heartbeat_count == 2

    retry = await _send(app, request_id="heartbeat-early", origin=START)

    assert retry.sent_at_unix == START
    assert await db.count_heartbeats(ESCROW_UID) == 2


@pytest.mark.asyncio
async def test_proof_by_another_principal_is_rejected(storefront):
    app, _db = storefront
    refusal = await _refused(
        app, signer=OTHER, body=_body(), resource=ESCROW_UID, request_id="heartbeat-wrong-proof",
    )
    assert refusal.status == 403


@pytest.mark.asyncio
async def test_wrong_durable_buyer_binding_is_rejected(storefront):
    app, _db = storefront
    refusal = await _refused(
        app, signer=OTHER, body=_body(buyer=OTHER), resource=ESCROW_UID, request_id="heartbeat-wrong-buyer",
    )
    assert refusal.status == 403
    assert "buyer" in str(refusal.body["detail"])


@pytest.mark.asyncio
async def test_unknown_deal_is_404(storefront):
    app, _db = storefront
    uid = "0x" + "55" * 32
    refusal = await _refused(
        app, signer=BUYER, body=_body(), resource=uid, request_id="heartbeat-unknown-deal",
    )
    assert refusal.status == 404


@pytest.mark.asyncio
async def test_bad_payload_schema_is_400(storefront):
    app, _db = storefront
    refusal = await _refused(
        app, signer=BUYER, body=_body(payload={"schema": "bogus.v9"}), resource=ESCROW_UID, request_id="heartbeat-bad-schema",
    )
    assert refusal.status == 400


def _snapshot(db) -> dict:
    with sqlite3.connect(db.db_path) as conn:
        return sqlite_snapshot(conn, exclude={REPLAY_TABLE, "stage_events"})


@pytest.mark.asyncio
async def test_a_heartbeat_retried_after_a_newer_one_changes_nothing(storefront, injected_clock):
    """The heartbeat's double-dispatch case: its exact retry after a newer
    heartbeat leaves the deal's heartbeats as the newer one left them, and is
    answered as the route answers that send time now."""
    app, db = storefront

    async def later_write():
        injected_clock.set(START + 60)
        await _send(app, request_id="heartbeat-newer")

    await run_double_dispatch(
        DoubleDispatchCase(
            operation="deal_heartbeat",
            request=lambda: _answer(_send(app, request_id="heartbeat-first")),
            later_write=later_write,
            exact_retry=lambda: _answer(_send(app, request_id="heartbeat-first", origin=START)),
            current_answer=lambda: _answer(_send(app, request_id="heartbeat-again", origin=START)),
        ),
        snapshot=lambda: _snapshot(db),
    )


async def _answer(sent) -> dict[str, Any]:
    return (await sent).to_dict()
