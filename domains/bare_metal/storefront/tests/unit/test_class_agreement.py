"""The classes written by hand that stand in for a schema of the storefront's specification.

Unit: each is held to its schema over instances made from it.
"""

from __future__ import annotations

from market_authenticated_requests.fixtures.class_agreement import disagreements
from market_contact_exchange import IntroductionEnd, IntroductionStart
from market_identity import Identity
from market_pool_overrides import PoolOverrideRecord


def test_every_mapped_class_agrees_with_its_schema() -> None:
    mapped = (Identity, IntroductionEnd, IntroductionStart, PoolOverrideRecord)

    assert disagreements("arkhai_bare_metal_storefront", *mapped) == []
