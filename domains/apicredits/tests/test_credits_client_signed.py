"""CreditsServiceClient's signed calls under the version 3 profile.

The authority is a double behind ``httpx.MockTransport``: it verifies each
request with ``kit/identity``'s ``verify_market_request`` over the query string
exactly as received, and signs its answer with ``sign_market_response``, as the
credits service's admission core does. Each case asserts what the request
stated -- role, operation, resource or none -- and how the client reads the
signed answer, or refuses one it cannot verify; and that a call under a request
ID the client already signed repeats that request's origin. Keys are deterministic
development fixtures, never used on a public network.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx
import injected_time
import pytest
from injected_time import InjectedTime
from market_identity import (
    Ed25519Signer,
    Identity,
    IdentityScheme,
    Signer,
    TrustedIdentitySet,
    sign_market_response,
    verify_market_request,
)

from arkhai_apicredits.settlement.credits_client import (
    ADMIN_ROLE,
    ISSUANCE_GET_OPERATION,
    ISSUE_OPERATION,
    KEY_ADJUST_OPERATION,
    KEY_USAGE_LIST_OPERATION,
    KEYS_LIST_OPERATION,
    REMEMBERED_REQUESTS,
    STOREFRONT_ROLE,
    SYSTEM_STATUS_OPERATION,
    CreditIssuanceRequest,
    CreditKeyTarget,
    CreditsServiceAuthenticationError,
    CreditsServiceClient,
    CreditsServiceError,
)

START = 1_800_000_000
AUTHORITY = Ed25519Signer(bytes(range(32)))
STOREFRONT = Ed25519Signer(bytes(range(1, 33)))
IMPOSTOR = Ed25519Signer(bytes(range(2, 34)))
OWNER = Identity(scheme=IdentityScheme.EIP191, identifier="0xabcdef0000000000000000000000000000000001")


@pytest.fixture(autouse=True)
def held_time() -> Iterator[InjectedTime]:
    before = injected_time.installed()
    source = injected_time.install(InjectedTime(START))
    yield source
    injected_time.install(before)


class Authority:
    """A credits authority double: it verifies each signed request, its query
    as received, and answers signed by ``signer``."""

    def __init__(self, answers: dict[str, tuple[int, Any]], *, signer: Signer = AUTHORITY) -> None:
        self._answers = answers
        self._signer = signer
        self.requests: list[Any] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        content = request.read()
        query = request.url.query.decode()
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=content, query=f"?{query}" if query else ""
        )
        assert verified.verified, verified.code
        stated = verified.request
        assert stated is not None and stated.addressed_to(AUTHORITY.identity)
        self.requests.append(stated)
        status, payload = self._answers[stated.operation]
        body = json.dumps(payload).encode()
        signed = sign_market_response(
            signer=self._signer, status=status, body=body, request=stated.binding, created=injected_time.now()
        )
        return httpx.Response(status, content=body, headers={**signed.headers, "Content-Type": "application/json"})


def _client(handler: Any, *, role: str = STOREFRONT_ROLE) -> CreditsServiceClient:
    return CreditsServiceClient(
        "http://credits-service",
        transport=httpx.MockTransport(handler),
        signer=STOREFRONT,
        expected_authorities=TrustedIdentitySet(identities=(AUTHORITY.identity,)),
        caller_role=role,
    )


def _issuance(quantity: int = 5) -> CreditIssuanceRequest:
    return CreditIssuanceRequest.create(
        negotiation_id="neg-1",
        owner=OWNER,
        service="weather-api",
        resource_id="quota-main",
        quantity=quantity,
        key=CreditKeyTarget(mode="new"),
    )


def _issued(request: CreditIssuanceRequest) -> dict[str, Any]:
    return {
        "schema": "arkhai.api-credits.issuance-result.v1",
        "fulfillment_id": request.fulfillment_id,
        "grant_id": request.fulfillment_id,
        "negotiation_id": request.negotiation_id,
        "owner": request.owner.model_dump(mode="json"),
        "service": request.service,
        "resource_id": request.resource_id,
        "quantity": request.quantity,
        "key_mode": "new",
        "key_id": "k1",
        "balance": request.quantity,
        "request_digest": request.request_digest,
        "committed_at_unix": START,
        "capacity_reservation_id": "quota-reservation",
        "already_issued": False,
        "secret": "k1.private",
    }


async def test_an_issuance_states_its_fulfillment_as_the_resource() -> None:
    request = _issuance()
    authority = Authority({ISSUE_OPERATION: (200, _issued(request))})

    result = await _client(authority.handle).submit_credit_issuance(request)

    (stated,) = authority.requests
    assert (stated.role, stated.operation, stated.resource) == (STOREFRONT_ROLE, ISSUE_OPERATION, request.fulfillment_id)
    assert stated.origin == START and stated.principal == STOREFRONT.identity
    assert result.key_id == "k1" and result.secret == "k1.private"


async def test_a_key_list_states_no_resource_and_signs_its_query() -> None:
    authority = Authority({KEYS_LIST_OPERATION: (200, {"keys": [], "total": 0})})

    await _client(authority.handle).list_keys(status="active", owner_id="0xabc")

    (stated,) = authority.requests
    assert (stated.operation, stated.resource) == (KEYS_LIST_OPERATION, None)
    assert stated.query == "?status=active&owner_id=0xabc"


async def test_a_usage_page_signs_its_cursor() -> None:
    authority = Authority({KEY_USAGE_LIST_OPERATION: (200, {"events": [], "total": 0})})

    await _client(authority.handle).list_key_usage("k1", after_id=7, limit=50)

    (stated,) = authority.requests
    assert (stated.operation, stated.resource, stated.query) == (KEY_USAGE_LIST_OPERATION, "k1", "?after_id=7&limit=50")


async def test_an_adjustment_digests_the_body_it_sends() -> None:
    authority = Authority({KEY_ADJUST_OPERATION: (200, {"key_id": "k1", "balance": 12})})

    adjusted = await _client(authority.handle).adjust_key_balance("k1", delta=7, reason="goodwill")

    (stated,) = authority.requests
    assert (stated.operation, stated.resource) == (KEY_ADJUST_OPERATION, "k1")
    assert adjusted["balance"] == 12


async def test_the_operators_status_read_is_signed_as_admin_with_no_resource() -> None:
    authority = Authority({SYSTEM_STATUS_OPERATION: (200, {"time": {"source": "wall"}})})

    status = await _client(authority.handle, role=ADMIN_ROLE).get_system_status()

    (stated,) = authority.requests
    assert (stated.role, stated.operation, stated.resource) == (ADMIN_ROLE, SYSTEM_STATUS_OPERATION, None)
    assert status == {"time": {"source": "wall"}}


async def test_a_signed_not_found_reads_as_no_grant() -> None:
    authority = Authority({ISSUANCE_GET_OPERATION: (404, {"detail": "issuance not found"})})

    assert await _client(authority.handle).get_credit_issuance("fulfil-1") is None


async def test_a_signed_refusal_carries_the_services_reason() -> None:
    authority = Authority({ISSUE_OPERATION: (409, {"error": "quota_exhausted", "detail": "no quota"})})

    with pytest.raises(CreditsServiceError) as refused:
        await _client(authority.handle).submit_credit_issuance(_issuance())

    assert not isinstance(refused.value, CreditsServiceAuthenticationError)
    assert (refused.value.reason, refused.value.status_code) == ("quota_exhausted", 409)


async def test_an_answer_signed_by_another_principal_is_refused_as_unauthenticated() -> None:
    authority = Authority({KEY_ADJUST_OPERATION: (200, {"key_id": "k1", "balance": 12})}, signer=IMPOSTOR)

    with pytest.raises(CreditsServiceAuthenticationError) as refused:
        await _client(authority.handle).adjust_key_balance("k1", delta=7, reason="goodwill")

    assert refused.value.reason == "unauthenticated_service"


async def test_an_unsigned_answer_is_refused_as_unauthenticated() -> None:
    def unsigned(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"key_id": "k1", "status": "active", "balance": 7})

    with pytest.raises(CreditsServiceAuthenticationError) as refused:
        await _client(unsigned).get_key("k1")

    assert refused.value.reason == "unauthenticated_service"


# ---------------------------------------------------------------------------
# The exact-retry seam
# ---------------------------------------------------------------------------


async def test_a_call_under_a_signed_request_id_repeats_its_origin_signed_anew(held_time: InjectedTime) -> None:
    authority = Authority({KEY_ADJUST_OPERATION: (200, {"key_id": "k1", "balance": 12})})
    client = _client(authority.handle)

    await client.adjust_key_balance("k1", delta=7, reason="goodwill", request_id="adjust-1")
    held_time.set(START + 60)
    await client.adjust_key_balance("k1", delta=7, reason="goodwill", request_id="adjust-1")

    first, retry = authority.requests
    assert (first.request_id, retry.request_id) == ("adjust-1", "adjust-1")
    assert (first.origin, retry.origin) == (START, START)
    assert (first.created, retry.created) == (START, START + 60)


async def test_a_call_without_a_request_id_is_a_new_request(held_time: InjectedTime) -> None:
    authority = Authority({KEY_ADJUST_OPERATION: (200, {"key_id": "k1", "balance": 12})})
    client = _client(authority.handle)

    await client.adjust_key_balance("k1", delta=7, reason="goodwill")
    held_time.set(START + 60)
    await client.adjust_key_balance("k1", delta=7, reason="goodwill")

    first, second = authority.requests
    assert first.request_id != second.request_id
    assert (first.origin, second.origin) == (START, START + 60)


async def test_a_request_id_reused_for_other_content_is_refused_before_sending() -> None:
    authority = Authority({KEY_ADJUST_OPERATION: (200, {"key_id": "k1", "balance": 12})})
    client = _client(authority.handle)
    await client.adjust_key_balance("k1", delta=7, reason="goodwill", request_id="adjust-1")

    with pytest.raises(ValueError, match="changed request content"):
        await client.adjust_key_balance("k1", delta=8, reason="goodwill", request_id="adjust-1")
    with pytest.raises(ValueError, match="changed request content"):
        await client.list_keys(status="active", request_id="adjust-1")

    assert len(authority.requests) == 1


async def test_the_oldest_signed_request_is_forgotten_beyond_the_bound(held_time: InjectedTime) -> None:
    authority = Authority({KEYS_LIST_OPERATION: (200, {"keys": [], "total": 0})})
    client = _client(authority.handle)
    for index in range(REMEMBERED_REQUESTS + 1):
        await client.list_keys(owner_id=f"owner-{index}", request_id=f"list-{index}")
    held_time.set(START + 60)

    await client.list_keys(owner_id="owner-1", request_id="list-1")
    await client.list_keys(owner_id="another", request_id="list-0")

    remembered, forgotten = authority.requests[-2:]
    assert forgotten.origin == START + 60
    assert remembered.origin == START


def test_signing_requires_both_halves() -> None:
    """Signing requests without verifying answers would authenticate the question and
    accept an unauthenticated answer."""
    with pytest.raises(ValueError, match="together"):
        CreditsServiceClient("http://credits-service", signer=STOREFRONT)
    with pytest.raises(ValueError, match="together"):
        CreditsServiceClient(
            "http://credits-service", expected_authorities=TrustedIdentitySet(identities=(AUTHORITY.identity,))
        )
