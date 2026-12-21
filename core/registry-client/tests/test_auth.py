"""Registry-client version 3 signing and response verification."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from market_identity import (
    RequestBinding,
    TrustedIdentitySet,
    VerificationCode,
    verify_market_request,
)
from market_identity.fixtures.accounts import build_account_certificate
from market_identity.fixtures.messages import (
    build_signed_response,
    development_authority,
    development_signer,
    validate_request_record,
)

from registry_client import (
    AdmissionRequiredError,
    CertificateSource,
    ListingRequest,
    NoCertificate,
    RegistryClient,
    RegistryClientError,
    SyncRegistryClient,
)
from registry_client.auth import request_route, sign_registry_request, verify_registry_response

_REGISTRY = development_authority("ed25519")
_REGISTRIES = TrustedIdentitySet(identities=(_REGISTRY.identity,))
_BODY = b'{"listing_id":"listing","listing_resource":{"region":"us"}}'


@pytest.mark.parametrize("scheme", ["ed25519", "eip191"])
def test_a_publication_is_signed_with_no_resource_and_addressed_to_the_registries(scheme: str) -> None:
    signer = development_signer(scheme)

    signed = sign_registry_request(
        signer=signer, role="seller", method="POST", path="/listings", body=_BODY, audience=_REGISTRIES,
        request_id="request-one", origin=123,
    )
    verification = verify_market_request(method="POST", headers=signed.headers, body=_BODY, query="")

    assert verification.code == VerificationCode.VERIFIED
    assert verification.request is not None
    assert verification.request.addressed_to(_REGISTRY.identity)
    assert (verification.request.operation, verification.request.resource) == ("listing.publish", None)
    assert (verification.request.request_id, verification.request.origin) == ("request-one", 123)
    assert "Market-Resource" not in signed.headers
    assert signed.record is not None
    validate_request_record(signed.record.model_dump(mode="json"), resource=False)


def test_the_signature_is_bound_to_the_exact_body() -> None:
    signed = sign_registry_request(
        signer=development_signer(), role="seller", method="POST", path="/listings", body=_BODY, audience=_REGISTRIES
    )

    verification = verify_market_request(
        method="POST", headers=signed.headers, body=_BODY.replace(b"us", b"eu"), query=""
    )

    assert verification.code == VerificationCode.BODY_HASH_MISMATCH


def test_a_read_sends_the_query_its_signature_covers() -> None:
    signed = sign_registry_request(
        signer=development_signer(), role="buyer", method="GET", path="/listings", body=b"", audience=_REGISTRIES,
        query=[("limit", "50"), ("filter_spec_etag", "abc"), ("region", "us east")],
    )

    assert signed.target == "/listings?limit=50&filter_spec_etag=abc&region=us%20east"
    query = signed.target[len("/listings"):]
    assert verify_market_request(method="GET", headers=signed.headers, body=b"", query=query).verified
    altered = query.replace("limit=50", "limit=51")
    assert verify_market_request(method="GET", headers=signed.headers, body=b"", query=altered).code == (
        VerificationCode.INVALID_PROOF
    )


@pytest.mark.parametrize(
    ("method", "path", "route"),
    [
        ("GET", "/listings", ("listing.list", None)),
        ("PUT", "/listings/l-1", ("listing.update", "l-1")),
        ("DELETE", "/listings/l-1", ("listing.delete", "l-1")),
        ("GET", "/filter-spec", ("filter.get", None)),
        ("GET", "/rfqs/filter-spec", ("rfq.filter.get", None)),
        ("POST", "/rfqs", ("rfq.create", None)),
        ("GET", "/rfqs", ("rfq.search", None)),
        ("GET", "/rfqs/own", ("rfq.list_own", None)),
        ("GET", "/rfqs/r-1", ("rfq.get", "r-1")),
        ("POST", "/rfqs/r-1/deadline", ("rfq.deadline.move", "r-1")),
        ("POST", "/rfqs/r-1/close", ("rfq.close", "r-1")),
        ("GET", "/rfqs/responses/own", ("rfq.responses.list_own", None)),
        ("POST", "/rfqs/r-1/responses", ("rfq.respond", "r-1")),
        ("POST", "/rfqs/r-1/responses/rp_1/withdraw", ("rfq.response.withdraw", "r-1:rp_1")),
        ("POST", "/rfqs/r-1/responses/rp_1/dismiss", ("rfq.response.dismiss", "r-1:rp_1")),
        ("POST", "/rfqs/r-1/select", ("rfq.select", "r-1")),
        ("GET", "/rfqs/introductions/i-1", ("rfq.introduction.get", "i-1")),
        ("POST", "/rfqs/introductions/i-1/end", ("rfq.introduction.end", "i-1")),
        ("GET", "/api/v1/system/health", ("health.read", None)),
        ("GET", "/api/v1/system/stats", ("system.stats.read", None)),
        ("POST", "/api/v1/listings/validate-publish", ("listing.validate", None)),
        ("POST", "/api/v1/write-access/check", ("write_access.check", None)),
        ("GET", "/publishers", ("publisher.list", None)),
        ("GET", "/publishers/7", ("publisher.get", "7")),
        ("POST", "/publishers/7/identity-rotations", ("publisher.identity.rotate", "7")),
        ("GET", "/publishers/7/identity-rotations/n", ("publisher.identity.rotation.read", "7:n")),
        ("POST", "/publishers/7/identity-rotations/n/retire", ("publisher.identity.retire", "7:n")),
    ],
)
def test_each_route_binds_its_operation_and_its_target_where_it_has_one(
    method: str, path: str, route: tuple[str, str | None]
) -> None:
    assert request_route(method, path) == route


def test_an_answer_signed_by_another_principal_is_refused() -> None:
    signed = sign_registry_request(
        signer=development_signer(), role="buyer", method="GET", path="/filter-spec", body=b"", audience=_REGISTRIES
    )
    answer = build_signed_response(signer=development_signer(index=7), request=signed.binding, body=b"{}")

    with pytest.raises(ValueError, match="wrong_principal"):
        verify_registry_response(
            status=200, headers=answer.headers, body=answer.body, binding=signed.binding,
            expected_registries=_REGISTRIES,
        )


def test_the_client_requires_a_signer_a_role_an_authority_and_a_trust_set() -> None:
    with pytest.raises(TypeError):
        SyncRegistryClient("http://unreachable.invalid")  # type: ignore[call-arg]


class _Unreachable(httpx.BaseTransport, httpx.AsyncBaseTransport):
    """A transport that fails the test if any request reaches it."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"no request may be sent: {request.method} {request.url}")

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"no request may be sent: {request.method} {request.url}")


@pytest.mark.parametrize("url", ["http://registry.example", "ftp://registry.example"])
def test_a_bootstrap_given_a_url_not_https_is_refused_naming_the_scheme_before_sending(url: str) -> None:
    scheme = url.partition(":")[0]

    with pytest.raises(ValueError, match=f"over https, not {scheme}"):
        SyncRegistryClient.bootstrap_registry_descriptor(url, transport=_Unreachable())


def test_the_async_bootstrap_refuses_plain_http_before_sending() -> None:
    with pytest.raises(ValueError, match="over https, not http"):
        asyncio.run(RegistryClient.bootstrap_registry_descriptor("http://registry.example", transport=_Unreachable()))


def test_a_refusal_raises_with_the_registry_s_status() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        binding = RequestBinding(
            method="GET", operation="filter.get", request_id=request.headers["Market-Request-ID"]
        )
        signed = build_signed_response(
            signer=_REGISTRY, request=binding, status=403, body=b'{"detail":"no"}', created=injected_time.now()
        )
        return httpx.Response(signed.status, headers=signed.headers, content=signed.body)

    client = SyncRegistryClient(
        "http://registry.test", signer=development_signer(), caller_role="buyer",
        expected_registries=_REGISTRIES, registry_authority="test-registry",
        transport=httpx.MockTransport(answer),
    )

    with pytest.raises(RegistryClientError) as refused:
        client.get_filter_spec()
    assert refused.value.status_code == 403


# -- The account certificate ----------------------------------------------------------

_ADMISSION_REQUIRED = b'{"code":"admission_required","accepts":["write_key","account"],"detail":"no grant"}'


def _source(*answers: str | NoCertificate) -> MagicMock:
    """A certificate source answering ``answers`` in turn, one for each ask."""
    source = MagicMock(spec=CertificateSource)
    source.certificate.side_effect = list(answers)
    return source


def _registry(status: int, body: bytes, seen: list[httpx.Request]):
    """A registry answering every request signed with ``status`` and ``body``."""

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        binding = RequestBinding(
            method=request.method,
            operation=request.headers["Market-Operation"],
            resource=request.headers.get("Market-Resource"),
            request_id=request.headers["Market-Request-ID"],
        )
        signed = build_signed_response(
            signer=_REGISTRY, request=binding, status=status, body=body, created=injected_time.now()
        )
        return httpx.Response(signed.status, headers=signed.headers, content=signed.body)

    return answer


def _sync_client(transport, certificates=None) -> SyncRegistryClient:
    return SyncRegistryClient(
        "http://registry.test", signer=development_signer("ed25519"), caller_role="buyer",
        expected_registries=_REGISTRIES, registry_authority="test-registry",
        transport=httpx.MockTransport(transport), certificates=certificates,
    )


def _verified_account(request: httpx.Request) -> str | None:
    query = request.url.query.decode()
    verification = verify_market_request(
        method=request.method, headers=request.headers, body=request.content, query="?" + query if query else ""
    )
    assert verification.verified, verification.code
    assert verification.request is not None
    return verification.request.account


def test_a_request_signed_with_the_source_s_certificate_covers_market_account() -> None:
    certificate = build_account_certificate(development_signer("ed25519").identity, now=injected_time.now())
    seen: list[httpx.Request] = []
    client = _sync_client(_registry(200, b"{}", seen), _source(certificate))

    client.get_filter_spec()

    (request,) = seen
    assert request.headers["Market-Account"] == certificate
    assert _verified_account(request) == certificate


def test_the_source_is_asked_before_each_signed_request() -> None:
    now = injected_time.now()
    first = build_account_certificate(development_signer("ed25519").identity, now=now)
    refreshed = build_account_certificate(development_signer("ed25519").identity, now=now + 60)
    source = _source(first, refreshed)
    seen: list[httpx.Request] = []
    client = _sync_client(_registry(200, b"{}", seen), source)

    client.get_filter_spec()
    client.get_filter_spec()

    assert source.certificate.call_count == 2
    assert [request.headers["Market-Account"] for request in seen] == [first, refreshed]


def test_an_exact_retry_is_re_signed_with_the_certificate_the_source_holds_then() -> None:
    now = injected_time.now()
    first = build_account_certificate(development_signer("ed25519").identity, now=now)
    refreshed = build_account_certificate(development_signer("ed25519").identity, now=now + 1500)
    seen: list[httpx.Request] = []
    client = _sync_client(_registry(201, b"{}", seen), _source(first, refreshed))
    listing = ListingRequest(listing_resource={"region": "us"}, accepted_escrows=[], listing_id="listing-1")

    client.publish_listing(listing, request_id="request-one", origin=now)
    client.publish_listing(listing, request_id="request-one", origin=now)

    assert [request.headers["Market-Request-ID"] for request in seen] == ["request-one", "request-one"]
    assert [_verified_account(request) for request in seen] == [first, refreshed]


def test_a_source_with_none_signs_without_it_and_the_refusal_carries_its_reason() -> None:
    reason = NoCertificate("the issuer https://accounts.example.net did not answer")
    seen: list[httpx.Request] = []
    client = _sync_client(_registry(403, _ADMISSION_REQUIRED, seen), _source(reason))

    with pytest.raises(AdmissionRequiredError) as refused:
        client.get_filter_spec()

    (request,) = seen
    assert "Market-Account" not in request.headers
    assert _verified_account(request) is None
    assert refused.value.status_code == 403
    assert refused.value.accepts == ("write_key", "account")
    assert refused.value.certificate_sent is False
    assert refused.value.no_certificate == reason


def test_a_refusal_of_a_request_carrying_a_certificate_says_it_was_sent() -> None:
    certificate = build_account_certificate(development_signer("ed25519").identity, now=injected_time.now())
    client = _sync_client(_registry(403, _ADMISSION_REQUIRED, []), _source(certificate))

    with pytest.raises(AdmissionRequiredError) as refused:
        client.get_filter_spec()

    assert refused.value.certificate_sent is True
    assert refused.value.no_certificate is None


def test_with_no_source_a_request_is_signed_as_before_and_a_refusal_names_no_reason() -> None:
    seen: list[httpx.Request] = []
    client = _sync_client(_registry(403, _ADMISSION_REQUIRED, seen))

    with pytest.raises(AdmissionRequiredError) as refused:
        client.get_filter_spec()

    assert "Market-Account" not in seen[0].headers
    assert (refused.value.certificate_sent, refused.value.no_certificate) == (False, None)


@pytest.mark.parametrize(
    "body",
    [
        b'{"detail":"Write access requires a write-scoped API key"}',
        b'{"code":"admission_required"}',
        b'{"code":"admission_required","accepts":[1]}',
        b'["admission_required"]',
        b"not json",
    ],
    ids=["another-403", "no-accepts", "accepts-not-names", "not-an-object", "not-json"],
)
def test_another_403_is_no_admission_refusal(body: bytes) -> None:
    client = _sync_client(_registry(403, body, []), _source(NoCertificate("no session")))

    with pytest.raises(RegistryClientError) as refused:
        client.get_filter_spec()

    assert not isinstance(refused.value, AdmissionRequiredError)
    assert refused.value.status_code == 403


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (b'{"code":"key_refused","detail":"Invalid or revoked API key"}', "key_refused"),
        (b'{"detail":"Invalid request proof"}', None),
        (b'{"code":7}', None),
        (b'["key_refused"]', None),
        (b"not json", None),
    ],
    ids=["stated", "detail-only", "not-a-name", "not-an-object", "not-json"],
)
def test_a_refusal_names_the_code_its_body_states_and_none_otherwise(body: bytes, code: str | None) -> None:
    client = _sync_client(_registry(401, body, []))

    with pytest.raises(RegistryClientError) as refused:
        client.get_filter_spec()

    assert refused.value.code == code


def test_the_async_client_carries_the_source_s_certificate_and_explains_a_refusal() -> None:
    reason = NoCertificate("no session; run market login")
    certificate = build_account_certificate(development_signer("ed25519").identity, now=injected_time.now())

    async def scenario() -> tuple[httpx.Request, AdmissionRequiredError]:
        seen: list[httpx.Request] = []
        async with RegistryClient(
            "http://registry.test", signer=development_signer("ed25519"), caller_role="buyer",
            expected_registries=_REGISTRIES, registry_authority="test-registry",
            transport=httpx.MockTransport(_registry(200, b"{}", seen)), certificates=_source(certificate),
        ) as carrying:
            await carrying.get_filter_spec()
        async with RegistryClient(
            "http://registry.test", signer=development_signer("ed25519"), caller_role="buyer",
            expected_registries=_REGISTRIES, registry_authority="test-registry",
            transport=httpx.MockTransport(_registry(403, _ADMISSION_REQUIRED, [])), certificates=_source(reason),
        ) as without:
            with pytest.raises(AdmissionRequiredError) as refused:
                await without.get_filter_spec()
        return seen[0], refused.value

    request, refusal = asyncio.run(scenario())
    assert _verified_account(request) == certificate
    assert (refusal.certificate_sent, refusal.no_certificate) == (False, reason)
