"""Interservice coverage for the settled listing vocabulary.

Real registry app, real database, and the registry's client over an in-process
transport — the integration level `docs/guidance/engineering/test-levels.md`
defines.
"""

from __future__ import annotations

from typing import Any

import pytest

from registry_client.generated.models.listing_candidate import ListingCandidate
from registry_client.generated.models.listing_validation import ListingValidation
from tests.integration.conftest import publication, read_listing, search_listings

pytestmark = pytest.mark.asyncio

_COMPUTE_LISTING_RESOURCE = {
    "gpu_model": "H200",
    "region": "us-west",
    "offering_mode": "vm",
}


def _listing(listing_id: str, **overrides) -> dict[str, Any]:
    resource = {**_COMPUTE_LISTING_RESOURCE, **overrides}
    return publication(
        listing_id,
        listing_resource=resource,
        accepted_escrows=[
            {
                "chain_name": "anvil",
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "0x" + "22" * 20},
            }
        ],
        storefront_url="http://seller",
    )


class TestPublishAndQueryUnderTheSettledNames:
    """A compute listing round-trips through the registry's client under
    `listing_resource` and `offering_mode`."""

    async def test_listing_publishes_and_is_returned_under_the_settled_key(
        self, registry_client
    ):
        await registry_client.publish_listing(_listing("settled-1"))

        fetched = await read_listing(registry_client, "settled-1")

        assert fetched["listing_resource"] == _COMPUTE_LISTING_RESOURCE
        assert fetched["listing_resource"]["offering_mode"] == "vm"
        assert "offer" not in fetched

    async def test_offering_mode_filter_reads_the_settled_path(
        self, registry_client
    ):
        await registry_client.publish_listing(_listing("vm-1", offering_mode="vm"))
        await registry_client.publish_listing(
            _listing("bm-1", offering_mode="bare_metal")
        )

        matched = await search_listings(registry_client, filters={"offering_mode": "vm"})

        ids = {listing["listing_id"] for listing in matched}
        assert "vm-1" in ids
        assert "bm-1" not in ids

    async def test_a_listing_publishing_no_offering_mode_is_excluded(
        self, registry_client
    ):
        """The compute filter declares `on_missing: fail`, so absence excludes
        rather than matching — the behaviour the published field's optionality
        would otherwise hide."""
        await registry_client.publish_listing(_listing("with-mode"))
        without = _listing("without-mode")
        without["listing_resource"].pop("offering_mode")
        await registry_client.publish_listing(without)

        matched = await search_listings(registry_client, filters={"offering_mode": "vm"})

        ids = {listing["listing_id"] for listing in matched}
        assert "with-mode" in ids
        assert "without-mode" not in ids


class TestRetiredSpellingsAreRejected:
    """A listing under a retired spelling is not publishable."""

    async def _validated(self, registry_client, **members: Any) -> ListingValidation:
        return await registry_client.validate_publish_listing(
            ListingCandidate(storefront_url="http://seller", **members)
        )

    async def test_the_retired_shape_key_is_refused(self, registry_client):
        result = await self._validated(
            registry_client,
            listing_id="retired-shape",
            accepted_escrows=[],
            additional_properties={"offer_resource": _COMPUTE_LISTING_RESOURCE},
        )
        assert result.valid is False

    async def test_the_retired_offering_mode_key_is_refused(self, registry_client):
        result = await self._validated(
            registry_client,
            listing_id="retired-mode",
            listing_resource={
                "gpu_model": "H200",
                "region": "us-west",
                "virtualization_type": "vm",
            },
            accepted_escrows=[
                {
                    "chain_name": "anvil",
                    "escrow_address": "0x" + "11" * 20,
                    "literal_fields": {"token": "0x" + "22" * 20},
                }
            ],
        )
        # Refused, not carried: the offering-mode field is optional, so a
        # listing under the retired spelling would publish, store, and then
        # match nothing a buyer filters on, with no signal to the seller.
        assert result.valid is False
        assert any("virtualization_type" in error for error in result.errors), result.errors

    async def test_no_derived_resource_type_tag_is_reported(self, registry_client):
        result = await self._validated(
            registry_client,
            listing_id="no-tag",
            listing_resource=_COMPUTE_LISTING_RESOURCE,
            accepted_escrows=[],
        )
        assert not {"offer_resource_type", "listing_resource_type"} & set(result.to_dict())


class TestSchemaIdentityCompatibility:
    """A buyer declaring the family identity is compatible; one
    declaring the retired single-domain identity is not."""

    async def test_the_served_identity_names_the_family(self, registry_client):
        spec = await registry_client.get_filter_spec()

        assert spec.var_schema.id == "compute.market"

    async def test_the_offering_mode_filter_is_advertised_under_its_settled_name(
        self, registry_client
    ):
        spec = await registry_client.get_filter_spec()

        names = {f.name for f in spec.filters}
        assert "offering_mode" in names
        assert "virtualization_type" not in names

    async def test_every_advertised_filter_path_uses_the_settled_shape_key(
        self, registry_client
    ):
        spec = await registry_client.get_filter_spec()

        shape_paths = [
            f.path for f in spec.filters if f.path.startswith("$.listing")
        ]
        assert shape_paths, "no listing-shape filters advertised"
        assert not [
            f.path for f in spec.filters if "offer_resource" in f.path
        ]
