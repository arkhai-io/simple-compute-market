"""The approval request a resumed VM payment run reads back from its deal context.

Unit: ``recorded_approval`` over a deal context's ``settlement_request``, as
core's ``load_deal_context`` returns it from the run log. A well-formed record
read back and re-sent is shown against the served storefront, in its
``tests/integration/test_payment_approval_recovery.py``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import typer
from arkhai_vms_buyer.settlement_stages import recorded_approval


def test_a_run_with_no_recorded_request_has_none() -> None:
    assert recorded_approval(SimpleNamespace(settlement_request=None, settlement_request_fault=None)) is None


@pytest.mark.parametrize(
    "record",
    [
        {},
        {"operation_key": "approve-" + "0" * 64, "body": "{}",
         "authority": {"origin": "http://127.0.0.1:9", "livemode": False}},
        {"operation_key": "approve-" + "0" * 64, "body": "not json",
         "authority": {"origin": "http://127.0.0.1:9", "livemode": False}},
    ],
    ids=["empty", "not-an-approval", "not-json"],
)
def test_a_malformed_recorded_request_is_refused(record) -> None:
    with pytest.raises(typer.BadParameter, match="malformed recorded approval request"):
        recorded_approval(SimpleNamespace(settlement_request=record, settlement_request_fault=None))


def test_a_run_whose_records_conflict_is_refused_before_any_request_is_read() -> None:
    deal = SimpleNamespace(
        settlement_request=None, settlement_request_fault="Run-log 'r' has conflicting recorded settlement requests.",
    )
    with pytest.raises(typer.BadParameter, match="conflicting recorded settlement requests"):
        recorded_approval(deal)
