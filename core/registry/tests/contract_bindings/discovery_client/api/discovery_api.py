# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from __future__ import annotations

from collections.abc import Mapping
from typing import Optional

from tests.contract_bindings.discovery_client import models
from tests.contract_bindings.discovery_client.contract import OperationDeclaration
from tests.contract_bindings.discovery_client.requests import OperationRequest, Result, Transport, encode_query, fill_path, reader

_get_filter_spec_declaration = OperationDeclaration(
    signed_operation="filter.get",
    access="signed",
    request_profile="arkhai.market-request-signature.v3",
    response_profile="arkhai.market-response-signature.v3",
    audience="registry-authority",
    roles=("buyer", "seller", "service", ),
    resource=None,
    credential_policy="registry.read-key",
    exact_retry="rerun",
)

_get_listing_declaration = OperationDeclaration(
    signed_operation="listing.get",
    access="signed",
    request_profile="arkhai.market-request-signature.v3",
    response_profile="arkhai.market-response-signature.v3",
    audience="registry-authority",
    roles=("buyer", "seller", "service", ),
    resource="listing_id",
    credential_policy="registry.read-key",
    exact_retry="rerun",
)

_get_registry_descriptor_declaration = OperationDeclaration(
    signed_operation="registry.descriptor.read",
    access="public",
    request_profile="arkhai.market-request-signature.v3",
    response_profile="arkhai.market-response-signature.v3",
    audience=None,
    roles=(),
    resource=None,
    credential_policy=None,
    exact_retry=None,
)

_list_listings_declaration = OperationDeclaration(
    signed_operation="listing.list",
    access="signed",
    request_profile="arkhai.market-request-signature.v3",
    response_profile="arkhai.market-response-signature.v3",
    audience="registry-authority",
    roles=("buyer", "seller", "service", ),
    resource=None,
    credential_policy="registry.read-key",
    exact_retry="rerun",
)



class DiscoveryApi:
    """The contract's operations, each one request handed to the transport."""

    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    async def get_filter_spec(
        self,
    ) -> Result[models.FilterSpecification]:
        """Read the listing shape and the filters the registry honours.

        The filters a listing search may name are those of the selected registry's specification, read at runtime. A client caches it by registry and ETag, and sends that ETag with each search it compiles from it."""

        path_values: dict[str, str] = {}
        declaration = _get_filter_spec_declaration
        request = OperationRequest(
            operation_id="get_filter_spec_filter_spec_get",
            declaration=declaration,
            resource=path_values[declaration.resource] if declaration.resource else None,
            method="GET",
            path=fill_path("/filter-spec", path_values),
        )
        refusals = {
            400: models.RequestRefusal,
            401: models.AuthenticationRefusal,
            403: models.Refusal,
            409: models.ConflictRefusal,
            421: models.AudienceRefusal,
            500: models.Refusal,
            503: models.UnavailableRefusal,
        }
        return await self._transport.send(request, reader(request, models.FilterSpecification, refusals))

    async def get_listing(
        self,
        listing_id: str,
    ) -> Result[models.ListingDetail]:
        """Read one listing."""

        path_values: dict[str, str] = {"listing_id": listing_id}
        declaration = _get_listing_declaration
        request = OperationRequest(
            operation_id="get_listing_listings__listing_id__get",
            declaration=declaration,
            resource=path_values[declaration.resource] if declaration.resource else None,
            method="GET",
            path=fill_path("/listings/{listing_id}", path_values),
        )
        refusals = {
            400: models.RequestRefusal,
            401: models.AuthenticationRefusal,
            403: models.Refusal,
            404: models.Refusal,
            409: models.ConflictRefusal,
            421: models.AudienceRefusal,
            500: models.Refusal,
            503: models.UnavailableRefusal,
        }
        return await self._transport.send(request, reader(request, models.ListingDetail, refusals))

    async def get_registry_descriptor(
        self,
    ) -> Result[models.RegistryDescriptor]:
        """Read who the registry is and how it admits requests.

        The trust bootstrap of a client that knows only the registry's URL: the request carries a request identity and no signature, and the answer is signed by a principal the descriptor names."""

        path_values: dict[str, str] = {}
        declaration = _get_registry_descriptor_declaration
        request = OperationRequest(
            operation_id="get_registry_descriptor__well_known_arkhai_registry_descriptor_json_get",
            declaration=declaration,
            resource=path_values[declaration.resource] if declaration.resource else None,
            method="GET",
            path=fill_path("/.well-known/arkhai/registry-descriptor.json", path_values),
        )
        refusals = {
            400: models.RequestRefusal,
            500: models.Refusal,
            503: models.Refusal,
        }
        return await self._transport.send(request, reader(request, models.RegistryDescriptor, refusals))

    async def list_listings(
        self,
        *,
        status: Optional[str] = None,
        publisher_scheme: Optional[str] = None,
        publisher_identifier: Optional[str] = None,
        limit: Optional[int] = None,
        offset: Optional[int] = None,
        filter_spec_etag: Optional[str] = None,
        filters: Optional[Mapping[str, str]] = None,
    ) -> Result[models.ListingPage]:
        """Search the registry's listings.

        Returns one page of the matching listings, newest first. `count` is the page's length and `total_after_filter` the number of matches on every page."""

        path_values: dict[str, str] = {}
        declaration = _list_listings_declaration
        request = OperationRequest(
            operation_id="query_listings_listings_get",
            declaration=declaration,
            resource=path_values[declaration.resource] if declaration.resource else None,
            method="GET",
            path=fill_path("/listings", path_values),
            query=encode_query(
                [
                    ("status", status),
                    ("publisher_scheme", publisher_scheme),
                    ("publisher_identifier", publisher_identifier),
                    ("limit", limit),
                    ("offset", offset),
                    ("filter_spec_etag", filter_spec_etag),
                ],
                filters,
            ),
        )
        refusals = {
            400: models.RequestRefusal,
            401: models.AuthenticationRefusal,
            403: models.Refusal,
            409: models.ConflictRefusal,
            412: models.FilterSpecificationStale,
            421: models.AudienceRefusal,
            422: models.ParameterRefusal,
            500: models.Refusal,
            503: models.UnavailableRefusal,
        }
        return await self._transport.send(request, reader(request, models.ListingPage, refusals))
