"""A purchase is delivered with the address the authority resolved from its route.

The buyer negotiates, settles, and reads its result through the storefront's
typed client. Beyond the storefront, the chain is scripted at the Alkahest
stage's injected escrow verifier and attestation client, and the inference
authority at its HTTP boundary, answering the result version that carries the
route's address. Every key and address is a deterministic development value.
"""

from __future__ import annotations

import json

from storefront_client.settlement_routes import SETTLE

from tests.integration.deal_parties import (
    BUYER_SIGNER,
    BUYER_WALLET,
    ScriptedChain,
    open_negotiation,
    publish_request,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ROUTE_ADDRESS, ScriptedAuthority


async def test_a_settled_purchase_is_delivered_with_the_routes_address_and_keeps_it(
    storefront, registries, monkeypatch
):
    chain = ScriptedChain()
    authority = ScriptedAuthority()
    async with running(monkeypatch, chain, authority) as parties:
        listing = await parties.public.get_listing(
            (await parties.listings.publish_from_quota(publish_request(3))).listing_id
        )
        opened = await open_negotiation(parties, listing)
        # Raw, as this suite's other settles: the typed settle sends no
        # chain, which this storefront's Alkahest settle requires.
        await parties.buyer.authenticated_request(
            "POST",
            SETTLE.path(ESCROW_UID),
            role=SETTLE.role,
            operation=SETTLE.operation,
            resource=ESCROW_UID,
            body={
                "negotiation_id": opened["negotiation_id"],
                "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
                "buyer_evm_address": BUYER_WALLET,
                "chain_name": "anvil",
            },
        )
        settled = await parties.admin.wait_for_settlement(ESCROW_UID, timeout=10)
        delivered = await parties.buyer.get_settle_status(ESCROW_UID)
        authority.route_address = "http://moved-gateway.test:8090/v1"
        read_again = await parties.buyer.get_settle_status(ESCROW_UID)

    assert (settled.ready, settled.status) == (True, "ready")
    (body,) = authority.requests
    assert body["result_versions"] == [2]
    for status in (delivered, read_again):
        assert status.tenant_credentials["base_url"] == ROUTE_ADDRESS
        assert json.loads(status.extra["connection_details"])["base_url"] == ROUTE_ADDRESS
