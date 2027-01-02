"""The signed status read's identity report, as its model declares it."""

from __future__ import annotations

from typing import get_args

import pytest
from market_identity import Ed25519Signer
from pydantic import ValidationError

from core_storefront.identity_authority import (
    ADMINISTRATOR_AUTHORITY,
    InactiveCause,
    InactiveConfiguredPrincipal,
)
from core_storefront.models.system_models import HealthResponse, SystemStatusResponse

# A deterministic development key; never used on any network.
_OPERATOR = Ed25519Signer(b"\x61" * 32).identity


def _entry(cause: InactiveCause) -> dict:
    return InactiveConfiguredPrincipal(
        authority=ADMINISTRATOR_AUTHORITY,
        subject="operator",
        principal=_OPERATOR,
        cause=cause,
    ).as_status()


def test_the_status_serializes_every_inactive_principal_with_its_cause() -> None:
    causes = get_args(InactiveCause)
    status = SystemStatusResponse(
        status="healthy", identity={"inactive_configured": [_entry(cause) for cause in causes]}
    )

    assert status.model_dump(mode="json")["identity"] == {
        "inactive_configured": [
            {
                "authority": ADMINISTRATOR_AUTHORITY,
                "subject": "operator",
                "principal": _OPERATOR.model_dump(mode="json"),
                "cause": cause,
            }
            for cause in causes
        ]
    }


def test_the_status_of_a_storefront_with_no_inactive_principal_says_so() -> None:
    status = SystemStatusResponse(status="healthy", identity={"inactive_configured": []})

    assert status.model_dump(mode="json")["identity"] == {"inactive_configured": []}


@pytest.mark.parametrize(
    "fields",
    [{}, {"identity": None}, {"identity": {}}],
    ids=["absent", "null", "no-list"],
)
def test_the_status_refuses_to_be_built_without_its_identity_report(fields) -> None:
    with pytest.raises(ValidationError, match="identity"):
        SystemStatusResponse(status="healthy", **fields)


def test_an_entry_naming_an_unknown_cause_is_refused() -> None:
    with pytest.raises(ValidationError, match="cause"):
        SystemStatusResponse(
            status="healthy",
            identity={"inactive_configured": [{**_entry("never_bound"), "cause": "pending"}]},
        )


def test_the_liveness_probes_model_carries_no_identity_report() -> None:
    assert "identity" not in HealthResponse.model_fields
    assert "identity" not in HealthResponse(status="healthy").model_dump()
