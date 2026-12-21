"""The recorded form of a prepared approval, as a run log holds it."""

from __future__ import annotations

import base64
import json

import pytest

from market_arkhai_payments import (
    PaymentSettlementData,
    PreparedApproval,
    RecordedApprovalMalformed,
    ServiceAuthority,
    approval_event_fields,
    prepare_approval,
    prepared_from_event,
)

from payment_terms import SERVICE, agreement, config


def _prepared(origin="http://127.0.0.1:9"):
    data = PaymentSettlementData.for_agreement(agreement(), config())
    authority = ServiceAuthority(origin=origin, service_identity=SERVICE.identity, livemode=False)
    return prepare_approval(data.mandate, agreement=None, authority=authority)


@pytest.mark.parametrize("origin", ["http://127.0.0.1:9", "http://[::1]:9", "https://payments.example"])
def test_a_recorded_request_reads_back_exactly(origin):
    prepared = _prepared(ServiceAuthority.from_wire({"origin": origin, "livemode": False}).origin)
    assert PreparedApproval.from_wire(json.loads(json.dumps(prepared.to_wire()))) == prepared


def test_an_ipv6_origin_keeps_its_brackets():
    authority = ServiceAuthority.from_wire({"origin": "http://[::1]:9/", "livemode": False})
    assert authority.origin == "http://[::1]:9"


def _altered(change):
    wire = _prepared().to_wire()
    change(wire)
    return wire


@pytest.mark.parametrize(
    "change",
    [
        lambda wire: wire.update(operation_key="approve-" + "0" * 64),
        lambda wire: wire.update(body="{}"),
        lambda wire: wire.update(body="not json"),
        lambda wire: wire.pop("authority"),
        lambda wire: wire["authority"].update(origin="payments.example"),
        lambda wire: wire["authority"].update(livemode="false"),
        lambda wire: wire["authority"].update(service_identity={"scheme": "none"}),
    ],
    ids=["key", "empty-body", "malformed-body", "no-authority", "bad-origin", "mode", "identity"],
)
def test_a_malformed_record_is_refused(change):
    with pytest.raises(ValueError):
        PreparedApproval.from_wire(_altered(change))


def test_the_event_holds_the_request_the_agreement_bytes_and_the_settlement_data():
    prepared = _prepared()
    data = PaymentSettlementData.for_agreement(agreement(), config())
    raw = b'{"an": "agreement"}'

    fields = approval_event_fields("neg-1", prepared, raw, data.to_wire())

    assert fields == {
        "negotiation_id": "neg-1",
        "settlement_request": prepared.to_wire(),
        "agreement_bytes": base64.b64encode(raw).decode("ascii"),
        "settlement_data": data.to_wire(),
    }
    assert prepared_from_event(fields["settlement_request"]) == prepared


def test_a_run_that_recorded_no_request_reads_back_none():
    assert prepared_from_event(None) is None


def _without(field):
    return lambda wire: {key: value for key, value in wire.items() if key != field}


@pytest.mark.parametrize(
    "damage",
    [
        _without("operation_key"),
        _without("body"),
        _without("authority"),
        lambda wire: {**wire, "authority": {"origin": 1, "service_identity": None, "livemode": False}},
        lambda wire: {**wire, "authority": {**wire["authority"], "service_identity": {"scheme": "x"}}},
        lambda wire: {**wire, "body": "not an approval request"},
        lambda wire: {**wire, "operation_key": "approve-" + "0" * 64},
        lambda wire: {**wire, "body": 7},
        lambda wire: [wire],
    ],
    ids=[
        "no key", "no body", "no authority", "bad origin", "bad identity", "body not a request",
        "key not its mandate's", "body not text", "not a mapping",
    ],
)
def test_a_recorded_request_that_is_not_the_request_it_was_is_refused(damage):
    prepared = _prepared()

    with pytest.raises(RecordedApprovalMalformed):
        prepared_from_event(damage(prepared.to_wire()))
