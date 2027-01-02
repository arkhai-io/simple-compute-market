"""The storefront's application in this process, admitted as its composition admits it, and
the typed client that calls it.

Every answer a client is given is held to the storefront's specification (:func:`served`).
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

import httpx
import injected_time
from apicredits_storefront_client import CreditsStorefrontClient, signed_client
from core_storefront.identity_config import administrator_trust
from fastapi import FastAPI
from market_authenticated_requests import AuthenticatedApplication, install_service
from market_identity import (
    EMPTY_BODY,
    Identity,
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    canonical_json,
    sign_market_request,
    verify_market_response,
)
from market_signed_http.fixtures.answer_check import AnswerCheck, rejection_test

import apicredits_storefront.admission as admission
from apicredits_storefront.routes import storefront_routes

BASE_URL = "http://seller"

#: The storefront's specification.
DOCUMENT = json.loads(resources.files("apicredits_storefront").joinpath("openapi.json").read_bytes())


def application(*, injected_time: bool = False) -> AuthenticatedApplication:
    """Every operation the storefront serves, on an application with none of its lifespan."""

    return install_service(
        FastAPI(), storefront_routes(injected_time=injected_time), admission=admission.storefront_core
    )


def served(app: Any, *, raise_app_exceptions: bool = True, base_url: str = BASE_URL) -> AnswerCheck:
    """The transport to ``app``, served at ``base_url``, holding each answer to the
    specification."""

    inner = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    return AnswerCheck(inner, DOCUMENT, base_url)


def client_of(
    app: Any,
    signer: Signer,
    role: str,
    *,
    publisher: Identity,
    transport: httpx.AsyncBaseTransport | None = None,
    base_url: str = BASE_URL,
) -> CreditsStorefrontClient:
    """The storefront's client signing as ``signer``, trusting ``publisher``'s answers."""

    return signed_client(
        base_url,
        signer=signer,
        role=role,
        trusted=TrustedIdentitySet(identities=(publisher,)),
        transport=transport or served(app, base_url=base_url),
    )


def verify_answer(response: httpx.Response, *, request: RequestBinding, publisher: Identity) -> None:
    """Hold ``response`` to be ``publisher``'s signed answer to ``request``."""

    verification = verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=request,
        expected_principals=TrustedIdentitySet(identities=(publisher,)),
        now=injected_time.now(),
        max_skew=300,
    )
    assert verification.verified, verification.code


async def send_refused(
    transport: httpx.AsyncBaseTransport,
    method: str,
    path: str,
    *,
    signer: Signer,
    role: str,
    operation: str,
    resource: str | None,
    audience: Identity,
    status: int,
    code: str | None = None,
    query: str = "",
    sent_query: str | None = None,
    body: Any = EMPTY_BODY,
) -> httpx.Response:
    """A signed request no typed client sends, for a rejection path, held to be answered
    with ``status`` and ``code`` in an answer ``audience`` signed. ``sent_query`` replaces the
    signed ``query`` on the way, as an intermediary would."""

    content = b"" if body is EMPTY_BODY else canonical_json(body)
    now = injected_time.now()
    request = MarketRequest(
        method=method, role=role, operation=operation, resource=resource, request_id="refused", origin=now
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=content,
        created=now,
        query=query,
        audience=TrustedIdentitySet(identities=(audience,)),
    )
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as raw:
        response = await raw.request(
            method,
            path + (query if sent_query is None else sent_query),
            content=content or None,
            headers={**signed.headers, "Content-Type": "application/json"},
            extensions=rejection_test(status, code),
        )
    verify_answer(response, request=request.binding, publisher=audience)
    return response


def trust_administrators(monkeypatch: Any, *administrators: Identity) -> None:
    """Make ``administrators`` the storefront's configured administrators, each
    under a subject of its own."""

    trust = administrator_trust(
        {f"administrator-{index}": (principal,) for index, principal in enumerate(administrators)}
    )
    monkeypatch.setattr(admission, "administrator_identities", lambda: trust)
