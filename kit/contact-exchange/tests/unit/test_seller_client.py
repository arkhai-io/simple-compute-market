"""The typed seller client builds exactly the request the storefront binds."""

from __future__ import annotations

import asyncio
import inspect

import pytest
from pydantic import ValidationError
from storefront_client import StorefrontClientError

from market_contact_exchange import (
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTE,
    IntroductionDeletedOutcome,
    IntroductionEnd,
    IntroductionPayloadsDeleted,
    IntroductionReveal,
    IntroductionSellerClient,
    SyncIntroductionSellerClient,
)
from market_contact_exchange.introduction_routes import (
    IntroductionRecord,
    introduction_payloads_deleted_detail,
    introduction_projection,
)

_REF = "ab" * 32


def _record() -> IntroductionRecord:
    return IntroductionRecord(
        obligation_ref=_REF,
        agreement_ref="agreement-1",
        buyer_contact={"email": "buyer@example.test"},
        seller_contact={"email": "seller@example.test"},
        introduction_package={"listing_id": "listing-1"},
    )


class _Recording:
    """Stands where a core storefront client's ``authenticated_request`` does."""

    def __init__(
        self, answer: dict | None = None, refusal: StorefrontClientError | None = None
    ) -> None:
        self.calls: list[tuple] = []
        self._answer = (
            introduction_projection(_record(), for_role="seller")
            if answer is None
            else answer
        )
        self._refusal = refusal

    def authenticated_request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if self._refusal is not None:
            raise self._refusal
        return self._answer


class _AsyncRecording(_Recording):
    async def authenticated_request(self, method, path, **kwargs):
        return super().authenticated_request(method, path, **kwargs)


def test_the_request_is_the_one_the_storefront_binds() -> None:
    recording = _Recording()
    reveal = SyncIntroductionSellerClient(recording).read_introduction(
        _REF, request_id="read-1"
    )
    assert reveal.counterparty_contact == {"email": "buyer@example.test"}
    assert recording.calls == [
        (
            "GET",
            f"/api/v1/introductions/{_REF}",
            {
                "role": "seller",
                "operation": "introduction_read",
                "resource": _REF,
                "request_id": "read-1",
            },
        )
    ]
    assert INTRODUCTION_ROUTE.format(obligation_ref=_REF) == recording.calls[0][1]
    assert INTRODUCTION_READ_OPERATION == recording.calls[0][2]["operation"]


def test_the_seller_view_is_the_route_projection() -> None:
    projection = introduction_projection(
        _record(), for_role="seller", retention={"seconds": 2592000}
    )
    reveal = SyncIntroductionSellerClient(_Recording(projection)).read_introduction(_REF)
    assert reveal == IntroductionReveal.model_validate(projection)
    assert reveal.retention == {"seconds": 2592000}


def test_both_variants_send_the_same_request() -> None:
    sync_recording, async_recording = _Recording(), _AsyncRecording()
    SyncIntroductionSellerClient(sync_recording).read_introduction(_REF)
    asyncio.run(IntroductionSellerClient(async_recording).read_introduction(_REF))
    assert sync_recording.calls == async_recording.calls


@pytest.mark.parametrize("method", ["read_introduction", "end_introduction"])
def test_the_variants_share_one_signature(method: str) -> None:
    assert inspect.signature(getattr(IntroductionSellerClient, method)) == inspect.signature(
        getattr(SyncIntroductionSellerClient, method)
    )


_DELETED = introduction_payloads_deleted_detail("2026-10-01T12:00:00Z")


def test_the_end_is_the_request_the_storefront_binds() -> None:
    recording = _Recording(_DELETED)
    outcome = SyncIntroductionSellerClient(recording).end_introduction(
        _REF, negotiation_id="neg-1", request_id="end-1"
    )
    assert outcome == IntroductionDeletedOutcome.model_validate(_DELETED)
    assert recording.calls == [
        (
            "POST",
            f"/api/v1/introductions/{_REF}/end",
            {
                "role": "seller",
                "operation": "introduction_end",
                "resource": _REF,
                "body": {"negotiation_id": "neg-1"},
                "request_id": "end-1",
            },
        )
    ]
    assert INTRODUCTION_END_ROUTE.format(obligation_ref=_REF) == recording.calls[0][1]
    assert INTRODUCTION_END_OPERATION == recording.calls[0][2]["operation"]
    # The body is the one the route service's wire model admits.
    IntroductionEnd.model_validate(recording.calls[0][2]["body"])


def test_both_variants_send_the_same_end() -> None:
    sync_recording, async_recording = _Recording(_DELETED), _AsyncRecording(_DELETED)
    SyncIntroductionSellerClient(sync_recording).end_introduction(_REF, negotiation_id="neg-1")
    asyncio.run(
        IntroductionSellerClient(async_recording).end_introduction(_REF, negotiation_id="neg-1")
    )
    assert sync_recording.calls == async_recording.calls


def test_an_end_answering_anything_but_the_deleted_outcome_is_refused() -> None:
    with pytest.raises(ValidationError):
        SyncIntroductionSellerClient(
            _Recording(introduction_projection(_record(), for_role="seller"))
        ).end_introduction(_REF, negotiation_id="neg-1")


def test_an_unexpected_answer_is_refused() -> None:
    projection = introduction_projection(_record(), for_role="seller")
    with pytest.raises(ValidationError):
        SyncIntroductionSellerClient(
            _Recording({**projection, "buyer_contact": {}})
        ).read_introduction(_REF)


#: 63 characters, uppercase, non-hexadecimal, and a path segment.
_MALFORMED = ["ab" * 31 + "a", "AB" * 32, "zz" * 32, "../" + "ab" * 30 + "a"]


@pytest.mark.parametrize("reference", _MALFORMED)
@pytest.mark.parametrize(
    ("method", "arguments"),
    [("read_introduction", {}), ("end_introduction", {"negotiation_id": "neg-1"})],
)
def test_a_malformed_obligation_reference_is_refused_before_sending(
    method: str, arguments: dict, reference: str
) -> None:
    sync_recording, async_recording = _Recording(_DELETED), _AsyncRecording(_DELETED)

    with pytest.raises(ValidationError):
        getattr(SyncIntroductionSellerClient(sync_recording), method)(reference, **arguments)
    with pytest.raises(ValidationError):
        asyncio.run(
            getattr(IntroductionSellerClient(async_recording), method)(reference, **arguments)
        )

    assert sync_recording.calls == async_recording.calls == []


def test_an_end_without_a_negotiation_is_refused_before_sending() -> None:
    recording = _Recording(_DELETED)

    with pytest.raises(ValidationError):
        SyncIntroductionSellerClient(recording).end_introduction(_REF, negotiation_id="")

    assert recording.calls == []


def test_a_read_of_a_deleted_introduction_raises_the_deleted_outcome() -> None:
    refusal = StorefrontClientError("storefront answered 410", 410, body={"detail": _DELETED})

    with pytest.raises(IntroductionPayloadsDeleted) as sync_raised:
        SyncIntroductionSellerClient(_Recording(refusal=refusal)).read_introduction(_REF)
    with pytest.raises(IntroductionPayloadsDeleted) as async_raised:
        asyncio.run(
            IntroductionSellerClient(_AsyncRecording(refusal=refusal)).read_introduction(_REF)
        )

    for raised in (sync_raised, async_raised):
        assert raised.value.obligation_ref == _REF
        assert raised.value.payloads_deleted_at == "2026-10-01T12:00:00Z"
        assert raised.value.__cause__ is refusal


def test_a_read_refused_otherwise_stays_a_client_error() -> None:
    refusal = StorefrontClientError(
        "storefront answered 409", 409, body={"detail": "introduction has not been started"}
    )

    with pytest.raises(StorefrontClientError) as raised:
        SyncIntroductionSellerClient(_Recording(refusal=refusal)).read_introduction(_REF)

    assert raised.value is refusal
