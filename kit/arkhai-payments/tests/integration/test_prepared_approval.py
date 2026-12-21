"""A prepared approval sent through the client, over a mocked HTTP boundary.

Library integration: the real client and the buyer's approval against
``httpx.MockTransport``, which records each request as the service received it.
"""

from __future__ import annotations

import json

import httpx
import pytest

from market_arkhai_payments import (
    PaymentApproval,
    PaymentSettlementData,
    PaymentsApprovalKeyConflict,
    PaymentsAuthorityMismatch,
    PaymentsClient,
    payments_client_for_owner,
)
from market_arkhai_payments.fixtures import FakePaymentsClient, build_signed_receipt

from payment_terms import BUYER, IMPOSTOR, SERVICE, agreement, agreement_bytes, config


def _service_client(
    handler, *, origin="http://127.0.0.1:9", identity=SERVICE.identity, livemode=False, trusted=(),
):
    return PaymentsClient(
        origin, development_account=BUYER, transport=httpx.MockTransport(handler),
        service_identity=identity, livemode=livemode, trusted_identities=trusted,
    )


def test_a_prepared_approval_is_sent_byte_for_byte_under_its_operation_key():
    terms = agreement(deposit=True)
    data = PaymentSettlementData.for_agreement(terms, config())
    receipt = build_signed_receipt(signer=SERVICE, mandate=data.mandate)
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json=receipt.model_dump(mode="json", by_alias=True, exclude_none=True))

    client = _service_client(handler)
    prepared = client.prepare(data.mandate, terms)
    assert client.send_prepared(prepared) == receipt
    assert client.send_prepared(prepared) == receipt
    assert [request.content for request in seen] == [prepared.body, prepared.body]
    assert {request.headers["Idempotency-Key"] for request in seen} == {
        f"approve-{data.transaction_id}"
    }
    assert seen[0].url.path == "/transactions"
    assert json.loads(prepared.body)["attachments"][0]["content"] == terms


@pytest.mark.parametrize(
    "other",
    [{"origin": "http://127.0.0.2:9"}, {"identity": IMPOSTOR.identity}, {"livemode": True}],
    ids=["origin", "identity", "mode"],
)
def test_a_prepared_approval_is_never_sent_to_another_authority(other):
    data = PaymentSettlementData.for_agreement(agreement(), config())
    prepared = _service_client(lambda request: httpx.Response(500)).prepare(data.mandate)
    seen: list[httpx.Request] = []
    client = _service_client(lambda request: seen.append(request) or httpx.Response(500), **other)
    with pytest.raises(PaymentsAuthorityMismatch) as refused:
        client.send_prepared(prepared)
    assert seen == []
    assert refused.value.recorded == prepared.authority.describe()
    assert prepared.authority.describe() in str(refused.value)


def test_a_reused_operation_key_is_raised_naming_the_conflict_and_not_resent():
    data = PaymentSettlementData.for_agreement(agreement(), config())
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(409, json={"error": "request_id_reused"})

    client = _service_client(handler)
    prepared = client.prepare(data.mandate)
    with pytest.raises(PaymentsApprovalKeyConflict) as refused:
        client.send_prepared(prepared)
    assert len(seen) == 1
    assert refused.value.code == "request_id_reused"
    assert f"approve-{data.transaction_id}" in str(refused.value)


def test_approve_sends_through_the_prepared_request():
    data = PaymentSettlementData.for_agreement(agreement(), config())
    receipt = build_signed_receipt(signer=SERVICE, mandate=data.mandate)
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json=receipt.model_dump(mode="json", by_alias=True, exclude_none=True))

    client = _service_client(handler)
    client.approve(data.mandate)
    assert seen[0].content == client.prepare(data.mandate).body
    assert seen[0].headers["Idempotency-Key"] == f"approve-{data.transaction_id}"


def test_a_buyer_approval_reaches_the_client_the_configuration_builds():
    terms = agreement()
    data = PaymentSettlementData.for_agreement(terms, config())
    served = FakePaymentsClient(signer=SERVICE)
    receipt = build_signed_receipt(signer=SERVICE, mandate=data.mandate)
    served.serve(receipt, mandate=data.mandate)
    snapshot = served.get_transaction(data.transaction_id)
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(201, json=receipt.model_dump(mode="json", by_alias=True, exclude_none=True))
        return httpx.Response(200, json=snapshot.model_dump(mode="json", by_alias=True, exclude_none=True))

    settings = config()
    transport = httpx.MockTransport(handler)
    recorded = []
    approval = PaymentApproval(
        settings, BUYER,
        client_for_owner=lambda owner: payments_client_for_owner(settings, owner, transport=transport),
    )
    assert approval.approve(agreement_bytes(terms), data.to_wire(), record=recorded.append) == data.transaction_id
    assert recorded[0].authority == approval.authority
    assert seen[0].content == recorded[0].body
    assert seen[0].headers["Idempotency-Key"] == f"approve-{data.transaction_id}"


def test_a_client_sends_a_request_prepared_under_a_key_it_still_trusts_and_refuses_one_it_does_not():
    data = PaymentSettlementData.for_agreement(agreement(), config())
    receipt = build_signed_receipt(signer=SERVICE, mandate=data.mandate)
    prepared = _service_client(lambda request: httpx.Response(500)).prepare(data.mandate)
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json=receipt.model_dump(mode="json", by_alias=True, exclude_none=True))

    after_switch = _service_client(handler, identity=IMPOSTOR.identity, trusted=(SERVICE.identity,))
    assert after_switch.send_prepared(prepared) == receipt
    assert seen[0].content == prepared.body

    seen.clear()
    removed = _service_client(handler, identity=IMPOSTOR.identity)
    with pytest.raises(PaymentsAuthorityMismatch):
        removed.send_prepared(prepared)
    assert seen == []
