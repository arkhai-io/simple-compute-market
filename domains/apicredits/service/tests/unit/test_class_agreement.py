"""The classes written by hand that stand in for a schema of the service's specification.

Unit: each is held to its schema over instances made from it.
"""

from __future__ import annotations

from market_authenticated_requests.fixtures.class_agreement import disagreements
from market_identity import Identity
from market_site.http_models import (
    CommitRequest,
    ProbeRequest,
    ReleaseRequest,
    ReserveRequest,
    ResourceRegisterRequest,
    TruncateLeaseRequest,
)

from apicredits_service.models.keys_model import KeyDisposition


def test_every_mapped_class_agrees_with_its_schema() -> None:
    mapped = (
        CommitRequest,
        Identity,
        KeyDisposition,
        ProbeRequest,
        ReleaseRequest,
        ReserveRequest,
        ResourceRegisterRequest,
        TruncateLeaseRequest,
    )

    assert disagreements("apicredits_service", *mapped) == []
