"""The transport that signs a client's requests and verifies their answers.

It sits beneath a generated client and above the transport that sends. From the
specification it reads which operation a request is for, whether that operation's
messages are signed, and the resource it signs, so nothing above it states them. An
answer is verified, and a refusal raised as ``RefusalError``, before the client sees any
of it.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
import injected_time
from market_identity import (
    EnvelopeCapture,
    MarketRequest,
    RequestBinding,
    RequestRecord,
    Signer,
    TrustedIdentitySet,
    build_public_request,
    capture_envelope,
    derive_resource,
    sign_market_request,
    verify_market_response,
)
from market_identity.wire import (
    CONTENT_DIGEST,
    MARKET_ACCOUNT,
    MARKET_AUDIENCE,
    MARKET_OPERATION,
    MARKET_REQUEST_ID,
    MARKET_REQUEST_ORIGIN,
    MARKET_RESOURCE,
    MARKET_ROLE,
    SIGNATURE,
    SIGNATURE_INPUT,
)

from market_signed_http.operations import Operation, Operations
from market_signed_http.refusal import Unverified, refused, unverifiable

#: How far the instant an answer was signed at may be from the client's own.
MAX_SKEW_SECONDS = 300

_REQUEST_AUTHENTICATION = (
    CONTENT_DIGEST, MARKET_ACCOUNT, MARKET_AUDIENCE, MARKET_OPERATION, MARKET_REQUEST_ID, MARKET_REQUEST_ORIGIN,
    MARKET_RESOURCE, MARKET_ROLE, SIGNATURE, SIGNATURE_INPUT,
)
_RESPONSE_AUTHENTICATION = (SIGNATURE, SIGNATURE_INPUT, CONTENT_DIGEST)


def request_identity(*, request_id: str | None = None, origin: int | None = None) -> dict[str, str]:
    """The headers one call takes to repeat the request it names exactly: the
    ``request_id`` and ``origin`` that request was signed with. A first attempt whose
    ``request_id`` its caller must know names that alone."""

    headers = {}
    if request_id is not None:
        headers[MARKET_REQUEST_ID] = request_id
    if origin is not None:
        headers[MARKET_REQUEST_ORIGIN] = str(origin)
    return headers


class NetworkTransport(httpx.AsyncBaseTransport):
    """Sends over the network as an ``httpx.AsyncClient`` given no transport does: by the
    proxies and certificate authorities the environment names, which a client given a
    transport of its own ignores."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._client.send(request, stream=True)

    async def aclose(self) -> None:
        await self._client.aclose()


@dataclass(frozen=True)
class _Sent:
    """A request as it is sent, and what its answer is held to: ``binding`` is ``None``
    where the answer is unsigned, and ``trusted`` where the request, a public one, was
    addressed to nobody."""

    operation: Operation
    request: httpx.Request
    body: bytes
    binding: RequestBinding | None = None
    trusted: TrustedIdentitySet | None = None
    record: RequestRecord | None = None


class SigningTransport(httpx.AsyncBaseTransport, httpx.BaseTransport):
    """Sends each request as its operation declares, and answers only what it verified.

    ``inner`` sends, in the form the client above uses, asynchronous or synchronous.
    ``document`` is the service's specification and ``base_url`` where it is served, a
    gateway's prefix included. ``signer`` signs in ``role``; a transport given neither
    makes public requests alone. ``trusted`` is the principals a request is addressed to
    and its answer accepted from, or a function giving them, called once for each request:
    before a signed one is sent, and once a public one, addressed to nobody, is answered.
    ``account``, called for each signed
    request, gives the account certificate it carries, or ``None``. ``capture`` is given
    each verified answer and then the signed request it answers, a refusal's too, before
    the client sees the answer.

    A caller repeats a request exactly by giving one call the ``Market-Request-ID`` and
    ``Market-Request-Origin`` headers of the first; every other identity header is this
    transport's own. A request that names no operation, or whose values make no
    resource, is refused before anything is signed or sent, as ``UnknownOperation`` or
    ``market_identity.ResourceRefused``.
    """

    def __init__(
        self,
        inner: httpx.AsyncBaseTransport | httpx.BaseTransport,
        *,
        document: Mapping[str, Any],
        base_url: str,
        signer: Signer | None = None,
        role: str | None = None,
        trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
        account: Callable[[], str | None] | None = None,
        capture: EnvelopeCapture | None = None,
        max_skew: int = MAX_SKEW_SECONDS,
    ) -> None:
        if not isinstance(trusted, TrustedIdentitySet) and not callable(trusted):
            raise TypeError("trusted must be a TrustedIdentitySet or a function returning one")
        if (signer is None) != (role is None):
            raise TypeError("a signer signs in a role: give both, or neither for public requests alone")
        self._inner = inner
        self._operations = Operations(document, base_url)
        self._signer = signer
        self._role = role
        self._trusted = trusted
        self._account = account
        self._capture = capture
        self._max_skew = max_skew

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        assert isinstance(self._inner, httpx.AsyncBaseTransport)
        sent = self._prepare(request, await request.aread())
        response = await self._inner.handle_async_request(sent.request)
        try:
            await response.aread()
        except BaseException:
            await response.aclose()
            raise
        self._accept(sent, response)
        return response

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        assert isinstance(self._inner, httpx.BaseTransport)
        sent = self._prepare(request, request.read())
        response = self._inner.handle_request(sent.request)
        try:
            response.read()
        except BaseException:
            response.close()
            raise
        self._accept(sent, response)
        return response

    async def aclose(self) -> None:
        assert isinstance(self._inner, httpx.AsyncBaseTransport)
        await self._inner.aclose()

    def close(self) -> None:
        assert isinstance(self._inner, httpx.BaseTransport)
        self._inner.close()

    def _prepare(self, request: httpx.Request, body: bytes) -> _Sent:
        operation, path_values = self._operations.of(request)

        def carrying(identity: Mapping[str, str]) -> httpx.Request:
            headers = request.headers.copy()
            # The body is sent whole, whatever form it was given in.
            for name in (*_REQUEST_AUTHENTICATION, "Transfer-Encoding"):
                headers.pop(name, None)
            headers.update(identity)
            return httpx.Request(
                request.method, request.url, headers=headers, content=body, extensions=request.extensions
            )

        if operation.signed_operation is None:
            return _Sent(operation, carrying({}), body)
        if not operation.signs_request:
            public = build_public_request(method=operation.method, operation=operation.signed_operation)
            return _Sent(operation, carrying(public.headers), body, public.binding)
        if self._signer is None or self._role is None:
            raise TypeError(f"{operation.operation_id} is signed, and this client has no signer")
        query = request.url.query.decode("ascii")
        now = injected_time.now()
        market = MarketRequest(
            method=operation.method,
            role=self._role,
            operation=operation.signed_operation,
            resource=operation.resource
            and derive_resource(operation.resource, path_params=path_values, query=query, body=body),
            request_id=request.headers.get(MARKET_REQUEST_ID) or uuid.uuid4().hex,
            origin=int(request.headers.get(MARKET_REQUEST_ORIGIN, now)),
        )
        trusted = self._trusted_now()
        signed = sign_market_request(
            signer=self._signer,
            request=market,
            body=body,
            created=now,
            query=f"?{query}" if query else "",
            audience=trusted,
            account=self._account() if self._account is not None else None,
        )
        return _Sent(operation, carrying(signed.headers), body, market.binding, trusted, signed.record)

    def _trusted_now(self) -> TrustedIdentitySet:
        trusted = self._trusted() if callable(self._trusted) else self._trusted
        if not isinstance(trusted, TrustedIdentitySet):
            raise TypeError("the function giving the trusted principals returned no TrustedIdentitySet")
        return trusted

    def _accept(self, sent: _Sent, response: httpx.Response) -> None:
        if sent.binding is not None:
            self._verify(sent, sent.binding, response)
        if not response.is_success:
            raise refused(sent.operation.operation_id, response.status_code, response.content)

    def _verify(self, sent: _Sent, binding: RequestBinding, response: httpx.Response) -> None:
        operation_id, status = sent.operation.operation_id, response.status_code
        missing = [name for name in _RESPONSE_AUTHENTICATION if name not in response.headers]
        if len(missing) == len(_RESPONSE_AUTHENTICATION):
            raise unverifiable(
                operation_id, status, Unverified.UNAUTHENTICATED, "carried no response authentication"
            )
        if missing:
            raise unverifiable(
                operation_id, status, Unverified.PROOF_FAILED,
                f"carried incomplete response authentication, missing {', '.join(missing)}",
            )
        trusted = self._trusted_now() if sent.trusted is None else sent.trusted
        now = injected_time.now()
        verified = verify_market_response(
            status=status,
            headers=response.headers,
            body=response.content,
            request=binding,
            expected_principals=trusted,
            now=now,
            max_skew=self._max_skew,
        )
        if not verified.verified or verified.record is None:
            raise unverifiable(
                operation_id, status, Unverified.PROOF_FAILED,
                f"failed response authentication: {verified.code.value}",
            )
        capture_envelope(
            self._capture, envelope=verified.record, raw_body=response.content, verified_at=now,
            expected_principals=trusted,
        )
        if sent.record is not None and self._signer is not None:
            capture_envelope(
                self._capture, envelope=sent.record, raw_body=sent.body, verified_at=now,
                expected_principals=TrustedIdentitySet(identities=(self._signer.identity,)),
            )
