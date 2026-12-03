"""A settled inference settlement retried after its escrow changed on chain.

The composed storefront through its lifespan, over the deal parties' scripted
chain, whose escrow verification refuses once the escrow has expired, and
scripted authority.
"""

from __future__ import annotations

from typing import Any

from market_alkahest.escrow_verification import EscrowVerificationError
from storefront_client.settlement_routes import SETTLE

from tests.integration.deal_parties import (
    BUYER_SIGNER,
    BUYER_WALLET,
    ScriptedChain,
    open_negotiation,
    publish_request,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ScriptedAuthority


class ExpiringChain(ScriptedChain):
    """An escrow that verifies once, then has expired."""

    async def verify_escrow(self, *, settlement_plan: dict[str, Any], **escrow: Any) -> int:
        if self.verified_against:
            raise EscrowVerificationError("escrow has expired")
        return await super().verify_escrow(settlement_plan=settlement_plan, **escrow)


async def test_a_settle_retried_after_its_escrow_expired_is_answered_with_its_progress(
    storefront, registries, monkeypatch
):
    """A settlement verified and issued is answered from its progress when the
    same settle arrives again after its escrow expired: the expiry governs only
    whether a new settlement may start, so the escrow is not verified again.
    """
    chain = ExpiringChain()
    authority = ScriptedAuthority()
    async with running(monkeypatch, chain, authority) as parties:
        listing = await parties.public.get_listing(
            (await parties.listings.publish_from_quota(publish_request(3))).listing_id
        )
        opened = await open_negotiation(parties, listing)

        async def settle() -> dict[str, Any]:
            return await parties.buyer.authenticated_request(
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

        await settle()
        settled = await parties.admin.wait_for_settlement(ESCROW_UID, timeout=10)
        again = await settle()

    assert (settled.ready, settled.status) == (True, "ready")
    assert again["status"] == "ready"
    assert len(chain.verified_against) == 1
    assert len(authority.requests) == 1
    assert chain.attestations == [ESCROW_UID]
