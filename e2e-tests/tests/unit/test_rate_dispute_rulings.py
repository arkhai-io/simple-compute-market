"""The contested cases' programmed rulings are the ones their adjudicator documents.

``contested_payer_end_ruling`` builds what the lanes' mediation double records and
applies; the double computes no ruling, so the effects, their order and their
instants are held here. The key is a development fixture, never used on any network.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.e2e.roles.helpers.rate_dispute_stages import contested_payer_end_ruling

ADJUDICATOR = {"id": "contested-payer-end", "key": "ed25519:" + "A" * 43}
CLAIMED_END = 1_794_823_260
STOP = {"kind": "stop", "part": 0, "at": CLAIMED_END, "partialPeriod": "returned"}
REVERSE = {"kind": "reverse", "part": 0, "amount": "250000"}


@pytest.mark.parametrize(("stops", "effects"), [
    (True, [STOP, REVERSE]), (False, [REVERSE]),
], ids=["a running part", "a part its payer stopped"])
def test_the_ruling_ends_delivery_at_the_claim_then_moves_the_money(
        stops: bool, effects: list[dict[str, Any]]) -> None:
    ruling = contested_payer_end_ruling(ADJUDICATOR, claimed_end=CLAIMED_END,
                                        reverse_amount=250_000, stops=stops)

    assert (ruling.basis, ruling.adjudicator) == ("adjudicator", ADJUDICATOR)
    assert (ruling.delivery_end, ruling.delivery_end_at) == (True, CLAIMED_END)
    assert ruling.effects == effects
    assert ruling.close
