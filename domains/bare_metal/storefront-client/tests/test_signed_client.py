"""What the bare-metal storefront's client adds to its generated class: the two forms of a settle,
the messages of a lease, its signing, its timeout, and what it refuses to send or to believe.

Unit: over an in-memory transport.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from typing import Any

import httpx
import pytest
from market_identity import CapturedEnvelope, verify_market_request
from market_identity.fixtures.messages import development_signer
from tests.support import AUTHORITY, BASE_URL, Storefront

from bare_metal_storefront_client import (
    PathValueRefused,
    RefusalError,
    Unverified,
    BareMetalStorefrontClient,
    request_identity,
    specification,
    unsigned_client,
)

BUYER = development_signer("ed25519").identity.model_dump(mode="json")
SETTLED = {
    "escrow_uid": "negotiation-1",
    "negotiation_id": "negotiation-1",
    "buyer_principal": BUYER,
    "seller_principal": AUTHORITY.identity.model_dump(mode="json"),
    "status": "settlement_verified",
    "fulfillment_available": True,
}


def _signed(request: httpx.Request) -> Any:
    signed = verify_market_request(
        method=request.method, headers=request.headers, body=request.content, query=""
    ).request
    assert signed is not None
    return signed


def test_an_agreement_settle_carries_the_negotiation_and_its_signer_and_nothing_of_a_chain() -> None:
    storefront = Storefront(SETTLED)
    with storefront.client() as client:
        assert client.settle_agreement_sync("negotiation-1").status == "settlement_verified"

    (request,) = storefront.sent
    assert (request.method, str(request.url)) == ("POST", f"{BASE_URL}/api/v1/settle/negotiation-1")
    assert json.loads(request.content) == {"negotiation_id": "negotiation-1", "buyer_principal": BUYER}
    signed = _signed(request)
    assert (signed.operation, signed.resource, signed.role) == ("settle_escrow", "negotiation-1", "buyer")


def test_an_evm_settle_names_the_escrow_and_the_wallet_that_funded_it() -> None:
    storefront = Storefront(SETTLED)
    with storefront.client() as client:
        client.settle_evm_sync("0xescrow", negotiation_id="negotiation-1", buyer_evm_address="0xwallet")

    (request,) = storefront.sent
    assert request.url.path == "/api/v1/settle/0xescrow"
    assert json.loads(request.content) == {
        "negotiation_id": "negotiation-1",
        "buyer_principal": BUYER,
        "buyer_evm_address": "0xwallet",
    }
    assert _signed(request).resource == "0xescrow"


def test_each_method_has_both_forms_taking_the_same_values() -> None:
    """The specification's operations, and the settles and messages written by hand over them."""

    operations = {
        operation["operationId"]
        for path in specification()["paths"].values()
        for operation in path.values()
        if "operationId" in operation
    }
    by_hand = {name for name, method in vars(BareMetalStorefrontClient).items() if inspect.iscoroutinefunction(method)}

    assert len(by_hand) == 6
    for name in operations | by_hand:
        asynchronous = getattr(BareMetalStorefrontClient, name)
        synchronous = getattr(BareMetalStorefrontClient, f"{name}_sync")
        assert inspect.iscoroutinefunction(asynchronous) and not inspect.iscoroutinefunction(synchronous), name
        taken, given = (inspect.signature(form).parameters.values() for form in (asynchronous, synchronous))
        assert [(p.name, p.kind, p.default) for p in taken] == [(p.name, p.kind, p.default) for p in given], name


def test_both_forms_of_each_settle_send_one_request() -> None:
    storefront = Storefront(SETTLED)
    identity = request_identity(request_id="request-one", origin=123)
    evm = {"negotiation_id": "negotiation-1", "buyer_evm_address": "0xwallet"}

    async def asynchronous() -> None:
        async with storefront.client() as client:
            await client.settle_agreement("negotiation-1", _headers=identity)
            await client.settle_evm("0xescrow", **evm, _headers=identity)

    asyncio.run(asynchronous())
    with storefront.client() as client:
        client.settle_agreement_sync("negotiation-1", _headers=identity)
        client.settle_evm_sync("0xescrow", **evm, _headers=identity)

    sent = [
        (request.url, request.content, _signed(request).request_id, _signed(request).origin)
        for request in storefront.sent
    ]
    assert sent[:2] == sent[2:]
    assert {(request_id, origin) for _, _, request_id, origin in sent} == {("request-one", 123)}


def test_each_message_of_a_lease_names_its_kind_its_deal_and_its_key() -> None:
    accepted = Storefront({"outcome": {"status": "accepted"}})
    payload = {"interval": 3}
    with accepted.client() as buyer:
        buyer.lifecycle_commit_sync("negotiation-1", operation_key="pay", commitment_ref="payment-1", payload=payload)
        buyer.lifecycle_hint_sync("negotiation-1", operation_key="look")
        buyer.lifecycle_end_delivery_sync("negotiation-1", operation_key="end")
    with accepted.client(role="admin") as operator:
        operator.lifecycle_notice_sync("negotiation-1", operation_key="stop", at=1_800_000_000)
        operator.lifecycle_notice_sync("negotiation-1", operation_key="stop now")

    deal = {"negotiation_id": "negotiation-1"}
    assert [json.loads(request.content) for request in accepted.sent] == [
        {"kind": "commit", **deal, "operation_key": "pay", "commitment_ref": "payment-1", "payload": payload},
        {"kind": "hint", **deal, "operation_key": "look"},
        {"kind": "end_delivery", **deal, "operation_key": "end"},
        {"kind": "notice", **deal, "operation_key": "stop", "at": 1_800_000_000},
        {"kind": "notice", **deal, "operation_key": "stop now"},
    ]
    assert [(signed.role, signed.operation, signed.resource) for signed in map(_signed, accepted.sent)] == [
        ("buyer", "lifecycle_peer", "negotiation-1")
    ] * 3 + [("admin", "lifecycle_submit", "negotiation-1")] * 2


def test_a_capture_is_given_the_verified_answer_and_its_request() -> None:
    captured: list[CapturedEnvelope] = []
    storefront = Storefront(SETTLED)
    with storefront.client(capture=captured.append) as client:
        client.get_settle_status_sync("negotiation-1")

    answer, request = captured
    assert request.body == b""
    assert json.loads(answer.body) == SETTLED


def test_an_answer_signed_by_another_principal_is_refused() -> None:
    storefront = Storefront(SETTLED, signer=development_signer("ed25519", index=7))
    with storefront.client() as client, pytest.raises(RefusalError) as refused:
        client.settle_agreement_sync("negotiation-1")

    assert refused.value.unverified is Unverified.PROOF_FAILED


@pytest.mark.parametrize(
    "altered",
    (
        lambda answer: httpx.Response(answer.status_code, headers=answer.headers, content=answer.content + b" "),
        lambda answer: httpx.Response(202, headers=answer.headers, content=answer.content),
    ),
    ids=("another body", "another status"),
)
def test_an_answer_changed_on_the_way_is_refused(altered: Any) -> None:
    storefront = Storefront(SETTLED, altered=altered)
    with storefront.client() as client, pytest.raises(RefusalError) as refused:
        client.settle_agreement_sync("negotiation-1")

    assert refused.value.unverified is Unverified.PROOF_FAILED


def test_the_answer_to_another_request_is_refused() -> None:
    storefront = Storefront(SETTLED, answered_request="another-request")
    with storefront.client() as client, pytest.raises(RefusalError) as refused:
        client.settle_agreement_sync("negotiation-1")

    assert refused.value.unverified is Unverified.PROOF_FAILED


def test_a_call_waits_as_long_as_its_client_is_told() -> None:
    storefront = Storefront(SETTLED)
    with storefront.client(timeout=2.5) as client:
        client.get_settle_status_sync("negotiation-1")

    assert [request.extensions["timeout"]["read"] for request in storefront.sent] == [2.5]


# An answer to either held operation: a client keeps the members its class does not name.
HELD = {
    "events": [], "count": 0, "truncated": False,
    "ready": False, "status": "provisioning", "elapsed_ms": 0, "last_error": None,
}


@pytest.mark.parametrize(
    ("operation", "asked", "waited"),
    [
        ("get_events", {"wait_seconds": 30}, 32.5),
        ("get_events", {}, 2.5),
        ("wait_for_settlement", {"escrow_uid": "negotiation-1", "timeout": 120}, 122.5),
        ("wait_for_settlement", {"escrow_uid": "negotiation-1"}, 62.5),
    ],
)
def test_a_held_request_waits_its_clients_timeout_past_the_hold(
    operation: str, asked: dict[str, Any], waited: float
) -> None:
    storefront = Storefront(HELD)
    with storefront.client(role="admin", timeout=2.5) as client:
        getattr(client, f"{operation}_sync")(**asked)

    assert [request.extensions["timeout"]["read"] for request in storefront.sent] == [waited]


@pytest.mark.parametrize("negotiation_id", ["", ".", "..", "a/b"])
def test_an_id_that_is_not_one_path_segment_signs_and_sends_nothing(negotiation_id: str) -> None:
    storefront = Storefront(SETTLED)
    with storefront.client() as client, pytest.raises(PathValueRefused, match="escrow_uid must be one path segment"):
        client.settle_agreement_sync(negotiation_id)

    assert storefront.sent == []


def test_a_client_with_no_signer_reads_the_listings_and_sends_nothing_signed() -> None:
    sent: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200, json={"listings": [], "count": 0, "limit": 5, "offset": 0})

    with unsigned_client(BASE_URL, transport=httpx.MockTransport(answer)) as client:
        assert client.list_listings_sync(limit=5).listings == []
        with pytest.raises(TypeError, match="no signer"):
            client.settle_agreement_sync("negotiation-1")
        with pytest.raises(TypeError, match="no signer"):
            client.get_settle_status_sync("negotiation-1")

    assert [str(request.url) for request in sent] == [f"{BASE_URL}/api/v1/listings?limit=5"]
    assert not [name for name in sent[0].headers if name.startswith("market-")]
