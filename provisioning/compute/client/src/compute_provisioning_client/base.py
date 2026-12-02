"""Request signing and response verification shared by both client variants.

Every request is signed under ``kit/identity``'s version 3 profile: it states the
route's operation, the object it acts on where the operation has one, the
caller's role, a request ID and origin, and names as its audience the authority
principals the client would accept the answer from; its signature covers the
exact query and body bytes sent. Every answer must verify against the request it
answers and come from one of those principals before its body is trusted. The
pinned set is either fixed when the client is built or read from a provider at
each request. The variants differ only in how they send.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import OrderedDict
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any, TypeAlias

import httpx
import injected_time
from compute_provisioning_contracts import (
    PROVISIONING_ROUTE_TABLE,
    ProvisioningRouteContract,
    route_contract_from_declaration,
)
from market_identity import (
    EMPTY_BODY,
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    VerificationCode,
    encode_query,
    sign_market_request,
    verify_market_response,
)

from .errors import (
    ComputeProvisioningAuthenticationError,
    ComputeProvisioningError,
    ComputeProvisioningUnauthenticatedResponseError,
)

CALLER_ROLES = frozenset({"seller", "admin"})

#: The authority principals an answer must come from: a fixed set, or a
#: provider called at each request. A provider lets trust that rotates in
#: durable state reach a long-lived client without rebuilding it. It is called
#: synchronously, on an async client's event loop too, so it should read only
#: local state.
AuthorityTrust: TypeAlias = TrustedIdentitySet | Callable[[], TrustedIdentitySet]

#: The response field every signed answer carries.
_SIGNATURE_FIELD = "signature"

#: How many recent request IDs the client remembers for an exact retry. A
#: retry follows its request within one exchange, so older IDs are forgotten
#: and the map stays bounded however long the client lives.
_REMEMBERED_REQUESTS = 1024


def _unix_time() -> int:
    """The process time source's instant: every request's signing time and
    origin, and the reference an answer's freshness is checked against."""
    return injected_time.now()


def wire_query(query: Mapping[str, Any] | None) -> list[tuple[str, str]]:
    """A query as it travels and is signed: strings, with ``None`` omitted.

    The service reads query values as strings, so the client signs the same
    strings it sends; a boolean travels as ``true`` or ``false``.
    """

    return [
        (key, str(value).lower() if isinstance(value, bool) else str(value))
        for key, value in (query or {}).items()
        if value is not None
    ]


@dataclass(frozen=True)
class Signed:
    """One request ready to send, and what its answer is verified against."""

    request: httpx.Request
    binding: RequestBinding
    authorities: TrustedIdentitySet


class SigningBase:
    def __init__(
        self,
        base_url: str,
        signer: Signer,
        caller_role: str,
        expected_authorities: AuthorityTrust,
        *,
        max_timestamp_skew: int,
    ) -> None:
        if not isinstance(signer, Signer):
            raise TypeError("signer must implement market_identity.Signer")
        if caller_role not in CALLER_ROLES:
            raise ValueError("caller_role must be 'seller' or 'admin'")
        if not (
            isinstance(expected_authorities, TrustedIdentitySet)
            or callable(expected_authorities)
        ):
            raise TypeError(
                "expected_authorities must be a market_identity.TrustedIdentitySet "
                "or a callable returning one"
            )
        if max_timestamp_skew < 0:
            raise ValueError("max_timestamp_skew must not be negative")
        self._base_url = base_url.rstrip("/")
        self._signer = signer
        self._caller_role = caller_role
        self._expected_authorities = expected_authorities
        self._max_timestamp_skew = max_timestamp_skew
        # Each recent request ID's signed content, as a digest, and origin, so
        # an exact retry under the same ID repeats its origin and a changed
        # reuse is refused here.
        self._request_contexts: OrderedDict[str, tuple[tuple[str, str, str | None, str, str], int]] = OrderedDict()

    @staticmethod
    def payload(body: Any) -> Any:
        if hasattr(body, "model_dump"):
            return body.model_dump(mode="json", exclude_none=True)
        return body

    def build(
        self,
        build_request: Callable[..., httpx.Request],
        method: str,
        path: str,
        body: Any = EMPTY_BODY,
        *,
        query: Mapping[str, Any] | None = None,
        files: Any = None,
        data: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        route: ProvisioningRouteContract | Mapping[str, Any] | None = None,
    ) -> Signed:
        """Build and sign one request.

        ``route`` names another owner's declaration; without it the path
        resolves against the family's own routes. A JSON body is sent as the
        compact bytes signed; a multipart request (``files``, ``data``) is
        signed over the exact multipart bytes sent. An exact retry passes the
        ``request_id`` of the request it repeats, and is sent with that
        request's origin.
        """

        payload = self.payload(body)
        suffix = encode_query(wire_query(query))
        headers: dict[str, str] = {}
        if files is not None or data is not None:
            multipart = build_request(method, path, files=files, data=data)
            content = multipart.read()
            headers["Content-Type"] = multipart.headers["content-type"]
            resource_body: Any = None
        elif payload is EMPTY_BODY:
            content = b""
            resource_body = None
        else:
            content = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
            resource_body = payload
        contract, resource = self._resolve(method, path, resource_body, route)
        if self._caller_role not in contract.allowed_roles:
            raise ComputeProvisioningAuthenticationError(
                f"{method} {path} permits caller roles {contract.allowed_roles}"
            )
        resolved_request_id = request_id or uuid.uuid4().hex
        now = _unix_time()
        context = (method.upper(), contract.operation, resource, suffix, hashlib.sha256(content).hexdigest())
        recorded = self._request_contexts.get(resolved_request_id)
        if recorded is not None and recorded[0] != context:
            raise ValueError("request_id was reused with changed request content")
        origin = now if recorded is None else recorded[1]
        request = MarketRequest(
            method=method.upper(),
            role=self._caller_role,
            operation=contract.operation,
            resource=resource,
            request_id=resolved_request_id,
            origin=origin,
        )
        authorities = self._current_authorities()
        signed = sign_market_request(
            signer=self._signer,
            request=request,
            body=content,
            created=now,
            query=suffix,
            audience=authorities,
        )
        self._request_contexts[resolved_request_id] = (context, origin)
        self._request_contexts.move_to_end(resolved_request_id)
        while len(self._request_contexts) > _REMEMBERED_REQUESTS:
            self._request_contexts.popitem(last=False)
        headers.update(signed.headers)
        return Signed(
            request=build_request(method, path + suffix, content=content, headers=headers),
            binding=request.binding,
            authorities=authorities,
        )

    @staticmethod
    def _resolve(
        method: str,
        path: str,
        body: Any,
        route: ProvisioningRouteContract | Mapping[str, Any] | None,
    ) -> tuple[ProvisioningRouteContract, str | None]:
        if route is None:
            return PROVISIONING_ROUTE_TABLE.resolve(method, path, body)
        contract = route_contract_from_declaration(route)
        matched = contract.matches(method, path)
        if matched is None:
            raise ValueError(f"route {contract.operation!r} does not describe {method} {path}")
        return contract, contract.resource(matched, body)

    def finish(
        self,
        response: httpx.Response,
        signed: Signed,
        *,
        accepted_statuses: Collection[int] = (),
    ) -> Any:
        """Verify an answer against its request, then return its body or raise."""

        self._verify(response, signed)
        if response.content:
            try:
                body: Any = response.json()
            except ValueError:
                body = response.text
        else:
            body = EMPTY_BODY
        if not response.is_success and response.status_code not in accepted_statuses:
            detail = body.get("detail", response.text) if isinstance(body, dict) else body
            code = body.get("code") if isinstance(body, dict) else None
            if code is None and isinstance(detail, dict):
                code = detail.get("code")
            raise ComputeProvisioningError(
                str(detail), status_code=response.status_code,
                code=code if isinstance(code, str) else None,
            )
        return body

    def _current_authorities(self) -> TrustedIdentitySet:
        """The principals an answer must come from, read now.

        A provider that fails, or returns anything but a trusted set, fails the
        request closed before it is sent.
        """

        if isinstance(self._expected_authorities, TrustedIdentitySet):
            return self._expected_authorities
        try:
            authorities = self._expected_authorities()
        except Exception as exc:
            raise ComputeProvisioningAuthenticationError(
                "provisioning authority trust could not be resolved"
            ) from exc
        if not isinstance(authorities, TrustedIdentitySet):
            raise ComputeProvisioningAuthenticationError(
                "provisioning authority trust provider returned no trusted identity set"
            )
        return authorities

    def _verify(self, response: httpx.Response, signed: Signed) -> None:
        if _SIGNATURE_FIELD not in response.headers:
            raise ComputeProvisioningUnauthenticatedResponseError(
                f"provisioning service answered HTTP {response.status_code} "
                "without response authentication",
                status_code=response.status_code,
            )
        result = verify_market_response(
            status=response.status_code,
            headers=response.headers,
            body=response.content,
            request=signed.binding,
            expected_principals=signed.authorities,
            now=_unix_time(),
            max_skew=self._max_timestamp_skew,
        )
        if result.code != VerificationCode.VERIFIED:
            raise ComputeProvisioningAuthenticationError(
                f"provisioning response authentication failed: {result.code.value}",
                status_code=response.status_code,
            )

    @staticmethod
    def unsigned_body(
        response: httpx.Response, *, accepted_statuses: Collection[int] = ()
    ) -> Any:
        if not response.is_success and response.status_code not in accepted_statuses:
            raise ComputeProvisioningError(response.text[:500], status_code=response.status_code)
        return response.json()


__all__ = [
    "CALLER_ROLES",
    "AuthorityTrust",
    "Signed",
    "SigningBase",
    "wire_query",
]
