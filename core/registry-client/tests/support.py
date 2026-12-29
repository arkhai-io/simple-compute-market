"""A registry that answers a client's requests as it is told to, signing each answer."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx
import injected_time
from market_identity import RequestBinding, Signer, TrustedIdentitySet
from market_identity.fixtures.messages import build_signed_response, development_authority, development_signer

from registry_client import RegistryClient, signed_client

BASE_URL = "https://registry.example"
AUTHORITY = development_authority("ed25519")
EMPTY_PAGE = {"items": [], "count": 0, "total_after_filter": 0}


@dataclass
class Registry:
    """Answers each request with the next of ``answers``, a status and a JSON body, or
    with its last; ``sent`` is every request that reached it."""

    answers: list[tuple[int, Any]]
    signer: Signer = AUTHORITY
    sent: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        status, body = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        content = body if isinstance(body, bytes) else json.dumps(body).encode()
        if "Market-Operation" not in request.headers:
            return httpx.Response(status, content=content)
        signed = build_signed_response(
            signer=self.signer,
            request=RequestBinding(
                method=request.method,
                operation=request.headers["Market-Operation"],
                resource=request.headers.get("Market-Resource"),
                request_id=request.headers["Market-Request-ID"],
            ),
            status=status,
            body=content,
            created=injected_time.now(),
        )
        return httpx.Response(signed.status, headers=signed.headers, content=signed.body)

    def client(self, **options: Any) -> RegistryClient:
        return signed_client(
            BASE_URL,
            signer=development_signer("ed25519"),
            role="buyer",
            trusted=TrustedIdentitySet(identities=(AUTHORITY.identity,)),
            transport=httpx.MockTransport(self),
            **options,
        )
