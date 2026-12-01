"""Lifecycle recovery, operator work and negotiation evidence capture leave the
event loop available.

Negotiation evidence is kept through the admission core's signed-outcome hook,
which the core runs in a worker thread before it sends the answer; the case
drives that capture through the storefront's own core.
"""

import asyncio
import threading

import pytest
from market_deal_servicing.evidence import transaction

from market_authenticated_requests import Answer, SignedOutcome
from market_identity import (
    MarketRequest,
    RequestBinding,
    TrustedIdentitySet,
    canonical_json,
    sign_market_request,
    sign_market_response,
)

import market_storefront.admission as admission
from tests.integration.test_payment_settlement import BUYER, NEGOTIATION, SELLER, make


def _accepting_round(h) -> Answer:
    """The storefront's signed answer accepting a buyer's round, as its core
    hands it to the signed-outcome hook."""
    now = h.lifecycle.clock()
    request_body = canonical_json({"action": "accept", "buyer_principal": BUYER.identity.model_dump(mode="json")})
    request = MarketRequest(
        method="POST", role="buyer", operation="negotiate_continue", resource=NEGOTIATION,
        request_id="fixture-round", origin=now,
    )
    signed_request = sign_market_request(
        signer=BUYER, request=request, body=request_body, created=now,
        audience=TrustedIdentitySet(identities=(SELLER.identity,)),
    )
    response_body = canonical_json({
        "negotiation_id": NEGOTIATION, "action": "accept", "agreement_bytes": "fixture accepted agreement",
    })
    response = sign_market_response(
        signer=SELLER, status=200, body=response_body,
        request=RequestBinding(method="POST", operation="negotiate_continue", resource=NEGOTIATION,
                               request_id="fixture-round"),
        created=now,
    )
    return Answer(200, [], response_body, SignedOutcome(
        request=signed_request.record, request_body=request_body,
        response=response.record, response_body=response_body,
    ))


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["cycle", "interrupt", "capture_negotiation"])
async def test_busy_writer_does_not_block_lifecycle_operations(make, operation):
    h = await make()
    h.serve()
    await h.settle()
    await h.delivered()
    locked = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    progressed = []

    def hold():
        with transaction(h.lifecycle.path):
            loop.call_soon_threadsafe(locked.set)
            progressed.append(release.wait(timeout=2))

    holder = asyncio.create_task(asyncio.to_thread(hold))
    await asyncio.wait_for(locked.wait(), 5)
    if operation == "cycle":
        action = h.lifecycle.cycle()
    elif operation == "interrupt":
        action = h.lifecycle.interrupt(
            NEGOTIATION, actor=SELLER.identity, operation_key="operator-end", reason="fixture maintenance",
        )
    else:
        action = admission.core.capture(_accepting_round(h))
    task = asyncio.create_task(action)
    try:
        await asyncio.sleep(0)  # One explicit scheduling turn, not elapsed-time ordering.
    finally:
        release.set()
        await holder
    await task
    assert progressed == [True], "SQLite blocked the event loop from releasing an independent writer"
    if operation == "capture_negotiation":
        record = await h.lifecycle.evidence.read(NEGOTIATION)
        kept = {item.evidence_id.split(":", 1)[0]: item for item in record.items}
        assert "request" in kept["buyer-envelope"].context
        assert "response" in kept["seller-envelope"].context
        assert record.acceptance_expires_at == h.data.mandate.expires
