"""Signed in-memory site authority for ``market_site_client`` unit tests.

The fake authenticates as the site's admission core does, under ``kit/identity``'s
version 3 profile: it verifies each request over the exact query and body bytes it
received, binds the route's operation and resource, checks the audience names it,
freshness, the caller's role and principal, and reserves the request ID; an exact
retry of a ``recorded`` route is answered with its kept outcome and one of a
``rerun`` route is dispatched again, as the site's contracts declare. Every answer
naming a request, refusals included, is signed over that request.
"""

from __future__ import annotations

import itertools
import json
import urllib.parse
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

import httpx
import injected_time
from market_identity import (
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    VerificationCode,
    principal_text,
    sign_market_response,
    stated_request_binding,
    verify_market_request,
)

from market_site_client.client import resolve_capacity_route

#: The skew the fake accepts, the admission core's default.
MAX_SKEW = 300

#: The operations whose exact retry the site answers with the kept outcome; every
#: other capacity route is re-run, as the site's route contracts declare.
RECORDED_OPERATIONS = frozenset(
    {"capacity_resource_put", "provisioning_capacity_definitions_import"}
)

#: The roles each operation admits; every capacity route admits the seller, and
#: the operator's ``admin`` reaches every route.
_ADMIN_ONLY = frozenset({"provisioning_capacity_definitions_import"})


def _roles(operation: str) -> frozenset[str]:
    return frozenset({"admin"}) if operation in _ADMIN_ONLY else frozenset({"seller", "admin"})


class FakeSite:
    """Dict-backed capacity ledger behind the site's version 3 identity boundary."""

    def __init__(
        self,
        *,
        caller: Signer,
        authority: Signer,
        deliverable_modes: set[str] | frozenset[str] | None = None,
    ) -> None:
        self.caller = caller
        self.authority = authority
        self.deliverable_modes = frozenset(deliverable_modes or ())
        self.resources: dict[str, dict[str, Any]] = {}
        self.reservations: dict[str, dict[str, Any]] = {}
        self.placements: dict[str, str] = {}
        self.events: list[dict[str, Any]] = []
        self.seen_requests: list[dict[str, Any]] = []
        self.dispatch_count = 0
        #: The activation deadline a first commit answers with; the site derives
        #: it, so the fake states what the site would have recorded.
        self.activation_deadline_utc: str | None = None
        self._versions = itertools.count(1)
        self._ids = itertools.count(1)
        # Each reserved request ID's request hash, and a recorded route's outcome.
        self._replays: dict[tuple[str, str], tuple[str, tuple[int, Any] | None]] = {}

        # One-shot or persistent protocol-failure controls used by focused tests.
        #: Alters the next request's body after it was signed, as an
        #: intermediary would.
        self.mutate_next_request_body = False
        #: Replaces the next request's query after it was signed, as an
        #: intermediary would: the raw query string the site receives instead.
        self.rewrite_next_query: str | None = None
        self.mutate_next_response_body = False
        self.response_signer: Signer | None = None
        self.response_request_id: str | None = None
        self.response_operation: str | None = None
        self.response_resource: str | None = None
        #: Replaces the signature tag of every answer, so it carries no
        #: signature under the response profile.
        self.response_tag: str | None = None

    def add_resource(
        self,
        resource_id: str,
        total_units: int,
        *,
        attributes: dict[str, Any] | None = None,
    ) -> None:
        self.resources[resource_id] = {
            "resource_id": resource_id,
            "total_units": int(total_units),
            "attributes": dict(attributes or {}),
            "enabled": True,
        }

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _emit(self, kind: str, resource_id: str | None) -> None:
        self.events.append(
            {
                "version": next(self._versions),
                "kind": kind,
                "resource_id": resource_id,
                "occurred_at": "2026-01-01T00:00:00Z",
            }
        )

    def _available(self, resource_id: str) -> int:
        held = sum(
            reservation["units"]
            for reservation in self.reservations.values()
            if reservation["resource_id"] == resource_id
            and reservation["state"]
            in ("reserved", "leased", "releasing")
        )
        return self.resources[resource_id]["total_units"] - held

    def _handle(self, request: httpx.Request) -> httpx.Response:
        content = request.content
        raw_query = request.url.query.decode("ascii")
        if self.rewrite_next_query is not None:
            raw_query, self.rewrite_next_query = self.rewrite_next_query, None
        received = content
        if self.mutate_next_request_body:
            self.mutate_next_request_body = False
            received = content + b" "
        body = json.loads(received) if received.strip() else None
        params = dict(urllib.parse.parse_qsl(raw_query))
        stated = stated_request_binding(method=request.method, headers=request.headers)
        seen: dict[str, Any] = {
            "method": request.method,
            "path": request.url.path,
            "query": "?" + raw_query if raw_query else "",
            "headers": dict(request.headers),
            "content": received,
            "body": deepcopy(body),
        }
        self.seen_requests.append(seen)

        try:
            operation, resource = resolve_capacity_route(request.method, request.url.path, body)
        except ValueError:
            seen["verification"] = None
            return self._answer(stated, 404, {"code": "operation_not_served"})
        seen.update(operation=operation, resource=resource)
        bound = (
            None
            if stated is None
            else RequestBinding.model_construct(
                method=stated.method, operation=operation, resource=resource,
                request_id=stated.request_id,
            )
        )
        verification = verify_market_request(
            method=request.method,
            headers=request.headers,
            body=received,
            query="?" + raw_query if raw_query else "",
        )
        seen["verification"] = verification.code
        if not verification.verified or verification.request is None:
            return self._answer(bound, 401, {"detail": verification.code.value})
        verified = verification.request
        seen.update(
            request_id=verified.request_id,
            origin=verified.origin,
            created=verified.created,
            signature=verified.proof,
        )
        assert bound is not None
        if (verified.operation, verified.resource) != (operation, resource):
            return self._answer(bound, 400, {"code": "operation_mismatch"})
        if not verified.addressed_to(self.authority.identity):
            return self._answer(bound, 421, {"code": "audience_mismatch"})
        if not verified.fresh(now=injected_time.now(), max_skew=MAX_SKEW):
            seen["verification"] = VerificationCode.TIMESTAMP_SKEW
            return self._answer(bound, 401, {"detail": VerificationCode.TIMESTAMP_SKEW.value})
        if verified.role not in _roles(operation):
            return self._answer(bound, 403, {"detail": "Marketplace role is not authorized"})
        if not TrustedIdentitySet(identities=(self.caller.identity,)).allows(verified.principal):
            seen["verification"] = VerificationCode.WRONG_PRINCIPAL
            return self._answer(bound, 403, {"detail": VerificationCode.WRONG_PRINCIPAL.value})

        replay_key = (principal_text(verified.principal), verified.request_id)
        reserved = self._replays.get(replay_key)
        if reserved is not None:
            request_hash, outcome = reserved
            if request_hash != verified.request_hash:
                seen["verification"] = VerificationCode.CHANGED_REUSE
                return self._answer(
                    bound, 409, {"detail": "Request ID was reused with changed signed content"}
                )
            seen["verification"] = VerificationCode.EXACT_RETRY
            if outcome is not None:
                status_code, response_body = outcome
                return self._answer(bound, status_code, deepcopy(response_body))
        recorded = operation in RECORDED_OPERATIONS
        self.dispatch_count += 1
        status_code, response_body = self._dispatch(request, body, params)
        self._replays[replay_key] = (
            verified.request_hash,
            (status_code, deepcopy(response_body)) if recorded else None,
        )
        return self._answer(bound, status_code, response_body)

    def _answer(
        self, binding: RequestBinding | None, status_code: int, body: Any
    ) -> httpx.Response:
        """A JSON answer signed over ``binding``, or unsigned for a request
        stating no request identity."""

        emitted = body
        if self.mutate_next_response_body:
            self.mutate_next_response_body = False
            emitted = (
                {**body, "transit_mutation": True}
                if isinstance(body, dict)
                else {"transit_mutation": True}
            )
        signed_content = json.dumps(body, separators=(",", ":")).encode()
        content = json.dumps(emitted, separators=(",", ":")).encode()
        headers = {"content-type": "application/json"}
        if binding is None:
            return httpx.Response(status_code, content=content, headers=headers)
        signed_binding = RequestBinding.model_construct(
            method=binding.method,
            operation=self.response_operation or binding.operation,
            resource=(
                self.response_resource
                if self.response_resource is not None
                else binding.resource
            ),
            request_id=self.response_request_id or binding.request_id,
        )
        signature = sign_market_response(
            signer=self.response_signer or self.authority,
            status=status_code,
            body=signed_content,
            request=signed_binding,
            created=injected_time.now(),
        )
        headers.update(signature.headers)
        if self.response_tag is not None:
            headers["Signature-Input"] = headers["Signature-Input"].replace(
                "arkhai.market-response-signature.v3", self.response_tag
            )
        return httpx.Response(status_code, content=content, headers=headers)

    def _dispatch(
        self, request: httpx.Request, body: Any, params: dict[str, str]
    ) -> tuple[int, Any]:
        path = request.url.path

        if request.method == "PUT" and path.startswith(
            "/api/v1/capacity/resources/"
        ):
            resource_id = path.rsplit("/", 1)[1]
            self.resources[resource_id] = {
                "resource_id": resource_id,
                "total_units": body["total_units"],
                "resource_type": body.get("resource_type", "compute.gpu"),
                "pool_id": body.get("pool_id"),
                "resource_subtype": body.get("resource_subtype"),
                "attributes": body.get("attributes") or {},
                "capacity": body.get("capacity"),
                "enabled": body.get("enabled", True),
            }
            self._emit("released", resource_id)
            return 200, self.resources[resource_id]

        if request.method == "GET" and path == "/api/v1/capacity/resources":
            rows = list(self.resources.values())
            return 200, {"resources": rows, "total": len(rows)}

        if path == "/api/v1/capacity/site-resource-pools/version":
            return 200, {"revision": 1, "digest": "pools"}
        if path == "/api/v1/capacity/site-resource-pools":
            return 200, {
                "revision": 1,
                "digest": "pools",
                "resource_pools": [],
            }
        if path == "/api/v1/capacity/site-capacity-buckets/version":
            return 200, {"revision": 1, "digest": "buckets"}
        if path == "/api/v1/capacity/site-capacity-buckets":
            return 200, {
                "revision": 1,
                "digest": "buckets",
                "capacity_buckets": [],
            }

        if path == "/api/v1/capacity/snapshot":
            return 200, {
                "resources": [
                    {
                        "resource_id": resource_id,
                        "resource_type": "compute.gpu",
                        "unit": "count",
                        "value": row["total_units"],
                        "available_units": self._available(resource_id),
                        "available": {
                            "gpu_count": self._available(resource_id)
                        },
                        "state": (
                            "available"
                            if self._available(resource_id) > 0
                            else "leased"
                        ),
                        "attributes": row["attributes"],
                        "enabled": True,
                    }
                    for resource_id, row in self.resources.items()
                    if row["enabled"]
                ]
            }

        if path == "/api/v1/capacity/probe":
            return 200, {"match": self._match(body["claim"])}

        if request.method == "POST" and path == "/api/v1/capacity/reservations":
            placement_key = body.get("placement_key")
            if not isinstance(placement_key, str) or not placement_key:
                return 422, {"detail": "placement_key is required"}
            if placement_key in self.placements:
                return 200, {
                    "reservation": self.reservations[self.placements[placement_key]]
                }
            match = self._match(body["claim"])
            if match is None:
                return 200, {"reservation": None}
            capacity_reservation_id = f"alloc-{next(self._ids)}"
            self.placements[placement_key] = capacity_reservation_id
            self.reservations[capacity_reservation_id] = {
                "capacity_reservation_id": capacity_reservation_id,
                "resource_id": match["resource_id"],
                "units": match["allocated_gpu_count"],
                "state": "reserved",
                "deal_ref": body.get("deal_ref") or {},
                "activated_at_utc": None,
            }
            self._emit("reserved", match["resource_id"])
            public_match = {
                key: value
                for key, value in match.items()
                if key not in {"resource_id", "host_id"}
            }
            return 200, {
                "reservation": {
                    **public_match,
                    "capacity_reservation_id": capacity_reservation_id,
                    "hold_expires_at": None,
                }
            }

        if path.endswith("/commit"):
            capacity_reservation_id = path.split("/")[-2]
            reservation = self.reservations.get(capacity_reservation_id)
            if reservation is None:
                return 404, {"detail": "not found"}
            reservation["state"] = "leased"
            reservation["lease_start_utc"] = body.get("lease_start_utc")
            reservation["lease_end_utc"] = body.get("lease_end_utc")
            reservation["activation_deadline_utc"] = self.activation_deadline_utc
            self._emit("committed", reservation["resource_id"])
            return 200, {"reservation": reservation}

        if path == "/api/v1/capacity/releases":
            if not body.get("capacity_reservation_id"):
                return 422, {"detail": "capacity_reservation_id is required"}
            reservation = self.reservations.get(body["capacity_reservation_id"])
            if reservation is None or reservation["state"] == "released":
                return 200, {"reservation": None}
            reservation["state"] = "released"
            reservation["failure_reason"] = body.get("failure_reason")
            reservation["failure_message"] = body.get("failure_message")
            self._emit("released", reservation["resource_id"])
            return 200, {
                "reservation": {
                    **reservation,
                    "allocated_gpu_count": reservation["units"],
                }
            }

        if path.endswith("/truncate-lease"):
            capacity_reservation_id = path.split("/")[-2]
            reservation = self.reservations.get(capacity_reservation_id)
            if reservation is None:
                return 200, {"reservation": None}
            reservation["lease_end_utc"] = body["lease_end_utc"]
            self._emit("lease_truncated", reservation["resource_id"])
            return 200, {"reservation": reservation}

        if path.endswith("/activate-lease"):
            capacity_reservation_id = path.split("/")[-2]
            reservation = self.reservations.get(capacity_reservation_id)
            if reservation is None:
                return 404, {"detail": "not found"}
            if reservation["state"] != "leased":
                return 409, {"detail": f"is {reservation['state']}; cannot activate"}
            if reservation.get("lease_end_utc") is None:
                return 409, {"detail": "has no lease tail; cannot activate"}
            if reservation["activated_at_utc"] is None:
                reservation["activated_at_utc"] = datetime.fromtimestamp(
                    injected_time.now(), timezone.utc
                ).isoformat()
            return 200, {"reservation": reservation}

        if request.method == "GET" and path == "/api/v1/capacity/reservations":
            escrow = params.get("escrow_uid")
            state = params.get("state")
            rows = [
                reservation
                for reservation in self.reservations.values()
                if (
                    escrow is None
                    or reservation["deal_ref"].get("escrow_uid") == escrow
                )
                and (state is None or reservation["state"] == state)
            ]
            return 200, {"reservations": rows, "total": len(rows)}

        if request.method == "GET" and path.startswith(
            "/api/v1/capacity/reservations/"
        ):
            capacity_reservation_id = path.rsplit("/", 1)[1]
            reservation = self.reservations.get(capacity_reservation_id)
            if reservation is None:
                return 404, {"detail": "not found"}
            return 200, {"reservation": reservation}

        if path == "/api/v1/capacity/events":
            after = int(params.get("after", 0))
            limit = int(params.get("limit", 500))
            page = [event for event in self.events if event["version"] > after][
                :limit
            ]
            latest = self.events[-1]["version"] if self.events else 0
            return 200, {"events": page, "latest_version": latest}

        return 404, {"detail": f"unhandled {path}"}

    def _match(self, claim: dict[str, Any]) -> dict[str, Any] | None:
        claim = claim or {}
        offering_mode = claim.get("offering_mode")
        if (
            not isinstance(offering_mode, str)
            or offering_mode not in self.deliverable_modes
        ):
            return None
        dimensions = claim.get("dimensions") or {}
        requested = int(dimensions.get("gpu_count") or claim.get("gpu_count") or 1)
        required_resource_type = claim.get("resource_type")
        if (
            required_resource_type is not None
            and required_resource_type != "compute.gpu"
        ):
            return None
        for resource_id, row in self.resources.items():
            if not row["enabled"]:
                continue
            attributes = row["attributes"]
            top_level = {"resource_id": resource_id, "pool_id": resource_id}
            mismatched = any(
                attributes.get(key, top_level.get(key)) != value
                for key, value in claim.items()
                if key not in (
                    "gpu_count",
                    "dimensions",
                    "resource_type",
                    "offering_mode",
                )
            )
            if mismatched or self._available(resource_id) < requested:
                continue
            return {
                "resource_id": resource_id,
                "pool_id": None,
                "member_id": None,
                "host_id": attributes.get("host_id"),
                "allocated_gpu_count": requested,
                "available_gpu_count": self._available(resource_id),
                "attributes": attributes,
            }
        return None
