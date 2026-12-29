"""Integration tests for POST /api/v1/listings/validate-publish.

Validation is now schema-driven: the ``listing_shape`` in filter-spec.yaml
defines what a publishable listing looks like.  These tests pin the
behavior at the boundary — happy path, individual structural failures,
and that no derived resource-type tag is reported: the accept/reject decision
is the listing shape's, and a cosmetic tag named for the shape key was dropped
rather than renamed alongside it.
"""

from __future__ import annotations
import json

import httpx
import pytest
from registry_client.models import ValidatePublishRequest
from tests.integration.conftest import served



def _client() -> httpx.AsyncClient:
    """A raw JSON client: the suite's fixture signs the exact bytes each request
    carries, as every real client does, so a body the server re-serialized
    through its request model would fail verification rather than agree with
    a test that re-serialized it the same way."""
    return httpx.AsyncClient(
        transport=served(),
        base_url="http://test",
    )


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
async def test_valid_listing_passes() -> None:
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=_valid_payload())
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is True
    assert body["errors"] == []
    assert body["listing_id"] == "test-listing-1"
    assert body["accepted_escrows_count"] == 1
    assert "listing_resource_type" not in body



@pytest.mark.asyncio
async def test_payload_omitting_optional_fields_authenticates() -> None:
    """A caller that omits optional fields is still authenticated.

    The proof binds the document the caller hashed. `demands` and
    `settlement_options` are optional and default to empty lists, so a server
    that verified against its own parsed model would compare a body carrying
    both against one carrying neither, and refuse a well-formed request with a
    context mismatch.
    """
    payload = _valid_payload()
    assert "demands" not in payload and "settlement_options" not in payload
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)
    assert resp.status_code == 200, resp.text
    assert resp.json()["valid"] is True

@pytest.mark.asyncio
async def test_mechanism_option_passes_without_alkahest_choice() -> None:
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
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)

    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is True
    assert body["accepted_escrows_count"] == 0
    assert body["settlement_options_count"] == 1


@pytest.mark.asyncio
async def test_a_listing_without_gpus_is_valid(registry_client) -> None:
    """A machine without GPUs states neither GPU field; through the canonical
    client, its dry run is valid."""
    result = await registry_client.validate_publish_listing(
        ValidatePublishRequest(
            **_valid_payload(
                listing_resource={"region": "us-west", "vcpu_count": 16, "ram_gb": 64}
            )
        )
    )

    assert result.valid, result.errors
    assert result.errors == []


@pytest.mark.asyncio
async def test_a_listing_without_a_region_is_invalid(registry_client) -> None:
    """The schema requires only ``region`` of the listing resource, so a GPU
    field's absence is never among the reasons."""
    result = await registry_client.validate_publish_listing(
        ValidatePublishRequest(
            **_valid_payload(listing_resource={"vcpu_count": 16, "ram_gb": 64})
        )
    )

    assert not result.valid
    joined = " ".join(result.errors)
    assert "region" in joined
    assert "gpu_model" not in joined


@pytest.mark.asyncio
async def test_empty_accepted_escrows_rejected() -> None:
    payload = _valid_payload(accepted_escrows=[])
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)
    body = resp.json()
    assert body["valid"] is False
    assert any("accepted_escrows" in e for e in body["errors"])
    assert body["accepted_escrows_count"] == 0


@pytest.mark.asyncio
async def test_accepted_escrow_missing_required_keys_rejected() -> None:
    payload = _valid_payload(
        accepted_escrows=[
            {"escrow_address": "0x" + "11" * 20}
        ]  # missing chain_name + literal_fields
    )
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)
    body = resp.json()
    assert body["valid"] is False
    joined = " ".join(body["errors"])
    assert "chain_name" in joined
    assert "literal_fields" in joined


@pytest.mark.asyncio
async def test_blank_listing_id_rejected() -> None:
    payload = _valid_payload(listing_id="")
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)
    body = resp.json()
    assert body["valid"] is False
    assert any("listing_id" in e for e in body["errors"])


@pytest.mark.asyncio
async def test_invalid_gpu_interconnect_enum_rejected() -> None:
    payload = _valid_payload()
    payload["listing_resource"]["gpu_interconnect"] = "not-a-real-mode"
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)
    body = resp.json()
    # The interconnect enum is part of the listing_shape, so schema-driven
    # validation refuses a value outside it.
    assert body["valid"] is False
    assert any("gpu_interconnect" in e for e in body["errors"])


@pytest.mark.asyncio
async def test_negative_max_duration_rejected() -> None:
    payload = _valid_payload(max_duration_seconds=-1)
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)
    body = resp.json()
    assert body["valid"] is False
    assert any("max_duration_seconds" in e for e in body["errors"])


@pytest.mark.asyncio
async def test_null_max_duration_accepted() -> None:
    """``max_duration_seconds: None`` means open-ended; schema allows null."""
    payload = _valid_payload(max_duration_seconds=None)
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=payload)
    body = resp.json()
    assert body["valid"] is True


# Rejection test: the client sends no null for a member it leaves out.
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "member", ["storefront_url", "listing_resource", "accepted_escrows", "settlement_options", "demands"]
)
async def test_a_null_member_the_specification_never_makes_null_is_refused(member: str) -> None:
    async with _client() as c:
        resp = await c.post("/api/v1/listings/validate-publish", json=_valid_payload(**{member: None}))
    assert resp.status_code == 422
