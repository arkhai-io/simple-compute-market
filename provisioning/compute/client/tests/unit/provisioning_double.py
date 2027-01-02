"""A provisioning service that answers a client's requests as it is told to, signing each answer."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import httpx
import injected_time
from compute_provisioning_client import ProvisioningSite, signed_client
from compute_provisioning_client.fixtures.service import requested_operation
from compute_provisioning_client.signed import ComputeProvisioningClient
from market_identity import RequestBinding, Signer, TrustedIdentitySet, verify_market_request
from market_identity.fixtures.messages import build_signed_response, development_authority, development_signer

BASE_URL = "https://provisioning.example"
AUTHORITY = development_authority("ed25519")
CALLER = development_signer("ed25519")
TRUSTED = TrustedIdentitySet(identities=(AUTHORITY.identity,))


def _query(request: httpx.Request) -> str:
    query = request.url.query.decode("ascii")
    return f"?{query}" if query else ""


@dataclass
class ProvisioningDouble:
    """Verifies each request, and answers it with the body ``answers`` gives its operation, and
    ``status``, a string as the YAML document it is; ``sent`` is every request that reached
    it."""

    answers: Mapping[str, Any]
    status: int = 200
    signer: Signer = AUTHORITY
    sent: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        operation, resource = requested_operation(request)
        signed_request = verify_market_request(
            method=request.method, headers=request.headers, body=request.content, query=_query(request)
        ).request
        assert signed_request is not None and signed_request.principal == CALLER.identity
        assert (signed_request.operation, signed_request.resource) == (operation, resource)
        answer = self.answers[operation]
        document = isinstance(answer, str)
        signed = build_signed_response(
            signer=self.signer,
            request=RequestBinding(
                method=request.method,
                operation=operation,
                resource=resource,
                request_id=request.headers["Market-Request-ID"],
            ),
            status=self.status,
            body=answer.encode() if document else json.dumps(answer).encode(),
            created=injected_time.now(),
        )
        kind = {"content-type": "application/yaml" if document else "application/json"}
        return httpx.Response(signed.status, headers={**signed.headers, **kind}, content=signed.body)

    def body(self, index: int = -1) -> Any:
        return json.loads(self.sent[index].content)

    def client(self, *, role: str = "admin", **options: Any) -> ComputeProvisioningClient:
        return signed_client(
            BASE_URL, signer=CALLER, role=role, trusted=TRUSTED, transport=httpx.MockTransport(self), **options
        )

    def site(
        self, trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet] = TRUSTED
    ) -> ProvisioningSite:
        return ProvisioningSite(
            f"{BASE_URL}/", signer=CALLER, trusted=trusted, transport=httpx.MockTransport(self)
        )
