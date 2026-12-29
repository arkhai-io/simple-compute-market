"""The signed status read's identity report, as its model declares it."""

from __future__ import annotations

from typing import get_args

import pytest
import storefront_client.client
from market_identity import Ed25519Signer
from pydantic import ValidationError
from storefront_client.fixtures.system_status import validate_identity_report
from storefront_client.models import INACTIVE_CAUSES

from core_storefront.identity_authority import (
    ADMINISTRATOR_AUTHORITY,
    InactiveCause,
    InactiveConfiguredPrincipal,
)
from core_storefront.models.system_models import (
    STAGE_EVENT_WAIT_CAP_SECONDS,
    HealthResponse,
    SystemStatusResponse,
)

# A deterministic development key; never used on any network.
_OPERATOR = Ed25519Signer(b"\x61" * 32).identity


def _entry(cause: InactiveCause) -> dict:
    return InactiveConfiguredPrincipal(
        authority=ADMINISTRATOR_AUTHORITY,
        subject="operator",
        principal=_OPERATOR,
        cause=cause,
    ).as_status()


@pytest.mark.parametrize(
    "entries",
    [[], [_entry(cause) for cause in get_args(InactiveCause)]],
    ids=["empty", "every-cause"],
)
def test_the_status_serializes_the_report_the_client_reads(entries) -> None:
    status = SystemStatusResponse(
        status="healthy", identity={"inactive_configured": entries}
    )

    validate_identity_report(status.model_dump(mode="json")["identity"])


def test_the_storefront_and_its_client_name_the_same_causes() -> None:
    assert set(get_args(InactiveCause)) == INACTIVE_CAUSES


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


def test_the_client_splits_a_wait_at_the_bound_the_storefront_holds_a_read_to():
    assert storefront_client.client.STAGE_EVENT_WAIT_CAP_SECONDS == STAGE_EVENT_WAIT_CAP_SECONDS
