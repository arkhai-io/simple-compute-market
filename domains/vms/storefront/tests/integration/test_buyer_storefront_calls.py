"""A settle the VM buyer's calls send again, against the storefront it settles with.

Application integration: the shared buyer loop, the buyer's storefront client, and the
storefront's routes, admission core, payments stage and database are real. The storefront
runs on the test's event loop, where the delivery a settle starts must be awaited, and the
buyer in a thread of its own.
"""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing

import httpx
import injected_time
import pytest
from arkhai_vms_buyer.storefront_calls import VmStorefrontCalls
from core_buyer.orchestration import submit_settlement_request, wait_for_settlement
from injected_time import InjectedTime
from market_identity import TrustedIdentitySet
from market_signed_http import NetworkTransport
from market_signed_http.fixtures.answer_check import AnswerCheck

from tests.admission import DOCUMENT
from tests.buyer_transport import Recorded, buying_through
from tests.integration.test_payment_settlement import BUYER, NEGOTIATION, SELLER
from tests.integration.test_payment_settlement import make as make
from tests.loopback import served

NOW = 1_794_822_300


@pytest.fixture
def source():
    before = injected_time.installed()
    held = InjectedTime(start=NOW)
    injected_time.install(held)
    yield held
    injected_time.install(before)


@pytest.mark.asyncio
async def test_a_settle_whose_answer_was_lost_is_resolved_as_its_exact_retry(source, make):
    h = await make()
    h.serve()

    def settle(url: str) -> dict:
        calls = VmStorefrontCalls(
            url, signer=BUYER, trusted=lambda: TrustedIdentitySet(identities=(SELLER.identity,))
        )
        submit_settlement_request(
            calls=calls,
            escrow_uid=NEGOTIATION,
            payload={"negotiation_id": NEGOTIATION},
            principal=BUYER.identity,
            max_attempts=2,
            retryable=lambda failure: isinstance(failure, httpx.TransportError),
            sleep=lambda _seconds: source.set(NOW + 3),
        )
        return wait_for_settlement(calls=calls, escrow_uid=NEGOTIATION, poll_interval=0)

    async with served(h.app) as url:
        transport = Recorded(AnswerCheck(NetworkTransport(), DOCUMENT, url), lost=1)
        with buying_through(transport):
            final = await asyncio.to_thread(settle, url)
        await h.delivered()

    first, again, *_ = transport.sent
    assert first == again
    assert first[0] == f"/api/v1/settle/{NEGOTIATION}"
    assert final["status"] == "ready"
    assert h.delivery.starts == [NEGOTIATION]
    with closing(sqlite3.connect(h.db.db_path)) as conn:
        replays = conn.execute("SELECT resolution FROM authenticated_request_replay").fetchall()
    # The two sends of the settle are one request; each status read is another of its own.
    assert len(replays) == len(transport.sent) - 1
