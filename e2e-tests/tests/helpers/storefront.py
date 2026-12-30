"""Builds every client of a compute storefront that the harness uses, and sends the calls the
compute scenarios share."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import bare_metal_storefront_client
import injected_time
import vm_storefront_client
from bare_metal_storefront_client import BareMetalStorefrontClient
from market_deal_lifecycle_contracts.models import DealPage, LifecycleRead
from market_signed_http import NetworkTransport
from market_signed_http.fixtures.answer_check import AnswerCheck
from vm_storefront_client import VmStorefrontClient

#: How long past the storefront's own bound a caller waits for a long-poll's answer.
_ANSWER_SECONDS = 10.0


def checked_storefront_client(url: str, **options: Any) -> VmStorefrontClient:
    """A client of the VM storefront at ``url`` that holds every whole answer to the
    storefront's API specification. ``options`` are its ``signed_client``'s: the signer, its
    role, and the principals trusted to answer."""

    check = AnswerCheck(NetworkTransport(), vm_storefront_client.specification(), url)
    return vm_storefront_client.signed_client(url, transport=check, **options)


def checked_bare_metal_storefront_client(url: str, **options: Any) -> BareMetalStorefrontClient:
    """:func:`checked_storefront_client` for the bare-metal storefront."""

    check = AnswerCheck(NetworkTransport(), bare_metal_storefront_client.specification(), url)
    return bare_metal_storefront_client.signed_client(url, transport=check, **options)


def public_bare_metal_storefront_client(url: str) -> BareMetalStorefrontClient:
    """A client that signs nothing, for what the bare-metal storefront at ``url`` answers
    anybody, its answers held to the specification as every other's are."""

    check = AnswerCheck(NetworkTransport(), bare_metal_storefront_client.specification(), url)
    return bare_metal_storefront_client.unsigned_client(url, transport=check)


def open_negotiation(
    buyer: Any,
    *,
    listing_id: str,
    provision_terms: Mapping[str, Any],
    initial_amount: int,
    settlement_selection: Mapping[str, Any] | None = None,
    escrow_address: str | None = None,
    chain_name: str = "anvil",
    token: str | None = None,
    literal_fields: Mapping[str, Any] | None = None,
    demands: Sequence[Mapping[str, Any]] | None = None,
    escrow_expiration_unix: int | None = None,
) -> dict[str, Any]:
    """Open a negotiation as ``buyer``, offering ``initial_amount`` base units; the
    storefront's answer.

    An opening that names no ``escrow_address`` says nothing of an escrow: it is for a
    mechanism that has none, which ``settlement_selection`` names.
    """

    # A digit string: a base-unit amount can be past every number JSON can sign.
    proposal: dict[str, Any] = {"fields": {"amount": str(initial_amount)}}
    if escrow_address is not None:
        proposal |= {
            "chain_name": chain_name,
            "escrow_address": escrow_address,
            "literal_fields": {**({"token": token} if token else {}), **(literal_fields or {})},
            "expiration_unix": escrow_expiration_unix or injected_time.now() + 3600,
            **({} if demands is None else {"demands": list(demands)}),
        }
    opened: dict[str, Any] = buyer.negotiate_new_sync({
        "listing_id": listing_id,
        "buyer_principal": buyer.principal.model_dump(mode="json"),
        "provision_terms": provision_terms,
        "proposal": proposal,
        "settlement_selection": settlement_selection,
    }).to_dict()
    return opened


def wait_for_settlement(administrator: Any, settlement_ref: str, *, timeout: float) -> Any:
    """What the settlement came to, once it ended or ``timeout`` seconds passed; the
    storefront holds the request open until then."""

    return administrator.wait_for_settlement_sync(
        settlement_ref, timeout=timeout, _request_timeout=timeout + _ANSWER_SECONDS
    )


# The lifecycle's contract types refuse a member they do not state, and a generated answer
# states each one it lacks as null, so these parse the answer's own body.


def lifecycle_read(buyer: Any, negotiation_id: str) -> LifecycleRead:
    """The storefront's lifecycle read of the deal, as its buyer reads it."""

    answer = buyer.lifecycle_buyer_read_sync_with_http_info(negotiation_id)
    return LifecycleRead.model_validate_json(answer.raw_data)


def deal_page(administrator: Any, continuation: str | None = None) -> DealPage:
    """One page of the seller's deals, the first unless ``continuation`` names another."""

    answer = administrator.lifecycle_list_sync_with_http_info(
        limit=100, continuation=continuation
    )
    return DealPage.model_validate_json(answer.raw_data)
