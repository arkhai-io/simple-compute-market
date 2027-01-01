"""HTTP clients for the Arkhai storefront REST API.

Two clients with identical method signatures:

``StorefrontClient``      — async, backed by ``httpx.AsyncClient``
``SyncStorefrontClient``  — sync,  backed by ``httpx.Client``

Both clients:
- Own their HTTP session internally — callers never create or pass a session.
- Accept a ``transport=`` kwarg at construction for in-process test injection.
- Raise ``StorefrontClientError`` on unexpected non-2xx responses.
- Return typed model objects from all methods.

Usage (async)::

    from market_identity import Ed25519Signer, Identity
    from storefront_client import StorefrontClient

    client = StorefrontClient(
        "http://seller-storefront:8001",
        signer=Ed25519Signer(seed),
        caller_role="buyer",
        expected_publishers=TrustedIdentitySet(
            identities=(
                Identity(
                    scheme="ed25519",
                    identifier="configured-publisher-key",
                ),
            )
        ),
    )
    async with client:
        resp = await client.negotiate_new(
            listing_id="listing-id",
            initial_amount=100,
            escrow_address="0x...",
            provision_terms={...},
        )
"""

from __future__ import annotations

import json
import logging
import urllib.parse
from collections import OrderedDict
from typing import Any

import httpx
import injected_time
from market_identity import (
    EMPTY_BODY,
    EnvelopeCapture,
    Identity,
    RotationIntent,
    RotationRequest,
    Signer,
    TrustedIdentitySet,
    canonical_json,
    sign_rotation,
)

from storefront_client.auth import (
    Query,
    SignedRequest,
    StorefrontAuthenticationError,
    build_authenticated_request,
    query_suffix,
    verify_authenticated_response,
)
from storefront_client.settlement_routes import REFUND, SETTLE, SETTLE_STATUS
from storefront_client.models import (
    AgreementSettleResponse,
    RefundSettlementResponse,
    EvaluateNegotiateResponse,
    IdentitySubjectStatusResponse,
    StorefrontListingClaimResponse,
    StorefrontListingCloseResponse,
    StorefrontListingCreateResponse,
    StorefrontListingRefundResponse,
    HealthResponse,
    ListingListResponse,
    ListingSummary,
    ListingPauseResponse,
    NegotiationListResponse,
    NegotiationDetail,
    NegotiationActionResponse,
    AdminPauseResponse,
    ReleaseReservationsResponse,
    ReserveCapacityResponse,
    SettleResponse,
    SettleStatusResponse,
    SettleWaitResponse,
    StageEvent,
    StageEventListResponse,
    TimeSettingResponse,
)

#: The longest a storefront holds one stage-event read, its own bound on the read's
#: ``wait_seconds``. A longer wait is several reads.
STAGE_EVENT_WAIT_CAP_SECONDS = 30.0

logger = logging.getLogger(__name__)

#: The signed operation of every storefront's time-setting route, which acts on
#: no target.
ADMIN_TIME_OPERATION = "admin_time"

# A site's lease-end report route. The provisioning contracts declare the same
# route, which the storefronts serve; the provisioning service's tests hold the
# two equal.
LEASE_ENDED_PATH = "/api/v1/capacity/reservations/{capacity_reservation_id}/lease-ended"
LEASE_ENDED_OPERATION = "lease_ended"

#: How many recent request IDs a client remembers, so an exact retry under one
#: repeats its origin and a changed reuse is refused before it is sent.
_REMEMBERED_REQUESTS = 1024


class StorefrontClientError(Exception):
    """HTTP or protocol error from the storefront API.

    ``code`` is the refusal's body code where the storefront's answer states
    one -- ``request_in_progress`` for an exact retry its first attempt still
    holds, say -- and ``None`` otherwise.

    ``body`` is the JSON of a signed response the client refused for its
    status, set only once the publisher's signature over it verified, so a
    caller may read a refusal's detail as the storefront's own answer. It is
    ``None`` for every other error: an unsigned, unverifiable or non-JSON
    response, a response to an unauthenticated request, or a broken contract.
    """

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        code: str | None = None,
        *,
        body: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.body = body


def _body_code(text: str) -> str | None:
    """The ``code`` a refusal's JSON body states, or ``None``."""
    try:
        payload = json.loads(text)
    except ValueError:
        return None
    code = payload.get("code") if isinstance(payload, dict) else None
    return code if isinstance(code, str) else None


def _strict(model: Any, payload: Any) -> Any:
    """Parse a strict response model, reporting contract breaks as client errors."""
    try:
        return model.from_dict(payload)
    except ValueError as exc:
        raise StorefrontClientError(f"storefront response broke its contract: {exc}") from exc


def _validate_provision_terms_envelope(
    provision_terms: dict[str, Any],
) -> dict[str, Any]:
    """Validate the shared, schema-opaque negotiation envelope."""
    if not isinstance(provision_terms, dict):
        raise TypeError("provision_terms must be a mapping")
    expected = {"kind", "version", "payload"}
    actual = set(provision_terms)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise ValueError(
            "provision_terms must contain exactly kind, version, and payload "
            f"(missing={missing}, extra={extra})"
        )
    kind = provision_terms["kind"]
    version = provision_terms["version"]
    payload = provision_terms["payload"]
    if not isinstance(kind, str) or not kind.strip():
        raise ValueError("provision_terms.kind must be a non-empty string")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ValueError("provision_terms.version must be a positive integer")
    if not isinstance(payload, dict):
        raise ValueError("provision_terms.payload must be a mapping")
    return {
        "kind": kind,
        "version": version,
        "payload": dict(payload),
    }


# ---------------------------------------------------------------------------
# Request helpers shared by both clients
# ---------------------------------------------------------------------------


def _build_listings_params(
    *, limit: int, offset: int, **filters: Any
) -> dict[str, Any]:
    """Pack listing-list filter kwargs into URL params, dropping ``None`` and
    serializing booleans as the lowercase strings FastAPI expects.
    """
    params: dict[str, Any] = {"limit": limit, "offset": offset}
    for key, val in filters.items():
        if val is None:
            continue
        params[key] = "true" if val is True else "false" if val is False else val
    return params


def _require_a_retryable_expiry(
    *, request_id: str | None, selection_only: bool, escrow_expiration_unix: int | None,
) -> None:
    """An escrow opening naming a ``request_id`` states its expiry: the default,
    an hour from the call, which also replaces an expiry of ``0``, would differ
    in an exact retry, which the client refuses for changed content."""
    if request_id is not None and not selection_only and not escrow_expiration_unix:
        raise ValueError(
            "an escrow opening naming a request_id states escrow_expiration_unix, "
            "since its default expiry differs from call to call and an exact retry "
            "must carry the first call's content"
        )


def _negotiate_new_proposal(
    *,
    initial_amount: int | None,
    proposal_fields: dict[str, Any] | None,
    token: str,
    chain_name: str,
    escrow_address: str,
    escrow_expiration_unix: int | None,
    literal_fields: dict[str, Any] | None,
    rates: list[dict[str, Any]] | None,
    demands: list[dict[str, Any]] | None,
    settlement_selection: dict[str, Any] | None,
    selection_only: bool,
) -> dict[str, Any]:
    """The opening proposal ``negotiate_new`` sends.

    An escrow opening carries an Alkahest escrow carrier: chain, escrow address,
    fields, literal fields, and expiry. It must name the escrow contract it
    funds, since a storefront refuses an escrow naming none, so an opening with
    no ``escrow_address`` is refused here; the chain and expiry have development
    defaults, and the token appears only when the caller states one. A
    selection-only opening carries only ``fields`` beside its
    ``settlement_selection``: a payments or introduction mechanism has no escrow,
    and a storefront may refuse a proposal that mixes the two carriers. Stating
    an escrow parameter in a selection-only opening is refused here rather than
    silently dropped.
    """
    fields = dict(proposal_fields or {})
    if initial_amount is not None:
        fields.setdefault("amount", str(initial_amount))
    if selection_only:
        if settlement_selection is None:
            raise ValueError("a selection-only opening requires settlement_selection")
        stated = [
            name
            for name, value in (
                ("token", token),
                ("chain_name", chain_name),
                ("escrow_address", escrow_address),
                ("escrow_expiration_unix", escrow_expiration_unix),
                ("literal_fields", literal_fields),
                ("rates", rates),
                ("demands", demands),
            )
            if value not in (None, "")
        ]
        if stated:
            raise ValueError(
                "a selection-only opening carries no escrow; remove " + ", ".join(stated)
            )
        return {"fields": fields}
    if not escrow_address:
        raise ValueError(
            "an escrow opening names the escrow contract it funds; pass escrow_address, "
            "or open with selection_only=True for a mechanism with no escrow"
        )
    literals = dict(literal_fields or {})
    if token:
        literals.setdefault("token", token)
    proposal: dict[str, Any] = {
        "chain_name": chain_name or "anvil",
        "escrow_address": escrow_address,
        "fields": fields,
        "literal_fields": literals,
        "expiration_unix": escrow_expiration_unix or (injected_time.now() + 3600),
    }
    if rates is not None:
        proposal["rates"] = rates
    if demands is not None:
        proposal["demands"] = demands
    return proposal


_ROTATION_AUTHORITIES = frozenset(
    {"storefront.administrator", "storefront.service-peer"}
)


def _validate_rotation_authority(authority: str) -> str:
    if authority not in _ROTATION_AUTHORITIES:
        raise ValueError(
            "authority must be 'storefront.administrator' or 'storefront.service-peer'"
        )
    return authority


def _rotation_resource(authority: str, subject: str) -> str:
    return "/".join(
        urllib.parse.quote(component, safe="") for component in (authority, subject)
    )


# ---------------------------------------------------------------------------
# Shared base — route paths, auth, response parsing
# ---------------------------------------------------------------------------


class _StorefrontClientBase:
    def __init__(
        self,
        base_url: str,
        signer: Signer | None,
        caller_role: str | None,
        expected_publishers: TrustedIdentitySet | None,
        timeout: float,
        capture: EnvelopeCapture | None = None,
    ) -> None:
        if signer is not None and not isinstance(signer, Signer):
            raise TypeError("signer must implement market_identity.Signer")
        if signer is not None and caller_role is None:
            raise ValueError("caller_role is required when signer is configured")
        if signer is None and caller_role is not None:
            raise ValueError("caller_role requires signer")
        if signer is not None and expected_publishers is None:
            raise ValueError(
                "expected_publishers is required when signer is configured"
            )
        if signer is None and expected_publishers is not None:
            raise ValueError("expected_publishers requires signer")
        if expected_publishers is not None and not isinstance(
            expected_publishers, TrustedIdentitySet
        ):
            raise TypeError(
                "expected_publishers must be a market_identity.TrustedIdentitySet"
            )
        if (
            signer is not None
            and caller_role == "seller"
            and expected_publishers is not None
            and not expected_publishers.allows(signer.identity)
        ):
            raise ValueError("seller signer identity must be in expected_publishers")
        self._base = base_url.rstrip("/")
        self._signer = signer
        self._caller_role = caller_role
        self._expected_publishers = expected_publishers
        self._timeout = timeout
        self._capture = capture
        # Each recent request ID's signed content and origin, so an exact retry
        # under it repeats its origin and a changed reuse is refused here.
        self._signed_requests: OrderedDict[str, SignedRequest] = OrderedDict()

    def _url(self, path: str) -> str:
        return f"{self._base}{path}"

    def _signed_request(
        self,
        *,
        role: str,
        method: str,
        operation: str,
        resource: str | None,
        body: Any = EMPTY_BODY,
        query: Query = None,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> SignedRequest:
        """Sign one request, repeating a remembered request's origin.

        A ``request_id`` this client signed recently is an exact retry: it must
        carry the same content, and is sent with that request's origin, re-signed
        now. ``origin`` gives the origin of a request first signed elsewhere, such
        as one a durable outbox recorded before a restart.
        """
        if self._signer is None:
            raise ValueError("this operation requires a configured signer")
        if self._caller_role != role:
            raise ValueError(
                f"this operation requires caller_role={role!r}, "
                f"not {self._caller_role!r}"
            )
        assert self._expected_publishers is not None
        existing = self._signed_requests.get(request_id) if request_id is not None else None
        if existing is not None:
            content = None if body is EMPTY_BODY else canonical_json(body)
            context = (role, method.upper(), operation, resource, query_suffix(query), content)
            existing_context = (
                existing.role,
                existing.method,
                existing.operation,
                existing.resource,
                existing.query,
                existing.content,
            )
            if context != existing_context:
                raise ValueError("request_id was reused with changed request content")
            if existing.record.identity != self._signer.identity:
                raise ValueError("configured signer identity changed")
            if origin is not None and origin != existing.origin:
                raise ValueError("request_id was reused with a changed origin")
            origin = existing.origin
        signed = build_authenticated_request(
            signer=self._signer,
            role=role,
            method=method,
            operation=operation,
            resource=resource,
            body=body,
            query=query,
            audience=self._expected_publishers,
            request_id=request_id,
            origin=origin,
        )
        if request_id is not None:
            self._signed_requests[request_id] = signed
            self._signed_requests.move_to_end(request_id)
            while len(self._signed_requests) > _REMEMBERED_REQUESTS:
                self._signed_requests.popitem(last=False)
        return signed

    def _principal_body(self) -> dict[str, str]:
        if self._signer is None:
            raise ValueError("this operation requires a configured signer")
        return self._signer.identity.model_dump(mode="json")

    def _require_admin_rotation_operator(
        self,
        *,
        authority: str,
        principal: Identity,
        phase: str,
    ) -> None:
        if authority == "storefront.administrator" and (
            self._signer is None or self._signer.identity != principal
        ):
            raise ValueError(
                f"administrator rotation {phase} requires the client signer "
                "to match the rotation principal"
            )

    def _verify_response(
        self,
        response: httpx.Response,
        request: SignedRequest,
    ) -> None:
        if self._expected_publishers is None:
            raise StorefrontClientError(
                "authenticated responses require pinned expected_publishers"
            )
        try:
            verify_authenticated_response(
                headers=response.headers,
                expected_publishers=self._expected_publishers,
                request=request,
                status=response.status_code,
                body=response.content,
                capture=self._capture,
            )
        except StorefrontAuthenticationError as exc:
            raise StorefrontClientError(str(exc), status_code=response.status_code) from exc

    def _authenticated_payload(
        self,
        method: str,
        url: str,
        resp: httpx.Response,
        signed: SignedRequest,
        *,
        allowed_statuses: frozenset[int] = frozenset(),
    ) -> dict[str, Any]:
        """Verify a signed JSON object response and raise for its status.

        The signature is verified before the status is judged, so a refusal is
        raised only once it is known to be the storefront's.
        """
        self._verify_response(resp, signed)
        try:
            payload = resp.json()
        except ValueError as exc:
            raise StorefrontClientError(
                f"{method} {url} returned a non-JSON body", status_code=resp.status_code,
            ) from exc
        if resp.status_code not in allowed_statuses:
            self._raise_for_status(
                method, url, resp.status_code, resp.text, verified_body=payload
            )
        if not isinstance(payload, dict):
            raise StorefrontClientError(f"{method} {url} returned non-object JSON")
        return payload

    @staticmethod
    def _raise_for_status(
        method: str, url: str, status: int, text: str, *, verified_body: Any = None
    ) -> None:
        """Raise for a refused status, carrying ``verified_body`` as the error's body.

        Only a caller that has verified the response's signature over its
        parsed JSON passes ``verified_body``.
        """
        if status >= 400:
            raise StorefrontClientError(
                f"{method} {url} returned {status}: {text[:200]}",
                status_code=status,
                code=_body_code(text),
                body=verified_body,
            )


# ---------------------------------------------------------------------------
# Async client
# ---------------------------------------------------------------------------


class StorefrontClient(_StorefrontClientBase):
    """Async HTTP client for the Arkhai storefront REST API.

    Parameters
    ----------
    base_url:
        Base URL of the storefront (e.g. ``http://localhost:8001``).
    signer:
        Scheme-neutral marketplace signer used for authenticated operations.
    caller_role:
        Explicit role bound into every authenticated request. It must match the
        route's required role.
    expected_publishers:
        Required with ``signer``. Authenticated responses must carry a valid version 3
        signature from this exact one-or-two-principal trusted set.
    timeout:
        HTTP timeout in seconds.
    transport:
        Optional ``httpx.AsyncBaseTransport`` for in-process test injection.
    """

    def __init__(
        self,
        base_url: str,
        signer: Signer | None = None,
        *,
        caller_role: str | None = None,
        expected_publishers: TrustedIdentitySet | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
        capture: EnvelopeCapture | None = None,
    ) -> None:
        super().__init__(
            base_url,
            signer,
            caller_role,
            expected_publishers,
            timeout,
            capture,
        )
        self._client = httpx.AsyncClient(
            base_url=self._base,
            timeout=timeout,
            transport=transport,
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "StorefrontClient":
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.close()

    async def _authenticated_post(
        self,
        path: str,
        body: Any,
        *,
        role: str,
        operation: str,
        resource: str | None,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict[str, Any]:
        return await self.authenticated_request(
            "POST",
            path,
            role=role,
            operation=operation,
            resource=resource,
            body=body,
            request_id=request_id,
            origin=origin,
        )

    async def _authenticated_get(
        self,
        path: str,
        *,
        role: str,
        operation: str,
        resource: str | None,
        params: Query = None,
        request_id: str | None = None,
        allowed_statuses: frozenset[int] = frozenset(),
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return await self._send(
            "GET",
            path,
            role=role,
            operation=operation,
            resource=resource,
            params=params,
            request_id=request_id,
            allowed_statuses=allowed_statuses,
            timeout=timeout,
        )

    async def authenticated_request(
        self,
        method: str,
        path: str,
        *,
        role: str,
        operation: str,
        resource: str | None = None,
        body: Any = EMPTY_BODY,
        params: Query = None,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict[str, Any]:
        """Send one signed request and return its verified JSON object.

        Market-neutral transport for routes this client has no typed method for:
        the caller names the semantic ``operation`` and the ``resource`` the
        storefront binds, the identifier of the one object the operation acts
        on, or ``None`` for an operation with no target. ``params`` travel as the
        query, which the signature covers, and ``body`` is signed exactly as
        sent. The response must carry a valid publisher signature; a non-2xx
        status then raises ``StorefrontClientError`` carrying the status and, as
        ``body``, the verified JSON, so a typed method over this transport reads
        the refusal's detail.

        Sending again under the same ``request_id`` is an exact retry, signed
        afresh with the first attempt's origin, and the storefront resolves it as
        the route declares: a route that re-runs answers it from current state;
        a route that records its outcome answers it with the recorded answer
        while the outcome is retained (24 hours by default), and with a 410
        ``exact_retry_expired`` after, when the caller reads current state before
        sending a new request. A 503 ``admission_unavailable`` means nothing about
        the request was concluded: retry the same request. ``origin`` gives the
        first signing instant of a request this client did not sign itself.
        """
        return await self._send(
            method,
            path,
            role=role,
            operation=operation,
            resource=resource,
            body=body,
            params=params,
            request_id=request_id,
            origin=origin,
        )

    async def _send(
        self,
        method: str,
        path: str,
        *,
        role: str,
        operation: str,
        resource: str | None,
        body: Any = EMPTY_BODY,
        params: Query = None,
        request_id: str | None = None,
        origin: int | None = None,
        allowed_statuses: frozenset[int] = frozenset(),
        timeout: float | None = None,
    ) -> dict[str, Any]:
        signed = self._signed_request(
            role=role,
            method=method,
            operation=operation,
            resource=resource,
            body=body,
            query=params,
            request_id=request_id,
            origin=origin,
        )
        url = self._url(path)
        # The query suffix is sent exactly as it was signed, never re-encoded
        # by the HTTP library.
        resp = await self._client.request(
            signed.method,
            path + signed.query,
            content=signed.content,
            headers=signed.headers,
            timeout=self._timeout if timeout is None else timeout,
        )
        return self._authenticated_payload(
            signed.method, url, resp, signed, allowed_statuses=allowed_statuses
        )

    async def _get(self, path: str, *, params: dict | None = None) -> dict:
        url = self._url(path)
        resp = await self._client.get(path, params=params or {}, timeout=self._timeout)
        self._raise_for_status("GET", url, resp.status_code, resp.text)
        return resp.json()

    # ------------------------------------------------------------------
    # System / health
    # ------------------------------------------------------------------

    async def get_health(self) -> HealthResponse:
        """GET /health"""
        return HealthResponse.from_dict(await self._get("/health"))

    async def get_health_body(self) -> Any:
        """GET /health, its JSON as answered, with no field filled in: what tells
        a storefront's health response from another service's answer."""
        return await self._get("/health")

    def _system_status_role(self) -> str:
        """Role to assert for system status, which two callers may read.

        The route admits an administrator and a service peer, each against its
        own trusted principals, so a client asserts whichever of the two roles
        it holds. Anything else falls through to `admin` so the refusal names
        the role an operator would need.
        """
        if self._caller_role in ("admin", "service"):
            return self._caller_role
        return "admin"

    async def get_system_status(
        self,
        *,
        request_id: str | None = None,
    ) -> HealthResponse:
        """GET signed system status; a verified 503 remains inspectable, and a
        status carrying a malformed field is refused as a broken contract."""
        return _strict(
            HealthResponse,
            await self._authenticated_get(
                "/api/v1/system/status",
                role=self._system_status_role(),
                operation="admin_system_status",
                resource=None,
                request_id=request_id,
                allowed_statuses=frozenset({503}),
            ),
        )

    async def get_events(
        self,
        *,
        since_id: int = 0,
        limit: int = 100,
        stage: str | None = None,
        listing_id: str | None = None,
        negotiation_id: str | None = None,
        wait_seconds: float = 0.0,
        request_id: str | None = None,
    ) -> StageEventListResponse:
        """GET /api/v1/system/events through admin authentication.

        With ``wait_seconds``, the storefront holds a page that would be empty
        until a matching event is written or the wait ends, and refuses a wait
        past ``STAGE_EVENT_WAIT_CAP_SECONDS``.
        """
        params: dict[str, Any] = {
            "since_id": since_id,
            "limit": limit,
            "stream": "false",
        }
        if stage is not None:
            params["stage"] = stage
        if listing_id is not None:
            params["listing_id"] = listing_id
        if negotiation_id is not None:
            params["negotiation_id"] = negotiation_id
        if wait_seconds:
            params["wait_seconds"] = str(wait_seconds)
        return StageEventListResponse.from_dict(
            await self._authenticated_get(
                "/api/v1/system/events",
                params=params,
                role="admin",
                operation="admin_system_events",
                resource=None,
                request_id=request_id,
                timeout=wait_seconds + 10.0 if wait_seconds else None,
            )
        )

    async def wait_for_stage_event(
        self,
        stage: str,
        event: str,
        *,
        listing_id: str | None = None,
        negotiation_id: str | None = None,
        since_id: int = 0,
        timeout: float = 30.0,
    ) -> StageEvent:
        """Read GET /api/v1/system/events, held, until a matching event appears.

        Pass ``since_id`` to ignore events older than that id — useful
        when waiting for the *next* matching event after triggering an
        action. Snapshot ``max(e.id for e in get_events().events)``
        before the trigger, then pass it here.

        Raises TimeoutError if the event is not seen within *timeout* seconds.
        """
        import time as _time

        deadline = _time.monotonic() + timeout
        cursor = since_id
        while (remaining := deadline - _time.monotonic()) > 0:
            result = await self.get_events(
                since_id=cursor,
                limit=100,
                stage=stage,
                listing_id=listing_id,
                negotiation_id=negotiation_id,
                wait_seconds=min(remaining, STAGE_EVENT_WAIT_CAP_SECONDS),
            )
            for ev in result.events:
                cursor = max(cursor, ev.id)
                if ev.stage == stage and ev.event == event:
                    return ev
        raise TimeoutError(
            f"Stage event stage={stage!r} event={event!r} "
            f"listing_id={listing_id!r} not seen within {timeout}s "
            f"(since_id={since_id})"
        )

    # ------------------------------------------------------------------
    # Listings API (GET endpoints unauthenticated; admin writes use authentication)
    # ------------------------------------------------------------------

    async def list_listings(
        self,
        *,
        status: str | None = None,
        paused: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ListingListResponse:
        """GET /api/v1/listings — local resource enumeration.

        Discovery filters (gpu_model, region, token, etc.) moved to
        registries with milestone (a1b); query a registry's
        ``/filter-spec`` and ``/listings`` for those.
        """
        params = _build_listings_params(
            status=status,
            paused=paused,
            limit=limit,
            offset=offset,
        )
        return ListingListResponse.from_dict(
            await self._get("/api/v1/listings", params=params)
        )

    async def get_listing(self, listing_id: str) -> ListingSummary:
        """GET /api/v1/listings/{listing_id}"""
        return ListingSummary.from_dict(
            await self._get(f"/api/v1/listings/{listing_id}")
        )

    async def pause_listing(
        self,
        listing_id: str,
        *,
        request_id: str | None = None,
    ) -> ListingPauseResponse:
        """POST /api/v1/listings/{listing_id}/pause."""
        return ListingPauseResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/listings/{listing_id}/pause",
                {},
                role="admin",
                operation="admin_pause_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    async def resume_listing(
        self,
        listing_id: str,
        *,
        request_id: str | None = None,
    ) -> ListingPauseResponse:
        """POST /api/v1/listings/{listing_id}/resume."""
        return ListingPauseResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/listings/{listing_id}/resume",
                {},
                role="admin",
                operation="admin_resume_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    # ------------------------------------------------------------------
    # Negotiations API
    # ------------------------------------------------------------------

    async def list_negotiations(
        self,
        listing_id: str,
        *,
        terminal_state: str | None = None,
        buyer_principal: Identity | None = None,
        limit: int = 50,
        offset: int = 0,
        request_id: str | None = None,
    ) -> NegotiationListResponse:
        """GET /api/v1/listings/{listing_id}/negotiations through admin authentication."""
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if terminal_state is not None:
            params["terminal_state"] = terminal_state
        if buyer_principal is not None:
            if not isinstance(buyer_principal, Identity):
                raise TypeError("buyer_principal must be a market_identity.Identity")
            params["buyer_scheme"] = buyer_principal.scheme.value
            params["buyer_identifier"] = buyer_principal.identifier
        return NegotiationListResponse.from_dict(
            await self._authenticated_get(
                f"/api/v1/listings/{listing_id}/negotiations",
                params=params,
                role="admin",
                operation="admin_list_negotiations",
                resource=listing_id,
                request_id=request_id,
            )
        )

    async def get_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        *,
        request_id: str | None = None,
    ) -> NegotiationDetail:
        """GET one negotiation through admin authentication."""
        resource = f"{listing_id}/negotiations/{neg_id}"
        return NegotiationDetail.from_dict(
            await self._authenticated_get(
                f"/api/v1/listings/{resource}",
                role="admin",
                operation="admin_get_negotiation",
                resource=resource,
                request_id=request_id,
            )
        )

    async def advance_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        *,
        action: str,
        proposal: dict[str, Any] | None = None,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> NegotiationActionResponse:
        """POST /api/v1/listings/{listing_id}/negotiations/{neg_id}/advance  (admin key)"""
        body: dict[str, Any] = {"action": action}
        if proposal is not None:
            body["proposal"] = proposal
        if reason is not None:
            body["reason"] = reason
        return NegotiationActionResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/listings/{listing_id}/negotiations/{neg_id}/advance",
                body,
                role="admin",
                operation="admin_advance_negotiation",
                resource=f"{listing_id}/{neg_id}",
                request_id=request_id,
            )
        )

    async def force_accept_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        *,
        amount: int,
        request_id: str | None = None,
    ) -> NegotiationActionResponse:
        """POST /api/v1/listings/{listing_id}/negotiations/{neg_id}/force-accept  (admin key)"""
        return NegotiationActionResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/listings/{listing_id}/negotiations/{neg_id}/force-accept",
                # Decimal-digit string: this body is canonicalized for
                # signing, and an 18-decimal amount has no JSON number
                # form. The route parses either.
                {"amount": str(int(amount))},
                role="admin",
                operation="admin_force_accept_negotiation",
                resource=f"{listing_id}/{neg_id}",
                request_id=request_id,
            )
        )

    # ------------------------------------------------------------------
    # Admin API
    # ------------------------------------------------------------------

    async def admin_pause(
        self,
        *,
        request_id: str | None = None,
    ) -> AdminPauseResponse:
        """POST /api/v1/admin/pause."""
        return AdminPauseResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/admin/pause",
                {},
                role="admin",
                operation="admin_pause",
                resource=None,
                request_id=request_id,
            )
        )

    async def set_time(
        self,
        now: int,
        *,
        request_id: str | None = None,
    ) -> TimeSettingResponse:
        """POST /api/v1/admin/time: set an injected storefront to ``now``.

        ``now`` is sent as given, Unix seconds; the storefront refuses anything
        but an integer instant (422 ``invalid_time``) and an instant earlier
        than its own (409 ``time_moves_forward``), raised as
        :class:`StorefrontClientError`. A wall-time storefront serves no such
        route. The request is signed at this process's instant, which the
        storefront admits outside the signing skew for this operation alone.
        """
        return TimeSettingResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/admin/time",
                {"now": now},
                role="admin",
                operation=ADMIN_TIME_OPERATION,
                resource=None,
                request_id=request_id,
            )
        )

    async def admin_pause_lifecycle_loops(
        self,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/pause.

        Holds or releases the timer loops only. The storefront's trading pause
        is a separate control on /admin/pause; neither implies the other.
        """
        return await self._authenticated_post(
            "/api/v1/admin/lifecycle/pause",
            {},
            role="admin",
            operation="admin_pause_lifecycle_loops",
            resource=None,
            request_id=request_id,
        )

    async def admin_resume_lifecycle_loops(
        self,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/resume.

        Holds or releases the timer loops only. The storefront's trading pause
        is a separate control on /admin/resume; neither implies the other.
        """
        return await self._authenticated_post(
            "/api/v1/admin/lifecycle/resume",
            {},
            role="admin",
            operation="admin_resume_lifecycle_loops",
            resource=None,
            request_id=request_id,
        )

    async def admin_run_lifecycle_cycle(
        self,
        loop: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/{loop}/run-cycle.

        Run one cycle of a paused loop and return what that cycle reports.
        `loop` is the loop's route name -- `deal-servicing`,
        `delivery-recovery`, `payment-reconciliation`, `settlement-servicing`,
        `site-projections`, `capacity-events`, `publication`. The route
        calls the operation the timer was already invoking, so a caller
        advances production behaviour rather than a test-only path.

        `admin_dry_run_lifecycle_cycle` reports what a cycle would do for the
        loops that support it, so a caller can assert the cause before
        committing to the effect.
        """
        return await self._authenticated_post(
            f"/api/v1/admin/lifecycle/{loop}/run-cycle",
            {},
            role="admin",
            operation="admin_run_lifecycle_cycle",
            resource=loop,
            request_id=request_id,
        )

    async def admin_dry_run_lifecycle_cycle(
        self,
        loop: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/{loop}/dry-run.

        Report what one cycle of a paused loop would do, without doing any of
        it. Supported by `capacity-events`, whose deltas close and reopen
        derived listings: the dry run names the pending events so a caller can
        check the cause before advancing. Also supported by `publication`, whose
        dry run reports every publish, refresh, close, reopen, and hold the
        next cycle would perform, with its reason.
        """
        return await self._authenticated_post(
            f"/api/v1/admin/lifecycle/{loop}/dry-run",
            {},
            role="admin",
            operation="admin_dry_run_lifecycle_cycle",
            resource=loop,
            request_id=request_id,
        )

    async def admin_refresh_site_projections(
        self,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/capacity/projections/refresh.

        Pull every site-authority projection now instead of waiting out the
        poller interval, and return the per-site load state. A caller that has
        just declared capacity at the site authority uses this rather than
        sleeping: the response says whether the pull actually landed.
        """
        return await self._authenticated_post(
            "/api/v1/admin/capacity/projections/refresh",
            {},
            role="admin",
            operation="admin_refresh_site_projections",
            resource=None,
            request_id=request_id,
        )

    async def admin_resume(
        self,
        *,
        request_id: str | None = None,
    ) -> AdminPauseResponse:
        """POST /api/v1/admin/resume."""
        return AdminPauseResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/admin/resume",
                {},
                role="admin",
                operation="admin_resume",
                resource=None,
                request_id=request_id,
            )
        )

    async def admin_initiate_identity_rotation(
        self,
        *,
        authority: str,
        subject: str,
        current_signer: Signer,
        replacement_signer: Signer,
        nonce: str,
        overlap_seconds: int,
        expires_at: int,
        request_id: str | None = None,
    ) -> IdentitySubjectStatusResponse:
        """Apply one canonical rotation carrying both possession proofs."""
        authority = _validate_rotation_authority(authority)
        self._require_admin_rotation_operator(
            authority=authority,
            principal=current_signer.identity,
            phase="initiation",
        )
        rotation = sign_rotation(
            current_signer=current_signer,
            replacement_signer=replacement_signer,
            intent=RotationIntent(
                current=current_signer.identity,
                replacement=replacement_signer.identity,
                subject=subject,
                authority=authority,
                nonce=nonce,
                overlap_seconds=overlap_seconds,
                expires_at=expires_at,
            ),
        )
        return IdentitySubjectStatusResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/admin/identity/rotations",
                rotation.model_dump(mode="json"),
                role="admin",
                operation="admin_rotate_identity",
                resource=_rotation_resource(authority, subject),
                request_id=request_id,
            )
        )

    async def admin_complete_identity_rotation(
        self,
        *,
        rotation: RotationRequest,
        request_id: str | None = None,
    ) -> IdentitySubjectStatusResponse:
        """Retire the old principal from an applied two-proof rotation."""
        if not isinstance(rotation, RotationRequest):
            raise TypeError("rotation must be a market_identity.RotationRequest")
        intent = rotation.intent
        authority = _validate_rotation_authority(intent.authority)
        self._require_admin_rotation_operator(
            authority=authority,
            principal=intent.replacement,
            phase="completion",
        )
        body = {
            "authority": authority,
            "subject": intent.subject,
            "rotation_nonce": intent.nonce,
            "principal": intent.current.model_dump(mode="json"),
        }
        return IdentitySubjectStatusResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/admin/identity/retirements",
                body,
                role="admin",
                operation="admin_retire_identity",
                resource=_rotation_resource(authority, intent.subject),
                request_id=request_id,
            )
        )

    async def admin_get_identity_status(
        self,
        *,
        authority: str,
        subject: str,
        request_id: str | None = None,
    ) -> IdentitySubjectStatusResponse:
        """Inspect current and retired bindings for one identity subject."""
        authority = _validate_rotation_authority(authority)
        params = {"authority": authority, "subject": subject}
        return IdentitySubjectStatusResponse.from_dict(
            await self._authenticated_get(
                "/api/v1/admin/identity/status",
                params=params,
                role="admin",
                operation="admin_identity_status",
                resource=None,
                request_id=request_id,
            )
        )

    async def admin_interrupt_deal(
        self,
        escrow_uid: str,
        *,
        reason: str = "operator_interruption",
        interrupted_at_utc: str | None = None,
        interruption_kind: str | None = None,
        operation_key: str | None = None,
        dry_run: bool = False,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Interrupt an active interruptible deal through the admin control plane."""
        body: dict[str, Any] = {"reason": reason, "dry_run": dry_run}
        if interruption_kind is not None:
            body["interruption_kind"] = interruption_kind
        if operation_key is not None:
            body["operation_key"] = operation_key
        if interrupted_at_utc is not None:
            body["interrupted_at_utc"] = interrupted_at_utc
        return await self._authenticated_post(
            f"/api/v1/admin/deals/{escrow_uid}/interrupt",
            body,
            role="admin",
            operation="admin_interrupt_deal",
            resource=escrow_uid,
            request_id=request_id,
        )

    async def admin_reserve_capacity(
        self,
        *,
        required_attributes: dict[str, Any],
        listing_id: str | None = None,
        escrow_uid: str | None = None,
        request_id: str | None = None,
    ) -> ReserveCapacityResponse:
        """POST /api/v1/admin/portfolio/reservations."""
        body = {
            "required_attributes": required_attributes,
            "listing_id": listing_id,
            "escrow_uid": escrow_uid,
        }
        return ReserveCapacityResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/admin/portfolio/reservations",
                body,
                role="admin",
                operation="admin_reserve_capacity",
                resource=None,
                request_id=request_id,
            )
        )

    async def admin_release_reservations(
        self,
        *,
        request_id: str | None = None,
    ) -> ReleaseReservationsResponse:
        """POST /api/v1/admin/portfolio/release-reservations."""
        return ReleaseReservationsResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/admin/portfolio/release-reservations",
                {},
                role="admin",
                operation="admin_release_reservations",
                resource=None,
                request_id=request_id,
            )
        )

    async def notify_capacity_released(
        self,
        capacity_reservation_id: str,
        *,
        site_id: str,
        resource_id: str | None = None,
        provider_lease_id: str | None = None,
        released_at: str | None = None,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict:
        """Post a service-authenticated capacity release callback.

        After an uncertain acknowledgement, send the same notification again
        under the same ``request_id`` and ``origin``, the instant it was first
        signed: the route re-runs on an exact retry, so a resend hours later,
        re-signed, is dispatched again and converges on the released
        reservation. A changed reuse of a remembered ``request_id`` is refused
        locally.

        Deal-scoped event from the capacity side: the reservation's lease
        ended and its capacity returned to the pool. The provisioning
        service delivers it point-to-point to the deal's owning storefront,
        retrying from its durable event store until the storefront
        acknowledges it.
        """
        body: dict = {
            "capacity_reservation_id": capacity_reservation_id,
            "site_id": site_id,
        }
        if resource_id is not None:
            body["resource_id"] = resource_id
        if provider_lease_id is not None:
            body["provider_lease_id"] = provider_lease_id
        if released_at is not None:
            body["released_at"] = released_at
        return await self._authenticated_post(
            "/api/v1/admin/fulfillment/events/capacity-released",
            body,
            role="service",
            operation="fulfillment_capacity_released",
            resource=capacity_reservation_id,
            request_id=request_id,
            origin=origin,
        )

    async def report_lease_ended(
        self,
        capacity_reservation_id: str,
        report: dict[str, Any],
        *,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict[str, Any]:
        """Post a site's signed lease-end report to the storefront's
        lease-ended callback, ``POST
        /api/v1/capacity/reservations/{capacity_reservation_id}/lease-ended``.

        ``report`` is the signed report as the site signed it — its JSON
        object of ``payload``, ``signer`` and ``proof`` — sent exactly as
        given. The storefront binds the reported reservation and site to
        ``capacity_reservation_id`` and the calling service peer, and verifies
        the site's proof over the payload before it records the report against
        a deal. The answer is the storefront's verified JSON object, whose
        shape its domain declares for a recorded report, and ``{"status":
        "no_deal"}`` for a reservation no deal holds; a storefront that does
        not take reports answers 404, 405 or 501, or ``{"status":
        "unsupported"}``.

        The route re-runs on an exact retry, and a report is recognised by its
        event, so a report resent under the same ``request_id`` and ``origin``
        after an uncertain acknowledgement converges on the end already
        recorded. A changed reuse of a remembered ``request_id`` is refused
        locally.
        """
        return await self._authenticated_post(
            LEASE_ENDED_PATH.format(capacity_reservation_id=capacity_reservation_id),
            report,
            role="service",
            operation=LEASE_ENDED_OPERATION,
            resource=capacity_reservation_id,
            request_id=request_id,
            origin=origin,
        )

    async def evaluate_negotiate(
        self,
        listing_id: str,
        *,
        buyer_principal: Identity,
        provision_terms: dict[str, Any],
        proposal: dict[str, Any] | None = None,
        settlement_selection: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> EvaluateNegotiateResponse:
        """POST /api/v1/admin/listings/{listing_id}/evaluate-negotiate.

        Previews the opening ``negotiate_new`` would send — the same buyer
        principal, provision terms, proposal, and settlement selection —
        through the storefront's negotiation runtime, creating no thread,
        hold, or artifact. ``refused`` is true when the opening would be
        refused; ``would_negotiate`` is false when it would not proceed past
        round zero.
        """
        if not isinstance(buyer_principal, Identity):
            raise TypeError("buyer_principal must be a market_identity.Identity")
        body: dict[str, Any] = {
            "buyer_principal": buyer_principal.model_dump(mode="json"),
            "provision_terms": _validate_provision_terms_envelope(provision_terms),
            "proposal": proposal,
            "settlement_selection": settlement_selection,
        }
        return EvaluateNegotiateResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/admin/listings/{listing_id}/evaluate-negotiate",
                body,
                role="admin",
                operation="admin_evaluate_negotiation",
                resource=listing_id,
                request_id=request_id,
            )
        )

    async def create_listing(
        self,
        *,
        listing_resource: dict[str, Any],
        capacity_source: dict[str, Any],
        accepted_escrows: list[dict[str, Any]] | None = None,
        settlements: list[dict[str, Any]] | None = None,
        settlement_options: list[dict[str, Any]] | None = None,
        settlement_config: dict[str, Any] | None = None,
        demands: list[dict[str, Any]] | None = None,
        max_duration_seconds: int | None = None,
        paused: bool = False,
        request_id: str | None = None,
    ) -> StorefrontListingCreateResponse:
        """Create a listing through the seller-authenticated contract."""
        body = {
            "listing_resource": listing_resource,
            "capacity_source": capacity_source,
            "accepted_escrows": accepted_escrows or [],
            "settlements": settlements or [],
            "settlement_options": settlement_options or [],
            "settlement_config": settlement_config,
            "demands": demands or [],
            "max_duration_seconds": max_duration_seconds,
            "paused": paused,
        }
        return StorefrontListingCreateResponse.from_dict(
            await self._authenticated_post(
                "/api/v1/listings/create",
                body,
                role="seller",
                operation="create_listing",
                resource=None,
                request_id=request_id,
            )
        )

    async def close_listing(
        self,
        listing_id: str,
        *,
        request_id: str | None = None,
    ) -> StorefrontListingCloseResponse:
        """POST /api/v1/listings/{listing_id}/close."""
        return StorefrontListingCloseResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/listings/{listing_id}/close",
                EMPTY_BODY,
                role="seller",
                operation="close_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    async def refund_listing(
        self,
        *,
        listing_id: str,
        buyer_principal: Identity,
        buyer_evm_address: str,
        amount: str | int | None = None,
        token: str | None = None,
        request_id: str | None = None,
    ) -> StorefrontListingRefundResponse:
        """POST /api/v1/listings/{listing_id}/refund."""
        if not isinstance(buyer_principal, Identity):
            raise TypeError("buyer_principal must be a market_identity.Identity")
        body: dict[str, Any] = {
            "buyer_principal": buyer_principal.model_dump(mode="json"),
            "buyer_evm_address": buyer_evm_address,
            "amount": amount,
            "token": token,
        }
        return StorefrontListingRefundResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/listings/{listing_id}/refund",
                body,
                role="seller",
                operation="refund_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    async def claim_listing(
        self,
        *,
        listing_id: str,
        escrow_uid: str,
        fulfillment_uid: str,
        request_id: str | None = None,
    ) -> StorefrontListingClaimResponse:
        """POST /api/v1/listings/{listing_id}/claim."""
        body: dict[str, Any] = {
            "escrow_uid": escrow_uid,
            "claimant_principal": self._principal_body(),
            "fulfillment_uid": fulfillment_uid,
        }
        return StorefrontListingClaimResponse.from_dict(
            await self._authenticated_post(
                f"/api/v1/listings/{listing_id}/claim",
                body,
                role="seller",
                operation="claim_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    # ------------------------------------------------------------------
    # Buyer protocol — negotiate / settle
    # The request's signature binds the exact body sent and its request context.
    # ------------------------------------------------------------------

    async def negotiate_new(
        self,
        *,
        listing_id: str,
        initial_amount: int | None,
        provision_terms: dict[str, Any],
        buyer_agent_url: str = "",
        token: str = "",
        chain_name: str = "",
        escrow_address: str = "",
        escrow_expiration_unix: int | None = None,
        proposal_fields: dict[str, Any] | None = None,
        literal_fields: dict[str, Any] | None = None,
        rates: list[dict[str, Any]] | None = None,
        demands: list[dict[str, Any]] | None = None,
        settlement_selection: dict[str, Any] | None = None,
        selection_only: bool = False,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/negotiate/new through the buyer contract.

        ``provision_terms`` is the required versioned domain envelope. The
        shared client validates only its generic shape and never constructs or
        interprets a domain payload. ``initial_amount`` is the absolute opening
        amount for scalar escrows; amountless exact escrows can pass
        ``initial_amount=None`` with explicit ``literal_fields`` / ``rates``.
        An escrow opening must name its ``escrow_address``; ``ValueError``
        otherwise. ``selection_only=True`` opens with a ``settlement_selection``
        and no escrow carrier, as a payments or introduction buyer does.

        A ``request_id`` makes a repeated call an exact retry, which must carry
        the first call's content. An escrow opening's expiry defaults to an
        hour from the call, which differs from call to call, so an escrow
        opening naming a ``request_id`` must state ``escrow_expiration_unix``;
        ``ValueError`` otherwise.
        """
        _require_a_retryable_expiry(
            request_id=request_id,
            selection_only=selection_only,
            escrow_expiration_unix=escrow_expiration_unix,
        )
        proposal = _negotiate_new_proposal(
            initial_amount=initial_amount,
            proposal_fields=proposal_fields,
            token=token,
            chain_name=chain_name,
            escrow_address=escrow_address,
            escrow_expiration_unix=escrow_expiration_unix,
            literal_fields=literal_fields,
            rates=rates,
            demands=demands,
            settlement_selection=settlement_selection,
            selection_only=selection_only,
        )
        body = {
            "listing_id": listing_id,
            "buyer_principal": self._principal_body(),
            "provision_terms": _validate_provision_terms_envelope(
                provision_terms,
            ),
            "proposal": proposal,
            "settlement_selection": settlement_selection,
            "buyer_agent_url": buyer_agent_url,
        }
        return await self._authenticated_post(
            "/api/v1/negotiate/new",
            body,
            role="buyer",
            operation="negotiate_new",
            resource=listing_id,
            request_id=request_id,
        )

    async def negotiate_continue(
        self,
        neg_id: str,
        *,
        action: str,
        proposal: dict[str, Any] | None = None,
        settlement_selection: dict[str, Any] | None = None,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/negotiate/{neg_id}.

        ``proposal`` is the full EscrowProposal-shaped dict for ``counter``;
        omitted for ``accept`` / ``exit``. ``fields["amount"]`` carries the
        buyer's absolute new listing_resource in base units.
        """
        body: dict[str, Any] = {
            "action": action,
            "buyer_principal": self._principal_body(),
            "proposal": proposal,
            "settlement_selection": settlement_selection,
            "reason": reason,
        }
        return await self._authenticated_post(
            f"/api/v1/negotiate/{neg_id}",
            body,
            role="buyer",
            operation="negotiate_continue",
            resource=neg_id,
            request_id=request_id,
        )

    async def settle_evm(
        self,
        escrow_uid: str,
        *,
        negotiation_id: str,
        buyer_evm_address: str,
        request_id: str | None = None,
    ) -> SettleResponse:
        """POST /api/v1/settle/{escrow_uid} for an EVM settlement mechanism.

        ``buyer_evm_address`` is the selected EVM settlement-effect address; it
        is deliberately distinct from the signer-owned marketplace principal.
        The SSH key and chain are negotiated terms the storefront reads from the
        accepted negotiation, so settlement does not restate them.
        Agreement-settled mechanisms use ``settle_agreement`` instead.
        """
        body: dict[str, Any] = {
            "negotiation_id": negotiation_id,
            "buyer_principal": self._principal_body(),
            "buyer_evm_address": buyer_evm_address,
        }
        return SettleResponse.from_dict(
            await self._authenticated_post(
                SETTLE.path(escrow_uid),
                body,
                role=SETTLE.role,
                operation=SETTLE.operation,
                resource=escrow_uid,
                request_id=request_id,
            )
        )

    async def settle_agreement(
        self,
        negotiation_id: str,
        *,
        request_id: str | None = None,
    ) -> AgreementSettleResponse:
        """POST /api/v1/settle/{negotiation_id} for a mechanism that settles from the Agreement.

        The request carries only the negotiation and the buyer principal; the
        storefront reads every term from the accepted Agreement. A ``pending``
        status with ``retryable`` set means no payment evidence exists yet.
        """
        body: dict[str, Any] = {
            "negotiation_id": negotiation_id,
            "buyer_principal": self._principal_body(),
        }
        return _strict(AgreementSettleResponse,
            await self._authenticated_post(
                SETTLE.path(negotiation_id),
                body,
                role=SETTLE.role,
                operation=SETTLE.operation,
                resource=negotiation_id,
                request_id=request_id,
            )
        )

    async def refund_settlement(
        self,
        negotiation_id: str,
        *,
        request_id: str | None = None,
    ) -> RefundSettlementResponse:
        """POST /api/v1/settlements/{negotiation_id}/refund as the seller.

        Reverses the deal's still-held payment and records it refunded so
        delivery cannot start. Only the seller may refund.
        """
        return _strict(RefundSettlementResponse,
            await self._authenticated_post(
                REFUND.path(negotiation_id),
                EMPTY_BODY,
                role=REFUND.role,
                operation=REFUND.operation,
                resource=negotiation_id,
                request_id=request_id,
            )
        )

    async def get_settle_status(
        self,
        escrow_uid: str,
        *,
        request_id: str | None = None,
    ) -> SettleStatusResponse:
        """GET /api/v1/settle/{escrow_uid}/status through buyer authentication."""
        return SettleStatusResponse.from_dict(
            await self._authenticated_get(
                SETTLE_STATUS.path(escrow_uid),
                role=SETTLE_STATUS.role,
                operation=SETTLE_STATUS.operation,
                resource=escrow_uid,
                request_id=request_id,
            )
        )

    async def wait_for_settlement(
        self,
        escrow_uid: str,
        *,
        timeout: float = 60.0,
        request_id: str | None = None,
    ) -> SettleWaitResponse:
        """GET /api/v1/admin/settle/{escrow_uid}/wait — long-poll (admin).

        Single server-side long-poll: the storefront blocks internally until the
        settlement job reaches ``ready`` or ``failed``, or until *timeout* seconds
        elapse. Returns immediately if the job is already terminal.

        Callers must check ``result.ready`` and ``result.status``:
        - ``ready=True, status="ready"`` — provisioning complete, credentials available
        - ``ready=True, status="failed"`` — provisioning failed
        - ``ready=False`` — timed out before reaching a terminal state

        Raises ``StorefrontClientError`` on non-2xx responses.
        """
        timeout_value = str(timeout)
        return SettleWaitResponse.from_dict(
            await self._authenticated_get(
                f"/api/v1/admin/settle/{escrow_uid}/wait",
                params={"timeout": timeout_value},
                role="admin",
                operation="admin_settle_wait",
                resource=escrow_uid,
                request_id=request_id,
                timeout=timeout + 10.0,
            )
        )

    async def verify_settle(
        self,
        escrow_uid: str,
        *,
        negotiation_id: str,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/admin/settle/{escrow_uid}/verify.

        Reads the escrow from chain and confirms it matches the settlement
        plan the accepted negotiation ``negotiation_id`` committed, as settle
        verifies it. Returns dict with valid=True/False and reason on failure.
        No DB writes.
        """
        body = {"negotiation_id": negotiation_id}
        return await self._authenticated_post(
            f"/api/v1/admin/settle/{escrow_uid}/verify",
            body,
            role="admin",
            operation="admin_verify_settlement",
            resource=escrow_uid,
            request_id=request_id,
        )

    async def evaluate_settle(
        self,
        escrow_uid: str,
        *,
        listing_id: str,
        ssh_public_key: str = "",
        duration_seconds: int = 3600,
        negotiation_id: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/admin/settle/{escrow_uid}/evaluate.

        Previews the fulfillment settle would start, without chain reads, DB
        writes, or provisioning calls. Pass the ``negotiation_id`` settle will
        name: when its acceptance holds capacity, settle commits that hold and
        the preview reports it. Returns would_submit, host_id, and
        required_attributes; it names no guest, which provisioning names from
        the reservation settle commits.
        """
        body = {
            "listing_id": listing_id,
            "ssh_public_key": ssh_public_key,
            "duration_seconds": duration_seconds,
            "negotiation_id": negotiation_id,
        }
        return await self._authenticated_post(
            f"/api/v1/admin/settle/{escrow_uid}/evaluate",
            body,
            role="admin",
            operation="admin_evaluate_settlement",
            resource=escrow_uid,
            request_id=request_id,
        )


# ---------------------------------------------------------------------------
# Sync client
# ---------------------------------------------------------------------------


class SyncStorefrontClient(_StorefrontClientBase):
    """Synchronous HTTP client for the Arkhai storefront REST API.

    Identical method signatures to ``StorefrontClient`` but blocking.
    Suitable for synchronous CLI commands, smoke tests, and scripts.

    Parameters
    ----------
    base_url:
        Base URL of the storefront.
    signer:
        Scheme-neutral marketplace signer used for authenticated operations.
    caller_role:
        Explicit role bound into every authenticated request.
    expected_publishers:
        Required with ``signer``; pins version 3 responses to one or two publishers, and is the audience of every request.
    timeout:
        HTTP timeout in seconds.
    transport:
        Optional ``httpx.BaseTransport`` for in-process test injection.
    """

    def __init__(
        self,
        base_url: str,
        signer: Signer | None = None,
        *,
        caller_role: str | None = None,
        expected_publishers: TrustedIdentitySet | None = None,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        capture: EnvelopeCapture | None = None,
    ) -> None:
        super().__init__(
            base_url,
            signer,
            caller_role,
            expected_publishers,
            timeout,
            capture,
        )
        self._client = httpx.Client(
            base_url=self._base,
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SyncStorefrontClient":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def _authenticated_post(
        self,
        path: str,
        body: Any,
        *,
        role: str,
        operation: str,
        resource: str | None,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict[str, Any]:
        return self.authenticated_request(
            "POST",
            path,
            role=role,
            operation=operation,
            resource=resource,
            body=body,
            request_id=request_id,
            origin=origin,
        )

    def _authenticated_get(
        self,
        path: str,
        *,
        role: str,
        operation: str,
        resource: str | None,
        params: Query = None,
        request_id: str | None = None,
        allowed_statuses: frozenset[int] = frozenset(),
        timeout: float | None = None,
    ) -> dict[str, Any]:
        return self._send(
            "GET",
            path,
            role=role,
            operation=operation,
            resource=resource,
            params=params,
            request_id=request_id,
            allowed_statuses=allowed_statuses,
            timeout=timeout,
        )

    def authenticated_request(
        self,
        method: str,
        path: str,
        *,
        role: str,
        operation: str,
        resource: str | None = None,
        body: Any = EMPTY_BODY,
        params: Query = None,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict[str, Any]:
        """Send one signed request and return its verified JSON object.

        Market-neutral transport for routes this client has no typed method for:
        the caller names the semantic ``operation`` and the ``resource`` the
        storefront binds, the identifier of the one object the operation acts
        on, or ``None`` for an operation with no target. ``params`` travel as the
        query, which the signature covers, and ``body`` is signed exactly as
        sent. The response must carry a valid publisher signature; a non-2xx
        status then raises ``StorefrontClientError`` carrying the status and, as
        ``body``, the verified JSON, so a typed method over this transport reads
        the refusal's detail.

        Sending again under the same ``request_id`` is an exact retry, signed
        afresh with the first attempt's origin, and the storefront resolves it as
        the route declares: a route that re-runs answers it from current state;
        a route that records its outcome answers it with the recorded answer
        while the outcome is retained (24 hours by default), and with a 410
        ``exact_retry_expired`` after, when the caller reads current state before
        sending a new request. A 503 ``admission_unavailable`` means nothing about
        the request was concluded: retry the same request. ``origin`` gives the
        first signing instant of a request this client did not sign itself.
        """
        return self._send(
            method,
            path,
            role=role,
            operation=operation,
            resource=resource,
            body=body,
            params=params,
            request_id=request_id,
            origin=origin,
        )

    def _send(
        self,
        method: str,
        path: str,
        *,
        role: str,
        operation: str,
        resource: str | None,
        body: Any = EMPTY_BODY,
        params: Query = None,
        request_id: str | None = None,
        origin: int | None = None,
        allowed_statuses: frozenset[int] = frozenset(),
        timeout: float | None = None,
    ) -> dict[str, Any]:
        signed = self._signed_request(
            role=role,
            method=method,
            operation=operation,
            resource=resource,
            body=body,
            query=params,
            request_id=request_id,
            origin=origin,
        )
        url = self._url(path)
        # The query suffix is sent exactly as it was signed, never re-encoded
        # by the HTTP library.
        resp = self._client.request(
            signed.method,
            path + signed.query,
            content=signed.content,
            headers=signed.headers,
            timeout=self._timeout if timeout is None else timeout,
        )
        return self._authenticated_payload(
            signed.method, url, resp, signed, allowed_statuses=allowed_statuses
        )

    def _get(self, path: str, *, params: dict | None = None) -> dict:
        url = self._url(path)
        resp = self._client.get(path, params=params or {}, timeout=self._timeout)
        self._raise_for_status("GET", url, resp.status_code, resp.text)
        return resp.json()

    # ------------------------------------------------------------------
    # System / health
    # ------------------------------------------------------------------

    def get_health(self) -> HealthResponse:
        """GET /health"""
        return HealthResponse.from_dict(self._get("/health"))

    def get_health_body(self) -> Any:
        """GET /health, its JSON as answered, with no field filled in: what tells
        a storefront's health response from another service's answer."""
        return self._get("/health")

    def _system_status_role(self) -> str:
        """Role to assert for system status, which two callers may read.

        The route admits an administrator and a service peer, each against its
        own trusted principals, so a client asserts whichever of the two roles
        it holds. Anything else falls through to `admin` so the refusal names
        the role an operator would need.
        """
        if self._caller_role in ("admin", "service"):
            return self._caller_role
        return "admin"

    def get_system_status(
        self,
        *,
        request_id: str | None = None,
    ) -> HealthResponse:
        """GET signed system status; a verified 503 remains inspectable, and a
        status carrying a malformed field is refused as a broken contract."""
        return _strict(
            HealthResponse,
            self._authenticated_get(
                "/api/v1/system/status",
                role=self._system_status_role(),
                operation="admin_system_status",
                resource=None,
                request_id=request_id,
                allowed_statuses=frozenset({503}),
            ),
        )

    def get_events(
        self,
        *,
        since_id: int = 0,
        limit: int = 100,
        stage: str | None = None,
        listing_id: str | None = None,
        negotiation_id: str | None = None,
        wait_seconds: float = 0.0,
        request_id: str | None = None,
    ) -> StageEventListResponse:
        """GET /api/v1/system/events through admin authentication.

        With ``wait_seconds``, the storefront holds a page that would be empty
        until a matching event is written or the wait ends, and refuses a wait
        past ``STAGE_EVENT_WAIT_CAP_SECONDS``.
        """
        params: dict[str, Any] = {
            "since_id": since_id,
            "limit": limit,
            "stream": "false",
        }
        if stage is not None:
            params["stage"] = stage
        if listing_id is not None:
            params["listing_id"] = listing_id
        if negotiation_id is not None:
            params["negotiation_id"] = negotiation_id
        if wait_seconds:
            params["wait_seconds"] = str(wait_seconds)
        return StageEventListResponse.from_dict(
            self._authenticated_get(
                "/api/v1/system/events",
                params=params,
                role="admin",
                operation="admin_system_events",
                resource=None,
                request_id=request_id,
                timeout=wait_seconds + 10.0 if wait_seconds else None,
            )
        )

    def wait_for_stage_event(
        self,
        stage: str,
        event: str,
        *,
        listing_id: str | None = None,
        negotiation_id: str | None = None,
        since_id: int = 0,
        timeout: float = 30.0,
    ) -> StageEvent:
        """Read GET /api/v1/system/events, held, until a matching event appears.

        Pass ``since_id`` to ignore events older than that id — useful
        when waiting for the *next* matching event after triggering an
        action. Snapshot ``max(e.id for e in get_events().events)``
        before the trigger, then pass it here.

        Raises TimeoutError if the event is not seen within *timeout* seconds.
        """
        import time as _time

        deadline = _time.monotonic() + timeout
        cursor = since_id
        while (remaining := deadline - _time.monotonic()) > 0:
            result = self.get_events(
                since_id=cursor,
                limit=100,
                stage=stage,
                listing_id=listing_id,
                negotiation_id=negotiation_id,
                wait_seconds=min(remaining, STAGE_EVENT_WAIT_CAP_SECONDS),
            )
            for ev in result.events:
                cursor = max(cursor, ev.id)
                if ev.stage == stage and ev.event == event:
                    return ev
        raise TimeoutError(
            f"Stage event stage={stage!r} event={event!r} "
            f"listing_id={listing_id!r} not seen within {timeout}s "
            f"(since_id={since_id})"
        )

    # ------------------------------------------------------------------
    # Listings API
    # ------------------------------------------------------------------

    def list_listings(
        self,
        *,
        status: str | None = None,
        paused: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ListingListResponse:
        """GET /api/v1/listings — see :meth:`StorefrontClient.list_listings`."""
        params = _build_listings_params(
            status=status,
            paused=paused,
            limit=limit,
            offset=offset,
        )
        return ListingListResponse.from_dict(
            self._get("/api/v1/listings", params=params)
        )

    def get_listing(self, listing_id: str) -> ListingSummary:
        """GET /api/v1/listings/{listing_id}"""
        return ListingSummary.from_dict(self._get(f"/api/v1/listings/{listing_id}"))

    def pause_listing(
        self,
        listing_id: str,
        *,
        request_id: str | None = None,
    ) -> ListingPauseResponse:
        """POST /api/v1/listings/{listing_id}/pause."""
        return ListingPauseResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/listings/{listing_id}/pause",
                {},
                role="admin",
                operation="admin_pause_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    def resume_listing(
        self,
        listing_id: str,
        *,
        request_id: str | None = None,
    ) -> ListingPauseResponse:
        """POST /api/v1/listings/{listing_id}/resume."""
        return ListingPauseResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/listings/{listing_id}/resume",
                {},
                role="admin",
                operation="admin_resume_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    # ------------------------------------------------------------------
    # Negotiations API
    # ------------------------------------------------------------------

    def list_negotiations(
        self,
        listing_id: str,
        *,
        terminal_state: str | None = None,
        buyer_principal: Identity | None = None,
        limit: int = 50,
        offset: int = 0,
        request_id: str | None = None,
    ) -> NegotiationListResponse:
        """GET /api/v1/listings/{listing_id}/negotiations through admin authentication."""
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if terminal_state is not None:
            params["terminal_state"] = terminal_state
        if buyer_principal is not None:
            if not isinstance(buyer_principal, Identity):
                raise TypeError("buyer_principal must be a market_identity.Identity")
            params["buyer_scheme"] = buyer_principal.scheme.value
            params["buyer_identifier"] = buyer_principal.identifier
        return NegotiationListResponse.from_dict(
            self._authenticated_get(
                f"/api/v1/listings/{listing_id}/negotiations",
                params=params,
                role="admin",
                operation="admin_list_negotiations",
                resource=listing_id,
                request_id=request_id,
            )
        )

    def get_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        *,
        request_id: str | None = None,
    ) -> NegotiationDetail:
        """GET one negotiation through admin authentication."""
        resource = f"{listing_id}/negotiations/{neg_id}"
        return NegotiationDetail.from_dict(
            self._authenticated_get(
                f"/api/v1/listings/{resource}",
                role="admin",
                operation="admin_get_negotiation",
                resource=resource,
                request_id=request_id,
            )
        )

    def advance_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        *,
        action: str,
        proposal: dict[str, Any] | None = None,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> NegotiationActionResponse:
        """POST .../advance  (admin key required)"""
        body: dict[str, Any] = {"action": action}
        if proposal is not None:
            body["proposal"] = proposal
        if reason is not None:
            body["reason"] = reason
        return NegotiationActionResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/listings/{listing_id}/negotiations/{neg_id}/advance",
                body,
                role="admin",
                operation="admin_advance_negotiation",
                resource=f"{listing_id}/{neg_id}",
                request_id=request_id,
            )
        )

    def force_accept_negotiation(
        self,
        listing_id: str,
        neg_id: str,
        *,
        amount: int,
        request_id: str | None = None,
    ) -> NegotiationActionResponse:
        """POST .../force-accept  (admin key required)"""
        return NegotiationActionResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/listings/{listing_id}/negotiations/{neg_id}/force-accept",
                # Decimal-digit string: this body is canonicalized for
                # signing, and an 18-decimal amount has no JSON number
                # form. The route parses either.
                {"amount": str(int(amount))},
                role="admin",
                operation="admin_force_accept_negotiation",
                resource=f"{listing_id}/{neg_id}",
                request_id=request_id,
            )
        )

    # ------------------------------------------------------------------
    # Admin API
    # ------------------------------------------------------------------

    def admin_pause(
        self,
        *,
        request_id: str | None = None,
    ) -> AdminPauseResponse:
        """POST /api/v1/admin/pause."""
        return AdminPauseResponse.from_dict(
            self._authenticated_post(
                "/api/v1/admin/pause",
                {},
                role="admin",
                operation="admin_pause",
                resource=None,
                request_id=request_id,
            )
        )

    def set_time(
        self,
        now: int,
        *,
        request_id: str | None = None,
    ) -> TimeSettingResponse:
        """POST /api/v1/admin/time: set an injected storefront to ``now``.

        The synchronous form of :meth:`StorefrontClient.set_time`.
        """
        return TimeSettingResponse.from_dict(
            self._authenticated_post(
                "/api/v1/admin/time",
                {"now": now},
                role="admin",
                operation=ADMIN_TIME_OPERATION,
                resource=None,
                request_id=request_id,
            )
        )

    def admin_pause_lifecycle_loops(
        self,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/pause.

        Holds or releases the timer loops only. The storefront's trading pause
        is a separate control on /admin/pause; neither implies the other.
        """
        return self._authenticated_post(
            "/api/v1/admin/lifecycle/pause",
            {},
            role="admin",
            operation="admin_pause_lifecycle_loops",
            resource=None,
            request_id=request_id,
        )

    def admin_resume_lifecycle_loops(
        self,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/resume.

        Holds or releases the timer loops only. The storefront's trading pause
        is a separate control on /admin/resume; neither implies the other.
        """
        return self._authenticated_post(
            "/api/v1/admin/lifecycle/resume",
            {},
            role="admin",
            operation="admin_resume_lifecycle_loops",
            resource=None,
            request_id=request_id,
        )

    def admin_run_lifecycle_cycle(
        self,
        loop: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/{loop}/run-cycle.

        Run one cycle of a paused loop and return what that cycle reports.
        `loop` is the loop's route name -- `deal-servicing`,
        `delivery-recovery`, `payment-reconciliation`, `settlement-servicing`,
        `site-projections`, `capacity-events`, `publication`. The route
        calls the operation the timer was already invoking, so a caller
        advances production behaviour rather than a test-only path.

        `admin_dry_run_lifecycle_cycle` reports what a cycle would do for the
        loops that support it, so a caller can assert the cause before
        committing to the effect.
        """
        return self._authenticated_post(
            f"/api/v1/admin/lifecycle/{loop}/run-cycle",
            {},
            role="admin",
            operation="admin_run_lifecycle_cycle",
            resource=loop,
            request_id=request_id,
        )

    def admin_dry_run_lifecycle_cycle(
        self,
        loop: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/lifecycle/{loop}/dry-run.

        Report what one cycle of a paused loop would do, without doing any of
        it. Supported by `capacity-events`, whose deltas close and reopen
        derived listings: the dry run names the pending events so a caller can
        check the cause before advancing. Also supported by `publication`, whose
        dry run reports every publish, refresh, close, reopen, and hold the
        next cycle would perform, with its reason.
        """
        return self._authenticated_post(
            f"/api/v1/admin/lifecycle/{loop}/dry-run",
            {},
            role="admin",
            operation="admin_dry_run_lifecycle_cycle",
            resource=loop,
            request_id=request_id,
        )

    def admin_refresh_site_projections(
        self,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """POST /api/v1/admin/capacity/projections/refresh.

        Pull every site-authority projection now instead of waiting out the
        poller interval, and return the per-site load state. A caller that has
        just declared capacity at the site authority uses this rather than
        sleeping: the response says whether the pull actually landed.
        """
        return self._authenticated_post(
            "/api/v1/admin/capacity/projections/refresh",
            {},
            role="admin",
            operation="admin_refresh_site_projections",
            resource=None,
            request_id=request_id,
        )

    def admin_resume(
        self,
        *,
        request_id: str | None = None,
    ) -> AdminPauseResponse:
        """POST /api/v1/admin/resume."""
        return AdminPauseResponse.from_dict(
            self._authenticated_post(
                "/api/v1/admin/resume",
                {},
                role="admin",
                operation="admin_resume",
                resource=None,
                request_id=request_id,
            )
        )

    def admin_initiate_identity_rotation(
        self,
        *,
        authority: str,
        subject: str,
        current_signer: Signer,
        replacement_signer: Signer,
        nonce: str,
        overlap_seconds: int,
        expires_at: int,
        request_id: str | None = None,
    ) -> IdentitySubjectStatusResponse:
        """Apply one canonical rotation carrying both possession proofs."""
        authority = _validate_rotation_authority(authority)
        self._require_admin_rotation_operator(
            authority=authority,
            principal=current_signer.identity,
            phase="initiation",
        )
        rotation = sign_rotation(
            current_signer=current_signer,
            replacement_signer=replacement_signer,
            intent=RotationIntent(
                current=current_signer.identity,
                replacement=replacement_signer.identity,
                subject=subject,
                authority=authority,
                nonce=nonce,
                overlap_seconds=overlap_seconds,
                expires_at=expires_at,
            ),
        )
        return IdentitySubjectStatusResponse.from_dict(
            self._authenticated_post(
                "/api/v1/admin/identity/rotations",
                rotation.model_dump(mode="json"),
                role="admin",
                operation="admin_rotate_identity",
                resource=_rotation_resource(authority, subject),
                request_id=request_id,
            )
        )

    def admin_complete_identity_rotation(
        self,
        *,
        rotation: RotationRequest,
        request_id: str | None = None,
    ) -> IdentitySubjectStatusResponse:
        """Retire the old principal from an applied two-proof rotation."""
        if not isinstance(rotation, RotationRequest):
            raise TypeError("rotation must be a market_identity.RotationRequest")
        intent = rotation.intent
        authority = _validate_rotation_authority(intent.authority)
        self._require_admin_rotation_operator(
            authority=authority,
            principal=intent.replacement,
            phase="completion",
        )
        body = {
            "authority": authority,
            "subject": intent.subject,
            "rotation_nonce": intent.nonce,
            "principal": intent.current.model_dump(mode="json"),
        }
        return IdentitySubjectStatusResponse.from_dict(
            self._authenticated_post(
                "/api/v1/admin/identity/retirements",
                body,
                role="admin",
                operation="admin_retire_identity",
                resource=_rotation_resource(authority, intent.subject),
                request_id=request_id,
            )
        )

    def admin_get_identity_status(
        self,
        *,
        authority: str,
        subject: str,
        request_id: str | None = None,
    ) -> IdentitySubjectStatusResponse:
        """Inspect current and retired bindings for one identity subject."""
        authority = _validate_rotation_authority(authority)
        params = {"authority": authority, "subject": subject}
        return IdentitySubjectStatusResponse.from_dict(
            self._authenticated_get(
                "/api/v1/admin/identity/status",
                params=params,
                role="admin",
                operation="admin_identity_status",
                resource=None,
                request_id=request_id,
            )
        )

    def admin_interrupt_deal(
        self,
        escrow_uid: str,
        *,
        reason: str = "operator_interruption",
        interrupted_at_utc: str | None = None,
        interruption_kind: str | None = None,
        operation_key: str | None = None,
        dry_run: bool = False,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Interrupt an active interruptible deal through the admin control plane."""
        body: dict[str, Any] = {"reason": reason, "dry_run": dry_run}
        if interruption_kind is not None:
            body["interruption_kind"] = interruption_kind
        if operation_key is not None:
            body["operation_key"] = operation_key
        if interrupted_at_utc is not None:
            body["interrupted_at_utc"] = interrupted_at_utc
        return self._authenticated_post(
            f"/api/v1/admin/deals/{escrow_uid}/interrupt",
            body,
            role="admin",
            operation="admin_interrupt_deal",
            resource=escrow_uid,
            request_id=request_id,
        )

    def admin_reserve_capacity(
        self,
        *,
        required_attributes: dict[str, Any],
        listing_id: str | None = None,
        escrow_uid: str | None = None,
        request_id: str | None = None,
    ) -> ReserveCapacityResponse:
        """POST /api/v1/admin/portfolio/reservations."""
        body = {
            "required_attributes": required_attributes,
            "listing_id": listing_id,
            "escrow_uid": escrow_uid,
        }
        return ReserveCapacityResponse.from_dict(
            self._authenticated_post(
                "/api/v1/admin/portfolio/reservations",
                body,
                role="admin",
                operation="admin_reserve_capacity",
                resource=None,
                request_id=request_id,
            )
        )

    def admin_release_reservations(
        self,
        *,
        request_id: str | None = None,
    ) -> ReleaseReservationsResponse:
        """POST /api/v1/admin/portfolio/release-reservations."""
        return ReleaseReservationsResponse.from_dict(
            self._authenticated_post(
                "/api/v1/admin/portfolio/release-reservations",
                {},
                role="admin",
                operation="admin_release_reservations",
                resource=None,
                request_id=request_id,
            )
        )

    def notify_capacity_released(
        self,
        capacity_reservation_id: str,
        *,
        site_id: str,
        resource_id: str | None = None,
        provider_lease_id: str | None = None,
        released_at: str | None = None,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict:
        """Post a service-authenticated capacity release callback.

        After an uncertain acknowledgement, send the same notification again
        under the same ``request_id`` and ``origin``, the instant it was first
        signed: the route re-runs on an exact retry, so a resend hours later,
        re-signed, is dispatched again and converges on the released
        reservation. A changed reuse of a remembered ``request_id`` is refused
        locally.
        """
        body: dict[str, Any] = {
            "capacity_reservation_id": capacity_reservation_id,
            "site_id": site_id,
        }
        if resource_id is not None:
            body["resource_id"] = resource_id
        if provider_lease_id is not None:
            body["provider_lease_id"] = provider_lease_id
        if released_at is not None:
            body["released_at"] = released_at
        return self._authenticated_post(
            "/api/v1/admin/fulfillment/events/capacity-released",
            body,
            role="service",
            operation="fulfillment_capacity_released",
            resource=capacity_reservation_id,
            request_id=request_id,
            origin=origin,
        )

    def report_lease_ended(
        self,
        capacity_reservation_id: str,
        report: dict[str, Any],
        *,
        request_id: str | None = None,
        origin: int | None = None,
    ) -> dict[str, Any]:
        """Post a site's signed lease-end report to the storefront's
        lease-ended callback, ``POST
        /api/v1/capacity/reservations/{capacity_reservation_id}/lease-ended``.

        ``report`` is the signed report as the site signed it — its JSON
        object of ``payload``, ``signer`` and ``proof`` — sent exactly as
        given. The storefront binds the reported reservation and site to
        ``capacity_reservation_id`` and the calling service peer, and verifies
        the site's proof over the payload before it records the report against
        a deal. The answer is the storefront's verified JSON object, whose
        shape its domain declares for a recorded report, and ``{"status":
        "no_deal"}`` for a reservation no deal holds; a storefront that does
        not take reports answers 404, 405 or 501, or ``{"status":
        "unsupported"}``.

        The route re-runs on an exact retry, and a report is recognised by its
        event, so a report resent under the same ``request_id`` and ``origin``
        after an uncertain acknowledgement converges on the end already
        recorded. A changed reuse of a remembered ``request_id`` is refused
        locally.
        """
        return self._authenticated_post(
            LEASE_ENDED_PATH.format(capacity_reservation_id=capacity_reservation_id),
            report,
            role="service",
            operation=LEASE_ENDED_OPERATION,
            resource=capacity_reservation_id,
            request_id=request_id,
            origin=origin,
        )

    def evaluate_negotiate(
        self,
        listing_id: str,
        *,
        buyer_principal: Identity,
        provision_terms: dict[str, Any],
        proposal: dict[str, Any] | None = None,
        settlement_selection: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> EvaluateNegotiateResponse:
        """POST /api/v1/admin/listings/{listing_id}/evaluate-negotiate.

        Previews the opening ``negotiate_new`` would send — the same buyer
        principal, provision terms, proposal, and settlement selection —
        through the storefront's negotiation runtime, creating no thread,
        hold, or artifact. ``refused`` is true when the opening would be
        refused; ``would_negotiate`` is false when it would not proceed past
        round zero.
        """
        if not isinstance(buyer_principal, Identity):
            raise TypeError("buyer_principal must be a market_identity.Identity")
        body: dict[str, Any] = {
            "buyer_principal": buyer_principal.model_dump(mode="json"),
            "provision_terms": _validate_provision_terms_envelope(provision_terms),
            "proposal": proposal,
            "settlement_selection": settlement_selection,
        }
        return EvaluateNegotiateResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/admin/listings/{listing_id}/evaluate-negotiate",
                body,
                role="admin",
                operation="admin_evaluate_negotiation",
                resource=listing_id,
                request_id=request_id,
            )
        )

    def create_listing(
        self,
        *,
        listing_resource: dict[str, Any],
        capacity_source: dict[str, Any],
        accepted_escrows: list[dict[str, Any]] | None = None,
        settlements: list[dict[str, Any]] | None = None,
        settlement_options: list[dict[str, Any]] | None = None,
        settlement_config: dict[str, Any] | None = None,
        demands: list[dict[str, Any]] | None = None,
        max_duration_seconds: int | None = None,
        paused: bool = False,
        request_id: str | None = None,
    ) -> StorefrontListingCreateResponse:
        """Create a listing through the seller-authenticated contract."""
        body = {
            "listing_resource": listing_resource,
            "capacity_source": capacity_source,
            "accepted_escrows": accepted_escrows or [],
            "settlements": settlements or [],
            "settlement_options": settlement_options or [],
            "settlement_config": settlement_config,
            "demands": demands or [],
            "max_duration_seconds": max_duration_seconds,
            "paused": paused,
        }
        return StorefrontListingCreateResponse.from_dict(
            self._authenticated_post(
                "/api/v1/listings/create",
                body,
                role="seller",
                operation="create_listing",
                resource=None,
                request_id=request_id,
            )
        )

    def close_listing(
        self,
        listing_id: str,
        *,
        request_id: str | None = None,
    ) -> StorefrontListingCloseResponse:
        """POST /api/v1/listings/{listing_id}/close."""
        return StorefrontListingCloseResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/listings/{listing_id}/close",
                EMPTY_BODY,
                role="seller",
                operation="close_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    def refund_listing(
        self,
        *,
        listing_id: str,
        buyer_principal: Identity,
        buyer_evm_address: str,
        amount: str | int | None = None,
        token: str | None = None,
        request_id: str | None = None,
    ) -> StorefrontListingRefundResponse:
        """POST /api/v1/listings/{listing_id}/refund."""
        if not isinstance(buyer_principal, Identity):
            raise TypeError("buyer_principal must be a market_identity.Identity")
        body: dict[str, Any] = {
            "buyer_principal": buyer_principal.model_dump(mode="json"),
            "buyer_evm_address": buyer_evm_address,
            "amount": amount,
            "token": token,
        }
        return StorefrontListingRefundResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/listings/{listing_id}/refund",
                body,
                role="seller",
                operation="refund_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    def claim_listing(
        self,
        *,
        listing_id: str,
        escrow_uid: str,
        fulfillment_uid: str,
        request_id: str | None = None,
    ) -> StorefrontListingClaimResponse:
        """POST /api/v1/listings/{listing_id}/claim."""
        body: dict[str, Any] = {
            "escrow_uid": escrow_uid,
            "claimant_principal": self._principal_body(),
            "fulfillment_uid": fulfillment_uid,
        }
        return StorefrontListingClaimResponse.from_dict(
            self._authenticated_post(
                f"/api/v1/listings/{listing_id}/claim",
                body,
                role="seller",
                operation="claim_listing",
                resource=listing_id,
                request_id=request_id,
            )
        )

    # ------------------------------------------------------------------
    # Buyer protocol — negotiate / settle
    # The request's signature binds the exact body sent and its request context.
    # ------------------------------------------------------------------

    def negotiate_new(
        self,
        *,
        listing_id: str,
        initial_amount: int | None,
        provision_terms: dict[str, Any],
        buyer_agent_url: str = "",
        token: str = "",
        chain_name: str = "",
        escrow_address: str = "",
        escrow_expiration_unix: int | None = None,
        proposal_fields: dict[str, Any] | None = None,
        literal_fields: dict[str, Any] | None = None,
        rates: list[dict[str, Any]] | None = None,
        demands: list[dict[str, Any]] | None = None,
        settlement_selection: dict[str, Any] | None = None,
        selection_only: bool = False,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/negotiate/new through the buyer contract.

        ``provision_terms`` is the required versioned domain envelope. The
        shared client validates its generic shape without interpreting payload.
        An escrow opening must name its ``escrow_address``; ``ValueError``
        otherwise. ``selection_only=True`` opens with a ``settlement_selection``
        and no escrow carrier, as a payments or introduction buyer does.

        A ``request_id`` makes a repeated call an exact retry, which must carry
        the first call's content. An escrow opening's expiry defaults to an
        hour from the call, which differs from call to call, so an escrow
        opening naming a ``request_id`` must state ``escrow_expiration_unix``;
        ``ValueError`` otherwise.
        """
        _require_a_retryable_expiry(
            request_id=request_id,
            selection_only=selection_only,
            escrow_expiration_unix=escrow_expiration_unix,
        )
        proposal = _negotiate_new_proposal(
            initial_amount=initial_amount,
            proposal_fields=proposal_fields,
            token=token,
            chain_name=chain_name,
            escrow_address=escrow_address,
            escrow_expiration_unix=escrow_expiration_unix,
            literal_fields=literal_fields,
            rates=rates,
            demands=demands,
            settlement_selection=settlement_selection,
            selection_only=selection_only,
        )
        body = {
            "listing_id": listing_id,
            "buyer_principal": self._principal_body(),
            "provision_terms": _validate_provision_terms_envelope(
                provision_terms,
            ),
            "proposal": proposal,
            "settlement_selection": settlement_selection,
            "buyer_agent_url": buyer_agent_url,
        }
        return self._authenticated_post(
            "/api/v1/negotiate/new",
            body,
            role="buyer",
            operation="negotiate_new",
            resource=listing_id,
            request_id=request_id,
        )

    def negotiate_continue(
        self,
        neg_id: str,
        *,
        action: str,
        proposal: dict[str, Any] | None = None,
        settlement_selection: dict[str, Any] | None = None,
        reason: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/negotiate/{neg_id}.

        ``proposal`` is the full EscrowProposal-shaped dict for ``counter``;
        omitted for ``accept`` / ``exit``. ``fields["amount"]`` carries the
        buyer's absolute new listing_resource in base units.
        """
        body: dict[str, Any] = {
            "action": action,
            "buyer_principal": self._principal_body(),
            "proposal": proposal,
            "settlement_selection": settlement_selection,
            "reason": reason,
        }
        return self._authenticated_post(
            f"/api/v1/negotiate/{neg_id}",
            body,
            role="buyer",
            operation="negotiate_continue",
            resource=neg_id,
            request_id=request_id,
        )

    def settle_evm(
        self,
        escrow_uid: str,
        *,
        negotiation_id: str,
        buyer_evm_address: str,
        request_id: str | None = None,
    ) -> SettleResponse:
        """POST /api/v1/settle/{escrow_uid} for an EVM settlement mechanism.

        ``buyer_evm_address`` is the selected EVM settlement-effect address; it
        is deliberately distinct from the signer-owned marketplace principal.
        The SSH key and chain are negotiated terms the storefront reads from the
        accepted negotiation, so settlement does not restate them.
        Agreement-settled mechanisms use ``settle_agreement`` instead.
        """
        body: dict[str, Any] = {
            "negotiation_id": negotiation_id,
            "buyer_principal": self._principal_body(),
            "buyer_evm_address": buyer_evm_address,
        }
        return SettleResponse.from_dict(
            self._authenticated_post(
                SETTLE.path(escrow_uid),
                body,
                role=SETTLE.role,
                operation=SETTLE.operation,
                resource=escrow_uid,
                request_id=request_id,
            )
        )

    def settle_agreement(
        self,
        negotiation_id: str,
        *,
        request_id: str | None = None,
    ) -> AgreementSettleResponse:
        """POST /api/v1/settle/{negotiation_id} for a mechanism that settles from the Agreement.

        The request carries only the negotiation and the buyer principal; the
        storefront reads every term from the accepted Agreement. A ``pending``
        status with ``retryable`` set means no payment evidence exists yet.
        """
        body: dict[str, Any] = {
            "negotiation_id": negotiation_id,
            "buyer_principal": self._principal_body(),
        }
        return _strict(AgreementSettleResponse,
            self._authenticated_post(
                SETTLE.path(negotiation_id),
                body,
                role=SETTLE.role,
                operation=SETTLE.operation,
                resource=negotiation_id,
                request_id=request_id,
            )
        )

    def refund_settlement(
        self,
        negotiation_id: str,
        *,
        request_id: str | None = None,
    ) -> RefundSettlementResponse:
        """POST /api/v1/settlements/{negotiation_id}/refund as the seller.

        Reverses the deal's still-held payment and records it refunded so
        delivery cannot start. Only the seller may refund.
        """
        return _strict(RefundSettlementResponse,
            self._authenticated_post(
                REFUND.path(negotiation_id),
                EMPTY_BODY,
                role=REFUND.role,
                operation=REFUND.operation,
                resource=negotiation_id,
                request_id=request_id,
            )
        )

    def get_settle_status(
        self,
        escrow_uid: str,
        *,
        request_id: str | None = None,
    ) -> SettleStatusResponse:
        """GET /api/v1/settle/{escrow_uid}/status through buyer authentication."""
        return SettleStatusResponse.from_dict(
            self._authenticated_get(
                SETTLE_STATUS.path(escrow_uid),
                role=SETTLE_STATUS.role,
                operation=SETTLE_STATUS.operation,
                resource=escrow_uid,
                request_id=request_id,
            )
        )

    def wait_for_settlement(
        self,
        escrow_uid: str,
        *,
        timeout: float = 60.0,
        request_id: str | None = None,
    ) -> SettleWaitResponse:
        """GET /api/v1/admin/settle/{escrow_uid}/wait — long-poll (admin).

        Single server-side long-poll: the storefront blocks internally until the
        settlement job reaches ``ready`` or ``failed``, or until *timeout* seconds
        elapse. Returns immediately if the job is already terminal.

        Callers must check ``result.ready`` and ``result.status``:
        - ``ready=True, status="ready"`` — provisioning complete, credentials available
        - ``ready=True, status="failed"`` — provisioning failed
        - ``ready=False`` — timed out before reaching a terminal state

        Raises ``StorefrontClientError`` on non-2xx responses.
        """
        timeout_value = str(timeout)
        return SettleWaitResponse.from_dict(
            self._authenticated_get(
                f"/api/v1/admin/settle/{escrow_uid}/wait",
                params={"timeout": timeout_value},
                role="admin",
                operation="admin_settle_wait",
                resource=escrow_uid,
                request_id=request_id,
                timeout=timeout + 10.0,
            )
        )

    def verify_settle(
        self,
        escrow_uid: str,
        *,
        negotiation_id: str,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/admin/settle/{escrow_uid}/verify.

        Reads the escrow from chain and confirms it matches the settlement
        plan the accepted negotiation ``negotiation_id`` committed, as settle
        verifies it. Returns dict with valid=True/False and reason on failure.
        No DB writes.
        """
        body = {"negotiation_id": negotiation_id}
        return self._authenticated_post(
            f"/api/v1/admin/settle/{escrow_uid}/verify",
            body,
            role="admin",
            operation="admin_verify_settlement",
            resource=escrow_uid,
            request_id=request_id,
        )

    def evaluate_settle(
        self,
        escrow_uid: str,
        *,
        listing_id: str,
        ssh_public_key: str = "",
        duration_seconds: int = 3600,
        negotiation_id: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        """POST /api/v1/admin/settle/{escrow_uid}/evaluate.

        Previews the fulfillment settle would start, without chain reads, DB
        writes, or provisioning calls. Pass the ``negotiation_id`` settle will
        name: when its acceptance holds capacity, settle commits that hold and
        the preview reports it. Returns would_submit, host_id, and
        required_attributes; it names no guest, which provisioning names from
        the reservation settle commits.
        """
        body = {
            "listing_id": listing_id,
            "ssh_public_key": ssh_public_key,
            "duration_seconds": duration_seconds,
            "negotiation_id": negotiation_id,
        }
        return self._authenticated_post(
            f"/api/v1/admin/settle/{escrow_uid}/evaluate",
            body,
            role="admin",
            operation="admin_evaluate_settlement",
            resource=escrow_uid,
            request_id=request_id,
        )
