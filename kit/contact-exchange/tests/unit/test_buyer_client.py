"""The typed buyer client builds the request the storefront binds, or sends nothing."""

from __future__ import annotations

import asyncio
import inspect

import pytest
from pydantic import ValidationError
from storefront_client import StorefrontClientError

from market_contact_exchange import (
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_START_OPERATION,
    INTRODUCTION_START_ROUTE,
    IntroductionBuyerClient,
    IntroductionDeletedOutcome,
    IntroductionEnd,
    IntroductionPayloadsDeleted,
    IntroductionReveal,
    IntroductionStart,
    SyncIntroductionBuyerClient,
)
from market_contact_exchange.introduction_routes import (
    IntroductionRecord,
    introduction_payloads_deleted_detail,
    introduction_projection,
)

_REF = "ab" * 32
_CONTACT = {"email": "buyer@example.test"}
_DELETED_AT = "2026-10-01T12:00:00Z"
_DELETED = introduction_payloads_deleted_detail(_DELETED_AT)
#: What each reveal method takes beside the obligation reference.
_REVEAL_ARGUMENTS = {
    "start_introduction": {"negotiation_id": "neg-1", "contact_payload": _CONTACT},
    "read_introduction": {},
}


def _projection() -> dict:
    return introduction_projection(
        IntroductionRecord(
            obligation_ref=_REF,
            agreement_ref="agreement-1",
            buyer_contact=_CONTACT,
            seller_contact={"email": "seller@example.test"},
            introduction_package={"listing_id": "listing-1"},
        ),
        for_role="buyer",
    )


class _Recording:
    """Stands where a core storefront client's ``authenticated_request`` does.

    It answers ``answer``, or raises ``refusal`` as the core client raises a
    refused signed response.
    """

    def __init__(
        self, answer: dict | None = None, refusal: StorefrontClientError | None = None
    ) -> None:
        self.calls: list[tuple] = []
        self._answer = _projection() if answer is None else answer
        self._refusal = refusal

    def authenticated_request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        if self._refusal is not None:
            raise self._refusal
        return self._answer


class _AsyncRecording(_Recording):
    async def authenticated_request(self, method, path, **kwargs):
        return super().authenticated_request(method, path, **kwargs)


# ------------------------------------------------------------------ the requests


def test_the_start_is_the_request_the_storefront_binds() -> None:
    recording = _Recording()

    reveal = SyncIntroductionBuyerClient(recording).start_introduction(
        _REF, negotiation_id="neg-1", contact_payload=_CONTACT, request_id="start-1"
    )

    assert reveal == IntroductionReveal.model_validate(_projection())
    assert recording.calls == [
        (
            "POST",
            "/api/v1/introductions",
            {
                "role": "buyer",
                "operation": "introduction_start",
                "resource": _REF,
                "body": {
                    "negotiation_id": "neg-1",
                    "obligation_ref": _REF,
                    "contact_payload": _CONTACT,
                },
                "request_id": "start-1",
            },
        )
    ]
    assert recording.calls[0][1] == INTRODUCTION_START_ROUTE
    assert recording.calls[0][2]["operation"] == INTRODUCTION_START_OPERATION
    # The body is the one the start route's wire model admits.
    IntroductionStart.model_validate(recording.calls[0][2]["body"])


def test_the_read_is_the_request_the_storefront_binds() -> None:
    recording = _Recording()

    SyncIntroductionBuyerClient(recording).read_introduction(_REF, request_id="read-1")

    assert recording.calls == [
        (
            "GET",
            f"/api/v1/introductions/{_REF}",
            {
                "role": "buyer",
                "operation": INTRODUCTION_READ_OPERATION,
                "resource": _REF,
                "request_id": "read-1",
            },
        )
    ]


def test_the_end_is_the_request_the_storefront_binds() -> None:
    recording = _Recording(_DELETED)

    outcome = SyncIntroductionBuyerClient(recording).end_introduction(
        _REF, negotiation_id="neg-1", request_id="end-1"
    )

    assert outcome == IntroductionDeletedOutcome.model_validate(_DELETED)
    assert recording.calls == [
        (
            "POST",
            f"/api/v1/introductions/{_REF}/end",
            {
                "role": "buyer",
                "operation": INTRODUCTION_END_OPERATION,
                "resource": _REF,
                "body": {"negotiation_id": "neg-1"},
                "request_id": "end-1",
            },
        )
    ]
    IntroductionEnd.model_validate(recording.calls[0][2]["body"])


@pytest.mark.parametrize(
    ("method", "arguments", "answer"),
    [
        ("start_introduction", {"negotiation_id": "neg-1", "contact_payload": _CONTACT}, None),
        ("read_introduction", {}, None),
        ("end_introduction", {"negotiation_id": "neg-1"}, _DELETED),
    ],
)
def test_both_variants_send_the_same_request(method: str, arguments: dict, answer) -> None:
    sync_recording, async_recording = _Recording(answer), _AsyncRecording(answer)

    sync_result = getattr(SyncIntroductionBuyerClient(sync_recording), method)(
        _REF, **arguments, request_id="r-1"
    )
    async_result = asyncio.run(
        getattr(IntroductionBuyerClient(async_recording), method)(
            _REF, **arguments, request_id="r-1"
        )
    )

    assert sync_recording.calls == async_recording.calls
    assert sync_result == async_result


def _public_methods(client: type) -> set[str]:
    return {name for name in vars(client) if not name.startswith("_")}


def test_the_variants_share_their_methods_and_signatures() -> None:
    methods = _public_methods(IntroductionBuyerClient)

    assert methods == _public_methods(SyncIntroductionBuyerClient) == {
        "start_introduction",
        "read_introduction",
        "end_introduction",
    }
    for method in methods:
        assert inspect.signature(getattr(IntroductionBuyerClient, method)) == inspect.signature(
            getattr(SyncIntroductionBuyerClient, method)
        ), method


# ------------------------------------------------------------------ refused before sending


@pytest.mark.parametrize(
    "contact",
    [
        pytest.param({f"k{index}": "v" for index in range(17)}, id="17 entries"),
        pytest.param({"email": "x" * 513}, id="513-character value"),
        pytest.param({}, id="empty"),
    ],
)
def test_a_contact_over_the_payload_bounds_is_refused_before_sending(contact: dict) -> None:
    sync_recording, async_recording = _Recording(), _AsyncRecording()

    with pytest.raises(ValidationError):
        SyncIntroductionBuyerClient(sync_recording).start_introduction(
            _REF, negotiation_id="neg-1", contact_payload=contact
        )
    with pytest.raises(ValidationError):
        asyncio.run(
            IntroductionBuyerClient(async_recording).start_introduction(
                _REF, negotiation_id="neg-1", contact_payload=contact
            )
        )

    assert sync_recording.calls == async_recording.calls == []


#: 63 characters, uppercase, non-hexadecimal, and a path segment.
_MALFORMED = ["ab" * 31 + "a", "AB" * 32, "zz" * 32, "../" + "ab" * 30 + "a"]


@pytest.mark.parametrize("reference", _MALFORMED)
@pytest.mark.parametrize(
    ("method", "arguments"),
    [
        ("start_introduction", {"negotiation_id": "neg-1", "contact_payload": _CONTACT}),
        ("read_introduction", {}),
        ("end_introduction", {"negotiation_id": "neg-1"}),
    ],
)
def test_a_malformed_obligation_reference_is_refused_before_sending(
    method: str, arguments: dict, reference: str
) -> None:
    sync_recording, async_recording = _Recording(), _AsyncRecording()

    with pytest.raises(ValidationError):
        getattr(SyncIntroductionBuyerClient(sync_recording), method)(reference, **arguments)
    with pytest.raises(ValidationError):
        asyncio.run(
            getattr(IntroductionBuyerClient(async_recording), method)(reference, **arguments)
        )

    assert sync_recording.calls == async_recording.calls == []


def test_an_end_without_a_negotiation_is_refused_before_sending() -> None:
    recording = _Recording(_DELETED)

    with pytest.raises(ValidationError):
        SyncIntroductionBuyerClient(recording).end_introduction(_REF, negotiation_id="")

    assert recording.calls == []


# ------------------------------------------------------------------ the deleted outcome


def _refusal(status: int, body) -> StorefrontClientError:
    return StorefrontClientError(f"storefront answered {status}", status, body=body)


@pytest.mark.parametrize("method", ["start_introduction", "read_introduction"])
def test_a_refused_410_carrying_the_deleted_code_raises_the_deleted_outcome(method: str) -> None:
    arguments = _REVEAL_ARGUMENTS[method]
    refusal = _refusal(410, {"detail": _DELETED})

    with pytest.raises(IntroductionPayloadsDeleted) as sync_raised:
        getattr(SyncIntroductionBuyerClient(_Recording(refusal=refusal)), method)(
            _REF, **arguments
        )
    with pytest.raises(IntroductionPayloadsDeleted) as async_raised:
        asyncio.run(
            getattr(IntroductionBuyerClient(_AsyncRecording(refusal=refusal)), method)(
                _REF, **arguments
            )
        )

    for raised in (sync_raised, async_raised):
        assert raised.value.obligation_ref == _REF
        assert raised.value.payloads_deleted_at == _DELETED_AT
        assert raised.value.__cause__ is refusal
        assert raised.value.outcome() == {
            "obligation_ref": _REF,
            "revealed": False,
            "code": "introduction_payloads_deleted",
            "payloads_deleted_at": _DELETED_AT,
        }


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param(_refusal(409, {"detail": "introduction has not been started"}), id="409"),
        pytest.param(_refusal(503, {"detail": "completion is unavailable"}), id="503"),
        pytest.param(_refusal(410, {"detail": {"code": "gone_otherwise"}}), id="410 other code"),
        pytest.param(_refusal(410, None), id="410 without a verified body"),
        pytest.param(
            _refusal(410, {"detail": "introduction_payloads_deleted"}), id="410 string detail"
        ),
        pytest.param(
            _refusal(410, {"detail": {"code": "introduction_payloads_deleted"}}),
            id="410 deleted code without its time",
        ),
    ],
)
@pytest.mark.parametrize("method", ["start_introduction", "read_introduction"])
def test_every_other_refusal_is_re_raised(method: str, refusal: StorefrontClientError) -> None:
    arguments = _REVEAL_ARGUMENTS[method]

    with pytest.raises(StorefrontClientError) as sync_raised:
        getattr(SyncIntroductionBuyerClient(_Recording(refusal=refusal)), method)(
            _REF, **arguments
        )
    with pytest.raises(StorefrontClientError) as async_raised:
        asyncio.run(
            getattr(IntroductionBuyerClient(_AsyncRecording(refusal=refusal)), method)(
                _REF, **arguments
            )
        )

    assert sync_raised.value is refusal
    assert async_raised.value is refusal


def test_an_end_refused_as_not_revealed_stays_a_client_error() -> None:
    refusal = _refusal(409, {"detail": {"code": "introduction_not_revealed"}})

    with pytest.raises(StorefrontClientError) as raised:
        SyncIntroductionBuyerClient(_Recording(refusal=refusal)).end_introduction(
            _REF, negotiation_id="neg-1"
        )

    assert raised.value is refusal
