"""The clients the service's callers write themselves, transacting with it.

Application integration over the composed service, the answer check beneath each client:
the gated application's `TokensClient`, signing as `service`, and the storefront's
`CreditsServiceClient`, signing as `seller`, or as `admin` for the operator. Each signs what the service recomputes from
the operation it serves, so a name, a resource, a digest or a query that differs fails as
a refusal.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from apicredits_middleware.client import ConsumeResult, TokensClient, VerifyResult
from apicredits_middleware.signing import AuthoritySigning
from arkhai_apicredits.settlement import CreditsServiceClient
from arkhai_apicredits.settlement.credits_client import ADMIN_ROLE, CreditIssuanceRequest
from market_identity import Signer

from .composition import (
    AUTHORITY,
    BASE_URL,
    BUYER,
    GATED_SIGNER,
    IMPOSTOR_SIGNER,
    OPERATOR_SIGNER,
    START,
    STOREFRONT_SIGNER,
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


def _storefront_client(app: Any) -> CreditsServiceClient:
    return CreditsServiceClient(
        BASE_URL, transport=served(app), signer=STOREFRONT_SIGNER, expected_authorities=AUTHORITY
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


async def test_the_storefront_issues_reads_and_administers(service: Service, issued: Any) -> None:
    client = _storefront_client(service.app)

    second = await client.submit_credit_issuance(
        CreditIssuanceRequest.model_validate_json(httpx.Request("POST", BASE_URL, json=credit_request("neg-2", 7)).content)
    )
    listed = await client.list_keys(status="active", owner_id=BUYER)
    adjusted = await client.adjust_key_balance(second.key_id, delta=-3, reason="rollback:test")
    revoked = await client.revoke_key(second.key_id)
    held = await client.get_key(issued.key_id)

    grants = await client.list_key_grants(issued.key_id)
    usage = await client.list_key_usage(issued.key_id)

    assert {key["key_id"] for key in listed["keys"]} == {issued.key_id, second.key_id}
    assert (adjusted["balance"], revoked["status"]) == (4, "revoked")
    assert held is not None and held["balance"] == 5
    assert ([grant["quantity"] for grant in grants["grants"]], usage["events"]) == ([5], [])
    assert await client.get_credit_issuance("fulfillment-unknown") is None


async def test_the_operator_reads_and_sets_the_time(service: Service) -> None:
    client = CreditsServiceClient(
        BASE_URL, transport=served(service.app), signer=OPERATOR_SIGNER, caller_role=ADMIN_ROLE,
        expected_authorities=AUTHORITY,
    )

    assert await client.set_time(START + 1) == {"source": "injected", "now": START + 1}
    assert await client.get_system_status() == {"time": {"source": "injected", "now": START + 1}}
