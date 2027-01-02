"""Integration test for GET /filter-spec.

Exercises the full path through the read gate: the spec loads from
the shipped YAML, body and ETag are present, and the etag is stable across
two reads. It also queries listings under the shipped spec's GPU filters,
which a listing stating no GPU fails. The loader's structural validation
(invalid YAML, dup filter names, etc.) is covered in
``tests/unit/test_filter_spec.py``.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import httpx
import pytest
from market_identity import TrustedIdentitySet
from registry_client import RefusalError, compile_resource_query, schema_identity, signed_client

from core_registry.api import filter_spec as fs_mod
from core_registry.config import Settings
from tests.integration.conftest import answered, publication, read_listing, search_listings, served


@pytest.mark.asyncio
async def test_filter_spec_endpoint_returns_loaded_spec(registry_client) -> None:
    answer = await registry_client.get_filter_spec_with_http_info()
    spec = answer.data

    assert spec.version >= 1
    assert len(spec.etag) == 64  # sha256 hex
    assert answer.headers["etag"].strip('"') == spec.etag

    assert spec.listing_shape["type"] == "object"
    required = set(spec.listing_shape.get("required") or [])
    assert {"listing_id", "listing_resource", "storefront_url"} <= required
    settlement_requirements = {
        tuple(branch.get("required") or [])
        for branch in spec.listing_shape.get("anyOf") or []
    }
    assert ("accepted_escrows",) in settlement_requirements
    assert ("settlement_options",) in settlement_requirements

    filters = {declared.name: declared for declared in spec.filters}
    assert {"gpu_model", "region", "ram_gb_min", "token"} <= set(filters)

    # A numeric minimum states its alias kind, by which a plain
    # `?ram_gb_min=16` is read as a range.
    assert filters["ram_gb_min"].op == "range"
    assert filters["ram_gb_min"].alias_kind == "lower_bound"

    # The token filter must be underreport-friendly — sellers advertising no
    # tokens shouldn't be invisible to a `?token=...` query.
    assert filters["token"].on_missing == "pass"

    # The shipped spec declares its schema identity; the buyer matches
    # plugins to registries on this id.
    schema_id, schema_version = schema_identity(spec)
    assert schema_id == "compute.market"
    assert schema_version >= 1


def _listing(listing_id: str, **resource: object) -> dict[str, Any]:
    return publication(
        listing_id,
        listing_resource={"region": "us-west", "offering_mode": "vm", **resource},
        accepted_escrows=[
            {
                "chain_name": "anvil",
                # Development fixture addresses; never used on a public network.
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "0x" + "22" * 20},
            }
        ],
        storefront_url="http://seller",
    )


async def _ids(registry_client, **filters: str) -> set[str]:
    return {listing["listing_id"] for listing in await search_listings(registry_client, limit=100, filters=filters)}


@pytest.mark.asyncio
async def test_gpu_filters_exclude_a_listing_stating_no_gpu(registry_client) -> None:
    """A GPU filter fails on a missing value, so a listing stating no GPU is
    found only by queries that bound no GPU field."""
    await registry_client.publish_listing(_listing("cpu-only", vcpu_count=16, ram_gb=64))
    await registry_client.publish_listing(
        _listing("gpu", gpu_model="GB10", gpu_count=1, vcpu_count=16, ram_gb=64)
    )

    assert await _ids(registry_client, gpu_count_min="1") == {"gpu"}
    assert await _ids(registry_client, gpu_model="GB10") == {"gpu"}
    assert await _ids(registry_client, vcpu_count_min="16") == {"cpu-only", "gpu"}


@pytest.mark.asyncio
async def test_filter_spec_etag_stable_across_requests(registry_client) -> None:
    first = await registry_client.get_filter_spec_with_http_info()
    second = await registry_client.get_filter_spec_with_http_info()
    assert first.headers["etag"] == second.headers["etag"]
    assert first.data.etag == second.data.etag


@pytest.fixture
def served_spec(tmp_path: Path):
    """Serve a specification the test writes, restoring the configured one after."""

    def serve(body: str) -> None:
        path = tmp_path / "spec.yaml"
        path.write_text(textwrap.dedent(body).strip() + "\n")
        fs_mod.reset_cache(Settings(_env_file=None, REGISTRY_FILTER_SPEC_PATH=str(path)))

    yield serve
    fs_mod.reset_cache()


@pytest.mark.asyncio
async def test_the_etag_header_mirrors_the_served_spec_s_etag(registry_client, served_spec) -> None:

    served_spec(
        """
        version: 1
        listing_shape:
          type: object
        filters:
          - {name: region, path: $.listing_resource.region, op: in, value_type: string, on_missing: fail}
        """
    )
    answer = await registry_client.get_filter_spec_with_http_info()

    assert answer.headers["etag"].strip('"') == answer.data.etag
    assert answer.data.version == 1
    assert answer.data.filters[0].name == "region"
    assert "schema" not in answer.data.to_dict()  # spec declares none → key absent


@pytest.mark.asyncio
async def test_the_endpoint_serves_the_spec_s_schema_identity(registry_client, served_spec) -> None:
    served_spec(
        """
        version: 1
        schema:
          id: tokens.api
          version: 2
        listing_shape:
          type: object
        filters:
          - {name: region, path: $.listing_resource.region, op: in, value_type: string}
        """
    )

    spec = await registry_client.get_filter_spec()

    assert schema_identity(spec) == ("tokens.api", 2)


_SPEC_V1 = """
    version: 1
    listing_shape:
      type: object
    filters:
      - {name: region, path: $.listing_resource.region, op: in, value_type: string, on_missing: fail}
    """


@pytest.mark.asyncio
async def test_a_query_compiled_under_a_replaced_spec_is_refused_412(registry_client, served_spec) -> None:
    """registry-discovery "Filter specification changes during query
    construction": the compiled query carries the ETag it was compiled under,
    which the registry refuses once it serves another specification."""

    served_spec(_SPEC_V1)
    compiled = compile_resource_query(
        "region=us-west", filter_spec=await registry_client.get_filter_spec(), registry_url="http://test"
    )
    served_spec(_SPEC_V1.replace("version: 1", "version: 2"))

    with pytest.raises(RefusalError) as stale:
        await registry_client.list_listings(filter_spec_etag=compiled.etag, filters=compiled.as_params())

    assert stale.value.status == 412


@pytest.mark.asyncio
async def test_a_listing_read_whose_query_an_intermediary_changed_is_refused(
    maker_signer, registry_authority
) -> None:
    """A transport rewriting the signed query, as an intermediary could: the
    registry verifies the query it received, so the read is refused as an
    invalid proof, signed, and runs nothing."""

    registry = served()
    seen: list[str] = []

    class _Rewriting(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            rewritten = request.url.copy_with(query=request.url.query.replace(b"limit=50", b"limit=200"))
            seen.append(rewritten.query.decode())
            forwarded = httpx.Request(request.method, rewritten, headers=request.headers, content=request.content)
            return await registry.handle_async_request(forwarded)

    async with signed_client(
        "http://test",
        transport=_Rewriting(),
        signer=maker_signer,
        role="buyer",
        trusted=TrustedIdentitySet(identities=(registry_authority.identity,)),
    ) as client:
        status, body = await answered(client.list_listings_with_http_info(limit=50))

    assert status == 401
    assert "Invalid request proof" in str(body)
    assert "limit=200" in seen[0]


@pytest.mark.asyncio
async def test_packaged_gpu_vocabulary_retains_existing_models_and_exact_discovery(
    registry_client,
) -> None:
    for index, model in enumerate(("H200", "B300", "A30", "RTX PRO 6000 Blackwell")):
        listing_id = f"canonical-gpu-{index}"
        await registry_client.publish_listing(
            _listing(listing_id, gpu_model=model, gpu_count=1)
        )
        retained = await read_listing(registry_client, listing_id)
        assert retained["listing_resource"]["gpu_model"] == model
        assert await _ids(registry_client, gpu_model=model) == {listing_id}

    with pytest.raises(RefusalError) as refused:
        await registry_client.publish_listing(
            _listing("unknown-gpu", gpu_model="unknown-model", gpu_count=1)
        )
    assert refused.value.status == 422
    assert "unknown-gpu" not in await _ids(registry_client)
