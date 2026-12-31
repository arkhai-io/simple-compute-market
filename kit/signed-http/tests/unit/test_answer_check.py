"""What the answer check refuses of an answer, naming the operation and the field."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from market_signed_http import SigningTransport
from market_signed_http.fixtures.answer_check import AnswerCheck, AnswerDisagrees, rejection_test
from tests.unit.support import BASE_URL, Exchange, operation, signed_answer, trust

DOCUMENT: dict[str, Any] = {
    "paths": {
        "/listings": {
            "get": {
                **operation("list_listings", signed_operation="listing.list", resource=None),
                "responses": {
                    "200": {
                        "description": "A page.",
                        "headers": {
                            "ETag": {"$ref": "#/components/headers/Tag"},
                            "X-Hint": {"schema": {"type": "string"}},
                        },
                        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Page"}}},
                    },
                    "404": {"$ref": "#/components/responses/Refused"},
                },
            },
            "delete": {
                **operation("drop_listings", signed_operation="listing.drop", resource=None),
                "responses": {"204": {"description": "Dropped."}, "4XX": {"$ref": "#/components/responses/Refused"}},
            },
        },
    },
    "components": {
        "headers": {"Tag": {"required": True, "schema": {"type": "string"}}},
        "responses": {
            "Refused": {
                "description": "Refused.",
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Refusal"}}},
            }
        },
        "schemas": {
            "Refusal": {"type": "object", "required": ["code"], "properties": {"code": {"type": "string"}}},
            "Listing": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}},
            "Page": {
                "type": "object",
                "required": ["items", "total_after_filter"],
                "properties": {
                    "read_at": {"type": "string", "format": "date-time"},
                    "items": {"type": "array", "items": {"$ref": "#/components/schemas/Listing"}},
                    "total_after_filter": {"type": "integer"},
                },
            },
        },
    },
}
PAGE = {"items": [{"id": str(number)} for number in range(10)], "total_after_filter": 17}
TAGGED = {"ETag": '"1"'}


def _call(
    form: str, answer: httpx.Response, method: str = "GET", path: str = "/listings", **request: Any
) -> httpx.Response:
    """Send a raw request through the check to a service that answers ``answer``."""

    def answered(sent: httpx.Request) -> httpx.Response:
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)

    transport = AnswerCheck(httpx.MockTransport(answered), DOCUMENT, BASE_URL)

    async def asynchronous() -> httpx.Response:
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            return await client.request(method, path, **request)

    if form == "asynchronous":
        return asyncio.run(asynchronous())
    with httpx.Client(transport=transport, base_url=BASE_URL) as client:
        return client.request(method, path, **request)


@pytest.mark.parametrize(
    ("method", "answer"),
    [
        ("GET", httpx.Response(200, headers=TAGGED, json=PAGE)),
        ("GET", httpx.Response(200, headers=TAGGED, json={**PAGE, "read_at": "no time"})),
        ("GET", httpx.Response(404, json={"code": "none"})),
        ("DELETE", httpx.Response(204)),
        ("DELETE", httpx.Response(409, json={"code": "held"})),
    ],
)
def test_an_answer_its_operation_declares_is_passed_on(form: str, method: str, answer: httpx.Response) -> None:
    passed = _call(form, answer, method)

    assert (passed.status_code, passed.headers, passed.content) == (answer.status_code, answer.headers, answer.content)


@pytest.mark.parametrize(
    ("method", "answer", "problem"),
    [
        ("GET", httpx.Response(409, json={"code": "held"}),
         "operation list_listings: 409 is not among the statuses it declares, 200, 404"),
        ("GET", httpx.Response(200, headers=TAGGED, json={"items": PAGE["items"]}),
         "operation list_listings: 200 has a body its schema refuses: 'total_after_filter' is a required property"),
        ("GET", httpx.Response(200, headers=TAGGED, json={**PAGE, "items": [{"id": "0"}, {"id": 5}]}),
         "operation list_listings: 200 has a body its schema refuses: items.1.id: 5 is not of type 'string'"),
        ("GET", httpx.Response(200, json=PAGE), "operation list_listings: 200 lacks the header ETag"),
        ("GET", httpx.Response(404, json={"detail": "none"}),
         "operation list_listings: 404 has a body its schema refuses: 'code' is a required property"),
        ("GET", httpx.Response(404, text="none"),
         "operation list_listings: 404 has the content type 'text/plain', not application/json"),
        ("GET", httpx.Response(404), "operation list_listings: 404 has the content type 'of nothing'"),
        ("GET", httpx.Response(404, content=b"{", headers={"Content-Type": "application/json; charset=utf-8"}),
         "operation list_listings: 404 has a body that is not JSON"),
        ("DELETE", httpx.Response(204, content=b"done"),
         "operation drop_listings: 204 has a body, and declares none"),
        ("PUT", httpx.Response(405, json={}), "declares no operation for PUT /storefront/listings"),
    ],
)
def test_an_answer_that_disagrees_is_named(form: str, method: str, answer: httpx.Response, problem: str) -> None:
    with pytest.raises(AnswerDisagrees) as disagrees:
        _call(form, answer, method)
    assert problem in str(disagrees.value)


def test_a_rejection_test_is_held_to_its_status_and_code_alone(form: str) -> None:
    undeclared = httpx.Response(422, json={"code": "malformed", "anything": [1]})

    assert _call(form, undeclared, "PUT", extensions=rejection_test(422, "malformed")).status_code == 422
    for other in (rejection_test(400, "malformed"), rejection_test(422, "another"), rejection_test(422)):
        with pytest.raises(AnswerDisagrees, match="was answered 422 with the code malformed, not"):
            _call(form, undeclared, "PUT", extensions=other)
    with pytest.raises(AnswerDisagrees, match="was answered 200 with no code, not 422"):
        _call(form, httpx.Response(200, json=PAGE), extensions=rejection_test(422, "malformed"))


def test_the_check_beneath_the_signing_transport_sees_the_answer_it_signs_for() -> None:
    exchange = Exchange("synchronous")

    def answer(request: httpx.Request) -> httpx.Response:
        return signed_answer(request, {"items": []}, signer=exchange.authority)

    transport = SigningTransport(
        AnswerCheck(httpx.MockTransport(answer), DOCUMENT, BASE_URL),
        document=DOCUMENT, base_url=BASE_URL, signer=exchange.caller, role="buyer", trusted=trust(exchange.authority),
    )
    with httpx.Client(transport=transport) as client, pytest.raises(AnswerDisagrees, match="lacks the header ETag"):
        client.get(BASE_URL + "/listings")
