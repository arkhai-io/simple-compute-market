"""The RFQ routes' request models: what a response, a selection and a
withdrawal or dismissal admit.

Unit: the route models validated alone, as the RFQ routes validate a body
before any service runs.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from core_registry.api.rfq_routes import RfqResponseAction, RfqResponseSubmission, RfqSelection

RETENTION = {"window_seconds": 2_592_000, "basis": "current_policy", "scope": "introduction_record"}
RESPONSE = {
    "counterparty": "br_0123",
    "consent": True,
    "disclosed": {"retention": RETENTION, "latest_respond_by": "2027-03-09T13:05:00Z"},
    "contact": {"email": "capacity@seller.example.test"},
}
SELECTION = {
    "counterparty": "rp_0456",
    "consent": True,
    "disclosed": {"retention": RETENTION},
    "contact": {"email": "buyer@buyer.example.test"},
}


def test_a_response_with_or_without_a_count_is_admitted() -> None:
    assert RfqResponseSubmission.model_validate(RESPONSE).node_count is None
    assert RfqResponseSubmission.model_validate(RESPONSE | {"node_count": 1_000_000}).node_count == 1_000_000


@pytest.mark.parametrize(
    "change",
    [
        {"consent": False},
        {"consent": "true"},
        {"consent": 1},
        {"node_count": 0},
        {"node_count": 1_000_001},
        {"node_count": "4"},
        {"counterparty": 7},
        {"extra": "field"},
        {"disclosed": {"retention": RETENTION}},
        {"disclosed": {"retention": RETENTION | {"extra": 1}, "latest_respond_by": "2027-03-09T13:05:00Z"}},
        {"disclosed": {"retention": RETENTION | {"window_seconds": "30d"}, "latest_respond_by": "x"}},
        {"contact": {"email": " "}},
        {"contact": {"email": 7}},
        {"contact": {f"key{index}": "value" for index in range(17)}},
    ],
    ids=lambda change: next(iter(change)) + ":" + repr(next(iter(change.values())))[:24],
)
def test_a_response_out_of_its_shape_is_refused(change) -> None:
    with pytest.raises(ValidationError):
        RfqResponseSubmission.model_validate(RESPONSE | change)


def test_a_selection_is_admitted_naming_only_the_retention() -> None:
    assert RfqSelection.model_validate(SELECTION).disclosed.retention.window_seconds == 2_592_000


@pytest.mark.parametrize(
    "change",
    [
        {"consent": False},
        {"node_count": 2},
        {"disclosed": {"retention": RETENTION, "latest_respond_by": "2027-03-09T13:05:00Z"}},
        {"disclosed": {}},
        {"consent": 1},
        {"contact": {"email": " "}},
    ],
    ids=["consent-false", "node-count", "deadline-disclosed", "no-retention", "consent-one", "blank-contact"],
)
def test_a_selection_out_of_its_shape_is_refused(change) -> None:
    with pytest.raises(ValidationError):
        RfqSelection.model_validate(SELECTION | change)


def test_a_withdrawal_or_dismissal_states_nothing() -> None:
    RfqResponseAction.model_validate({})
    with pytest.raises(ValidationError):
        RfqResponseAction.model_validate({"reason": "changed my mind"})
