"""Consumption is keyed by its required idempotency key.

Application integration through the service's generated client, signing as the gated
application: a call given an earlier request's ID and origin, with the same
idempotency key, is its exact retry. A consume carrying no
idempotency key is a request the client never sends, so that rejection path is
raw, asserting its status, its signature, and that nothing was charged.
"""

from __future__ import annotations

import pytest
from apicredits_service_client import RefusalError
from market_identity import canonical_json

from .composition import (
    GATED_SIGNER,
    Service,
    credit_request,
    gated_client,
    repeating,
    seed_quota,
    send_signed,
    seller_client,
)


async def _issued_key(service: Service, negotiation_id: str, quantity: int = 5) -> str:
    await seed_quota(service.app)
    issued = await seller_client(service.app).submit_credit_issuance(credit_request(negotiation_id, quantity))
    return issued.key_id


def _balance(service: Service, key_id: str) -> int:
    ((balance,),) = service.rows("SELECT balance FROM api_keys WHERE key_id = ?", key_id)
    return int(balance)


async def test_a_consume_without_its_idempotency_key_is_refused_before_charging(service: Service) -> None:
    """api-credits "Consumption omits its idempotency key"."""
    key_id = await _issued_key(service, "neg-unkeyed")

    refused = await send_signed(
        service.app, method="POST", path=f"/api/v1/keys/{key_id}/consume", operation="credits_key_consume",
        resource=key_id, signer=GATED_SIGNER, role="service", body=canonical_json({"amount": 1}),
    )

    assert refused.status == 422 and refused.signed
    assert _balance(service, key_id) == 5
    assert service.rows("SELECT COUNT(*) FROM consumption_events") == [(0,)]


async def test_an_exact_consume_retry_runs_again_and_is_charged_once(service: Service) -> None:
    """api-credits "Consumption request is retried": the retry runs again and
    is answered as the duplicate its idempotency key makes it."""
    key_id = await _issued_key(service, "neg-retried")
    gated = gated_client(service.app)
    twice = {"amount": 2, "idempotency_key": "c-1"}
    spent = await gated.consume(key_id, twice, **repeating("consume-1"))
    service.advance(30)

    retried = await gated.consume(key_id, twice, **repeating("consume-1"))

    assert (spent.ok, spent.consumed, spent.duplicate, spent.balance) == (True, 2, None, 3)
    assert (retried.ok, retried.consumed, retried.duplicate, retried.balance) == (True, 0, True, 3)
    assert _balance(service, key_id) == 3
    assert service.rows("SELECT COUNT(*) FROM consumption_events") == [(1,)]


async def test_a_consume_retried_after_its_key_was_revoked_is_answered_as_a_duplicate(service: Service) -> None:
    """api-credits "A consume is retried after its key was revoked": its
    acknowledgement lost, the key revoked, and its exact retry answered as
    applied, charging nothing, while a new consume is refused as revoked."""
    key_id = await _issued_key(service, "neg-revoked")
    gated = gated_client(service.app)
    once = {"amount": 1, "idempotency_key": "before-revoke"}
    await gated.consume(key_id, once, **repeating("consume-1"))
    await seller_client(service.app).revoke_key(key_id)

    retried = await gated.consume(key_id, once, **repeating("consume-1"))
    with pytest.raises(RefusalError) as refused:
        await gated.consume(key_id, {"amount": 1, "idempotency_key": "after-revoke"})

    assert (retried.ok, retried.consumed, retried.duplicate, retried.balance) == (True, 0, True, 4)
    assert (refused.value.status, refused.value.code) == (403, "key_revoked")
    assert _balance(service, key_id) == 4
    assert service.rows("SELECT idempotency_key FROM consumption_events") == [("before-revoke",)]
