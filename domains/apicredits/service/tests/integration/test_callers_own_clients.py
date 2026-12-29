"""The client the gated application writes itself, transacting with the service.

Application integration over the composed service, the answer check beneath the
application's `TokensClient`, which signs as `service`. It signs what the service recomputes
from the operation it serves, so a name, a resource, a digest or a query that differs fails
as a refusal.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from apicredits_middleware.client import ConsumeResult, TokensClient, VerifyResult
from apicredits_middleware.signing import AuthoritySigning
from market_identity import Signer

from .composition import (
    AUTHORITY,
    BASE_URL,
    GATED_SIGNER,
    IMPOSTOR_SIGNER,
    Service,
    credit_request,
    seed_quota,
    seller_client,
    served,
)


def _tokens_client(app: Any, signer: Signer = GATED_SIGNER) -> TokensClient:
    return TokensClient(
        service_url=BASE_URL,
        http=httpx.AsyncClient(transport=served(app)),
        signing=AuthoritySigning(signer=signer, expected_authorities=AUTHORITY),
    )


@pytest.fixture
async def issued(service: Service) -> Any:
    """A key of five credits, as its issuance answered it."""
    await seed_quota(service.app)
    return await seller_client(service.app).submit_credit_issuance(credit_request("neg-callers", 5))


async def test_the_gated_application_verifies_and_consumes(service: Service, issued: Any) -> None:
    client = _tokens_client(service.app)

    assert await client.verify(key_id=issued.key_id, secret=issued.secret) == VerifyResult(True, "active", 5)
    spent = await client.consume(key_id=issued.key_id, amount=2, idempotency_key="i-1")
    again = await client.consume(key_id=issued.key_id, amount=2, idempotency_key="i-1")
    refused = await client.consume(key_id=issued.key_id, amount=9)
    batch = await client.consume_batch([{"key_id": issued.key_id, "amount": 1}, {"key_id": "none", "amount": 1}])

    assert spent == ConsumeResult(ok=True, balance=3, consumed=2)
    assert again == ConsumeResult(ok=True, balance=3, duplicate=True)
    assert refused == ConsumeResult(ok=False, balance=3, reason="insufficient_credits")
    assert batch == [
        ConsumeResult(ok=True, balance=2, consumed=1),
        ConsumeResult(ok=False, balance=0, reason="key_not_found"),
    ]


async def test_a_gated_application_the_service_does_not_trust_is_refused(service: Service, issued: Any) -> None:
    """The same secret its trusted twin is told is valid."""
    trusted, impostor = _tokens_client(service.app), _tokens_client(service.app, IMPOSTOR_SIGNER)

    assert (await trusted.verify(key_id=issued.key_id, secret=issued.secret)).valid
    assert await impostor.verify(key_id=issued.key_id, secret=issued.secret) == VerifyResult(False, None, 0)
