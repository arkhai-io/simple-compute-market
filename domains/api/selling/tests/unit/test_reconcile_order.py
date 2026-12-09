"""Quota publication publishes only the domain's own listings, under its offering mode."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from market_capacity_publication import (
    CapacityBindingError,
)

from arkhai_api_selling.publication import QuotaPublicationHooks
from tests.bundles import EXAMPLE


def _candidate(listing_resource, mode="example"):
    binding = SimpleNamespace(offering_mode=mode)
    return SimpleNamespace(
        payload={"listing_resource": listing_resource, "accepted_escrows": [{"chain_name": "dev"}]},
        binding=binding,
    )


def test_a_candidate_must_be_the_domains_listing_under_its_offering_mode():
    hooks = QuotaPublicationHooks(EXAMPLE, db=object(), publisher=lambda: None)

    hooks.validate_candidate(_candidate('{"product": "Example", "quota": "quota-a"}'))
    with pytest.raises(CapacityBindingError, match="not the domain's"):
        hooks.validate_candidate(_candidate({"gpu_model": "H200"}))
    with pytest.raises(CapacityBindingError, match="mode differs"):
        hooks.validate_candidate(_candidate({"product": "Example"}, mode="other"))
