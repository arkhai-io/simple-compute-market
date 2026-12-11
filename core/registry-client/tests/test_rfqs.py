"""The registry client's RFQ methods: the route each signs, and the answer each reads.

Unit: each client, async and sync, over an in-process transport answering as a
registry does, every answer signed over the request identity it states.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import urllib.parse
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from market_identity import RequestBinding, TrustedIdentitySet
from market_identity.fixtures.messages import build_signed_response, development_authority, development_signer

from registry_client import (
    AdmissionRequiredError,
    CertificateSource,
    NoCertificate,
    RegistryClient,
    RegistryClientError,
    RfqDeclarationResponse,
    RfqDetail,
    RfqIntroduction,
    RfqIntroductionEnded,
    RfqOwnList,
    RfqResponseOwnList,
    RfqResponseView,
    RfqSearchResponse,
    SyncRegistryClient,
)

_AUTHORITY = development_authority()
_RESPOND_BY = "2026-12-19T13:05:00Z"

#: A detail as the registry serves one: the published request's fields beside
#: the registry's own.
_DETAIL = {
    "rfq_id": "r-1",
    "registry": "test-registry",
    "state": "open",
    "version": 2,
    "created_at": "2026-12-09T13:05:00Z",
    "respond_by": _RESPOND_BY,
    "latest_respond_by": "2027-03-09T13:05:00Z",
    "buyer_reference": "br_0123",
    "replacement": None,
    "note": "Two lines.\nThe second.",
    "responses": [],
    "node_count": 4,
    "regions": ["DE"],
}
#: A response as its parties see it, which carries no contact.
_RESPONSE = {
    "response_id": "resp-1",
    "rfq_id": "r-1",
    "respondent_reference": "rp_0456",
    "state": "pending",
    "node_count": 2,
    "created_at": "2026-12-09T13:06:00Z",
    "introduction_id": None,
}
_SELECTED = {**_RESPONSE, "state": "selected", "introduction_id": "i-1"}
_RETENTION = {"window_seconds": 2592000, "basis": "current_policy", "scope": "introduction_record"}
_DISCLOSED = {"retention": _RETENTION, "latest_respond_by": "2027-03-09T13:05:00Z"}
_CONTACT = {"email": "capacity@seller.example"}
_INTRODUCTION = {
    "introduction_id": "i-1",
    "rfq_id": "r-1",
    "respondent_reference": "rp_0456",
    "counterparty_contact": {"email": "buyer@buyer.example"},
    "revealed_at": "2026-12-09T13:07:00Z",
    "retention": _RETENTION,
}
_ENDED = {"code": "introduction_payloads_deleted", "introduction_id": "i-1", "payloads_deleted_at": "2026-12-09T13:08:00Z"}
_SUMMARY = {
    "rfq_id": "r-1",
    "state": "open",
    "created_at": "2026-12-09T13:05:00Z",
    "respond_by": _RESPOND_BY,
    "node_count": 4,
    "regions": ["DE"],
}
_OWN_ENTRY = {
    "rfq_id": "r-1",
    "state": "expired",
    "respond_by": _RESPOND_BY,
    "version": 1,
    "created_at": "2026-12-09T13:05:00Z",
    "request_id": "req-1",
}
_DECLARATION = {
    "version": 1,
    "etag": "rfq-etag",
    "derived_from": {"id": "compute.market", "version": 10, "etag": "listing-etag"},
    "rfq_shape": {"type": "object"},
    "filters": [{"name": "region", "path": "$.regions", "op": "in", "value_type": "region"}],
}


def _signed_registry(seen: list[httpx.Request], status: int, body: dict) -> httpx.MockTransport:
    """A registry answering every request with ``status`` and ``body``, signed
    over the request identity it states, as the registry signs every answer."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        binding = RequestBinding(
            method=request.method,
            operation=request.headers["Market-Operation"],
            resource=request.headers.get("Market-Resource"),
            request_id=request.headers["Market-Request-ID"],
        )
        signed = build_signed_response(
            signer=_AUTHORITY, request=binding, status=status, body=json.dumps(body).encode(), created=injected_time.now()
        )
        return httpx.Response(signed.status, headers=signed.headers, content=signed.body)

    return httpx.MockTransport(handler)


def _arguments(transport: httpx.MockTransport, certificates: CertificateSource | None = None) -> dict[str, Any]:
    return {
        "signer": development_signer(),
        "caller_role": "buyer",
        "expected_registries": TrustedIdentitySet(identities=(_AUTHORITY.identity,)),
        "registry_authority": "test-registry",
        "transport": transport,
        "certificates": certificates,
    }


def _call(kind: str, transport: httpx.MockTransport, call: Callable, certificates: CertificateSource | None = None):
    """Make ``call`` on a client of ``kind``, async or sync, and answer its result."""

    if kind == "sync":
        with SyncRegistryClient("https://registry.example", **_arguments(transport, certificates)) as client:
            return call(client)

    async def run():
        async with RegistryClient("https://registry.example", **_arguments(transport, certificates)) as client:
            return await call(client)

    return asyncio.run(run())


# Each RFQ method: the call, then the method, path, operation, resource, JSON
# body and query it sends, then the answer the registry gives and its model.
CALLS = {
    "declaration": (
        lambda client: client.get_rfq_filter_spec(),
        ("GET", "/rfqs/filter-spec", "rfq.filter.get", None, None, {}),
        (200, _DECLARATION, RfqDeclarationResponse),
    ),
    "create": (
        lambda client: client.create_rfq({"node_count": 4, "regions": ["DE"]}),
        ("POST", "/rfqs", "rfq.create", None, {"node_count": 4, "regions": ["DE"]}, {}),
        (201, _DETAIL, RfqDetail),
    ),
    "read": (
        lambda client: client.get_rfq("r-1"),
        ("GET", "/rfqs/r-1", "rfq.get", "r-1", None, {}),
        (200, _DETAIL, RfqDetail),
    ),
    "search": (
        lambda client: client.search_rfqs(limit=20, offset=40, etag='W/"rfq-etag"', region="DE", sla_min=90.0),
        (
            "GET",
            "/rfqs",
            "rfq.search",
            None,
            None,
            {"limit": ["20"], "offset": ["40"], "filter_spec_etag": ["rfq-etag"], "region": ["DE"], "sla_min": ["90.0"]},
        ),
        (200, {"items": [_SUMMARY], "count": 7}, RfqSearchResponse),
    ),
    "list_own": (
        lambda client: client.list_own_rfqs(limit=10, offset=30),
        ("GET", "/rfqs/own", "rfq.list_own", None, None, {"limit": ["10"], "offset": ["30"]}),
        (200, {"items": [_OWN_ENTRY], "count": 31}, RfqOwnList),
    ),
    "move": (
        lambda client: client.move_rfq_deadline("r-1", version=2, respond_by=_RESPOND_BY),
        ("POST", "/rfqs/r-1/deadline", "rfq.deadline.move", "r-1", {"version": 2, "respond_by": _RESPOND_BY}, {}),
        (200, _DETAIL, RfqDetail),
    ),
    "close": (
        lambda client: client.close_rfq("r-1"),
        ("POST", "/rfqs/r-1/close", "rfq.close", "r-1", {}, {}),
        (200, {**_DETAIL, "state": "closed"}, RfqDetail),
    ),
    "close-naming-a-replacement": (
        lambda client: client.close_rfq("r-1", replacement="r-2"),
        ("POST", "/rfqs/r-1/close", "rfq.close", "r-1", {"replacement": "r-2"}, {}),
        (200, {**_DETAIL, "state": "closed", "replacement": "r-2"}, RfqDetail),
    ),
    "respond": (
        lambda client: client.respond_to_rfq(
            "r-1", counterparty="br_0123", disclosed=_DISCLOSED, contact=_CONTACT, node_count=2
        ),
        (
            "POST",
            "/rfqs/r-1/responses",
            "rfq.respond",
            "r-1",
            {"counterparty": "br_0123", "consent": True, "disclosed": _DISCLOSED, "contact": _CONTACT, "node_count": 2},
            {},
        ),
        (201, _RESPONSE, RfqResponseView),
    ),
    "respond-stating-no-count": (
        lambda client: client.respond_to_rfq("r-1", counterparty="br_0123", disclosed=_DISCLOSED, contact=_CONTACT),
        (
            "POST",
            "/rfqs/r-1/responses",
            "rfq.respond",
            "r-1",
            {"counterparty": "br_0123", "consent": True, "disclosed": _DISCLOSED, "contact": _CONTACT},
            {},
        ),
        (201, {**_RESPONSE, "node_count": None}, RfqResponseView),
    ),
    "withdraw": (
        lambda client: client.withdraw_rfq_response("r-1", "rp_0456"),
        ("POST", "/rfqs/r-1/responses/rp_0456/withdraw", "rfq.response.withdraw", "r-1:rp_0456", {}, {}),
        (200, {**_RESPONSE, "state": "withdrawn"}, RfqResponseView),
    ),
    "dismiss": (
        lambda client: client.dismiss_rfq_response("r-1", "rp_0456"),
        ("POST", "/rfqs/r-1/responses/rp_0456/dismiss", "rfq.response.dismiss", "r-1:rp_0456", {}, {}),
        (200, {**_RESPONSE, "state": "dismissed"}, RfqResponseView),
    ),
    "select": (
        lambda client: client.select_rfq_response(
            "r-1", counterparty="rp_0456", disclosed={"retention": _RETENTION}, contact=_CONTACT
        ),
        (
            "POST",
            "/rfqs/r-1/select",
            "rfq.select",
            "r-1",
            {"counterparty": "rp_0456", "consent": True, "disclosed": {"retention": _RETENTION}, "contact": _CONTACT},
            {},
        ),
        (200, _SELECTED, RfqResponseView),
    ),
    "list_own_responses": (
        lambda client: client.list_own_rfq_responses(limit=5, offset=10),
        ("GET", "/rfqs/responses/own", "rfq.responses.list_own", None, None, {"limit": ["5"], "offset": ["10"]}),
        (200, {"items": [{**_RESPONSE, "request_id": "req-2"}], "count": 11}, RfqResponseOwnList),
    ),
    "introduction": (
        lambda client: client.get_rfq_introduction("i-1"),
        ("GET", "/rfqs/introductions/i-1", "rfq.introduction.get", "i-1", None, {}),
        (200, _INTRODUCTION, RfqIntroduction),
    ),
    "end": (
        lambda client: client.end_rfq_introduction("i-1"),
        ("POST", "/rfqs/introductions/i-1/end", "rfq.introduction.end", "i-1", {}, {}),
        (200, _ENDED, RfqIntroductionEnded),
    ),
}


@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize("name", list(CALLS))
def test_each_rfq_method_signs_its_route_and_reads_its_answer(kind: str, name: str) -> None:
    call, (method, path, operation, resource, body, query), (status, answer, model) = CALLS[name]
    seen: list[httpx.Request] = []

    result = _call(kind, _signed_registry(seen, status, answer), call)

    (request,) = seen
    assert (request.method, request.url.path) == (method, path)
    assert request.headers["Market-Operation"] == operation
    assert request.headers.get("Market-Resource") == resource
    assert (json.loads(request.content) if request.content else None) == body
    assert urllib.parse.parse_qs(request.url.query.decode()) == query
    assert result == model.from_dict(answer)


@pytest.mark.parametrize("client_type", [RegistryClient, SyncRegistryClient])
def test_a_search_names_the_declaration_etag_it_compiled_under(client_type: type) -> None:
    # The ETag has no default: a typed client never searches without having read
    # the declaration, so a filter compiled under an older one is refused 412.
    etag = inspect.signature(client_type.search_rfqs).parameters["etag"]

    assert etag.kind is inspect.Parameter.KEYWORD_ONLY
    assert etag.default is inspect.Parameter.empty


def test_a_detail_carries_the_published_request_apart_from_the_registry_s_fields() -> None:
    detail = RfqDetail.from_dict({**_DETAIL, "state": "closed", "replacement": "r-2"})

    assert (detail.rfq_id, detail.state, detail.version, detail.replacement) == ("r-1", "closed", 2, "r-2")
    assert detail.note == "Two lines.\nThe second."
    assert detail.respond_by == _RESPOND_BY
    assert detail.request == {"respond_by": _RESPOND_BY, "node_count": 4, "regions": ["DE"]}


def test_a_detail_with_no_note_reads_none() -> None:
    assert RfqDetail.from_dict({**_DETAIL, "note": None}).note is None


def test_a_search_page_carries_summaries_with_no_note_and_the_whole_count() -> None:
    page = RfqSearchResponse.from_dict({"items": [_SUMMARY], "count": 7})

    (summary,) = page.items
    assert page.count == 7
    assert not hasattr(summary, "note")
    assert summary.request == {"respond_by": _RESPOND_BY, "node_count": 4, "regions": ["DE"]}


def test_the_owner_s_list_carries_each_create_s_request_id() -> None:
    (entry,) = RfqOwnList.from_dict({"items": [_OWN_ENTRY], "count": 31}).items

    assert (entry.rfq_id, entry.state, entry.version, entry.request_id) == ("r-1", "expired", 1, "req-1")


def test_the_declaration_names_the_listing_schema_it_is_derived_from() -> None:
    declaration = RfqDeclarationResponse.from_dict(_DECLARATION)

    assert (declaration.derived_from.id, declaration.derived_from.version) == ("compute.market", 10)
    assert declaration.etag == "rfq-etag"


@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize("name", list(CALLS))
def test_each_rfq_request_carries_the_certificate_its_source_holds(kind: str, name: str) -> None:
    call, _, (status, answer, _) = CALLS[name]
    source = MagicMock(spec=CertificateSource)
    source.certificate.return_value = "account-certificate"
    seen: list[httpx.Request] = []

    _call(kind, _signed_registry(seen, status, answer), call, source)

    (request,) = seen
    assert request.headers["Market-Account"] == "account-certificate"


def test_a_create_refused_for_want_of_a_grant_names_both_grants_and_the_source_s_reason() -> None:
    reason = NoCertificate("no account profile; run market login")
    source = MagicMock(spec=CertificateSource)
    source.certificate.return_value = reason
    refusal = {"code": "admission_required", "detail": "No grant", "accepts": ["write_key", "account"]}

    with pytest.raises(AdmissionRequiredError) as refused:
        _call("async", _signed_registry([], 403, refusal), CALLS["create"][0], source)

    assert refused.value.accepts == ("write_key", "account")
    assert (refused.value.certificate_sent, refused.value.no_certificate) == (False, reason)


def test_an_rfq_refusal_keeps_its_code_in_the_error_s_body() -> None:
    refusal = {"code": "rfq_version_stale", "detail": "The RFQ has moved on", "version": 3}

    with pytest.raises(RegistryClientError) as refused:
        _call("sync", _signed_registry([], 409, refusal), CALLS["move"][0])

    assert refused.value.status_code == 409
    assert json.loads(refused.value.body) == refusal


def test_a_detail_carries_the_responses_its_reader_may_see_apart_from_the_published_request() -> None:
    detail = RfqDetail.from_dict({**_DETAIL, "responses": [_RESPONSE, _SELECTED]})

    assert [response.state for response in detail.responses] == ["pending", "selected"]
    assert detail.responses[1].introduction_id == "i-1"
    assert "responses" not in detail.request


def test_a_response_carries_no_contact() -> None:
    response = RfqResponseView.from_dict(_RESPONSE)

    assert (response.respondent_reference, response.node_count, response.introduction_id) == ("rp_0456", 2, None)
    assert not hasattr(response, "contact")


def test_the_respondent_s_list_carries_each_response_s_request_id() -> None:
    (entry,) = RfqResponseOwnList.from_dict({"items": [{**_RESPONSE, "request_id": "req-2"}], "count": 11}).items

    assert (entry.request_id, entry.response.response_id, entry.response.state) == ("req-2", "resp-1", "pending")


def test_an_introduction_carries_the_other_party_s_contact_and_the_disclosure() -> None:
    introduction = RfqIntroduction.from_dict(_INTRODUCTION)

    assert introduction.counterparty_contact == {"email": "buyer@buyer.example"}
    assert introduction.retention == _RETENTION


def test_an_ended_introduction_names_when_its_contacts_were_deleted() -> None:
    ended = RfqIntroductionEnded.from_dict(_ENDED)

    assert (ended.code, ended.payloads_deleted_at) == ("introduction_payloads_deleted", "2026-12-09T13:08:00Z")


def test_a_read_of_an_ended_introduction_raises_with_the_deleted_outcome() -> None:
    gone = {"code": "introduction_payloads_deleted", "detail": "Deleted", **_ENDED}

    with pytest.raises(RegistryClientError) as refused:
        _call("async", _signed_registry([], 410, gone), CALLS["introduction"][0])

    assert refused.value.status_code == 410
    assert json.loads(refused.value.body)["payloads_deleted_at"] == _ENDED["payloads_deleted_at"]
