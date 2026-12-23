"""Settlement holds the recorded physical terms to the signed Agreement."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from arkhai_bare_metal import BareMetalTerms
from market_core.schemas import Agreement

from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.settlement_service import (
    BareMetalSettlementService,
    SettlementRequestError,
)

LISTING_ID = "listing-1"
NEGOTIATION_ID = "neg-1"


def _agreement(*, stated: int | None) -> Agreement:
    """An Agreement for one day whose signed message states ``stated`` seconds."""
    return Agreement(
        negotiation_id=NEGOTIATION_ID,
        listing_id=LISTING_ID,
        listing_hash="0" * 64,
        buyer={"scheme": "ed25519", "identifier": "buyer"},
        seller={"scheme": "ed25519", "identifier": "seller"},
        amount=100,
        duration_seconds=86400,
        start_utc="2030-01-01T00:00:00Z",
        accepted_at="2030-01-01T00:00:00Z",
        provision_terms={"kind": "bare_metal.v2", "version": 1, "payload": {
            **({} if stated is None else {"duration_seconds": stated}),
            "access_method": "ssh",
            "ssh_public_key": "ssh-ed25519 fixture",
        }},
    )


async def _physical_terms(*, stated: int | None):
    db = MagicMock()
    db._market_domain = get_market_domain_contract()
    db.load_bare_metal_terms = AsyncMock(return_value=BareMetalTerms(
        host_id="machine-1",
        physical_host_id="physical-1",
        listing_ref=LISTING_ID,
        duration_seconds=86400,
        ssh_public_key="ssh-ed25519 fixture",
    ))
    db.load_listing = AsyncMock(return_value={"listing_id": LISTING_ID})
    db.load_bare_metal_listing_payload = AsyncMock(return_value=SimpleNamespace(
        host_id="machine-1", physical_host_id="physical-1",
    ))
    service = BareMetalSettlementService(
        db=db, seller_wallet=None, chain_clients={}, chain_config_paths={},
        verify_escrow=AsyncMock(), settlement_runtime=MagicMock(),
    )
    thread = {
        "our_listing_id": LISTING_ID,
        "agreed_duration_seconds": 86400,
        "agreement_bytes": _agreement(stated=stated).model_dump_json(),
    }
    return await service.physical_terms(thread, NEGOTIATION_ID)


@pytest.mark.parametrize("stated", [None, 86400])
async def test_a_signed_message_may_state_the_agreed_duration_or_none(stated):
    terms, _ = await _physical_terms(stated=stated)

    assert terms.duration_seconds == 86400


async def test_a_signed_message_stating_another_duration_is_refused():
    with pytest.raises(SettlementRequestError, match="differ from the Agreement"):
        await _physical_terms(stated=3600)
