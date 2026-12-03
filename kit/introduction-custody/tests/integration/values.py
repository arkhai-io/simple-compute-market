"""Values the conformance suite's tests share."""

from __future__ import annotations

from market_introduction_custody import Party

#: The instant every test starts at.
START = 1794821400

BUYER = Party(role="buyer", contact={"email": "buyer@example.test"})
SELLER = Party(role="seller", contact={"email": "seller@example.test", "matrix": "@seller:example.test"})
RESPONDENT = {"email": "respondent@example.test"}
CONTEXT = {"listing": "listing-1", "profile": "default"}
