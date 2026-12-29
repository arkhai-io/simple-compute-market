"""What the transport signs, sends and accepts, in both forms of a client."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import injected_time
import pytest
from market_identity import (
    Ed25519Signer,
    Eip191Signer,
    RequestRecord,
    ResourceRefused,
    ResponseRecord,
    TrustedIdentitySet,
    is_public_request,
    verify_market_request,
)
from market_identity.fixtures.messages import (
    CREATED,
    READ_QUERY,
    REQUEST_BODY,
    development_signer,
)
from market_identity.fixtures.resources import load_signed_resource_examples

from market_signed_http import (
    PathValueRefused,
    RefusalError,
    SigningTransport,
    UnknownOperation,
    Unverified,
    request_identity,
    require_path_segments,
)
from tests.unit.support import BASE_URL, DOCUMENT, Exchange, operation, signed_answer, trust

VECTORS = json.loads(
    (Path(__file__).parents[4] / "kit/identity/tests/unit/vectors/market_v3.json").read_text("utf-8")
)
#: The deterministic development keys the vectors are signed with, never for a public
#: network: a signer under each scheme, and the authority the requests are addressed to.
VECTOR_SIGNERS = {
    "ed25519": Ed25519Signer(bytes(range(32))),
    "eip191": Eip191Signer(bytes.fromhex("5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a")),
}
VECTOR_AUTHORITY = Ed25519Signer(bytes(range(32, 64)))
VECTOR_REQUESTS = {
    "request_headers": ("storefront", "POST", "/pools/pool-gpu-a100/reservations", REQUEST_BODY),
    "targetless_request_headers": ("storefront", "POST", "/listings", REQUEST_BODY),
    "query_request_headers": ("buyer", "GET", "/listings" + READ_QUERY, b""),
}


@pytest.mark.parametrize("name", VECTOR_REQUESTS)
def test_a_request_is_signed_as_its_published_vector(form: str, scheme: str, name: str) -> None:
    role, method, path, body = VECTOR_REQUESTS[name]
    vector = VECTORS[scheme][name]
    exchange = Exchange(
        form, scheme,
        answer=lambda request: signed_answer(request, {}, signer=VECTOR_AUTHORITY),
        options={"signer": VECTOR_SIGNERS[scheme], "role": role, "trusted": trust(VECTOR_AUTHORITY)},
    )

    exchange.send(method, path, content=body, headers={"Market-Request-ID": vector["Market-Request-ID"]})

    (request,) = exchange.sent
    assert {name: request.headers[name] for name in vector} == vector
    assert request.read() == body


@pytest.mark.parametrize(
    ("name", "path"),
    [("response_headers", "/pools/pool-gpu-a100/reservations"), ("targetless_response_headers", "/listings")],
)
def test_a_published_vectors_answer_is_accepted(form: str, scheme: str, name: str, path: str) -> None:
    vector = VECTORS[scheme]
    content = b'{"reservation_id":"r-1"}'
    exchange = Exchange(
        form, scheme,
        answer=lambda request: httpx.Response(201, headers=vector[name], content=content),
        options={"trusted": trust(VECTOR_SIGNERS[scheme])},
    )

    request_id = vector["request_headers"]["Market-Request-ID"]
    response = exchange.send("POST", path, content=REQUEST_BODY, headers={"Market-Request-ID": request_id})

    assert (response.status_code, response.content) == (201, content)


def _document_of(template: dict[str, Any], path_names: list[str]) -> dict[str, Any]:
    path = "/" + "/".join(["bound", *(f"{{{name}}}" for name in path_names)])
    return {"paths": {path: {"post": operation("bind", signed_operation="bind", resource=template)}}}


@pytest.mark.parametrize("example", load_signed_resource_examples(), ids=lambda example: example["name"])
def test_a_shared_example_is_signed_or_refused_before_anything_is_sent(form: str, example: dict[str, Any]) -> None:
    given = example["request"]
    path = "/" + "/".join(["bound", *(quote(value, safe="") for value in given["path"].values())])
    exchange = Exchange(form, document=_document_of(example["template"], list(given["path"])))

    def send() -> None:
        exchange.send("POST", path + given["query"], content=given["body"].encode())

    if "refused" in example:
        with pytest.raises(ResourceRefused) as refused:
            send()
        assert list(refused.value.fields) == example["refused"]
        assert exchange.sent == []
    else:
        send()
        assert exchange.sent[0].headers["Market-Resource"] == example["resource"]


def test_what_is_sent_is_what_was_signed(form: str, scheme: str) -> None:
    exchange = Exchange(form, scheme)

    response = exchange.send(
        "POST", "/negotiations?a=1&b=%20x", json={"listing_id": "l-3", "note": "é"},
        headers={"X-Read-Key": "development-key", "Market-Operation": "another", "Market-Role": "admin"},
    )

    (request,) = exchange.sent
    verified = verify_market_request(
        method="POST", headers=request.headers, body=request.read(), query="?a=1&b=%20x"
    ).request
    assert verified is not None and response.json() == {"status": "ready"}
    assert (verified.principal, verified.role) == (exchange.caller.identity, "buyer")
    assert (verified.operation, verified.resource) == ("negotiate_new", "l-3")
    assert (verified.origin, verified.created) == (CREATED, CREATED)
    # Addressed to the principals its answer must come from.
    assert verified.addressed_to(exchange.authority.identity)
    assert request.headers["X-Read-Key"] == "development-key"
    assert request.headers["Content-Type"] == "application/json"


async def _streamed(parts: list[bytes]) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


def test_a_streamed_body_is_signed_and_sent_whole(form: str) -> None:
    exchange = Exchange(form)
    parts = [b'{"listing_id":', b'"l-3"}']

    exchange.send("POST", "/negotiations", content=_streamed(parts) if form == "asynchronous" else iter(parts))

    (request,) = exchange.sent
    assert "Transfer-Encoding" not in request.headers
    assert request.headers["Content-Length"] == str(len(request.read()))
    assert request.headers["Market-Resource"] == "l-3"


def test_an_unsigned_operation_is_sent_and_answered_unsigned(form: str) -> None:
    exchange = Exchange(form, answer=lambda request: httpx.Response(200, json={"status": "ok"}))

    response = exchange.send("GET", "/health", headers={"Market-Request-ID": "request-1"})

    (request,) = exchange.sent
    assert response.json() == {"status": "ok"}
    assert not [name for name in request.headers if name.startswith("market-") or name.startswith("signature")]
    assert exchange.captured == []


def test_a_public_operations_request_is_unsigned_and_its_answer_verified(form: str) -> None:
    exchange = Exchange(form)

    response = exchange.send("GET", "/listings/search")

    (request,) = exchange.sent
    assert response.json() == {"status": "ready"}
    assert is_public_request(request.headers)
    assert request.headers["Market-Operation"] == "search.describe"
    assert [type(each.envelope) for each in exchange.captured] == [ResponseRecord]

    exchange.answer = lambda request: httpx.Response(200, json={"status": "ready"})
    with pytest.raises(RefusalError) as refused:
        exchange.send("GET", "/listings/search")
    assert refused.value.unverified is Unverified.UNAUTHENTICATED


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/nothing"), ("DELETE", "/listings/l-3"), ("GET", "/listings/l-3/"), ("GET", "/listings/l-3/more")],
)
def test_a_request_no_operation_declares_is_not_sent(form: str, method: str, path: str) -> None:
    exchange = Exchange(form)

    with pytest.raises(UnknownOperation):
        exchange.send(method, path)
    assert exchange.sent == []


def test_a_request_outside_the_services_address_is_not_sent(form: str) -> None:
    exchange = Exchange(form, options={"base_url": BASE_URL + "/other"})

    with pytest.raises(UnknownOperation):
        exchange.send("GET", "/listings")
    assert exchange.sent == []


def test_a_value_holding_a_slash_stays_one_value(form: str) -> None:
    exchange = Exchange(form)

    exchange.send("GET", "/listings/a%2Fb")

    assert exchange.sent[0].headers["Market-Operation"] == "listing.read"
    assert exchange.sent[0].headers["Market-Resource"] == "a/b"


def test_a_caller_repeats_a_request_under_its_id_and_origin(form: str, clock: injected_time.InjectedTime) -> None:
    exchange = Exchange(form)
    body = {"listing_id": "l-3"}
    first = {"Market-Request-ID": "request-1", "Market-Request-Origin": str(CREATED)}

    exchange.send("POST", "/negotiations", json=body, headers={"Market-Request-ID": "request-1"})
    clock.set(CREATED + 60)
    exchange.answer = lambda request: signed_answer(request, {}, signer=exchange.authority, created=CREATED + 60)
    exchange.send("POST", "/negotiations", json=body, headers=first)
    exchange.send("POST", "/negotiations", json=body)

    def verified(request: httpx.Request) -> Any:
        return verify_market_request(method="POST", headers=request.headers, body=request.read()).request

    original, repeated, fresh = (verified(request) for request in exchange.sent)
    assert repeated.request_hash == original.request_hash
    assert (repeated.request_id, repeated.created) == ("request-1", CREATED + 60)
    assert fresh.request_id != "request-1" and fresh.origin == CREATED + 60


def test_the_trusted_principals_are_asked_for_at_each_request(form: str, scheme: str) -> None:
    retired, current = development_signer(scheme, index=2), development_signer(scheme, index=3)
    trusted = [trust(retired)]
    exchange = Exchange(form, scheme, options={"trusted": lambda: trusted[-1]})
    exchange.answer = lambda request: signed_answer(request, {}, signer=retired)
    exchange.send("GET", "/listings/l-3")
    trusted.append(trust(current))

    with pytest.raises(RefusalError, match="wrong_principal"):
        exchange.send("GET", "/listings/l-3")
    exchange.answer = lambda request: signed_answer(request, {}, signer=current)
    exchange.send("GET", "/listings/l-3")

    addressed = [
        verify_market_request(method="GET", headers=request.headers, body=b"").request for request in exchange.sent
    ]
    assert [request and request.audience for request in addressed] == [
        (retired.identity,), (current.identity,), (current.identity,)]


def test_an_answer_from_any_trusted_principal_is_accepted(form: str) -> None:
    replacement, old = development_signer(index=2), development_signer(index=3)
    exchange = Exchange(form, options={"trusted": trust(replacement, old)})
    exchange.answer = lambda request: signed_answer(request, {"status": "ready"}, signer=old)

    assert exchange.send("GET", "/listings/l-3").json() == {"status": "ready"}


def test_nothing_is_sent_without_principals_to_trust(form: str) -> None:
    with pytest.raises(TypeError, match="trusted"):
        SigningTransport(
            httpx.MockTransport(lambda request: httpx.Response(200)), document=DOCUMENT, base_url=BASE_URL,
            signer=development_signer(), role="buyer", trusted=None,  # type: ignore[arg-type]
        )

    exchange = Exchange(form, options={"trusted": lambda: None})
    with pytest.raises(TypeError, match="TrustedIdentitySet"):
        exchange.send("GET", "/listings/l-3")
    assert exchange.sent == []


def test_an_account_certificate_is_asked_for_and_covered_at_each_signed_request(form: str) -> None:
    certificates = iter(["certificate-1", None])
    exchange = Exchange(form, options={"account": lambda: next(certificates)})

    exchange.send("GET", "/listings/search")
    exchange.send("GET", "/listings/l-3")
    exchange.send("GET", "/listings/l-3")

    carried = [
        verify_market_request(method="GET", headers=request.headers, body=b"").request
        for request in exchange.sent[1:]
    ]
    assert "Market-Account" not in exchange.sent[0].headers
    assert [request and request.account for request in carried] == ["certificate-1", None]


def test_the_verified_answer_and_its_signed_request_are_handed_over(form: str, scheme: str) -> None:
    exchange = Exchange(form, scheme)

    response = exchange.send("GET", "/listings/l-3")

    answer, request = exchange.captured
    assert isinstance(answer.envelope, ResponseRecord) and isinstance(request.envelope, RequestRecord)
    assert (answer.body, request.body) == (response.content, b"")
    assert answer.envelope.resource == request.envelope.resource == "l-3"
    assert answer.expected_principals == trust(exchange.authority)
    assert request.expected_principals == trust(exchange.caller)


def test_a_capture_that_fails_keeps_the_answer_from_the_caller(form: str) -> None:
    def unwritable(envelope: object) -> None:
        raise OSError("the evidence could not be written")

    exchange = Exchange(form, options={"capture": unwritable})

    with pytest.raises(OSError, match="evidence"):
        exchange.send("GET", "/listings/l-3")


def test_a_transport_with_no_signer_makes_public_requests_alone(form: str) -> None:
    exchange = Exchange(form, options={"signer": None, "role": None})

    assert exchange.send("GET", "/listings/search").status_code == 200
    with pytest.raises(TypeError, match="list_listings is signed, and this client has no signer"):
        exchange.send("GET", "/listings")
    assert len(exchange.sent) == 1


def test_a_signer_is_given_with_its_role() -> None:
    with pytest.raises(TypeError, match="a signer signs in a role"):
        Exchange("synchronous", options={"role": None}).send("GET", "/listings")


def test_whom_a_public_answer_is_accepted_from_is_asked_once_it_has_arrived(form: str) -> None:
    exchange = Exchange(form)
    asked_after: list[int] = []

    def trusted() -> TrustedIdentitySet:
        asked_after.append(len(exchange.sent))
        return trust(exchange.authority)

    exchange.options = {"trusted": trusted}
    exchange.send("GET", "/listings/search")

    assert asked_after == [1]


def test_only_what_a_caller_gives_of_a_requests_identity_is_named() -> None:
    assert request_identity() == {}
    assert request_identity(request_id="r-1") == {"Market-Request-ID": "r-1"}
    assert request_identity(request_id="r-1", origin=7) == {"Market-Request-ID": "r-1", "Market-Request-Origin": "7"}


@pytest.mark.parametrize("value", ["", ".", "..", "a/b", "/"])
def test_a_value_that_is_not_one_path_segment_is_refused(value: str) -> None:
    require_path_segments({"listing_id": "a..b c%2F?#", "publisher_id": 7})
    with pytest.raises(PathValueRefused, match="listing_id must be one path segment"):
        require_path_segments({"listing_id": value})
