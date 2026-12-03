"""A settled API-credit settlement retried after its escrow changed on chain.

Library integration: the settlement coordinator over the storefront's migrated
database, as the composition root builds it, with the escrow verification and
the authority's issuance doubled through the Alkahest stage's seams.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from market_alkahest.escrow_verification import EscrowVerificationError

from tests.unit.test_settlement_fulfillment import (  # noqa: F401 - settled_db is a fixture
    _build_settlement_composition,
    _FakeAuthority,
    _fulfilled,
    _issuance_result,
    _settlement_request,
    settled_db,
)


async def test_a_settle_retried_after_its_escrow_expired_is_answered_with_its_progress(
    settled_db,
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

    async def issue(request):
        issued.append(request)
        return _issuance_result(request)

    async def attest(_payload, _escrow_uid):
        return "0xfulfill"

    client = SimpleNamespace(string_obligation=SimpleNamespace(do_obligation=attest))
    finished = asyncio.get_running_loop().create_future()
    _, _, coordinator = _build_settlement_composition(
        db, verify_escrow=verify, on_completion=finished.set_result,
        credits_client=_FakeAuthority(issue),
    )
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
