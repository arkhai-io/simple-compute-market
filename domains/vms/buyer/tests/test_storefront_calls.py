"""The VM buyer's calls to its storefront, as each piece of shared buyer code states them."""

from __future__ import annotations

import inspect

import httpx
import pytest
from core_buyer.storefront_calls import StorefrontCalls
from market_contact_exchange import BuyerIntroductionCalls
from market_deal_lifecycle_buyer import LifecycleCallError, LifecycleCalls
from market_signed_http import RefusalError

from arkhai_vms_buyer.escrow_client import looks_like_propagation_lag
from arkhai_vms_buyer.storefront_calls import (
    VmIntroductionCalls,
    VmLifecycleCalls,
    VmStorefrontCalls,
    storefront_client,
)
from identity_helpers import BUYER_SIGNER, SELLER_SIGNER, SELLER_TRUST, seller_principals

_SUPPLIED = [
    pytest.param(supplied, stated, name, id=f"{stated.__name__}.{name}")
    for supplied, stated in (
        (VmStorefrontCalls, StorefrontCalls),
        (VmIntroductionCalls, BuyerIntroductionCalls),
        (VmLifecycleCalls, LifecycleCalls),
    )
    for name in vars(stated)
    if not name.startswith("_")
]


@pytest.mark.parametrize(("supplied", "stated", "name"), _SUPPLIED)
def test_the_calls_fit_what_the_shared_code_states(supplied, stated, name) -> None:
    ours, theirs = getattr(supplied, name), getattr(stated, name)
    assert inspect.signature(ours, eval_str=True) == inspect.signature(theirs, eval_str=True)
    assert inspect.iscoroutinefunction(ours) == inspect.iscoroutinefunction(theirs)


def _refused(status: int, body: object) -> RefusalError:
    return RefusalError(
        f"settle_escrow was refused with HTTP {status}", operation_id="settle_escrow", status=status, body=body
    )


@pytest.mark.parametrize(
    ("failure", "lagging"),
    [
        (_refused(400, {"detail": "Failed to read escrow 0xee: buffer overrun"}), True),
        (_refused(400, {"detail": "escrow pays another recipient"}), False),
        (_refused(409, {"detail": "Failed to read escrow 0xee"}), False),
        (_refused(400, None), False),
        (httpx.ConnectError("Failed to read escrow"), False),
    ],
    ids=["unread-escrow", "another-refusal", "another-status", "no-body", "no-answer"],
)
def test_only_an_escrow_the_seller_s_node_has_not_read_is_settled_again(failure, lagging) -> None:
    assert looks_like_propagation_lag(failure) is lagging


def test_an_answer_is_the_members_the_seller_sent(seller) -> None:
    """Its class states a null for each other nullable member, which a run's log would keep."""

    seller.answer = lambda _request: {"status": "provisioning"}
    calls = VmStorefrontCalls("http://seller:8001", signer=BUYER_SIGNER, trusted=seller_principals)

    assert calls.settle_status("0xescrow") == {
        "status": "provisioning",
        "escrow_uid": "0xescrow",
        "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
        "seller_principal": SELLER_SIGNER.identity.model_dump(mode="json"),
    }


_REF = "ab" * 32


@pytest.mark.parametrize(
    ("call", "path", "operation", "body"),
    [
        (
            lambda calls, body: calls.start_introduction(body),
            "/api/v1/introductions", "introduction_start",
            {"negotiation_id": "neg-1", "obligation_ref": _REF, "contact_payload": {"email": "b@example.test"}},
        ),
        (
            lambda calls, body: calls.end_introduction(_REF, body),
            f"/api/v1/introductions/{_REF}/end", "introduction_end", {"negotiation_id": "neg-1"},
        ),
    ],
    ids=["start", "end"],
)
def test_an_introduction_s_message_is_sent_whole(seller, call, path, operation, body) -> None:
    answer = {
        "obligation_ref": _REF, "mechanism": "contact-exchange.v1", "revealed": True,
        "introduction": {"listing_id": "listing-1"}, "counterparty_contact": {"email": "s@example.test"},
    } if operation == "introduction_start" else {
        "code": "introduction_payloads_deleted", "payloads_deleted_at": "2026-10-01T12:00:00Z",
    }
    seller.answer = lambda _request: answer
    calls = VmIntroductionCalls("http://seller:8001", signer=BUYER_SIGNER, trusted=seller_principals)

    assert call(calls, body) == answer

    [request] = seller.received
    assert (request.method, request.url.path) == ("POST", path)
    assert request.headers["market-operation"] == operation
    assert seller.bodies() == [body]


async def _read(transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    async with storefront_client(
        "http://seller:8001", signer=BUYER_SIGNER, trusted=SELLER_TRUST, transport=transport
    ) as client:
        return await VmLifecycleCalls(client).lifecycle_read("neg-1")


async def test_a_refused_lifecycle_call_says_what_the_seller_said(seller) -> None:
    seller.answer = lambda _request: (404, {"detail": "no such deal"})

    with pytest.raises(LifecycleCallError, match="no such deal"):
        await _read(seller)


async def test_a_lifecycle_call_with_no_answer_leaves_its_outcome_unknown() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(LifecycleCallError, match="outcome is unknown"):
        await _read(httpx.MockTransport(down))
