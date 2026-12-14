"""The signed status read's identity report, as its model declares it."""

from __future__ import annotations

import pytest
from market_identity import Ed25519Signer
from pydantic import ValidationError

from core_storefront.models.system_models import HealthResponse, SystemStatusResponse

# A deterministic development key; never used on any network.
_OPERATOR = Ed25519Signer(b"\x61" * 32).identity

_ENTRY = {
    "authority": "storefront.administrator",
    "subject": "operator",
    "principal": _OPERATOR.model_dump(mode="json"),
    "cause": "never_bound",
}


@pytest.mark.parametrize("entries", [[], [_ENTRY]], ids=["empty", "one"])
def test_the_status_serializes_its_inactive_configured_list(entries) -> None:
    status = SystemStatusResponse(
        status="healthy", identity={"inactive_configured": entries}
    )

    assert status.model_dump(mode="json")["identity"] == {"inactive_configured": entries}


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
            identity={"inactive_configured": [{**_ENTRY, "cause": "pending"}]},
        )


def test_the_liveness_probes_model_carries_no_identity_report() -> None:
    assert "identity" not in HealthResponse.model_fields
    assert "identity" not in HealthResponse(status="healthy").model_dump()
