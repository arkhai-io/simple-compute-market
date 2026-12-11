"""The canonical client's time setting: what it signs and what it reads back."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet, VerifiedRequest

from storefront_client.client import StorefrontClient, StorefrontClientError
from storefront_double import signed_response, verify

_ADMIN = Ed25519Signer(bytes(range(32)))
_STOREFRONT = Ed25519Signer(bytes(range(1, 33)))
_T = 1000
_LATER = 1794823200


def _storefront(status: int, body: dict, seen: list[VerifiedRequest]):
    """A storefront answering every request with ``status`` and ``body``,
    signed at the instant the body names, after recording what was signed."""

    def handler(request: httpx.Request) -> httpx.Response:
        verified = verify(request)
        seen.append(verified)
        return signed_response(
            request, _STOREFRONT, status=status, body=body,
            created=int(body.get("now", verified.record.timestamp)),
        )

    return httpx.MockTransport(handler)


def _client(transport) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=_ADMIN,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(_STOREFRONT.identity,)),
        transport=transport,
    )


def test_set_time_signs_admin_time_over_the_instant_and_reads_the_answer(held_time):
    seen: list[VerifiedRequest] = []
    held_time.set(_LATER)
    transport = _storefront(200, {"source": "injected", "now": _LATER}, seen)

    async def run():
        async with _client(transport) as client:
            return await client.set_time(_LATER)

    answer = asyncio.run(run())

    assert (answer.source, answer.now) == ("injected", _LATER)
    (signed,) = seen
    assert (signed.role, signed.record.timestamp, signed.origin) == ("admin", _LATER, _LATER)
    # The time-set acts on no target, so its request states no resource.
    assert (signed.operation, signed.resource) == ("admin_time", None)
    assert signed.principal == _ADMIN.identity


@pytest.mark.parametrize(
    ("status", "code"), ((409, "time_moves_forward"), (422, "invalid_time"))
)
def test_a_refused_setting_raises_with_the_storefront_s_status(held_time, status, code):
    transport = _storefront(status, {"code": code, "detail": "refused"}, [])

    async def run():
        async with _client(transport) as client:
            await client.set_time(_T)

    with pytest.raises(StorefrontClientError) as refused:
        asyncio.run(run())

    assert refused.value.status_code == status
