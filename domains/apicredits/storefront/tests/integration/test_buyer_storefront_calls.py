"""The credits buyer's calls to this storefront, driven by the shared buyer loop.

Application integration: the buyer's loop, its storefront client, and the storefront's
routes, admission core, runtime and database are real. The buyer sends through the
transport that holds each answer to the storefront's specification.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from typing import Any

import httpx
import injected_time
import pytest
from apicredits_storefront_client import RefusalError
from arkhai_apicredits.negotiation import make_api_credits_provision_terms
from arkhai_apicredits_buyer.buyer_client import negotiate_with_seller
from arkhai_apicredits_buyer.storefront_calls import CreditsStorefrontCalls
from core_buyer.orchestration import submit_settlement_request, wait_for_settlement
from core_buyer.storefront_calls import failure_text
from injected_time import InjectedTime
from market_identity import Identity, TrustedIdentitySet
from market_policy.negotiation_middleware import NegotiationDecision, load_negotiation_chain

from tests._settings_overrides import settings_overrides
from tests.admission import BASE_URL, served
from tests.integration.credit_negotiation import (
    BUYER_SIGNER,
    LISTING_ID,
    PAYER_ACCOUNT,
    SELLER_SIGNER,
    payment_option,
    payment_selection,
)
from tests.integration.test_exact_selection_api import storefront  # noqa: F401 - a fixture
from tests.integration.test_payment_settlement import BUYER, NEGOTIATION, SELLER, harness  # noqa: F401 - harness is a fixture

NOW = 1_794_822_300


class Recorded(httpx.AsyncBaseTransport):
    """Keeps each request sent through ``inner``, and loses the first ``lost`` answers."""

    def __init__(self, inner: httpx.AsyncBaseTransport, *, lost: int = 0) -> None:
        self._inner = inner
        self._lost = lost
        self.sent: list[tuple[str, Any]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        self.sent.append((request.url.path, json.loads(content) if content else None))
        answer = await self._inner.handle_async_request(request)
        if len(self.sent) <= self._lost:
            raise httpx.ReadError("the answer was lost", request=request)
        return answer


def _trusting(seller: Identity) -> Callable[[], TrustedIdentitySet]:
    return lambda: TrustedIdentitySet(identities=(seller,))


def _negotiate(transport, chain, **policy_params):
    """Three credits, bounded by 100 each, opening where the policy does."""

    return negotiate_with_seller(
        seller_url=BASE_URL,
        principal=BUYER_SIGNER.identity,
        storefront_calls=lambda url, trusted: CreditsStorefrontCalls(
            url, signer=BUYER_SIGNER, trusted=trusted, transport=transport
        ),
        listing_id=LISTING_ID,
        initial_price=50,
        max_price=100,
        unit_count=3,
        provision_terms=make_api_credits_provision_terms(quantity=3, key_mode="new", key_id=None),
        settlement_selection=payment_selection(),
        policy_params=policy_params,
        chain=chain,
        resolve_seller_principals=_trusting(SELLER_SIGNER.identity),
    )


async def test_a_selection_with_no_amount_is_heard_and_refused_by_name(storefront):  # noqa: F811
    """The request may state no amount; an option priced by the credit needs one."""

    transport = Recorded(served(storefront.app))

    with pytest.raises(RefusalError) as refused:
        await asyncio.to_thread(_negotiate, transport, load_negotiation_chain(["listed_price"]))

    [(path, opening)] = transport.sent
    assert path == "/api/v1/negotiate/new"
    assert opening["proposal"] == {"fields": {}}
    assert opening["settlement_selection"]["settlement"]["payer_account"] == PAYER_ACCOUNT
    assert refused.value.status == 409
    assert "missing_amount" in failure_text(refused.value)


async def _answer_a_counter(app, answer):
    """Open at 250 for three credits, which this storefront counters, and make ``answer`` of the
    counter's proposal; gives the outcome and what was sent."""

    def policy(history, context):
        if history:
            return answer(history[-1].proposal), context
        opening = {**context.our_escrow_proposal, "fields": {"amount": "250"}}
        return NegotiationDecision(action="counter", proposal=opening), context

    transport = Recorded(served(app))
    chain = [*load_negotiation_chain(["buyer_escrow_shape_guard"]), policy]
    with settings_overrides(**{"negotiation.policies": ["bisection"]}):
        outcome = await asyncio.to_thread(
            _negotiate, transport, chain, _selected_settlement_option=payment_option().model_dump(mode="json")
        )
    return outcome, transport.sent


async def test_an_accepted_counter_states_the_selection_the_opening_did(storefront):  # noqa: F811
    outcome, sent = await _answer_a_counter(
        storefront.app, lambda proposal: NegotiationDecision(action="accept", proposal=proposal)
    )

    [(_, opening), (path, accepted)] = sent
    assert path == f"/api/v1/negotiate/{outcome.negotiation_id}"
    assert accepted["settlement_selection"] == opening["settlement_selection"]
    assert (outcome.status, outcome.agreed_amount) == ("agreed", 275)


async def test_a_counter_reaches_the_storefront_with_its_amount(storefront):  # noqa: F811
    """Only its amount, the listing's price, makes the buyer's second offer acceptable."""

    outcome, sent = await _answer_a_counter(
        storefront.app,
        lambda proposal: NegotiationDecision(
            action="counter", proposal={**proposal, "fields": {"amount": "300"}}
        ),
    )

    [_, (path, countered)] = sent
    assert path == f"/api/v1/negotiate/{outcome.negotiation_id}"
    assert countered["proposal"]["fields"] == {"amount": "300"}
    assert (outcome.status, outcome.agreed_amount) == ("agreed", 300)


async def test_a_rejected_counter_ends_the_negotiation(storefront):  # noqa: F811
    outcome, sent = await _answer_a_counter(
        storefront.app, lambda _proposal: NegotiationDecision(action="reject", reason="too_dear")
    )

    path, left = sent[-1]
    assert path == f"/api/v1/negotiate/{outcome.negotiation_id}"
    assert (left["action"], left["reason"]) == ("exit", "too_dear")
    assert (outcome.status, outcome.reason) == ("exited", "too_dear")
    thread = await storefront.db.load_negotiation_thread_row(negotiation_id=outcome.negotiation_id)
    assert thread["terminal_state"] == "failure"


@pytest.fixture
def source():
    before = injected_time.installed()
    held = InjectedTime(start=NOW)
    injected_time.install(held)
    yield held
    injected_time.install(before)


async def test_a_settle_whose_answer_was_lost_is_resolved_as_its_exact_retry(source, harness):  # noqa: F811
    h = await harness()
    h.serve()
    transport = Recorded(served(h.app), lost=1)
    captured = []
    calls = CreditsStorefrontCalls(
        BASE_URL, signer=BUYER, trusted=_trusting(SELLER.identity), capture=captured.append, transport=transport
    )

    def settle():
        return submit_settlement_request(
            calls=calls,
            escrow_uid=NEGOTIATION,
            payload={"negotiation_id": NEGOTIATION},
            principal=BUYER.identity,
            max_attempts=2,
            retryable=lambda failure: isinstance(failure, httpx.TransportError),
            sleep=lambda _seconds: source.set(NOW + 3),
        )

    settled = await asyncio.to_thread(settle)
    final = await asyncio.to_thread(lambda: wait_for_settlement(calls=calls, escrow_uid=NEGOTIATION))

    assert transport.sent[0] == transport.sent[1]
    assert settled["status"] == final["status"] == "ready"
    assert settled["tenant_credentials"] == final["tenant_credentials"]
    assert h.issuer.issued == [NEGOTIATION]
    with closing(sqlite3.connect(h.db.db_path)) as conn:
        replays = conn.execute(
            "SELECT request_id, resolution FROM authenticated_request_replay"
        ).fetchall()
    assert [resolution for _, resolution in replays] == ["rerun", "rerun"]
    # The two answers received, the settle's and the status's, each with its request.
    assert len(captured) == 4
