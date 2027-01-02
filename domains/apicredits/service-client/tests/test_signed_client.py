"""What the API-credit service's client adds to its generated class: its signing, its
timeout, and the inputs it refuses before it signs.

Unit: over an in-memory transport.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from market_identity import verify_market_request
from market_identity.fixtures.messages import development_signer
from tests.support import AUTHORITY, BASE_URL, CreditsService

from apicredits_service_client import PathValueRefused, RefusalError, Unverified, request_identity

VERIFIED = {"valid": True, "status": "active", "balance": 3}


def test_a_verification_is_signed_as_its_operation_and_an_exact_retry_repeats_its_identity() -> None:
    service = CreditsService(VERIFIED)
    with service.client() as client:
        answer = client.verify_sync(
            "key-1", {"secret": "presented"}, _headers=request_identity(request_id="request-one", origin=123)
        )

    (request,) = service.sent
    assert (answer.valid, answer.status, answer.balance) == (True, "active", 3)
    assert (request.method, str(request.url)) == ("POST", f"{BASE_URL}/api/v1/keys/key-1/verify")
    assert json.loads(request.content) == {"secret": "presented"}
    signed = verify_market_request(method="POST", headers=request.headers, body=request.content, query="").request
    assert signed is not None
    assert (signed.operation, signed.resource, signed.role) == ("credits_key_verify", "key-1", "service")
    assert signed.principal == development_signer("ed25519").identity
    assert signed.audience == (AUTHORITY.identity,)
    assert (signed.request_id, signed.origin) == ("request-one", 123)


def test_a_refusal_carries_its_status_body_and_code() -> None:
    service = CreditsService({"error": "insufficient_credits", "balance": 1}, status=402)
    with service.client() as client, pytest.raises(RefusalError) as refused:
        client.consume_sync("key-1", {"amount": 2, "idempotency_key": "request-1"})

    assert (refused.value.status, refused.value.code) == (402, "insufficient_credits")
    assert refused.value.body == {"error": "insufficient_credits", "balance": 1}
    assert refused.value.unverified is None


def test_an_answer_signed_by_another_principal_is_refused_in_both_forms() -> None:
    service = CreditsService(VERIFIED, signer=development_signer("ed25519", index=7))

    async def asynchronous() -> None:
        async with service.client() as client:
            await client.verify("key-1", {"secret": "presented"})

    with service.client() as client, pytest.raises(RefusalError) as refused:
        client.verify_sync("key-1", {"secret": "presented"})
    assert refused.value.unverified is Unverified.PROOF_FAILED
    with pytest.raises(RefusalError) as refused:
        asyncio.run(asynchronous())
    assert refused.value.unverified is Unverified.PROOF_FAILED


def test_a_call_waits_as_long_as_its_client_is_told_or_as_it_says_itself() -> None:
    service = CreditsService(VERIFIED)
    with service.client(timeout=2.5) as client:
        client.verify_sync("key-1", {"secret": "presented"})
        client.verify_sync("key-1", {"secret": "presented"}, _request_timeout=1.0)

    assert [request.extensions["timeout"]["read"] for request in service.sent] == [2.5, 1.0]


@pytest.mark.parametrize("key_id", ["", ".", "..", "a/b"])
def test_a_key_id_that_is_not_one_path_segment_signs_and_sends_nothing(key_id: str) -> None:
    service = CreditsService(VERIFIED)
    with service.client() as client, pytest.raises(PathValueRefused, match="key_id must be one path segment"):
        client.verify_sync(key_id, {"secret": "presented"})

    assert service.sent == []
