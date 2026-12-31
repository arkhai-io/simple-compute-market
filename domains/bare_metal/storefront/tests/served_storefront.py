"""The storefront's typed client over its application in this process, or served on a loopback
port, and the calls several suites make through it.

Every answer a client here is given is held to the storefront's specification.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from importlib import resources
from typing import Any

import httpx
import injected_time
from bare_metal_storefront_client import BareMetalStorefrontClient, signed_client, unsigned_client
from bare_metal_storefront_client.generated import (
    IdentityStatus,
    NegotiationAnswer,
)
from market_contact_exchange import BuyerIntroductions
from market_deal_lifecycle_contracts.models import DealPage, LifecycleRead
from market_identity import Identity, RotationIntent, RotationRequest, Signer, TrustedIdentitySet, sign_rotation
from market_signed_http import NetworkTransport
from market_signed_http.fixtures.answer_check import AnswerCheck

BASE_URL = "http://seller"

#: The storefront's specification.
DOCUMENT = json.loads(resources.files("arkhai_bare_metal_storefront").joinpath("openapi.json").read_bytes())


def served(app: Any, *, raise_app_exceptions: bool = True, base_url: str = BASE_URL) -> AnswerCheck:
    """The transport to ``app``, served at ``base_url``, holding each answer to the
    specification."""

    inner = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    return AnswerCheck(inner, DOCUMENT, base_url)


def reached(base_url: str) -> AnswerCheck:
    """:func:`served` for a storefront served at ``base_url``, over the network."""

    return AnswerCheck(NetworkTransport(), DOCUMENT, base_url)


def client_of(
    app: Any, signer: Signer, role: str, *, publisher: Identity, transport: httpx.AsyncBaseTransport | None = None
) -> BareMetalStorefrontClient:
    """The storefront's client signing as ``signer``, trusting ``publisher``'s answers."""

    return signed_client(
        BASE_URL,
        signer=signer,
        role=role,
        trusted=TrustedIdentitySet(identities=(publisher,)),
        transport=transport or served(app),
    )


def public_client(app: Any) -> BareMetalStorefrontClient:
    """The storefront's client with no credential, for its unsigned reads."""

    return unsigned_client(BASE_URL, transport=served(app))


async def run_cycle(client: BareMetalStorefrontClient, loop: str, **options: Any) -> dict[str, Any]:
    """Run one cycle of ``loop`` as an operator does; its report, in the loop's own terms."""

    return (await client.admin_run_lifecycle_cycle(loop, **options)).to_dict()


async def preview_cycle(client: BareMetalStorefrontClient, loop: str, **options: Any) -> dict[str, Any]:
    """What ``loop``'s next cycle would do, in the loop's own terms."""

    return (await client.admin_dry_run_lifecycle_cycle(loop, **options)).to_dict()


async def system_status(client: BareMetalStorefrontClient) -> dict[str, Any]:
    """The storefront's signed status as JSON, as the storefront sent it."""

    return (await client.get_system_status_without_preload_content()).json()


# The lifecycle's contract types refuse a member they do not state, and a generated answer
# states each one it lacks as null, so these parse the answer's own body.


async def buyer_read(buyer: BareMetalStorefrontClient, negotiation_id: str) -> LifecycleRead:
    """The deal's lifecycle, as its buyer reads it."""

    answer = await buyer.lifecycle_buyer_read_with_http_info(negotiation_id)
    return LifecycleRead.model_validate_json(answer.raw_data)


async def seller_read(administrator: BareMetalStorefrontClient, negotiation_id: str) -> LifecycleRead:
    """The deal's lifecycle, as the storefront's administrator reads it."""

    answer = await administrator.lifecycle_seller_read_with_http_info(negotiation_id)
    return LifecycleRead.model_validate_json(answer.raw_data)


async def deal_page(administrator: BareMetalStorefrontClient, **query: Any) -> DealPage:
    """One page of the storefront's deals, the first unless ``continuation`` names another."""

    return DealPage.model_validate_json((await administrator.lifecycle_list_with_http_info(**query)).raw_data)


async def rotate(
    admin: BareMetalStorefrontClient,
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
    admin: BareMetalStorefrontClient, rotation: RotationRequest, *, headers: dict[str, str] | None = None
) -> IdentityStatus:
    """End the overlap of ``rotation``, retiring the principal it replaced."""

    intent = rotation.intent
    return await admin.retire_identity(
        {
            "authority": intent.authority,
            "subject": intent.subject,
            "rotation_nonce": intent.nonce,
            "principal": intent.current.model_dump(mode="json"),
        },
        _headers=headers,
    )


async def open_negotiation(
    buyer: BareMetalStorefrontClient,
    *,
    listing_id: str,
    provision_terms: Mapping[str, Any],
    initial_amount: int | None = None,
    settlement_selection: Mapping[str, Any] | None = None,
    proposal_fields: Mapping[str, Any] | None = None,
    escrow_address: str | None = None,
    chain_name: str = "",
    token: str | None = None,
    literal_fields: Mapping[str, Any] | None = None,
    escrow_expiration_unix: int | None = None,
    demands: list[dict[str, Any]] | None = None,
    buyer_agent_url: str = "",
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Open a negotiation as ``buyer``, offering ``initial_amount``; the storefront's answer.

    An opening that names no ``escrow_address`` says nothing of an escrow: it is for a
    mechanism that has none, which ``settlement_selection`` names.
    """

    amount = {} if initial_amount is None else {"amount": str(initial_amount)}
    proposal: dict[str, Any] = {"fields": {**amount, **(proposal_fields or {})}}
    if escrow_address is not None:
        proposal |= {
            "chain_name": chain_name or "anvil",
            "escrow_address": escrow_address,
            "literal_fields": {**({"token": token} if token else {}), **(literal_fields or {})},
            "expiration_unix": escrow_expiration_unix or injected_time.now() + 3600,
            **({"demands": demands} if demands else {}),
        }
    opened = await buyer.negotiate_new(
        {
            "listing_id": listing_id,
            "buyer_principal": buyer.principal.model_dump(mode="json"),
            "provision_terms": provision_terms,
            "proposal": proposal,
            "settlement_selection": settlement_selection,
            "buyer_agent_url": buyer_agent_url,
        },
        _headers=headers,
    )
    return opened.to_dict()


async def answer_round(
    buyer: BareMetalStorefrontClient,
    negotiation_id: str,
    *,
    action: str,
    headers: dict[str, str] | None = None,
    **stated: Any,
) -> NegotiationAnswer:
    """Take the negotiation's next round as ``buyer``."""

    return await buyer.negotiate_continue(
        negotiation_id,
        {"action": action, "buyer_principal": buyer.principal.model_dump(mode="json"), **stated},
        _headers=headers,
    )


class _IntroductionCalls:
    """One party's introduction calls through ``client``, each stating ``headers``."""

    def __init__(self, client: BareMetalStorefrontClient, headers: dict[str, str] | None) -> None:
        self._client = client
        self._headers = headers

    def start_introduction(self, body: dict[str, Any]) -> dict[str, Any]:
        return json.loads(self._client.start_introduction_sync_with_http_info(body, _headers=self._headers).raw_data)

    def read_introduction(self, obligation_ref: str) -> dict[str, Any]:
        answer = self._client.read_introduction_sync_with_http_info(obligation_ref, _headers=self._headers)
        return json.loads(answer.raw_data)

    def end_introduction(self, obligation_ref: str, body: dict[str, Any]) -> dict[str, Any]:
        answer = self._client.end_introduction_sync_with_http_info(obligation_ref, body, _headers=self._headers)
        return json.loads(answer.raw_data)


def introductions(client: BareMetalStorefrontClient, *, headers: dict[str, str] | None = None) -> BuyerIntroductions:
    """The introductions of the party ``client`` signs as, of which the seller starts none.

    An exact retry is given the ``headers`` of its first request, which name its identity.
    """

    return BuyerIntroductions(_IntroductionCalls(client, headers))
