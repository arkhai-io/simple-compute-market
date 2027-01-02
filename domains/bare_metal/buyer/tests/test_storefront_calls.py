"""The bare-metal buyer's calls to its storefront, as each piece of shared buyer code states
them, and its own reads of a delivery."""

from __future__ import annotations

import inspect

import core_buyer
import httpx
import injected_time
import pytest
from bare_metal_storefront_client import specification
from core_buyer.storefront_calls import StorefrontCalls
from market_contact_exchange import BuyerIntroductionCalls
from market_deal_lifecycle_buyer import LifecycleCallError, LifecycleCalls
from market_signed_http.fixtures.hand_made_calls import hand_made_calls

import arkhai_bare_metal_buyer
from arkhai_bare_metal_buyer.storefront_calls import (
    BareMetalDeliveryCalls,
    BareMetalIntroductionCalls,
    BareMetalLifecycleCalls,
    BareMetalStorefrontCalls,
    storefront_client,
)
from seller import BUYER_SIGNER, SELLER_SIGNER, SELLER_TRUST, reaching

_URL = "http://seller:8001"
_SIGNING = {"signer": BUYER_SIGNER, "trusted": lambda: SELLER_TRUST}
_REF = "ab" * 32
_PARTIES = {
    "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
    "seller_principal": SELLER_SIGNER.identity.model_dump(mode="json"),
}

_SUPPLIED = [
    pytest.param(supplied, stated, name, id=f"{stated.__name__}.{name}")
    for supplied, stated in (
        (BareMetalStorefrontCalls, StorefrontCalls),
        (BareMetalIntroductionCalls, BuyerIntroductionCalls),
        (BareMetalLifecycleCalls, LifecycleCalls),
    )
    for name in vars(stated)
    if not name.startswith("_")
]


@pytest.mark.parametrize(("supplied", "stated", "name"), _SUPPLIED)
def test_the_calls_fit_what_the_shared_code_states(supplied, stated, name) -> None:
    ours, theirs = getattr(supplied, name), getattr(stated, name)
    assert inspect.signature(ours, eval_str=True) == inspect.signature(theirs, eval_str=True)
    assert inspect.iscoroutinefunction(ours) == inspect.iscoroutinefunction(theirs)


def test_an_answer_is_the_members_the_seller_sent() -> None:
    """Its class states a null for each other nullable member, which a run's log would keep."""

    answer = {
        **_PARTIES, "escrow_uid": "neg-1", "negotiation_id": "neg-1", "status": "settlement_verified",
        "fulfillment_available": True,
    }
    with reaching(lambda _request: answer):
        assert BareMetalStorefrontCalls(_URL, **_SIGNING).settle_status("neg-1") == answer


@pytest.mark.parametrize(
    ("call", "path", "operation", "answer"),
    [
        (
            "result", "/api/v1/fulfillments/neg-1/result", "bare_metal_fulfillment_result",
            {
                "negotiation_id": "neg-1",
                "receipt": {"host_id": "machine-1", "physical_host_id": "host-1", "status": "ready"},
                "result": {
                    "ssh_user": "tenant", "ready_at": "2030-01-01T00:00:00Z",
                    "lease_end_utc": "2030-01-01T01:00:00Z",
                },
            },
        ),
        (
            "access", "/api/v1/fulfillments/neg-1/access", "bare_metal_fulfillment_access",
            {"negotiation_id": "neg-1", "method": "ssh", "host": "192.0.2.10", "port": 22, "username": "tenant"},
        ),
    ],
    ids=["result", "access"],
)
def test_a_delivery_is_read_as_the_deal_s_buyer(call, path, operation, answer) -> None:
    with reaching(lambda _request: answer) as seller:
        assert getattr(BareMetalDeliveryCalls(_URL, **_SIGNING), call)("neg-1") == answer

    [request] = seller.received
    assert (request.method, request.url.path) == ("GET", path)
    assert request.headers["market-operation"] == operation
    assert request.headers["market-resource"] == "neg-1"


def test_a_repeated_request_states_the_time_it_was_first_sent() -> None:
    body = {"negotiation_id": "neg-1", "buyer_principal": _PARTIES["buyer_principal"]}
    answer = {**_PARTIES, "escrow_uid": "neg-1", "negotiation_id": "neg-1", "status": "pending"}
    before = injected_time.installed()
    source = injected_time.install(injected_time.InjectedTime(1_800_000_000))
    try:
        with reaching(lambda _request: answer) as seller:
            calls = BareMetalStorefrontCalls(_URL, **_SIGNING)
            for request_id in ("settle-1", "settle-1", "settle-2"):
                calls.settle_escrow("neg-1", body, request_id=request_id)
                source.set(1_800_000_060)
    finally:
        injected_time.install(before)

    assert [
        (request.headers["market-request-id"], request.headers["market-request-origin"])
        for request in seller.received
    ] == [("settle-1", "1800000000"), ("settle-1", "1800000000"), ("settle-2", "1800000060")]


_REVEALED = {
    "obligation_ref": _REF, "mechanism": "contact-exchange.v1", "revealed": True,
    "introduction": {"listing_id": "listing-1"}, "counterparty_contact": {"email": "s@example.test"},
}


@pytest.mark.parametrize(
    ("call", "path", "operation", "body", "answer"),
    [
        (
            lambda calls, body: calls.start_introduction(body),
            "/api/v1/introductions", "introduction_start",
            {"negotiation_id": "neg-1", "obligation_ref": _REF, "contact_payload": {"email": "b@example.test"}},
            _REVEALED,
        ),
        (
            lambda calls, body: calls.end_introduction(_REF, body),
            f"/api/v1/introductions/{_REF}/end", "introduction_end", {"negotiation_id": "neg-1"},
            {"code": "introduction_payloads_deleted", "payloads_deleted_at": "2026-10-01T12:00:00Z"},
        ),
    ],
    ids=["start", "end"],
)
def test_an_introduction_s_message_is_sent_whole(call, path, operation, body, answer) -> None:
    with reaching(lambda _request: answer) as seller:
        assert call(BareMetalIntroductionCalls(_URL, **_SIGNING), body) == answer

    [request] = seller.received
    assert (request.method, request.url.path) == ("POST", path)
    assert request.headers["market-operation"] == operation
    assert httpx.Response(200, content=request.content).json() == body


async def _read(transport: httpx.AsyncBaseTransport) -> bytes:
    async with storefront_client(
        _URL, signer=BUYER_SIGNER, trusted=SELLER_TRUST, transport=transport
    ) as client:
        return await BareMetalLifecycleCalls(client).lifecycle_read("neg-1")


async def test_a_refused_lifecycle_call_says_what_the_seller_said() -> None:
    with reaching(lambda _request: (404, {"detail": "no such deal"})) as seller:
        with pytest.raises(LifecycleCallError, match="no such deal"):
            await _read(seller)


async def test_a_lifecycle_call_with_no_answer_leaves_its_outcome_unknown() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(LifecycleCallError, match="outcome is unknown"):
        await _read(httpx.MockTransport(down))


@pytest.mark.parametrize("package", [core_buyer, arkhai_bare_metal_buyer], ids=lambda package: package.__name__)
def test_every_request_to_a_storefront_is_its_client_s(package) -> None:
    assert hand_made_calls(package, specification()) == []
