"""The account certificate a client carries, and the refusal it explains."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from market_identity import verify_market_request
from market_identity.fixtures.accounts import build_account_certificate
from market_identity.fixtures.messages import development_signer
from tests.support import EMPTY_PAGE, Registry

from registry_client import AdmissionRequiredError, CertificateSource, NoCertificate, RefusalError, request_identity

_NO_GRANT = {"code": "admission_required", "accepts": ["write_key", "account"], "detail": "no grant"}


def _certificate(*, later: int = 0) -> str:
    return build_account_certificate(development_signer("ed25519").identity, now=injected_time.now() + later)


def _source(*answers: str | NoCertificate) -> MagicMock:
    """A certificate source answering ``answers`` in turn, one for each ask."""
    source = MagicMock(spec=CertificateSource)
    source.certificate.side_effect = list(answers)
    return source


def _verified_account(request: httpx.Request) -> str | None:
    query = request.url.query.decode()
    verification = verify_market_request(
        method=request.method, headers=request.headers, body=request.content, query="?" + query if query else ""
    )
    assert verification.verified, verification.code
    assert verification.request is not None
    return verification.request.account


def test_each_signed_request_carries_what_the_source_holds_then() -> None:
    first, refreshed = _certificate(), _certificate(later=60)
    registry = Registry([(200, EMPTY_PAGE)])
    source = _source(first, refreshed)
    retried = request_identity(request_id="request-one", origin=injected_time.now())
    with registry.client(certificates=source) as client:
        client.list_listings_sync(_headers=retried)
        client.list_listings_sync(_headers=retried)

    assert source.certificate.call_count == 2
    assert [request.headers["Market-Request-ID"] for request in registry.sent] == ["request-one", "request-one"]
    assert [_verified_account(request) for request in registry.sent] == [first, refreshed]


@pytest.mark.parametrize("carried", [True, False])
def test_a_write_refused_for_a_grant_says_what_the_request_carried(carried: bool) -> None:
    reason = NoCertificate("the issuer https://accounts.example.net did not answer")
    registry = Registry([(403, _NO_GRANT)])
    source = _source(_certificate() if carried else reason)
    with registry.client(certificates=source) as client, pytest.raises(AdmissionRequiredError) as refused:
        client.create_rfq_sync({})

    assert (refused.value.status, refused.value.code) == (403, "admission_required")
    assert refused.value.accepts == ("write_key", "account")
    assert refused.value.certificate_sent is carried
    assert refused.value.no_certificate == (None if carried else reason)
    assert ("Market-Account" in registry.sent[0].headers) is carried


def test_with_no_source_a_refusal_names_no_reason() -> None:
    registry = Registry([(403, _NO_GRANT)])
    with registry.client() as client, pytest.raises(AdmissionRequiredError) as refused:
        client.create_rfq_sync({})

    assert "Market-Account" not in registry.sent[0].headers
    assert (refused.value.certificate_sent, refused.value.no_certificate) == (False, None)


def test_requests_sent_at_once_are_each_told_of_their_own_certificate() -> None:
    reason = NoCertificate("no session; run market login")
    registry = Registry([(403, _NO_GRANT)])

    async def scenario() -> list[Any]:
        async with registry.client(certificates=_source(_certificate(), reason)) as client:
            return await asyncio.gather(client.create_rfq({}), client.create_rfq({}), return_exceptions=True)

    assert [(refusal.certificate_sent, refusal.no_certificate) for refusal in asyncio.run(scenario())] == [
        (True, None), (False, reason),
    ]


@pytest.mark.parametrize(
    "body",
    [{"detail": "a write key is required"}, {"code": "admission_required"}, b"not json"],
    ids=["another-403", "no-accepts", "not-json"],
)
def test_another_403_is_no_admission_refusal(body: Any) -> None:
    registry = Registry([(403, body)])
    with registry.client(certificates=_source(NoCertificate("no session"))) as client:
        with pytest.raises(RefusalError) as refused:
            client.create_rfq_sync({})

    assert not isinstance(refused.value, AdmissionRequiredError)
    assert refused.value.status == 403
