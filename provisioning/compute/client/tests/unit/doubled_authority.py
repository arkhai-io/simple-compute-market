"""A doubled provisioning service, admitting each request as the service does.

It verifies the request's version 3 signature over the method, the raw query as
received and the exact body bytes; resolves the route from its table and requires
the request to state that route's operation, and its resource exactly when the
route has a target; requires the audience to name it, the signing instant to be
fresh by the process time source, the role to be one the route admits, and the
principal to be its caller. A request failing any of these is refused with a
signed answer over the request identity it states, as the service refuses it, and
the refusal's reason is recorded. An admitted request is recorded and answered
with the body the test programs, signed over the request it answers.

Every signer seed in these tests (a repeated byte) is a deterministic development
key that must never be used on a public network.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import injected_time
from compute_provisioning_contracts import (
    PROVISIONING_ROUTE_TABLE,
    ProvisioningRouteResolutionError,
)
from market_identity import (
    EMPTY_BODY,
    RequestBinding,
    Signer,
    VerifiedRequest,
    sign_market_response,
    stated_request_binding,
    verify_market_request,
)

#: The instant the process time source holds at the start of every test.
START = 1_800_000_000
#: The freshness bound the doubled authority holds a request's signing instant to.
SKEW = 300


@dataclass(frozen=True)
class Admission:
    """One admitted request: as it arrived, and as it verified."""

    request: httpx.Request
    verified: VerifiedRequest

    @property
    def body(self) -> Any:
        """The request's JSON body, or ``EMPTY_BODY`` where it sent none."""

        return json.loads(self.request.content) if self.request.content else EMPTY_BODY


def signed_json(signer: Signer, status: int, payload: Any, binding: RequestBinding) -> httpx.Response:
    """A JSON answer to ``binding``, signed by ``signer`` at the process's instant."""

    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return signed_content(signer, status, body, binding, content_type="application/json")


def signed_content(
    signer: Signer, status: int, body: bytes, binding: RequestBinding, *, content_type: str
) -> httpx.Response:
    signed = sign_market_response(
        signer=signer, status=status, body=body, request=binding, created=injected_time.now()
    )
    return httpx.Response(status, content=body, headers={"content-type": content_type, **signed.headers})


def received_query(request: httpx.Request) -> str:
    """The query suffix a request arrived with, as the service verifies it: ``?``
    and the raw query string exactly as received, or empty where there is none."""

    raw = request.url.query
    return "?" + raw.decode("latin-1") if raw else ""


class DoubledAuthority:
    """The provisioning service ``signer`` signs for, trusting ``caller``.

    ``answer`` is the admitted request's JSON body, or a callable given the
    :class:`Admission` returning it; ``text`` answers a text document instead.
    ``respond`` replaces the signed answer, given the request binding the answer
    should bind and the admission, for a test whose authority answers wrongly.
    ``tamper`` alters each request between the client and the authority, as an
    intermediary would.
    """

    def __init__(
        self,
        signer: Signer,
        caller: Signer,
        *,
        table: Any = PROVISIONING_ROUTE_TABLE,
        answer: Any = None,
        status: int = 200,
        text: str | None = None,
        respond: Callable[[RequestBinding, Admission], httpx.Response] | None = None,
        tamper: Callable[[httpx.Request], httpx.Request] | None = None,
    ) -> None:
        self.signer = signer
        self._caller = caller
        self._table = table
        self._answer = {"ok": True} if answer is None else answer
        self._status = status
        self._text = text
        self._respond = respond
        self._tamper = tamper
        self.admitted: list[Admission] = []
        self.refused: list[str] = []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self._tamper is not None:
            request = self._tamper(request)
        verification = verify_market_request(
            method=request.method,
            headers=request.headers,
            body=request.content,
            query=received_query(request),
        )
        if verification.request is None:
            stated = stated_request_binding(method=request.method, headers=request.headers)
            return self._refuse(stated, 401, verification.code.value)
        verified = verification.request
        try:
            contract, resource = self._table.resolve(request.method, request.url.path, _json_body(request))
        except ProvisioningRouteResolutionError:
            return self._refuse(verified.binding, 404, "operation_not_served")
        bound = RequestBinding(
            method=verified.method,
            operation=contract.operation,
            resource=resource,
            request_id=verified.request_id,
        )
        if (verified.operation, verified.resource) != (contract.operation, resource):
            return self._refuse(bound, 400, "operation_mismatch")
        if not verified.addressed_to(self.signer.identity):
            return self._refuse(bound, 421, "audience_mismatch")
        if not verified.fresh(now=injected_time.now(), max_skew=SKEW):
            return self._refuse(bound, 401, "timestamp_skew")
        if verified.role not in contract.allowed_roles:
            return self._refuse(bound, 403, "role_not_authorized")
        if verified.principal != self._caller.identity:
            return self._refuse(bound, 403, "wrong_principal")
        admission = Admission(request, verified)
        self.admitted.append(admission)
        if self._respond is not None:
            return self._respond(bound, admission)
        if self._text is not None:
            return signed_content(
                self.signer, self._status, self._text.encode("utf-8"), bound, content_type="application/yaml"
            )
        payload = self._answer(admission) if callable(self._answer) else self._answer
        return signed_json(self.signer, self._status, payload, bound)

    def _refuse(self, binding: RequestBinding | None, status: int, reason: str) -> httpx.Response:
        self.refused.append(reason)
        if binding is None:
            return httpx.Response(status, json={"code": reason})
        return signed_json(self.signer, status, {"code": reason}, binding)


def _json_body(request: httpx.Request) -> Any:
    """The body a route binding its resource from the body reads: the decoded
    JSON object, or ``None`` for any other body."""

    if request.content and request.headers.get("content-type") == "application/json":
        return json.loads(request.content)
    return None
