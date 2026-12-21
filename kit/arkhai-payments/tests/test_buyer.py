"""Buyer approval checks and its own attachment policy."""

from __future__ import annotations

import json

import pytest

from market_arkhai_payments import (
    MandatePolicyError,
    PaymentApproval,
    PaymentApprovalDeclined,
    PaymentSettlementData,
    PaymentsApprovalKeyConflict,
    PaymentsAuthorityMismatch,
    PaymentsTransportError,
    PreparedApproval,
    ReceiptIdentity,
    ReceiptVerificationError,
    ServiceAuthority,
    derive_mandate,
    mandate_policy_for_agreement,
    transaction_id,
)
from market_arkhai_payments.fixtures import FakePaymentsClient, build_signed_receipt
from market_identity import Ed25519Signer

from payment_terms import (
    BUYER,
    IMPOSTOR,
    OTHER,
    SERVICE,
    agreement,
    agreement_bytes,
    config,
)


def _seller_data(terms):
    return PaymentSettlementData.for_agreement(terms, config()).to_wire()


def _approval(fake, **overrides):
    return PaymentApproval(config(**overrides), BUYER, client_for_owner=fake)


def test_approval_returns_the_transaction_and_never_runs_the_seller_deposit():
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement(deposit=True)
    txid = _approval(fake).approve(agreement_bytes(terms), _seller_data(terms))
    assert txid == _seller_data(terms)["transaction_id"]
    assert fake.owners == [BUYER]
    assert fake.count("ensure_agreement_attached") == 0
    assert fake.count("attach_agreement") == 0


@pytest.mark.parametrize("attach", [False, True])
@pytest.mark.parametrize("deposit", [False, True])
def test_attachment_follows_only_the_buyer_policy(attach, deposit):
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement(deposit=deposit)
    _approval(fake, attach_agreement=attach).approve(agreement_bytes(terms), _seller_data(terms))
    assert [call for call in fake.calls if call[0] == "approve"] == [("approve", attach)]


def test_a_seller_transaction_id_for_another_mandate_is_refused():
    terms = agreement()
    data = _seller_data(terms)
    data["transaction_id"] = "0" * 64
    with pytest.raises(MandatePolicyError):
        _approval(FakePaymentsClient(signer=SERVICE)).check(agreement_bytes(terms), data)


@pytest.mark.parametrize("change", ["fee", "stop", "hold", "extend", "cap", "reverse"])
def test_a_mandate_the_buyer_policy_does_not_derive_is_refused(change):
    terms = agreement()
    mandate = _seller_data(terms)["mandate"]
    part = mandate["parts"][0]
    if change == "fee":
        mandate["fee"] = {"bps": 0}
    elif change == "stop":
        part["authorities"]["stop"] = [
            {"account": mandate["to"], "notice": "PT0S", "partialPeriod": "charged"}
        ]
    elif change == "hold":
        part["hold"] = {"afterStop": "PT0S"}
    elif change == "cap":
        part["maxHoldExtension"] = "PT0S"
    else:
        part["authorities"][change] = [OTHER]
    data = {"mandate": mandate, "transaction_id": transaction_id(mandate)}
    with pytest.raises(MandatePolicyError):
        _approval(FakePaymentsClient(signer=SERVICE)).check(agreement_bytes(terms), data)


def test_another_payer_is_refused():
    terms = agreement(payer=OTHER)
    with pytest.raises(MandatePolicyError):
        _approval(FakePaymentsClient()).check(agreement_bytes(terms), _seller_data(terms))


def test_a_declined_confirmation_approves_nothing():
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    with pytest.raises(PaymentApprovalDeclined):
        _approval(fake).approve(
            agreement_bytes(terms), _seller_data(terms), confirm=lambda *_: False
        )
    assert fake.count("approve") == 0


@pytest.mark.parametrize(
    "configured,signed,verifies",
    [(True, True, True), (True, False, False), (None, True, False)],
    ids=["live-accepts-live", "live-refuses-test", "default-refuses-live"],
)
def test_an_approval_receipt_verifies_only_in_the_configured_mode(configured, signed, verifies):
    fake = FakePaymentsClient(signer=SERVICE, livemode=signed)
    terms = agreement()
    approval = _approval(fake) if configured is None else _approval(fake, livemode=configured)
    if verifies:
        txid = approval.approve(agreement_bytes(terms), _seller_data(terms))
        assert txid == _seller_data(terms)["transaction_id"]
    else:
        with pytest.raises(ReceiptVerificationError):
            approval.approve(agreement_bytes(terms), _seller_data(terms))


def test_a_polled_receipt_is_verified_apart_from_the_approval_receipt():
    class PolledInTestMode(FakePaymentsClient):
        """Approves with a live receipt, then serves a test-mode one when polled."""

        def approve(self, mandate, **kwargs):
            self.approved_mandate = mandate
            return super().approve(mandate, **kwargs)

        def poll(self, transaction, **kwargs):
            self.serve(
                build_signed_receipt(
                    signer=SERVICE, mandate=self.approved_mandate, livemode=False
                )
            )
            return super().poll(transaction, **kwargs)

    fake = PolledInTestMode(signer=SERVICE, livemode=True)
    terms = agreement()
    with pytest.raises(ReceiptVerificationError, match="transaction receipt"):
        _approval(fake, livemode=True).approve(agreement_bytes(terms), _seller_data(terms))
    assert fake.count("approve") == 1


def test_an_approval_receipt_from_another_key_is_refused():
    fake = FakePaymentsClient(signer=IMPOSTOR)
    terms = agreement()
    with pytest.raises(ReceiptVerificationError):
        _approval(fake).approve(agreement_bytes(terms), _seller_data(terms))


def _recorded_approval(fake, terms, **overrides):
    """Approve once, returning the prepared request as the caller recorded it."""

    recorded: list[PreparedApproval] = []

    def record(prepared):
        # The record happens before anything reaches the service.
        assert fake.count("send_prepared") == 0
        recorded.append(prepared)

    _approval(fake, **overrides).approve(agreement_bytes(terms), _seller_data(terms), record=record)
    assert len(recorded) == 1
    return recorded[0]


def test_the_request_is_recorded_before_its_first_send_and_sent_as_recorded():
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    data = _seller_data(terms)
    assert prepared.operation_key == f"approve-{data['transaction_id']}"
    assert prepared.authority == ServiceAuthority(
        origin="http://127.0.0.1:9", service_identity=SERVICE.identity, livemode=False,
    )
    assert fake.operations[prepared.operation_key][0] == prepared.body
    assert json.loads(prepared.body)["mandate"] == data["mandate"]


def test_a_lost_answer_is_retried_with_the_same_request_and_one_operation():
    fake = FakePaymentsClient(signer=SERVICE)
    fake.lose_approval_responses = 1
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    assert fake.calls.count(("send_prepared", prepared.operation_key)) == 2
    assert fake.count("approve") == 1
    assert list(fake.operations) == [prepared.operation_key]


def test_answers_lost_past_the_bound_raise_with_one_operation():
    fake = FakePaymentsClient(signer=SERVICE)
    fake.lose_approval_responses = 10
    terms = agreement()
    with pytest.raises(PaymentsTransportError):
        _approval(fake).approve(agreement_bytes(terms), _seller_data(terms))
    assert fake.count("send_prepared") == 3
    assert fake.count("approve") == 1


def test_a_resend_sends_the_recorded_request_after_the_attachment_policy_changed():
    fake = FakePaymentsClient(signer=SERVICE)
    fake.lose_approval_responses = 3
    terms = agreement()
    recorded: list[PreparedApproval] = []
    with pytest.raises(PaymentsTransportError):
        _approval(fake, attach_agreement=False).approve(
            agreement_bytes(terms), _seller_data(terms), record=recorded.append,
        )
    restored = PreparedApproval.from_wire(json.loads(json.dumps(recorded[0].to_wire())))
    txid = _approval(fake, attach_agreement=True).resend(
        restored, agreement_bytes(terms), _seller_data(terms),
    )
    assert txid == _seller_data(terms)["transaction_id"]
    assert fake.sent_bodies[-1] == recorded[0].body
    assert "attachments" not in json.loads(fake.sent_bodies[-1])
    assert fake.count("approve") == 1
    assert fake.attachments == []


@pytest.mark.parametrize(
    "change",
    [{"service_url": "http://127.0.0.2:9"}, {"service_identity": IMPOSTOR.identity},
     {"livemode": True}],
    ids=["origin", "identity", "mode"],
)
def test_a_resend_to_another_authority_sends_nothing(change):
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    fake.calls.clear()
    with pytest.raises(PaymentsAuthorityMismatch) as refused:
        _approval(fake, **change).resend(prepared, agreement_bytes(terms), _seller_data(terms))
    assert refused.value.recorded == prepared.authority.describe()
    assert "http://127.0.0.1:9" in str(refused.value)
    assert fake.calls == [] and fake.owners == [BUYER]


def test_a_resend_of_a_request_for_another_mandate_sends_nothing():
    fake = FakePaymentsClient(signer=SERVICE)
    terms, other = agreement(), agreement(amount="20000")
    prepared = _recorded_approval(fake, other)
    fake.calls.clear()
    with pytest.raises(MandatePolicyError):
        _approval(fake).resend(prepared, agreement_bytes(terms), _seller_data(terms))
    assert fake.calls == []


def test_another_body_under_a_recorded_key_is_refused_as_a_conflict():
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    altered = PreparedApproval(
        operation_key=prepared.operation_key,
        body=json.dumps(json.loads(prepared.body)).encode(),
        authority=prepared.authority,
    )
    assert altered.body != prepared.body
    with pytest.raises(PaymentsApprovalKeyConflict):
        _approval(fake).resend(altered, agreement_bytes(terms), _seller_data(terms))
    assert fake.count("approve") == 1


NEXT = Ed25519Signer(b"\x09" * 32)
UNTIL = 2_000_000_000


def _switched(*, keep_old):
    """The configuration after a receipt-key switch: the new key current, the old retiring or removed."""

    identities = [ReceiptIdentity(identity=NEXT.identity)]
    if keep_old:
        identities.append(
            ReceiptIdentity(identity=SERVICE.identity, valid_until=UNTIL, retiring=True)
        )
    return {"service_identity": NEXT.identity, "receipt_identities": identities}


def test_a_resend_after_a_receipt_key_switch_goes_to_the_service_whose_old_key_is_retiring():
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    fake.calls.clear()
    txid = _approval(fake, **_switched(keep_old=True)).resend(
        prepared, agreement_bytes(terms), _seller_data(terms),
    )
    assert txid == _seller_data(terms)["transaction_id"]
    assert fake.sent_bodies[-1] == prepared.body


def test_a_resend_under_a_key_the_configuration_no_longer_lists_sends_nothing():
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    fake.calls.clear()
    with pytest.raises(PaymentsAuthorityMismatch):
        _approval(fake, **_switched(keep_old=False)).resend(
            prepared, agreement_bytes(terms), _seller_data(terms),
        )
    assert fake.calls == []


@pytest.mark.parametrize(
    "change",
    [{"service_url": "http://127.0.0.2:9"}, {"livemode": True}],
    ids=["origin", "mode"],
)
def test_a_retiring_key_never_admits_another_origin_or_mode(change):
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    fake.calls.clear()
    with pytest.raises(PaymentsAuthorityMismatch):
        _approval(fake, **_switched(keep_old=True), **change).resend(
            prepared, agreement_bytes(terms), _seller_data(terms),
        )
    assert fake.calls == []


def test_a_resend_against_another_agreement_sends_nothing():
    fake = FakePaymentsClient(signer=SERVICE)
    terms = agreement()
    prepared = _recorded_approval(fake, terms)
    fake.calls.clear()
    other = agreement(accepted_at="2026-10-07T12:00:01.250000Z")
    assert other != terms
    with pytest.raises(MandatePolicyError):
        _approval(fake).resend(prepared, agreement_bytes(other), _seller_data(terms))
    assert fake.calls == []
