"""A double of the owning storefront's two callback routes, at the storefront
client's transport.

It answers the signed lease-end report and capacity-released callbacks as the
storefront does: a 200 signed by the storefront's publisher identity under the
version 3 response profile, bound to the request it answers, as the service's
client verifies it. A test scripts each route's next answers — an HTTP error
status, an explicit ``unsupported``, or an acknowledgement lost after the
storefront took the request — and reads back every request it took. The signing
identity is a public deterministic development fixture, never for a public
network.

It differs from the storefront in two ways, neither of which the service reads:
it verifies each request's version 3 signature but judges neither its signer's
trust, its freshness nor its audience, and an acknowledgement's body is
``{"status": "accepted"}`` rather than the storefront's full delivery or
fulfillment view — the service reads only an answer's ``status``.
"""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass, field

import httpx
import injected_time
from market_identity import (
    Signer,
    VerifiedRequest,
    sign_market_response,
    verify_market_request,
)

LEASE_ENDED = "lease_ended"
CAPACITY_RELEASED = "capacity_released"

#: An answer: an HTTP status to fail with, ``"unsupported"``, ``"lost"`` —
#: the storefront took the request and its acknowledgement never arrived — or
#: ``"in_progress"``, the admission core's signed 409 for an exact retry its
#: first attempt still holds.
ACKNOWLEDGE = 200
UNSUPPORTED = "unsupported"
LOST = "lost"
IN_PROGRESS = "in_progress"

_CAPACITY_RELEASED_PATH = "/api/v1/admin/fulfillment/events/capacity-released"


@dataclass(frozen=True)
class TakenRequest:
    route: str
    resource: str
    request_id: str
    #: The request's signed origin, its first signing instant.
    origin: int
    content: bytes
    role: str
    signer: str

    @property
    def body(self) -> dict:
        return json.loads(self.content)


@dataclass
class StorefrontPeerDouble:
    signer: Signer
    requests: list[TakenRequest] = field(default_factory=list)
    _scripts: dict[str, deque] = field(default_factory=dict)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def answer(self, route: str, *answers: int | str) -> None:
        """Answer the route's next requests with ``answers``, in order, then
        acknowledge."""
        self._scripts.setdefault(route, deque()).extend(answers)

    def taken(self, route: str) -> list[TakenRequest]:
        return [request for request in self.requests if request.route == route]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == _CAPACITY_RELEASED_PATH:
            route = CAPACITY_RELEASED
            resource = json.loads(request.content)["capacity_reservation_id"]
        elif path.endswith("/lease-ended"):
            route = LEASE_ENDED
            resource = path.rstrip("/").split("/")[-2]
        else:
            return httpx.Response(404, json={"detail": "not found"})
        query = request.url.query.decode("ascii")
        verified = verify_market_request(
            method=request.method,
            headers=request.headers,
            body=request.content,
            query=f"?{query}" if query else "",
        ).request
        if verified is None:
            return httpx.Response(401, json={"detail": "the request did not verify"})
        taken = TakenRequest(
            route,
            resource,
            verified.request_id,
            verified.origin,
            request.content,
            verified.role,
            verified.principal.identifier,
        )
        script = self._scripts.get(route)
        answer = script.popleft() if script else ACKNOWLEDGE
        if answer == LOST:
            self.requests.append(taken)
            raise httpx.ReadError("acknowledgement lost", request=request)
        self.requests.append(taken)
        if isinstance(answer, int) and answer != ACKNOWLEDGE:
            return httpx.Response(answer, json={"detail": "refused by the storefront double"})
        if answer == IN_PROGRESS:
            return self._signed(
                verified,
                {"code": "request_in_progress", "detail": "The authenticated request is still in progress"},
                status=409,
            )
        body = {"status": "unsupported"} if answer == UNSUPPORTED else {"status": "accepted"}
        return self._signed(verified, body)

    def _signed(self, verified: VerifiedRequest, body: dict, *, status: int = 200) -> httpx.Response:
        content = json.dumps(body).encode()
        signed = sign_market_response(
            signer=self.signer,
            status=status,
            body=content,
            request=verified,
            created=injected_time.now(),
        )
        return httpx.Response(
            status,
            content=content,
            headers={"content-type": "application/json", **signed.headers},
        )
