"""Typed, authenticated async clients for a site authority's capacity API.

Every request is signed under ``kit/identity``'s version 3 profile by the
injected signer, the configured seller/storefront identity, naming as its
audience the bounded trusted set of site-authority principals it accepts an
answer from; its signature covers the exact query and body bytes sent, the query
built through the profile's one query encoding. An answer is accepted only when
it verifies against its request and comes from that set, which is either fixed
when the client is built or read from a provider at each request.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping, TypeAlias

import httpx
import injected_time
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

from market_site_client.models import (
    CapacityDefinitionsImportRequest,
    CapacityDefinitionsImportResponse,
    ResourceRegistration,
)


#: The response field every signed answer carries.
_SIGNATURE_FIELD = "signature"

#: How many recent request IDs the client remembers for an exact retry. A
#: retry follows its request within one exchange, so older IDs are forgotten
#: and the map stays bounded however long the client lives.
_REMEMBERED_REQUESTS = 1024


#: The site-authority principals a request is addressed to and its answer must
#: come from: a fixed set, or a provider called once for each request. A provider
#: lets trust that rotates in durable state reach a long-lived client without
#: rebuilding it. It is called synchronously, on an async client's event loop
#: too, so it should read only local state.
AuthorityTrust: TypeAlias = TrustedIdentitySet | Callable[[], TrustedIdentitySet]


class SiteCapacityClientError(Exception):
    """HTTP, transport, or protocol error from a site capacity API."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SiteCapacityAdminClientError(SiteCapacityClientError):
    """Error from the operator resource-registration surface."""


class SiteCapacityAuthenticationError(SiteCapacityAdminClientError):
    """A response did not carry a valid acknowledgement from the authority."""


class SiteCapacityUnauthenticatedResponseError(SiteCapacityAuthenticationError):
    """The answer carried no response authentication at all.

    Refused like any unverifiable answer, and reported by its status alone:
    an unsigned answer is what a site gives a request it cannot route, and
    also what anything between the client and the site may give, so nothing
    it says is repeated.
    """


@dataclass(frozen=True, slots=True)
class CapacityRouteContract:
    """One authenticated capacity route: the operation a request states, and the
    object it acts on, read from the path or the body, or none for an operation
    with no target."""

    method: str
    pattern: re.Pattern[str]
    operation: str
    path_resource: str | None = None
    body_resource: str | None = None

    def matches(self, method: str, path: str) -> re.Match[str] | None:
        if method.upper() != self.method:
            return None
        return self.pattern.fullmatch(path)

    def resource(self, matched: re.Match[str], body: Any) -> str | None:
        if self.path_resource is not None:
            return matched.group(self.path_resource)
        if self.body_resource is not None:
            resource = body.get(self.body_resource) if isinstance(body, dict) else None
            if not isinstance(resource, str) or not resource:
                raise ValueError(
                    f"{self.operation} requires body.{self.body_resource}"
                )
            return resource
        return None


CAPACITY_ROUTE_CONTRACTS = (
    CapacityRouteContract(
        "PUT",
        re.compile(r"/api/v1/capacity/resources/(?P<resource_id>[^/]+)"),
        "capacity_resource_put",
        path_resource="resource_id",
    ),
    CapacityRouteContract(
        "GET",
        re.compile(r"/api/v1/capacity/resources"),
        "capacity_resources_list",
    ),
    CapacityRouteContract(
        "GET",
        re.compile(r"/api/v1/capacity/site-resource-pools/version"),
        "capacity_resource_pools_version",
    ),
    CapacityRouteContract(
        "GET",
        re.compile(r"/api/v1/capacity/site-resource-pools"),
        "capacity_resource_pools_get",
    ),
    CapacityRouteContract(
        "GET",
        re.compile(r"/api/v1/capacity/site-capacity-buckets/version"),
        "capacity_buckets_version",
    ),
    CapacityRouteContract(
        "GET",
        re.compile(r"/api/v1/capacity/site-capacity-buckets"),
        "capacity_buckets_get",
    ),
    CapacityRouteContract(
        "GET", re.compile(r"/api/v1/capacity/snapshot"), "capacity_snapshot"
    ),
    CapacityRouteContract(
        "POST", re.compile(r"/api/v1/capacity/probe"), "capacity_probe"
    ),
    CapacityRouteContract(
        "POST", re.compile(r"/api/v1/capacity/reservations"), "capacity_reserve"
    ),
    CapacityRouteContract(
        "POST",
        re.compile(
            r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)/commit"
        ),
        "capacity_commit",
        path_resource="reservation_id",
    ),
    CapacityRouteContract(
        "POST",
        re.compile(r"/api/v1/capacity/releases"),
        "capacity_release",
        body_resource="capacity_reservation_id",
    ),
    CapacityRouteContract(
        "POST",
        re.compile(
            r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)/truncate-lease"
        ),
        "capacity_truncate_lease",
        path_resource="reservation_id",
    ),
    CapacityRouteContract(
        "POST",
        re.compile(
            r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)/activate-lease"
        ),
        "capacity_activate_lease",
        path_resource="reservation_id",
    ),
    CapacityRouteContract(
        "GET",
        re.compile(r"/api/v1/capacity/reservations"),
        "capacity_reservations_list",
    ),
    CapacityRouteContract(
        "GET",
        re.compile(r"/api/v1/capacity/reservations/(?P<reservation_id>[^/]+)"),
        "capacity_reservation_get",
        path_resource="reservation_id",
    ),
    CapacityRouteContract(
        "GET", re.compile(r"/api/v1/capacity/events"), "capacity_events"
    ),
)


#: Capacity-definition import, which a site hosted inside another service may
#: serve beside its capacity routes; only ``admin`` reaches it.
CAPACITY_DEFINITION_ROUTE_CONTRACTS = (
    CapacityRouteContract(
        "POST",
        re.compile(r"/api/v1/capacity/definitions/import"),
        "provisioning_capacity_definitions_import",
    ),
)


def resolve_capacity_route(
    method: str,
    path: str,
    body: Any = None,
) -> tuple[str, str | None]:
    """Return the server-owned operation and resource for a route, the resource
    ``None`` for an operation with no target."""

    for contract in CAPACITY_ROUTE_CONTRACTS + CAPACITY_DEFINITION_ROUTE_CONTRACTS:
        matched = contract.matches(method, path)
        if matched is not None:
            return contract.operation, contract.resource(matched, body)
    raise ValueError(f"no authenticated capacity contract for {method} {path}")


class _AuthenticatedSiteClient:
    _error_type: type[SiteCapacityClientError] = SiteCapacityClientError

    def __init__(
        self,
        base_url: str,
        signer: Signer,
        expected_authorities: AuthorityTrust,
        *,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None,
        max_timestamp_skew: int,
        caller_role: str = "seller",
    ) -> None:
        if not isinstance(signer, Signer):
            raise TypeError("signer must implement market_identity.Signer")
        if caller_role not in {"seller", "admin"}:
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
        self._expected_authorities = expected_authorities
        self._timeout = timeout
        self._transport = transport
        self._max_timestamp_skew = max_timestamp_skew
        self._caller_role = caller_role
        # Each recent request ID's signed content, as a digest, and origin, so
        # an exact retry under the same ID repeats its origin and a changed
        # reuse is refused here.
        self._request_contexts: OrderedDict[
            str, tuple[tuple[str, str, str | None, str, str], int]
        ] = OrderedDict()
        self._topology_error_handler: Callable[[], Awaitable[None]] | None = None

    @property
    def base_url(self) -> str:
        return self._base_url

    def set_topology_error_handler(
        self, handler: Callable[[], Awaitable[None]] | None
    ) -> None:
        """Install a bounded drift check after verified topology-sensitive errors."""

        self._topology_error_handler = handler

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
            raise SiteCapacityAuthenticationError(
                "site-authority trust could not be resolved"
            ) from exc
        if not isinstance(authorities, TrustedIdentitySet):
            raise SiteCapacityAuthenticationError(
                "site-authority trust provider returned no trusted identity set"
            )
        return authorities

    def _verify_response(
        self,
        response: httpx.Response,
        *,
        binding: RequestBinding,
        authorities: TrustedIdentitySet,
    ) -> None:
        if _SIGNATURE_FIELD not in response.headers:
            raise SiteCapacityUnauthenticatedResponseError(
                f"site authority answered HTTP {response.status_code} "
                "without response authentication",
                status_code=response.status_code,
            )
        result = verify_market_response(
            status=response.status_code,
            headers=response.headers,
            body=response.content,
            request=binding,
            expected_principals=authorities,
            now=injected_time.now(),
            max_skew=self._max_timestamp_skew,
        )
        if result.code != VerificationCode.VERIFIED:
            raise SiteCapacityAuthenticationError(
                f"site-authority response authentication failed: {result.code.value}",
                status_code=response.status_code,
            )

    @staticmethod
    def _response_body(response: httpx.Response) -> Any:
        if not response.content:
            return EMPTY_BODY
        try:
            return response.json()
        except ValueError:
            return response.text

    def _raise_response_error(self, response: httpx.Response, body: Any) -> None:
        if response.is_success:
            return
        detail = body.get("detail", response.text) if isinstance(body, dict) else body
        raise self._error_type(str(detail), status_code=response.status_code)

    async def _request(
        self,
        method: str,
        path: str,
        body: Any = EMPTY_BODY,
        *,
        query: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> Any:
        """Send one signed request and return its verified answer's body.

        An exact retry passes the ``request_id`` of the request it repeats, and
        is sent with that request's origin; a request ID reused for other
        content is refused here.
        """

        payload = (
            body.model_dump(mode="json", exclude_none=True)
            if hasattr(body, "model_dump")
            else body
        )
        content = b"" if payload is EMPTY_BODY else json.dumps(payload, separators=(",", ":")).encode()
        suffix = encode_query(
            (key, str(value)) for key, value in (query or {}).items() if value is not None
        )
        operation, resource = resolve_capacity_route(
            method, path, None if payload is EMPTY_BODY else payload
        )
        resolved_request_id = request_id or uuid.uuid4().hex
        now = injected_time.now()
        context = (method.upper(), operation, resource, suffix, hashlib.sha256(content).hexdigest())
        recorded = self._request_contexts.get(resolved_request_id)
        if recorded is not None and recorded[0] != context:
            raise ValueError("request_id was reused with changed request content")
        origin = now if recorded is None else recorded[1]
        request = MarketRequest(
            method=method.upper(),
            role=self._caller_role,
            operation=operation,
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
        headers = dict(signed.headers)
        if content:
            headers["Content-Type"] = "application/json"

        async with httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            transport=self._transport,
        ) as http:
            try:
                response = await http.request(
                    method, path + suffix, headers=headers, content=content or None
                )
            except httpx.HTTPError as exc:
                raise self._error_type(
                    f"{method.upper()} {path} failed to reach {self._base_url!r}: {exc}"
                ) from exc

        self._verify_response(response, binding=request.binding, authorities=authorities)
        response_body = self._response_body(response)
        if (
            method.upper() == "POST"
            and response.status_code in {404, 409, 422}
            and self._topology_error_handler is not None
        ):
            await self._topology_error_handler()
        self._raise_response_error(response, response_body)
        return response_body


class SiteCapacityAdminClient(_AuthenticatedSiteClient):
    """Authenticated seller client for site resource registration and reads."""

    _error_type = SiteCapacityAdminClientError

    def __init__(
        self,
        base_url: str,
        signer: Signer,
        expected_authorities: AuthorityTrust,
        *,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
        max_timestamp_skew: int = 300,
        caller_role: str = "seller",
    ) -> None:
        super().__init__(
            base_url,
            signer,
            expected_authorities,
            timeout=timeout,
            transport=transport,
            max_timestamp_skew=max_timestamp_skew,
            caller_role=caller_role,
        )

    async def register_resource(
        self,
        resource_id: str,
        *,
        pool_id: str,
        total_units: int | None = None,
        resource_type: str = "compute.gpu",
        resource_subtype: str | None = None,
        attributes: dict[str, Any] | None = None,
        capacity: dict[str, Any] | None = None,
        enabled: bool = True,
        host_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        body = ResourceRegistration(
            total_units=total_units,
            resource_type=resource_type,
            pool_id=pool_id,
            resource_subtype=resource_subtype,
            attributes=attributes or {},
            capacity=capacity,
            enabled=enabled,
            host_id=host_id,
        )
        result = await self._request(
            "PUT",
            f"/api/v1/capacity/resources/{resource_id}",
            body,
            request_id=request_id,
        )
        return dict(result)

    async def list_resources(
        self, *, request_id: str | None = None
    ) -> list[dict[str, Any]]:
        result = await self._request(
            "GET", "/api/v1/capacity/resources", request_id=request_id
        )
        return list(result.get("resources") or [])

    async def import_capacity_definitions(
        self,
        yaml_text: str,
        *,
        validate_only: bool = False,
        request_id: str | None = None,
    ) -> CapacityDefinitionsImportResponse:
        """Reconcile a capacity-definitions document; ``admin`` only.

        A refused import raises with status 422, its message carrying every
        problem; ``validate_only`` returns them as structured problems, with
        the diff an import would produce.
        """
        result = await self._request(
            "POST",
            "/api/v1/capacity/definitions/import",
            CapacityDefinitionsImportRequest(
                yaml_text=yaml_text, validate_only=validate_only
            ),
            request_id=request_id,
        )
        return CapacityDefinitionsImportResponse.model_validate(result)


class SiteCapacityClient(_AuthenticatedSiteClient):
    """Authenticated seller client for buyer-facing site capacity operations."""

    def __init__(
        self,
        base_url: str,
        signer: Signer,
        expected_authorities: AuthorityTrust,
        *,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        max_timestamp_skew: int = 300,
        caller_role: str = "seller",
    ) -> None:
        super().__init__(
            base_url,
            signer,
            expected_authorities,
            timeout=timeout,
            transport=transport,
            max_timestamp_skew=max_timestamp_skew,
            caller_role=caller_role,
        )

    async def snapshot(
        self, *, request_id: str | None = None
    ) -> list[dict[str, Any]]:
        data = await self._request(
            "GET", "/api/v1/capacity/snapshot", request_id=request_id
        )
        return list(data.get("resources") or [])

    async def resource_pool_projection_version(
        self, *, request_id: str | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/api/v1/capacity/site-resource-pools/version",
            request_id=request_id,
        )

    async def resource_pool_projection(
        self, *, request_id: str | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/api/v1/capacity/site-resource-pools",
            request_id=request_id,
        )

    async def capacity_bucket_projection_version(
        self, *, request_id: str | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/api/v1/capacity/site-capacity-buckets/version",
            request_id=request_id,
        )

    async def capacity_bucket_projection(
        self, *, request_id: str | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/api/v1/capacity/site-capacity-buckets",
            request_id=request_id,
        )

    async def probe(
        self,
        *,
        claim: Mapping[str, Any] | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        body: dict[str, Any] = {"claim": dict(claim or {})}
        if lease_start_utc is not None:
            body["lease_start_utc"] = str(lease_start_utc)
        if lease_duration_seconds is not None:
            body["lease_duration_seconds"] = int(lease_duration_seconds)
        result = await self._request(
            "POST", "/api/v1/capacity/probe", body, request_id=request_id
        )
        return result.get("match")

    async def reserve(
        self,
        *,
        placement_key: str,
        claim: Mapping[str, Any] | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        ttl_seconds: float | None = None,
        lease_start_utc: str | None = None,
        lease_duration_seconds: int | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Reserve capacity for the one placement ``placement_key`` names.

        A repeat under the same key returns the reservation the site recorded
        for it, in its current state; ``deal_ref`` is bookkeeping the site
        records and never interprets.
        """
        body: dict[str, Any] = {
            "placement_key": placement_key,
            "claim": dict(claim or {}),
            "deal_ref": dict(deal_ref or {}),
        }
        if ttl_seconds is not None:
            body["ttl_seconds"] = float(ttl_seconds)
        if lease_start_utc is not None:
            body["lease_start_utc"] = str(lease_start_utc)
        if lease_duration_seconds is not None:
            body["lease_duration_seconds"] = int(lease_duration_seconds)
        result = await self._request(
            "POST", "/api/v1/capacity/reservations", body, request_id=request_id
        )
        return result.get("reservation")

    async def commit(
        self,
        *,
        resource_id: str | None = None,
        capacity_reservation_id: str | None = None,
        lease_start_utc: str | None = None,
        lease_end_utc: str | None = None,
        idempotency_ref: str | None = None,
        deal_ref: Mapping[str, Any] | None = None,
        delivery_deadline_seconds: int | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Commit a reservation; the reservation as the site recorded it.

        The site may record a window other than the one named: a repeat commit
        leaves the window the first one recorded. ``deal_ref`` correlates the
        reservation with its deal; an escrow it names is recorded where the
        reservation has none. ``delivery_deadline_seconds`` is the deal's
        accepted delivery deadline, omitted where the deal accepted none; the
        site answers with the ``activation_deadline_utc`` it recorded, and
        refuses as a conflict a first commit whose deadline exceeds its
        pool's.
        """
        if not capacity_reservation_id:
            raise ValueError(
                "remote capacity commit requires the capacity_reservation_id the "
                "reserve returned (the site ledger has no aggregate path)"
            )
        body = {
            key: value
            for key, value in {
                "resource_id": resource_id,
                "lease_start_utc": (
                    str(lease_start_utc) if lease_start_utc is not None else None
                ),
                "lease_end_utc": (
                    str(lease_end_utc) if lease_end_utc is not None else None
                ),
                "idempotency_ref": idempotency_ref,
                "deal_ref": dict(deal_ref) if deal_ref else None,
                "delivery_deadline_seconds": delivery_deadline_seconds,
            }.items()
            if value is not None
        }
        result = await self._request(
            "POST",
            "/api/v1/capacity/reservations/"
            f"{capacity_reservation_id}/commit",
            body,
            request_id=request_id,
        )
        return result.get("reservation")

    async def release(
        self,
        *,
        capacity_reservation_id: str,
        failure_reason: str | None = None,
        failure_message: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        body: dict[str, Any] = {"capacity_reservation_id": capacity_reservation_id}
        if failure_reason is not None:
            body["failure_reason"] = failure_reason
        if failure_message is not None:
            body["failure_message"] = failure_message
        result = await self._request(
            "POST", "/api/v1/capacity/releases", body, request_id=request_id
        )
        return result.get("reservation")

    async def truncate_lease(
        self,
        *,
        capacity_reservation_id: str,
        lease_end_utc: str,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        result = await self._request(
            "POST",
            "/api/v1/capacity/reservations/"
            f"{capacity_reservation_id}/truncate-lease",
            {"lease_end_utc": str(lease_end_utc)},
            request_id=request_id,
        )
        return result.get("reservation")

    async def activate_lease(
        self,
        *,
        capacity_reservation_id: str,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Activate a lease; the reservation as the site recorded it.

        The request names the reservation and carries no body: the instant is
        the site's. A retry answers the instant the first activation recorded.
        An unknown reservation (404) and a refused one (409) raise
        :class:`SiteCapacityClientError` carrying the status.
        """
        result = await self._request(
            "POST",
            "/api/v1/capacity/reservations/"
            f"{capacity_reservation_id}/activate-lease",
            request_id=request_id,
        )
        return result.get("reservation")

    async def list_reservations(
        self,
        *,
        state: str | None = None,
        escrow_uid: str | None = None,
        request_id: str | None = None,
    ) -> list[dict[str, Any]]:
        query: dict[str, Any] = {}
        if state is not None:
            query["state"] = state
        if escrow_uid is not None:
            query["escrow_uid"] = escrow_uid
        data = await self._request(
            "GET",
            "/api/v1/capacity/reservations",
            query=query,
            request_id=request_id,
        )
        return list(data.get("reservations") or [])

    async def get_reservation(
        self,
        capacity_reservation_id: str,
        *,
        request_id: str | None = None,
    ) -> dict[str, Any] | None:
        data = await self._request(
            "GET",
            "/api/v1/capacity/reservations/"
            f"{capacity_reservation_id}",
            request_id=request_id,
        )
        return data.get("reservation")

    async def events_after(
        self,
        after_version: int,
        *,
        limit: int = 500,
        request_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        query = {"after": int(after_version), "limit": int(limit)}
        data = await self._request(
            "GET",
            "/api/v1/capacity/events",
            query=query,
            request_id=request_id,
        )
        return list(data.get("events") or []), int(data.get("latest_version") or 0)
