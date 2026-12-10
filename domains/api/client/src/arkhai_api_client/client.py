"""The authority's typed client, binding each request from its route declaration.

Every method looks its route up by operation name in ``arkhai_api_contracts``
and takes the method, the path, and the resource it acts on from that one
declaration, so the request this client signs is the request the authority's
authentication reads. With a signer and a trusted authority set, each request
is signed under the marketplace's version 3 request profile in the caller's
role, the storefront's ``seller`` unless another is given (an operator's
``admin`` registers routes, reads the status and sets the time),
naming the expected authorities as its audience, and every answer, refusals
included, is verified as coming from one of them; without them the client
presents the shared ``X-Admin-Key`` an authority with no identity provisioned
accepts. Every instant signed and every freshness check reads the process time
source (``injected_time``). ``AuthorityClient`` runs over an async transport
and ``SyncAuthorityClient`` over a sync one, with identical methods.

Every method takes an optional ``request_id``. A request signed without one
gets a fresh ID. An exact retry passes the ID of the request it repeats and is
signed again with that request's origin, so the authority resolves it as the
route declares; reusing an ID for other content raises ``ValueError`` before
anything is sent. A client remembers its last :data:`REMEMBERED_REQUESTS`
signed requests. An unsigned client ignores the ID.
"""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx
import injected_time
from market_identity import (
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    VerificationCode,
    canonical_json,
    encode_query,
    sign_market_request,
    verify_market_response,
)

from arkhai_api_contracts import operations
from arkhai_api_contracts.models import (
    IssuanceLabel,
    IssuanceRequest,
    IssuanceResult,
    Route,
    RouteDefinitionsExportResponse,
    RouteDefinitionsImportRequest,
    RouteDefinitionsImportResponse,
    RouteDocument,
    RouteListResponse,
    issuance_request_model,
    issuance_result_model,
)
from arkhai_api_contracts.routes import SELLER_ROLE, route

logger = logging.getLogger(__name__)

ADMIN_KEY_HEADER = "X-Admin-Key"
_PATH_PARAMETER = re.compile(r"\(\?P<(\w+)>[^)]*\)")

#: The reason a refused route-definitions import is raised under.
ROUTE_DEFINITIONS_REFUSED = "route_definitions_refused"

#: How many signed requests a client remembers for their exact retries, the
#: oldest forgotten first.
REMEMBERED_REQUESTS = 1024


class AuthorityError(RuntimeError):
    """The authority refused a call; ``reason`` is its error vocabulary.

    Transport failures raise the underlying httpx error instead.
    """

    def __init__(self, reason: str, detail: str = "", *, status_code: int = 0) -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail
        self.status_code = status_code


class AuthorityAuthenticationError(AuthorityError):
    """Something answered, but not verifiably the authority."""


@dataclass(frozen=True)
class _Call:
    method: str
    path: str
    operation: str
    resource: str | None
    body: Any | None
    params: Mapping[str, Any] | None
    timeout: float


def _call(
    operation: str,
    *,
    timeout: float,
    body: Any | None = None,
    params: Mapping[str, Any] | None = None,
    **path_params: str,
) -> _Call:
    """One request bound from its declaration: method, path, and the resource it acts on."""

    declaration = route(operation)
    if any(re.fullmatch(r"[^/]+", str(value)) is None for value in path_params.values()):
        raise ValueError(f"{operation}: path parameters do not bind {declaration['path']!r}")
    # Each parameter is one escaped segment; the resource signed is the value itself.
    path = _PATH_PARAMETER.sub(
        lambda match: quote(str(path_params[match.group(1)]), safe=""), declaration["path"]
    )
    resource: str | None = None
    if (name := declaration.get("path_resource")) is not None:
        resource = str(path_params[name])
    elif (name := declaration.get("body_resource")) is not None:
        value = (body or {}).get(name)
        if not value:
            raise ValueError(f"{operation}: the request body names no {name}")
        resource = str(value)
    return _Call(declaration["method"], path, operation, resource, body, params, timeout)


class _SignedRequests:
    """Each remembered request ID's content digest and origin."""

    def __init__(self) -> None:
        self._entries: OrderedDict[str, tuple[str, int]] = OrderedDict()

    def origin(self, request_id: str, digest: str, now: int) -> int:
        """The origin a request under ``request_id`` is signed with: the first
        signing's for an exact retry, else ``now``."""
        recorded = self._entries.get(request_id)
        if recorded is not None:
            if recorded[0] != digest:
                raise ValueError("request_id was reused with changed request content")
            self._entries.move_to_end(request_id)
            return recorded[1]
        self._entries[request_id] = (digest, now)
        if len(self._entries) > REMEMBERED_REQUESTS:
            self._entries.popitem(last=False)
        return now


@dataclass(frozen=True)
class _Prepared:
    url: str
    headers: dict[str, str]
    content: bytes | None
    json: Any | None
    params: Mapping[str, Any] | None
    binding: RequestBinding | None


def _prepare(
    call: _Call,
    *,
    service_url: str,
    admin_key: str,
    signer: Signer | None,
    expected_authorities: TrustedIdentitySet | None,
    caller_role: str,
    signed_requests: _SignedRequests,
    request_id: str | None,
) -> _Prepared:
    """The request as sent: signed from the declaration, or under the shared secret.

    On the signed path the bytes signed are the bytes sent: the body serialized
    once, and the query built through the profile's one query encoding, which
    the signature covers.
    """

    url = f"{service_url}{call.path}"
    if signer is None:
        headers = {ADMIN_KEY_HEADER: admin_key} if admin_key else {}
        return _Prepared(url, headers, None, call.body, call.params, None)
    content = b"" if call.body is None else canonical_json(call.body)
    # A list is a repeated key, each value in its order.
    suffix = encode_query(
        (key, str(item))
        for key, value in (call.params or {}).items()
        if value is not None
        for item in (value if isinstance(value, list) else [value])
    )
    now = injected_time.now()
    resolved_request_id = request_id or uuid.uuid4().hex
    digest = hashlib.sha256(
        canonical_json([call.method.upper(), call.operation, call.resource, suffix]) + b"\n" + content
    ).hexdigest()
    request = MarketRequest(
        method=call.method,
        role=caller_role,
        operation=call.operation,
        resource=call.resource,
        request_id=resolved_request_id,
        origin=signed_requests.origin(resolved_request_id, digest, now),
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=content,
        created=now,
        query=suffix,
        audience=expected_authorities,
    )
    headers = {"Accept": "application/json", **signed.headers}
    if call.body is not None:
        headers["Content-Type"] = "application/json"
    return _Prepared(url + suffix, headers, content or None, None, None, request.binding)


def _verify(
    response: httpx.Response,
    binding: RequestBinding,
    *,
    expected_authorities: TrustedIdentitySet,
    max_skew: int,
) -> None:
    """Establish that a trusted authority answered the request that was signed.

    Verified against the request as it was signed, never values recovered from
    the answer, so a substituted answer cannot nominate the question it is
    answering.
    """

    result = verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=binding,
        expected_principals=expected_authorities,
        now=injected_time.now(),
        max_skew=max_skew,
    )
    if result.code != VerificationCode.VERIFIED:
        raise AuthorityAuthenticationError(
            "unauthenticated_service",
            f"HTTP {response.status_code}: authority response authentication failed: {result.code.value}",
            status_code=response.status_code,
        )


def _service_error(response: httpx.Response) -> AuthorityError:
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    # The key routes name their reason `error`; the time route, as every time
    # route does, names it `code`.
    return AuthorityError(
        str(payload.get("error") or payload.get("code") or f"http_{response.status_code}"),
        str(payload.get("detail") or response.text[:200]),
        status_code=response.status_code,
    )


def _require_both(signer: Signer | None, expected_authorities: TrustedIdentitySet | None) -> None:
    if (signer is None) != (expected_authorities is None):
        raise ValueError(
            "signer and expected_authorities must be supplied together: "
            "signing requests without verifying responses would accept "
            "an unauthenticated answer to an authenticated question"
        )


def _issue(request: IssuanceRequest, timeout: float) -> _Call:
    payload = request.model_dump(mode="json", exclude_none=True)
    return _call(operations.ISSUE, body=payload, timeout=timeout)


def _issuance_get(fulfillment_id: str, result_versions: list[int] | None, timeout: float) -> _Call:
    params = None if result_versions is None else {"result_versions": result_versions}
    return _call(operations.ISSUANCE_GET, fulfillment_id=fulfillment_id, params=params, timeout=timeout)


def _accepted(result_versions: Sequence[int] | None) -> list[int] | None:
    if result_versions is None:
        return None
    accepted = sorted(set(result_versions))
    if not accepted:
        raise ValueError("result_versions must name at least one version, or be left unset")
    return accepted


def _key_get(key_id: str, timeout: float) -> _Call:
    return _call(operations.KEY_GET, key_id=key_id, timeout=timeout)


def _keys_list(status: str | None, owner_id: str | None, timeout: float) -> _Call:
    params = {k: v for k, v in (("status", status), ("owner_id", owner_id)) if v is not None}
    return _call(operations.KEYS_LIST, params=params or None, timeout=timeout)


def _key_grants_list(key_id: str, timeout: float) -> _Call:
    return _call(operations.KEY_GRANTS_LIST, key_id=key_id, timeout=timeout)


def _key_usage_list(key_id: str, after_id: int, limit: int, timeout: float) -> _Call:
    return _call(
        operations.KEY_USAGE_LIST,
        key_id=key_id,
        params={"after_id": int(after_id), "limit": int(limit)},
        timeout=timeout,
    )


def _key_revoke(key_id: str, timeout: float) -> _Call:
    return _call(operations.KEY_REVOKE, key_id=key_id, timeout=timeout)


def _key_adjust(key_id: str, delta: int, reason: str, timeout: float) -> _Call:
    return _call(
        operations.KEY_ADJUST,
        key_id=key_id,
        body={"delta": int(delta), "reason": reason},
        timeout=timeout,
    )


class UnaddressableRouteIdentity(ValueError):
    """A route identity no signed request can carry.

    One that is not ASCII, or has surrounding whitespace, is registered by a
    route-definitions document; ``.``, ``..`` and one holding an ASCII control
    character are no route's identity at all.
    """

    def __init__(self, route_id: str) -> None:
        super().__init__(
            f"route identity {route_id!r} cannot be carried by a signed request: it is not "
            "ASCII, has surrounding whitespace or an ASCII control character, or is '.' "
            "or '..'; a route-definitions document registers the first two"
        )
        self.route_id = route_id


def _route_put(route_id: str, document: RouteDocument, timeout: float) -> _Call:
    if (
        not route_id.isascii()
        or route_id != route_id.strip()
        or route_id in {".", ".."}
        or any(ord(character) < 0x20 or ord(character) == 0x7F for character in route_id)
    ):
        raise UnaddressableRouteIdentity(route_id)
    return _call(
        operations.ROUTE_PUT, route_id=route_id, body=document.model_dump(mode="json"), timeout=timeout
    )


def _route_definitions_import(yaml_text: str, validate_only: bool, timeout: float) -> _Call:
    body = RouteDefinitionsImportRequest(yaml_text=yaml_text, validate_only=validate_only)
    return _call(operations.ROUTE_DEFINITIONS_IMPORT, body=body.model_dump(mode="json"), timeout=timeout)


def _route_definitions_export(timeout: float) -> _Call:
    return _call(operations.ROUTE_DEFINITIONS_EXPORT, timeout=timeout)


def _routes_list(timeout: float) -> _Call:
    return _call(operations.ROUTES_LIST, timeout=timeout)


def _system_status(timeout: float) -> _Call:
    return _call(operations.SYSTEM_STATUS, timeout=timeout)


def _set_time(now: int, timeout: float) -> _Call:
    return _call(operations.SYSTEM_TIME, body={"now": now}, timeout=timeout)


def _answered(response: httpx.Response) -> dict[str, Any]:
    if response.is_error:
        raise _service_error(response)
    return response.json()


def _imported(response: httpx.Response) -> RouteDefinitionsImportResponse:
    """The import's answer; a refused document raises naming every problem."""
    if response.status_code == 422:
        try:
            refused = RouteDefinitionsImportResponse.model_validate(response.json())
        except ValueError:
            raise _service_error(response) from None
        raise AuthorityError(
            ROUTE_DEFINITIONS_REFUSED,
            "; ".join(f"{p.path} ({p.code}): {p.message}" for p in refused.problems),
            status_code=422,
        )
    return RouteDefinitionsImportResponse.model_validate(_answered(response))


def _issued(model: type[IssuanceResult], response: httpx.Response) -> IssuanceResult:
    if response.status_code == 200:
        return model.model_validate(response.json())
    raise _service_error(response)


def _found_issuance(model: type[IssuanceResult], response: httpx.Response) -> IssuanceResult | None:
    if response.status_code == 404:
        return None
    return _issued(model, response)


def _found(response: httpx.Response) -> dict[str, Any] | None:
    if response.status_code == 404:
        return None
    return _json(response)


def _json(response: httpx.Response) -> dict[str, Any]:
    response.raise_for_status()
    return response.json()


def _rollback_target(issuance: Mapping[str, Any]) -> tuple[str, int, dict[str, Any]]:
    key_id = str(issuance.get("key_id") or "")
    quantity = int(issuance.get("quantity") or 0)
    outcome: dict[str, Any] = {"key_id": key_id, "rolled_back": False}
    if not key_id or quantity <= 0:
        outcome["reason"] = "nothing_to_roll_back"
    return key_id, quantity, outcome


def _rollback_failed(outcome: dict[str, Any], step: str, key_id: str, settlement_ref: str, exc: Exception) -> None:
    if step == "adjust":
        outcome["reason"] = f"adjust_failed: {exc}"
    else:
        outcome["revoked"] = False
    logger.warning(
        "[ISSUANCE] rollback %s failed for %s (settlement %s): %s", step, key_id, settlement_ref, exc
    )


class AuthorityClient:
    """The authority's typed client over an async transport.

    ``signer`` and ``expected_authorities`` are kept together because the
    authority accepts exactly one of signed and shared-secret authentication at
    a time, chosen by its own configuration, so the two sides flip together.

    ``caller_role`` is the role a signed request asserts: the storefront's
    ``seller`` by default, or ``admin`` for an operator registering routes,
    reading the authority's status or setting its time.

    ``result_versions`` are the issuance result versions this caller accepts,
    named on every issuance it submits and reads; the authority answers the
    highest it supports among them and refuses a caller naming none it
    supports. The client reads both versions; left unset, it names none and
    the authority answers the first, which carries no address.
    """

    def __init__(
        self,
        service_url: str,
        admin_key: str = "",
        *,
        label: IssuanceLabel,
        transport: httpx.AsyncBaseTransport | None = None,
        signer: Signer | None = None,
        expected_authorities: TrustedIdentitySet | None = None,
        max_response_skew: int = 300,
        caller_role: str = SELLER_ROLE,
        result_versions: Sequence[int] | None = None,
    ) -> None:
        _require_both(signer, expected_authorities)
        self._result_versions = _accepted(result_versions)
        self._service_url = service_url.rstrip("/")
        self._admin_key = admin_key
        self._transport = transport
        self._signer = signer
        self._expected_authorities = expected_authorities
        self._max_response_skew = max_response_skew
        self._caller_role = caller_role
        self._request_model = issuance_request_model(label)
        self._result = issuance_result_model(label)
        self._signed_requests = _SignedRequests()
        self._http: httpx.AsyncClient | None = None

    @property
    def signing_enabled(self) -> bool:
        return self._signer is not None

    def _accepting(self) -> dict[str, list[int]]:
        return {} if self._result_versions is None else {"result_versions": self._result_versions}

    async def close(self) -> None:
        """Close the HTTP client and the transport it was given."""
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _request(self, call: _Call, request_id: str | None) -> httpx.Response:
        prepared = _prepare(
            call,
            service_url=self._service_url,
            admin_key=self._admin_key,
            signer=self._signer,
            expected_authorities=self._expected_authorities,
            caller_role=self._caller_role,
            signed_requests=self._signed_requests,
            request_id=request_id,
        )
        # One HTTP client for this client's lifetime: closing one per call would
        # close the transport the caller supplied with it.
        if self._http is None:
            self._http = httpx.AsyncClient(transport=self._transport)
        response = await self._http.request(
            call.method,
            prepared.url,
            json=prepared.json,
            content=prepared.content,
            headers=prepared.headers,
            params=prepared.params,
            timeout=call.timeout,
        )
        if prepared.binding is not None:
            assert self._expected_authorities is not None
            _verify(
                response,
                prepared.binding,
                expected_authorities=self._expected_authorities,
                max_skew=self._max_response_skew,
            )
        return response

    async def submit_issuance(
        self, request: IssuanceRequest, *, timeout: float = 30.0, request_id: str | None = None
    ) -> IssuanceResult:
        """Commit, or retrieve on an exact retry, the immutable issuance request.

        The request is bound to this client's label before anything is sent, so
        another label's command never reaches the authority.
        """
        bound = self._request_model.model_validate(
            {**request.model_dump(mode="json"), **self._accepting()}
        )
        return _issued(self._result, await self._request(_issue(bound, timeout), request_id))

    async def get_issuance(
        self, fulfillment_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> IssuanceResult | None:
        """One committed grant, without its secret, or None when unknown."""
        return _found_issuance(self._result, await self._request(_issuance_get(fulfillment_id, self._result_versions, timeout), request_id))

    async def get_key(
        self, key_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any] | None:
        """The key's ownership claim and status, or None when unknown."""
        return _found(await self._request(_key_get(key_id, timeout), request_id))

    async def list_keys(
        self, *, status: str | None = None, owner_id: str | None = None, timeout: float = 10.0,
        request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(await self._request(_keys_list(status, owner_id, timeout), request_id))

    async def list_key_grants(
        self, key_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(await self._request(_key_grants_list(key_id, timeout), request_id))

    async def list_key_usage(
        self, key_id: str, *, after_id: int = 0, limit: int = 500, timeout: float = 10.0,
        request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(await self._request(_key_usage_list(key_id, after_id, limit, timeout), request_id))

    async def revoke_key(
        self, key_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(await self._request(_key_revoke(key_id, timeout), request_id))

    async def adjust_key_balance(
        self, key_id: str, *, delta: int, reason: str, timeout: float = 10.0,
        request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(await self._request(_key_adjust(key_id, delta, reason, timeout), request_id))

    async def register_route(
        self, route_id: str, document: RouteDocument, *, timeout: float = 10.0, request_id: str | None = None
    ) -> Route:
        """Register one route whole; the ``admin`` role alone may.

        A refusal raises :class:`AuthorityError` with the registration's reason,
        and an identity a signed request cannot carry
        :class:`UnaddressableRouteIdentity`, before anything is sent.
        """
        return Route.model_validate(_answered(await self._request(_route_put(route_id, document, timeout), request_id)))

    async def import_route_definitions(
        self, yaml_text: str, *, validate_only: bool = False, timeout: float = 30.0, request_id: str | None = None
    ) -> RouteDefinitionsImportResponse:
        """Apply a route-definitions document, or with ``validate_only`` report
        its changes and problems without applying; the ``admin`` role alone may.

        A document refused on an applying request raises :class:`AuthorityError`
        naming every problem.
        """
        return _imported(await self._request(_route_definitions_import(yaml_text, validate_only, timeout), request_id))

    async def export_route_definitions(self, *, timeout: float = 30.0, request_id: str | None = None) -> str:
        """Every registered route as a route-definitions document, which applies
        unchanged; the ``admin`` role alone may."""
        answer = _answered(await self._request(_route_definitions_export(timeout), request_id))
        return RouteDefinitionsExportResponse.model_validate(answer).yaml_text

    async def list_routes(self, *, timeout: float = 10.0, request_id: str | None = None) -> list[Route]:
        """Every registered route with its address."""
        return RouteListResponse.model_validate(_answered(await self._request(_routes_list(timeout), request_id))).routes

    async def get_system_status(
        self, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        """The authority's status, ``{"time": {...}, "last_unaddressed_issuance_at": ...}``;
        the ``admin`` role alone reads it."""
        return _answered(await self._request(_system_status(timeout), request_id))

    async def set_time(
        self, now: int, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        """Set an injected authority's time to ``now``, in Unix seconds, sent as given.

        The ``admin`` role alone may; the authority refuses anything but an
        integer instant (422 ``invalid_time``) and an instant earlier than its
        own (409 ``time_moves_forward``), raised as :class:`AuthorityError`
        with the status. A wall-time authority serves no such route. The
        request is signed at this process's instant, which an injected
        authority admits outside the signing skew for this operation alone.
        """
        return _answered(await self._request(_set_time(now, timeout), request_id))

    async def rollback_issuance(
        self, *, settlement_ref: str, issuance: Mapping[str, Any], key_mode: str
    ) -> dict[str, Any]:
        """Undo an issuance whose deal failed after the grant landed.

        Claws the granted quantity back and revokes a key this deal created. A
        refused adjustment is reported, not hidden: the operator decides.
        """
        key_id, quantity, outcome = _rollback_target(issuance)
        if "reason" in outcome:
            return outcome
        try:
            await self.adjust_key_balance(key_id, delta=-quantity, reason=f"rollback:{settlement_ref}")
            outcome["rolled_back"] = True
        except Exception as exc:
            _rollback_failed(outcome, "adjust", key_id, settlement_ref, exc)
        if key_mode == "new":
            try:
                await self.revoke_key(key_id)
                outcome["revoked"] = True
            except Exception as exc:
                _rollback_failed(outcome, "revoke", key_id, settlement_ref, exc)
        return outcome


class SyncAuthorityClient:
    """The authority's typed client over a sync transport; see ``AuthorityClient``."""

    def __init__(
        self,
        service_url: str,
        admin_key: str = "",
        *,
        label: IssuanceLabel,
        transport: httpx.BaseTransport | None = None,
        signer: Signer | None = None,
        expected_authorities: TrustedIdentitySet | None = None,
        max_response_skew: int = 300,
        caller_role: str = SELLER_ROLE,
        result_versions: Sequence[int] | None = None,
    ) -> None:
        _require_both(signer, expected_authorities)
        self._result_versions = _accepted(result_versions)
        self._service_url = service_url.rstrip("/")
        self._admin_key = admin_key
        self._transport = transport
        self._signer = signer
        self._expected_authorities = expected_authorities
        self._max_response_skew = max_response_skew
        self._caller_role = caller_role
        self._request_model = issuance_request_model(label)
        self._result = issuance_result_model(label)
        self._signed_requests = _SignedRequests()
        self._http: httpx.Client | None = None

    @property
    def signing_enabled(self) -> bool:
        return self._signer is not None

    def _accepting(self) -> dict[str, list[int]]:
        return {} if self._result_versions is None else {"result_versions": self._result_versions}

    def close(self) -> None:
        """Close the HTTP client and the transport it was given."""
        if self._http is not None:
            self._http.close()
            self._http = None

    def _request(self, call: _Call, request_id: str | None) -> httpx.Response:
        prepared = _prepare(
            call,
            service_url=self._service_url,
            admin_key=self._admin_key,
            signer=self._signer,
            expected_authorities=self._expected_authorities,
            caller_role=self._caller_role,
            signed_requests=self._signed_requests,
            request_id=request_id,
        )
        if self._http is None:
            self._http = httpx.Client(transport=self._transport)
        response = self._http.request(
            call.method,
            prepared.url,
            json=prepared.json,
            content=prepared.content,
            headers=prepared.headers,
            params=prepared.params,
            timeout=call.timeout,
        )
        if prepared.binding is not None:
            assert self._expected_authorities is not None
            _verify(
                response,
                prepared.binding,
                expected_authorities=self._expected_authorities,
                max_skew=self._max_response_skew,
            )
        return response

    def submit_issuance(
        self, request: IssuanceRequest, *, timeout: float = 30.0, request_id: str | None = None
    ) -> IssuanceResult:
        """Commit, or retrieve on an exact retry, the immutable issuance request; see ``AuthorityClient``."""
        bound = self._request_model.model_validate(
            {**request.model_dump(mode="json"), **self._accepting()}
        )
        return _issued(self._result, self._request(_issue(bound, timeout), request_id))

    def get_issuance(
        self, fulfillment_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> IssuanceResult | None:
        """One committed grant, without its secret, or None when unknown."""
        return _found_issuance(self._result, self._request(_issuance_get(fulfillment_id, self._result_versions, timeout), request_id))

    def get_key(
        self, key_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any] | None:
        """The key's ownership claim and status, or None when unknown."""
        return _found(self._request(_key_get(key_id, timeout), request_id))

    def list_keys(
        self, *, status: str | None = None, owner_id: str | None = None, timeout: float = 10.0,
        request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(self._request(_keys_list(status, owner_id, timeout), request_id))

    def list_key_grants(
        self, key_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(self._request(_key_grants_list(key_id, timeout), request_id))

    def list_key_usage(
        self, key_id: str, *, after_id: int = 0, limit: int = 500, timeout: float = 10.0,
        request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(self._request(_key_usage_list(key_id, after_id, limit, timeout), request_id))

    def revoke_key(
        self, key_id: str, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(self._request(_key_revoke(key_id, timeout), request_id))

    def adjust_key_balance(
        self, key_id: str, *, delta: int, reason: str, timeout: float = 10.0,
        request_id: str | None = None
    ) -> dict[str, Any]:
        return _json(self._request(_key_adjust(key_id, delta, reason, timeout), request_id))

    def register_route(
        self, route_id: str, document: RouteDocument, *, timeout: float = 10.0, request_id: str | None = None
    ) -> Route:
        """Register one route whole; see ``AuthorityClient``."""
        return Route.model_validate(_answered(self._request(_route_put(route_id, document, timeout), request_id)))

    def import_route_definitions(
        self, yaml_text: str, *, validate_only: bool = False, timeout: float = 30.0, request_id: str | None = None
    ) -> RouteDefinitionsImportResponse:
        """Apply or validate a route-definitions document; see ``AuthorityClient``."""
        return _imported(self._request(_route_definitions_import(yaml_text, validate_only, timeout), request_id))

    def export_route_definitions(self, *, timeout: float = 30.0, request_id: str | None = None) -> str:
        """Every registered route as a route-definitions document; see ``AuthorityClient``."""
        answer = _answered(self._request(_route_definitions_export(timeout), request_id))
        return RouteDefinitionsExportResponse.model_validate(answer).yaml_text

    def list_routes(self, *, timeout: float = 10.0, request_id: str | None = None) -> list[Route]:
        """Every registered route with its address."""
        return RouteListResponse.model_validate(_answered(self._request(_routes_list(timeout), request_id))).routes

    def get_system_status(
        self, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        """The authority's status; see ``AuthorityClient``."""
        return _answered(self._request(_system_status(timeout), request_id))

    def set_time(
        self, now: int, *, timeout: float = 10.0, request_id: str | None = None
    ) -> dict[str, Any]:
        """Set an injected authority's time to ``now``; see ``AuthorityClient``."""
        return _answered(self._request(_set_time(now, timeout), request_id))

    def rollback_issuance(
        self, *, settlement_ref: str, issuance: Mapping[str, Any], key_mode: str
    ) -> dict[str, Any]:
        """Undo an issuance whose deal failed after the grant landed; see ``AuthorityClient``."""
        key_id, quantity, outcome = _rollback_target(issuance)
        if "reason" in outcome:
            return outcome
        try:
            self.adjust_key_balance(key_id, delta=-quantity, reason=f"rollback:{settlement_ref}")
            outcome["rolled_back"] = True
        except Exception as exc:
            _rollback_failed(outcome, "adjust", key_id, settlement_ref, exc)
        if key_mode == "new":
            try:
                self.revoke_key(key_id)
                outcome["revoked"] = True
            except Exception as exc:
                _rollback_failed(outcome, "revoke", key_id, settlement_ref, exc)
        return outcome
