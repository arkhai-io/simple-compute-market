"""A negotiation the bare-metal buyer leaves, and a settle it sends again, against the
storefront it deals with.

Application integration: the shared buyer loop, the buyer's storefront client, and the
storefront's routes, admission core and database are real, each answer held to the
storefront's specification.
"""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing

import httpx
import injected_time
import pytest
from arkhai_bare_metal import BareMetalProvisionTerms
from arkhai_bare_metal_buyer.storefront_calls import BareMetalStorefrontCalls, bare_metal_storefront_calls
from core_buyer.negotiation_client import negotiate_with_seller
from core_buyer.orchestration import submit_settlement_request
from injected_time import InjectedTime
from market_identity import TrustedIdentitySet
from market_policy.negotiation_middleware import NegotiationDecision

from buyer_transport import Recorded, buying_through
from integration.test_payment_settlement_client import BUYER, SELLER, enabled as enabled, harness as harness
from served_storefront import BASE_URL, served
from source_sites import SourceSite
from test_http_negotiation import (
    BUYER_SIGNER,
    SELLER_SIGNER,
    _app,
    _countering_runtime,
    _escrow_proposal,
    _insert_listing,
    _opening,
)

NOW = 1_794_822_300


async def test_a_rejected_counter_ends_the_negotiation_with_the_policy_s_reason(tmp_path) -> None:
    runtime = _countering_runtime(str(tmp_path / "storefront.db"), SourceSite())
    await _insert_listing(runtime)
    app = _app(runtime)

    def policy(history, context):
        if history:
            return NegotiationDecision(action="reject", reason="too_dear"), context
        return NegotiationDecision(action="counter", proposal=_escrow_proposal(80)), context

    def negotiate():
        return negotiate_with_seller(
            seller_url=BASE_URL,
            principal=BUYER_SIGNER.identity,
            storefront_calls=bare_metal_storefront_calls(BUYER_SIGNER),
            listing_id="listing-1",
            resolve_seller_principals=lambda: TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
            initial_price=80,
            max_price=100,
            unit_count=1,
            provision_terms=BareMetalProvisionTerms.model_validate(_opening()["provision_terms"]),
            escrow_proposal=_escrow_proposal(80),
            encode_escrow_proposal=dict,
            chain=[policy],
        )

    async with app.router.lifespan_context(app):
        transport = Recorded(served(app))
        with buying_through(transport):
            outcome = await asyncio.to_thread(negotiate)
        thread = await runtime.db.load_negotiation_thread_row(negotiation_id=outcome.negotiation_id)

    [_, (path, left)] = transport.sent
    assert path == f"/api/v1/negotiate/{outcome.negotiation_id}"
    assert (left["action"], left["reason"]) == ("exit", "too_dear")
    assert (outcome.status, outcome.reason) == ("exited", "too_dear")
    assert thread["terminal_state"] == "failure"


@pytest.fixture
def source():
    before = injected_time.installed()
    held = InjectedTime(start=NOW)
    injected_time.install(held)
    yield held
    injected_time.install(before)


async def test_a_settle_whose_answer_was_lost_is_resolved_as_its_exact_retry(source, harness) -> None:
    harness.serve()
    negotiation_id = harness.negotiation_id
    path = harness.runtime.db.db_path

    def requests() -> int:
        with closing(sqlite3.connect(path)) as conn:
            return conn.execute("SELECT count(*) FROM authenticated_request_replay").fetchone()[0]

    def settle() -> dict:
        calls = BareMetalStorefrontCalls(
            "http://test", signer=BUYER, trusted=lambda: TrustedIdentitySet(identities=(SELLER.identity,))
        )
        submit_settlement_request(
            calls=calls,
            escrow_uid=negotiation_id,
            payload={"negotiation_id": negotiation_id},
            principal=BUYER.identity,
            max_attempts=2,
            retryable=lambda failure: isinstance(failure, httpx.TransportError),
            sleep=lambda _seconds: source.set(NOW + 3),
        )
        return calls.settle_status(negotiation_id)

    before = requests()
    transport = Recorded(served(harness.app, base_url="http://test"), lost=1)
    with buying_through(transport):
        status = await asyncio.to_thread(settle)

    first, again, _ = transport.sent
    assert first == again
    assert first[0] == f"/api/v1/settle/{negotiation_id}"
    assert status["status"] != "pending"
    assert len(harness.provisioning.begin_calls) == 1
    # The two sends of the settle are one request, and the status read is another.
    assert requests() - before == 2
