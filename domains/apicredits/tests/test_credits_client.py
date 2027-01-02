"""What an issuance request binds, and what a result is refused for."""

from __future__ import annotations

import json

import pytest
from market_identity import Identity, IdentityScheme
from pydantic import ValidationError

from arkhai_apicredits.settlement.credits_client import (
    CreditIssuanceRequest,
    CreditIssuanceResult,
    CreditKeyTarget,
)

_PRINCIPAL = Identity(
    scheme=IdentityScheme.EIP191,
    identifier="0xabcdef0000000000000000000000000000000001",
)


def _request(quantity: int = 10, **transient: str) -> CreditIssuanceRequest:
    return CreditIssuanceRequest.create(
        negotiation_id="esc-1",
        owner=_PRINCIPAL,
        service="test-service",
        resource_id="quota-main",
        quantity=quantity,
        key=CreditKeyTarget(mode="new"),
        **transient,
    )


def _result(request: CreditIssuanceRequest, **changed: object) -> dict:
    return {
        "schema": "arkhai.api-credits.issuance-result.v1",
        "fulfillment_id": request.fulfillment_id,
        "grant_id": request.fulfillment_id,
        "negotiation_id": request.negotiation_id,
        "owner": request.owner.model_dump(mode="json"),
        "service": request.service,
        "resource_id": request.resource_id,
        "quantity": request.quantity,
        "key_mode": request.key.mode,
        "key_id": "k1",
        "balance": request.quantity,
        "request_digest": request.request_digest,
        "committed_at_unix": 2_000_000_000,
        "capacity_reservation_id": "quota-reservation",
        "already_issued": False,
        "secret": "k1.private",
        **changed,
    }


def test_a_request_made_again_is_the_same_one_and_a_hold_does_not_change_its_digest():
    assert _request() == _request()
    assert _request(capacity_reservation_id="r1").request_digest == _request().request_digest
    assert _request(quantity=11).request_digest != _request().request_digest


def test_a_request_whose_digest_is_not_its_contents_is_refused():
    stated = _request().model_dump(mode="json")

    with pytest.raises(ValidationError, match="request_digest does not match"):
        CreditIssuanceRequest.model_validate_json(json.dumps({**stated, "quantity": 11}))


def test_a_results_secret_is_read_and_never_written_out():
    result = CreditIssuanceResult.model_validate(_result(_request()))

    assert result.secret == "k1.private"
    assert "secret" not in result.model_dump(mode="json")
    assert "private" not in repr(result)


@pytest.mark.parametrize(
    ("changed", "refusal"),
    [
        ({"grant_id": "another"}, "grant_id must equal"),
        ({"negotiation_id": "another"}, "fulfillment_id does not match"),
        ({"secret": "k2.private"}, "does not match key_id"),
        ({"key_mode": "existing"}, "must not return a secret"),
    ],
)
def test_a_result_that_contradicts_itself_is_refused(changed: dict, refusal: str):
    with pytest.raises(ValidationError, match=refusal):
        CreditIssuanceResult.model_validate(_result(_request(), **changed))
