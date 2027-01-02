"""Every signed claim the authority publishes as invalid is refused by the kit."""

from market_identity import Identity
from pydantic import ValidationError
import pytest

from market_arkhai_mediation.claims import verify_claim
from market_arkhai_mediation.contract import vectors
from market_arkhai_mediation.models import SignedDeliveryEndClaim


@pytest.mark.parametrize("vector", vectors()["invalid_delivery_end_claims"], ids=lambda v: v["name"])
def test_a_published_invalid_claim_is_refused(vector):
    """The claim is held to its own stated Agreement and signer, so what refuses it
    is its form or its proof, never a comparison with the deal it is for."""
    value = vector["signed"]
    try:
        signed = SignedDeliveryEndClaim.model_validate(value)
        seller = Identity.model_validate(value["signer"])
    except ValidationError:
        return
    assert not verify_claim(signed, agreement=value["agreement"], seller=seller)
