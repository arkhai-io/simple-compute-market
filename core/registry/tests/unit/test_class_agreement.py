"""The classes written by hand that stand in for a schema of the registry's specification.

Unit: each is held to its schema over instances made from it.
"""

from __future__ import annotations

from market_authenticated_requests.fixtures.class_agreement import disagreements
from market_core.registry_descriptor import RegistryPrincipal

from core_registry.api.key_issuance_model import ApiKeyIssuanceRequest
from core_registry.api.listing_model import ListingCandidate, ListingUpdate
from core_registry.api.rfq_model import (
    RfqAction,
    RfqClose,
    RfqDeadlineMove,
    RfqResponseDisclosed,
    RfqResponseSubmission,
    RfqRetentionShown,
    RfqSelection,
    RfqSelectionDisclosed,
)


def test_every_mapped_class_agrees_with_its_schema() -> None:
    assert (
        disagreements(
            "core_registry",
            ApiKeyIssuanceRequest,
            ListingCandidate,
            ListingUpdate,
            RegistryPrincipal,
            RfqAction,
            RfqClose,
            RfqDeadlineMove,
            RfqResponseDisclosed,
            RfqResponseSubmission,
            RfqRetentionShown,
            RfqSelection,
            RfqSelectionDisclosed,
        )
        == []
    )
