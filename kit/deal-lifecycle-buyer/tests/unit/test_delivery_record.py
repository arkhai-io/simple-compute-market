"""The buyer half answers a delivery record only for the deal it names."""

from unittest.mock import AsyncMock

import pytest
from market_deal_lifecycle.adapters import (
    DisputeAdapterTable, PaymentAdapterTable, PaymentBinding, PaymentSelector,
)
from market_deal_lifecycle_contracts.models import DeliveryAvailability, LifecycleDeliveryRead
from market_deal_lifecycle_buyer import BuyerDeal, BuyerLifecycle


def buyer(tmp_path, answer):
    deal = BuyerDeal("deal", "commitment", PaymentBinding("deal", PaymentSelector("fixture.payment")))
    peer = AsyncMock()
    peer.delivery_record.return_value = answer
    return BuyerLifecycle(
        deal=lambda _: deal, payments=PaymentAdapterTable([]), disputes=DisputeAdapterTable([]),
        operations=AsyncMock(), peer=peer,
    )


def record(**changes) -> LifecycleDeliveryRead:
    return LifecycleDeliveryRead(**{
        "negotiation_id": "deal", "commitment_ref": "commitment", "agreement_digest": "d",
        "rule": "existing", "availability": DeliveryAvailability(state="none_recorded"), **changes,
    })


@pytest.mark.asyncio
async def test_the_deals_record_is_answered_as_served(tmp_path):
    assert await buyer(tmp_path, record()).delivery_record("deal") == record()


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"negotiation_id": "other"}, {"commitment_ref": "other"}])
async def test_a_record_naming_another_deal_is_refused(tmp_path, changes):
    with pytest.raises(ValueError, match="names another deal"):
        await buyer(tmp_path, record(**changes)).delivery_record("deal")
