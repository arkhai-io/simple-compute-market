"""The class written by hand that stands in for a schema of the storefront's specification.

Unit: held to its schema over instances made from it.
"""

from __future__ import annotations

from market_authenticated_requests.fixtures.class_agreement import disagreements
from market_identity import Identity


def test_the_mapped_class_agrees_with_its_schema() -> None:
    assert disagreements("apicredits_storefront", Identity) == []
