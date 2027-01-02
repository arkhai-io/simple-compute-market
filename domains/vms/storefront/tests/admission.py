"""The storefront's application in this process, admitted as its composition admits it, and
the typed client that calls it.

Every answer a client is given is held to the storefront's specification (:func:`served`).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping
from importlib import resources
from typing import Any

import httpx
import injected_time
from fastapi import FastAPI
from market_authenticated_requests import AuthenticatedApplication, install_service
from market_identity import (
    EMPTY_BODY,
    Identity,
    MarketRequest,
    RequestBinding,
    RotationIntent,
    RotationRequest,
    Signer,
    TrustedIdentitySet,
    canonical_json,
    sign_market_request,
    sign_rotation,
    verify_market_response,
)
from market_signed_http import NetworkTransport
from market_signed_http.fixtures.answer_check import AnswerCheck, rejection_test
from vm_storefront_client import VmStorefrontClient, signed_client
from vm_storefront_client.generated import IdentityStatus, Principal

import market_storefront.admission as admission
from market_storefront.routes import storefront_routes

BASE_URL = "http://test"

#: The storefront's specification.
DOCUMENT = json.loads(resources.files("market_storefront").joinpath("openapi.json").read_bytes())


def application(*, injected_time: bool = False) -> AuthenticatedApplication:
    """Every operation the storefront serves, on an application with none of its lifespan."""

    return install_service(FastAPI(), storefront_routes(injected_time=injected_time), admission=admission.core)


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
) -> VmStorefrontClient:
    """The storefront's client signing as ``signer``, trusting ``publisher``'s answers."""

    return signed_client(
        base_url,
        signer=signer,
        role=role,
        trusted=TrustedIdentitySet(identities=(publisher,)),
        transport=transport or served(app, base_url=base_url),
    )


def reaching(base_url: str, signer: Signer, role: str, *, publisher: Identity) -> VmStorefrontClient:
    """:func:`client_of` for a storefront served at ``base_url``, over the network."""

    return signed_client(
        base_url,
        signer=signer,
        role=role,
        trusted=TrustedIdentitySet(identities=(publisher,)),
        transport=AnswerCheck(NetworkTransport(), DOCUMENT, base_url),
    )


async def run_cycle(client: VmStorefrontClient, loop: str) -> dict[str, Any]:
    """Run one cycle of ``loop`` as an operator does; its report, in the loop's own terms."""

    return (await client.admin_run_lifecycle_cycle(loop)).to_dict()


async def preview_cycle(client: VmStorefrontClient, loop: str) -> dict[str, Any]:
    """What ``loop``'s next cycle would do, in the loop's own terms."""

    return (await client.admin_dry_run_lifecycle_cycle(loop)).to_dict()


async def system_status(client: VmStorefrontClient) -> dict[str, Any]:
    """The storefront's signed status as JSON, each member it left out absent."""

    return (await client.get_system_status()).to_dict()


def identity_of(principal: Principal | Mapping[str, Any]) -> Identity:
    """The identity a principal in an answer names, which the generated classes hold as a
    :class:`Principal` or, where the answer may hold none, as its JSON."""

    return Identity.model_validate(principal.to_dict() if isinstance(principal, Principal) else principal)


async def rotate(
    admin: VmStorefrontClient,
    *,
    authority: str,
    subject: str,
    current: Signer,
    replacement: Signer,
    nonce: str,
    overlap_seconds: int,
    expires_at: int,
    headers: dict[str, str] | None = None,
) -> IdentityStatus:
    """Replace ``subject``'s principal ``current`` by ``replacement``, each proving itself."""

    rotation = sign_rotation(
        current_signer=current,
        replacement_signer=replacement,
        intent=RotationIntent(
            current=current.identity,
            replacement=replacement.identity,
            subject=subject,
            authority=authority,
            nonce=nonce,
            overlap_seconds=overlap_seconds,
            expires_at=expires_at,
        ),
    )
    return await admin.rotate_identity(rotation.model_dump(mode="json"), _headers=headers)


async def retire(
    admin: VmStorefrontClient, rotation: RotationRequest, *, headers: dict[str, str] | None = None
) -> IdentityStatus:
    """End the overlap of ``rotation``, retiring the principal it replaced."""

    intent = rotation.intent
    retirement = {
        "authority": intent.authority,
        "subject": intent.subject,
        "rotation_nonce": intent.nonce,
        "principal": intent.current.model_dump(mode="json"),
    }
    return await admin.retire_identity(retirement, _headers=headers)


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


async def send_signed(
    transport: httpx.AsyncBaseTransport,
    method: str,
    path: str,
    *,
    signer: Signer,
    role: str,
    operation: str,
    resource: str | None,
    audience: Identity,
    query: str = "",
    sent_query: str | None = None,
    headers: dict[str, str] | None = None,
    body: Any = EMPTY_BODY,
    created: int | None = None,
    request_id: str | None = None,
    refused: tuple[int, str | None] | None = None,
) -> httpx.Response:
    """A signed request no typed client sends, and its answer, held to be signed by
    ``audience``.

    ``refused`` is the status and code a rejection path expects. ``sent_query`` replaces the
    signed ``query`` on the way, and ``headers`` are added to it, as an intermediary would.
    """

    content = b"" if body is EMPTY_BODY else canonical_json(body)
    created = injected_time.now() if created is None else created
    request = MarketRequest(
        method=method,
        role=role,
        operation=operation,
        resource=resource,
        request_id=request_id or uuid.uuid4().hex,
        origin=created,
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=content,
        created=created,
        query=query,
        audience=TrustedIdentitySet(identities=(audience,)),
    )
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as raw:
        response = await raw.request(
            method,
            path + (query if sent_query is None else sent_query),
            content=content or None,
            headers={**signed.headers, "Content-Type": "application/json", **(headers or {})},
            extensions=rejection_test(*refused) if refused else {},
        )
    verify_answer(response, request=request.binding, publisher=audience)
    return response


async def open_negotiation(
    buyer: VmStorefrontClient,
    *,
    listing_id: str,
    provision_terms: dict[str, Any],
    initial_amount: int | None = None,
    settlement_selection: dict[str, Any] | None = None,
    proposal_fields: dict[str, Any] | None = None,
    escrow_address: str | None = None,
    chain_name: str = "anvil",
    token: str | None = None,
    literal_fields: dict[str, Any] | None = None,
    escrow_expiration_unix: int | None = None,
    headers: dict[str, str] | None = None,
    **escrow: Any,
) -> dict[str, Any]:
    """Open a negotiation as ``buyer``, offering ``initial_amount``; the storefront's answer.

    An opening that names no ``escrow_address`` says nothing of an escrow: it is for a
    mechanism that has none, which ``settlement_selection`` names.
    """

    amount = {} if initial_amount is None else {"amount": str(initial_amount)}
    proposal: dict[str, Any] = {"fields": {**amount, **(proposal_fields or {})}}
    if escrow_address is not None:
        proposal |= {
            "chain_name": chain_name,
            "escrow_address": escrow_address,
            "literal_fields": {**({"token": token} if token else {}), **(literal_fields or {})},
            "expiration_unix": escrow_expiration_unix or injected_time.now() + 3600,
            **escrow,
        }
    opened = await buyer.negotiate_new(
        {
            "listing_id": listing_id,
            "buyer_principal": buyer.principal.model_dump(mode="json"),
            "provision_terms": provision_terms,
            "proposal": proposal,
            "settlement_selection": settlement_selection,
        },
        _headers=headers,
    )
    return opened.to_dict()
