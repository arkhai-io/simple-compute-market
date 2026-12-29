"""Integration tests for POST /api/v1/listings/validate-publish.

Validation is schema-driven: the ``listing_shape`` in filter-spec.yaml
defines what a publishable listing looks like.  These tests pin the
behavior at the boundary — happy path, individual structural failures,
and that no derived resource-type tag is reported: the accept/reject decision
is the listing shape's alone.
"""

from __future__ import annotations

import pytest
from market_signed_http.fixtures.answer_check import rejection_test
from registry_client.generated.models.listing_candidate import ListingCandidate
from registry_client.generated.models.listing_validation import ListingValidation


async def _validated(registry_client, payload: dict) -> ListingValidation:
    return await registry_client.validate_publish_listing(ListingCandidate(**payload))


def _valid_payload(**overrides: object) -> dict:
    base: dict = {
        "listing_id": "test-listing-1",
        "storefront_url": "http://seller.example/",
        "listing_resource": {"gpu_model": "A100", "region": "us-west"},
        "accepted_escrows": [
            {
                "chain_name": "anvil",
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "0x" + "ab" * 20},
            }
        ],
        "max_duration_seconds": 3600,
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_valid_listing_passes(registry_client) -> None:
    result = await _validated(registry_client, _valid_payload())
    assert result.valid is True
    assert result.errors == []
    assert result.listing_id == "test-listing-1"
    assert result.accepted_escrows_count == 1
    assert "listing_resource_type" not in result.to_dict()


@pytest.mark.asyncio
async def test_payload_omitting_optional_fields_authenticates(registry_client) -> None:
    """The proof binds the document as the caller sent it, so one leaving out optional
    members is judged by what it holds."""
    payload = _valid_payload()
    assert "demands" not in payload and "settlement_options" not in payload
    result = await _validated(registry_client, payload)
    assert result.valid is True
    assert result.settlement_options_count == 0


@pytest.mark.asyncio
async def test_a_listing_leaving_out_all_but_its_id_is_judged(registry_client) -> None:
    result = await _validated(registry_client, {"listing_id": "bare"})

    assert (result.valid, result.listing_id) == (False, "bare")
    assert (result.accepted_escrows_count, result.settlement_options_count) == (0, 0)
    assert result.errors and not any("None" in error for error in result.errors)


@pytest.mark.asyncio
async def test_mechanism_option_passes_without_alkahest_choice(registry_client) -> None:
    payload = _valid_payload(
        accepted_escrows=[],
        settlement_options=[
            {
                "option_id": "a" * 64,
                "price": {
                    "asset": "usd",
                    "rates": [{"field": "amount", "per": "hour", "value": "125"}],
                },
                "settlement": {
                    "schema": "example.payment.v1",
                    **({"account_ref": "acct-seller"} or {}),
                },
            }
        ],
    )
    result = await _validated(registry_client, payload)

    assert result.valid is True
    assert result.accepted_escrows_count == 0
    assert result.settlement_options_count == 1


@pytest.mark.asyncio
async def test_a_listing_without_gpus_is_valid(registry_client) -> None:
    """A machine without GPUs states neither GPU field; through the registry's
    client, its dry run is valid."""
    result = await _validated(
        registry_client, _valid_payload(listing_resource={"region": "us-west", "vcpu_count": 16, "ram_gb": 64})
    )

    assert result.valid, result.errors
    assert result.errors == []


@pytest.mark.asyncio
async def test_a_listing_without_a_region_is_invalid(registry_client) -> None:
    """The schema requires only ``region`` of the listing resource, so a GPU
    field's absence is never among the reasons."""
    result = await _validated(
        registry_client, _valid_payload(listing_resource={"vcpu_count": 16, "ram_gb": 64})
    )

    assert not result.valid
    joined = " ".join(result.errors)
    assert "region" in joined
    assert "gpu_model" not in joined


@pytest.mark.asyncio
async def test_empty_accepted_escrows_rejected(registry_client) -> None:
    payload = _valid_payload(accepted_escrows=[])
    result = await _validated(registry_client, payload)
    assert result.valid is False
    assert any("accepted_escrows" in e for e in result.errors)
    assert result.accepted_escrows_count == 0


@pytest.mark.asyncio
async def test_accepted_escrow_missing_required_keys_rejected(registry_client) -> None:
    payload = _valid_payload(
        accepted_escrows=[
            {"escrow_address": "0x" + "11" * 20}
        ]  # missing chain_name + literal_fields
    )
    result = await _validated(registry_client, payload)
    assert result.valid is False
    joined = " ".join(result.errors)
    assert "chain_name" in joined
    assert "literal_fields" in joined


@pytest.mark.asyncio
async def test_blank_listing_id_rejected(registry_client) -> None:
    payload = _valid_payload(listing_id="")
    result = await _validated(registry_client, payload)
    assert result.valid is False
    assert any("listing_id" in e for e in result.errors)


@pytest.mark.asyncio
async def test_invalid_gpu_interconnect_enum_rejected(registry_client) -> None:
    payload = _valid_payload()
    payload["listing_resource"]["gpu_interconnect"] = "not-a-real-mode"
    result = await _validated(registry_client, payload)
    # The interconnect enum is part of the listing_shape, so schema-driven
    # validation refuses a value outside it.
    assert result.valid is False
    assert any("gpu_interconnect" in e for e in result.errors)


@pytest.mark.asyncio
async def test_negative_max_duration_rejected(registry_client) -> None:
    payload = _valid_payload(max_duration_seconds=-1)
    result = await _validated(registry_client, payload)
    assert result.valid is False
    assert any("max_duration_seconds" in e for e in result.errors)


@pytest.mark.asyncio
async def test_null_max_duration_accepted(registry_client) -> None:
    """``max_duration_seconds: None`` means open-ended; schema allows null."""
    payload = _valid_payload(max_duration_seconds=None)
    result = await _validated(registry_client, payload)
    assert result.valid is True


# Rejection test: the client sends no null for a member it leaves out.
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "member", ["storefront_url", "listing_resource", "accepted_escrows", "settlement_options", "demands"]
)
async def test_a_null_member_the_specification_never_makes_null_is_refused(raw, member: str) -> None:
    answer = await raw.request(
        "POST",
        "/api/v1/listings/validate-publish",
        json=_valid_payload(**{member: None}),
        extensions=rejection_test(422),
    )
    assert answer.status_code == 422
