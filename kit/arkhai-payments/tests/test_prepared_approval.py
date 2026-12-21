"""The recorded form of a prepared approval, as a run log holds it."""

from __future__ import annotations

import json

import pytest

from market_arkhai_payments import (
    PaymentSettlementData,
    PreparedApproval,
    ServiceAuthority,
    prepare_approval,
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
