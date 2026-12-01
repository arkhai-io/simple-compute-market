"""A settled API-credit settlement retried after its escrow changed on chain.

Library integration: the settlement coordinator over the storefront's migrated
database, as the composition root builds it. The escrow verification and the
credits service's issuance are doubled where the module and the client reach
them: the coordinator's ``prepare`` is the domain runtime's, which resolves both
itself, so neither is a constructor argument it could be handed.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from arkhai_apicredits.settlement.credits_client import CreditsServiceClient
from market_alkahest.escrow_verification import EscrowVerificationError

from apicredits_storefront import settlement_stages
from tests.unit.test_settlement_fulfillment import (  # noqa: F401 - settled_db is a fixture
    _build_settlement_composition,
    _fulfilled,
    _issuance_result,
    _settlement_request,
    settled_db,
)


async def test_a_settle_retried_after_its_escrow_expired_is_answered_with_its_progress(
    settled_db, monkeypatch,
):
    """A settlement verified and issued is answered from its progress when the
    same settle arrives again after its escrow expired: the expiry governs only
    whether a new settlement may start, so the escrow is not verified again.
    """
    db, neg_id = settled_db
    verified = []
    issued = []

    async def verify(**kwargs):
        verified.append(kwargs)
        if len(verified) > 1:
            raise EscrowVerificationError("escrow has expired")
        return 0

    async def issue(self, request):
        issued.append(request)
        return _issuance_result(request)

    async def attest(_payload, _escrow_uid):
        return "0xfulfill"

    monkeypatch.setattr(settlement_stages, "verify_escrow_against_plan", verify)
    monkeypatch.setattr(CreditsServiceClient, "submit_credit_issuance", issue)
    client = SimpleNamespace(string_obligation=SimpleNamespace(do_obligation=attest))
    finished = asyncio.get_running_loop().create_future()
    _, _, coordinator = _build_settlement_composition(db, on_completion=finished.set_result)
    await coordinator.start(
        escrow_uid="0xexpiring", negotiation_id=neg_id, mechanism_client=client,
        chain_name="anvil", request=_settlement_request(neg_id),
    )
    await _fulfilled(finished)

    again = await coordinator.start(
        escrow_uid="0xexpiring", negotiation_id=neg_id, mechanism_client=client,
        chain_name="anvil", request=_settlement_request(neg_id),
    )

    assert again["status"] == "ready"
    assert len(verified) == 1
    assert len(issued) == 1
