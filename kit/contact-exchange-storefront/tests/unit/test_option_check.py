"""A stored contact option is refused where its listing's origin has no seller
contact, and only there."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from market_contact_exchange import MECHANISM, ContactSettlementConfig
from market_contact_exchange_storefront import seller_contact_check

# A reserved address: a development value never for a public network.
CONFIG = ContactSettlementConfig.model_validate({
    "enabled": True,
    "origins": {"site-a": {"contact_payload": {"email": "sales@seller.invalid"}}},
    "profiles": {"default": {"channel": "email", "terms": "Introduction."}},
})
CONTACT = SimpleNamespace(settlement_schema=MECHANISM)


def test_an_origin_without_a_contact_is_refused():
    with pytest.raises(ValueError):
        seller_contact_check(CONFIG, "site-b")(CONTACT)


@pytest.mark.parametrize(
    ("config", "origin", "option"),
    [
        (CONFIG, "site-a", CONTACT),
        (CONFIG, "site-b", SimpleNamespace(settlement_schema="alkahest.v1")),
        (None, "site-b", CONTACT),
    ],
    ids=["configured-origin", "another-mechanism", "no-contact-section"],
)
def test_every_other_option_passes(config, origin, option):
    seller_contact_check(config, origin)(option)
