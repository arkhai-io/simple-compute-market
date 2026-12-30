"""The one error a client raises, and what it does not repeat of an unverified answer."""

from __future__ import annotations

import json
import traceback
from collections.abc import Callable
from typing import Any

import httpx
import injected_time
import pytest
from market_identity.fixtures.messages import CREATED, build_signed_response, development_signer

from market_signed_http import RefusalError, Unverified
from tests.unit.support import Exchange, binding, signed_answer

SECRET = "development-secret-never-repeated"


def _refused(exchange: Exchange) -> RefusalError:
    with pytest.raises(RefusalError) as refused:
        exchange.send("GET", "/listings/l-3")
    return refused.value


def _shown(error: RefusalError) -> str:
    """Everything the error holds and shows."""

    return repr(vars(error)) + repr(error) + "".join(traceback.format_exception_only(type(error), error))


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"code": "request_in_progress", "detail": "still in progress"}, "request_in_progress"),
        ({"detail": {"code": "wrong_binding"}}, "wrong_binding"),
        ({"detail": {"error": "offer_unfulfillable", "reason": "none left"}}, "offer_unfulfillable"),
        ({"error": "listing_closed"}, "listing_closed"),
        # Prose is no code.
        ({"error": "negotiation conflict"}, None),
        ({"detail": "no such listing"}, None),
        (["not", "an", "object"], None),
    ],
)
def test_a_verified_refusal_carries_its_status_code_and_body(
    form: str, scheme: str, body: Any, code: str | None
) -> None:
    exchange = Exchange(form, scheme)
    exchange.answer = lambda request: signed_answer(request, body, status=409, signer=exchange.authority)

    error = _refused(exchange)

    assert (error.operation_id, error.status, error.code, error.body) == ("read_listing", 409, code, body)
    assert error.unverified is None
    # A refusal is evidence as an acceptance is.
    assert len(exchange.captured) == 2


def test_an_unsigned_operations_refusal_is_the_same_error(form: str) -> None:
    exchange = Exchange(form, answer=lambda request: httpx.Response(503, text="starting"))

    with pytest.raises(RefusalError) as refused:
        exchange.send("GET", "/health")

    assert (refused.value.status, refused.value.body, refused.value.code) == (503, "starting", None)


@pytest.mark.parametrize(
    "answer",
    [
        lambda request: httpx.Response(502, text=f"<html>{SECRET}</html>", headers={"X-Gateway": SECRET}),
        lambda request: httpx.Response(404, json={"detail": f"Not Found {SECRET}"}),
        # The headers of another protocol prove nothing under this one.
        lambda request: httpx.Response(200, json={"status": SECRET}, headers={"X-Signature": SECRET}),
    ],
    ids=["a gateway's page", "an unsigned refusal", "another protocol's signature"],
)
def test_an_unauthenticated_answer_is_refused_without_repeating_it(
    form: str, answer: Callable[[httpx.Request], httpx.Response]
) -> None:
    exchange = Exchange(form, answer=answer)

    error = _refused(exchange)

    assert error.status == answer(exchange.sent[0]).status_code
    assert error.unverified is Unverified.UNAUTHENTICATED
    assert f"HTTP {error.status}, which carried no response authentication" in str(error)
    assert (error.body, error.code) == (None, None)
    assert SECRET not in _shown(error)
    assert exchange.captured == []


def _mutated(request: httpx.Request, exchange: Exchange, status: int) -> httpx.Response:
    signed = signed_answer(request, {"status": "ready"}, status=status, signer=exchange.authority)
    return httpx.Response(status, headers=signed.headers, content=json.dumps({"status": SECRET}).encode())


def _of_another_status(request: httpx.Request, exchange: Exchange, status: int) -> httpx.Response:
    signed = signed_answer(request, {"code": SECRET}, status=status + 1, signer=exchange.authority)
    return httpx.Response(status, headers=signed.headers, content=signed.content)


def _forged(request: httpx.Request, exchange: Exchange, status: int) -> httpx.Response:
    return signed_answer(request, {"code": SECRET}, status=status, signer=development_signer(exchange.scheme, index=2))


def _to_another_request(request: httpx.Request, exchange: Exchange, status: int) -> httpx.Response:
    content = json.dumps({"code": SECRET}).encode()
    signed = build_signed_response(
        signer=exchange.authority, request=binding(request).model_copy(update={"request_id": "an-older-request"}),
        status=status, body=content, created=CREATED,
    )
    return httpx.Response(status, headers=signed.headers, content=content)


@pytest.mark.parametrize("status", [200, 409])
@pytest.mark.parametrize("answer", [_mutated, _of_another_status, _forged, _to_another_request])
def test_an_answer_whose_proof_fails_is_refused_without_repeating_it(
    form: str, scheme: str, status: int, answer: Callable[..., httpx.Response]
) -> None:
    exchange = Exchange(form, scheme)
    exchange.answer = lambda request: answer(request, exchange, status)

    error = _refused(exchange)

    assert (error.status, error.unverified) == (status, Unverified.PROOF_FAILED)
    assert "failed response authentication" in str(error)
    signature = answer(exchange.sent[0], exchange, status).headers["Signature"]
    assert SECRET not in _shown(error) and signature not in _shown(error)
    assert (error.body, error.code, exchange.captured) == (None, None, [])


def test_an_answer_signed_too_long_ago_is_refused(form: str, clock: injected_time.InjectedTime) -> None:
    exchange = Exchange(form)
    exchange.answer = lambda request: signed_answer(request, {}, signer=exchange.authority, created=CREATED)

    clock.set(CREATED + 300)
    exchange.send("GET", "/listings/l-3")
    clock.set(CREATED + 301)
    assert _refused(exchange).unverified is Unverified.PROOF_FAILED


@pytest.mark.parametrize("missing", ["Signature", "Signature-Input", "Content-Digest"])
def test_an_answer_partly_authenticated_names_the_header_it_lacks(form: str, missing: str) -> None:
    def partly(request: httpx.Request) -> httpx.Response:
        answer = signed_answer(request, {}, signer=exchange.authority)
        del answer.headers[missing]
        return answer

    exchange = Exchange(form, answer=partly)

    error = _refused(exchange)

    assert error.unverified is Unverified.PROOF_FAILED
    assert str(error).endswith(f"incomplete response authentication, missing {missing}")
    assert not [value for value in partly(exchange.sent[0]).headers.values() if len(value) > 3 and value in _shown(error)]


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"detail": "the pool is disabled"}, "the pool is disabled"),
        ({"error": "listing_closed"}, "refused with HTTP 409"),
        ("no such page", "no such page"),
        (None, "refused with HTTP 409"),
    ],
)
def test_a_refusals_reason_is_its_services_words_where_it_states_any(body: Any, reason: str) -> None:
    assert RefusalError("refused with HTTP 409", operation_id="read", status=409, body=body).reason == reason
