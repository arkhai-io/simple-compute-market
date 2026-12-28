# Generated from the discovery contract by OpenAPI Generator. Do not edit: change the
# contract or the templates, and run `make generate-sdk-bindings`.

from collections.abc import Callable
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Path, Query, Request

from tests.contract_bindings.discovery_server import schemas
from tests.contract_bindings.discovery_server.apis.discovery_api_base import (
    GetRegistryDescriptorHandler,
    GetFilterSpecHandler,
    ListListingsHandler,
    GetListingHandler,
)
from tests.contract_bindings.discovery_server.contract import OperationDeclaration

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

#: Each route's declaration, by its method and path.
DECLARATIONS: Dict[tuple[str, str], OperationDeclaration] = {
    ("GET", "/.well-known/arkhai/registry-descriptor.json"): _get_registry_descriptor_declaration,
    ("GET", "/filter-spec"): _get_filter_spec_declaration,
    ("GET", "/listings"): _list_listings_declaration,
    ("GET", "/listings/{listing_id}"): _get_listing_declaration,
}


def create_router(
    admission: Callable[[OperationDeclaration], Callable[..., Any]],
    *,
    get_registry_descriptor: GetRegistryDescriptorHandler,
    get_filter_spec: GetFilterSpecHandler,
    list_listings: ListListingsHandler,
    get_listing: GetListingHandler,
) -> APIRouter:
    """The contract's routes, each answered by its handler.

    `admission` gives, for a route's declaration, the dependency that admits its
    requests. The routes admit nothing themselves, and enforce no credential policy.
    """

    router = APIRouter()

    @router.get(
        "/.well-known/arkhai/registry-descriptor.json",
        operation_id="get_registry_descriptor__well_known_arkhai_registry_descriptor_json_get",
        summary="Read who the registry is and how it admits requests.",
        tags=["discovery"],
        response_model=None,
        responses={
            200: {"model": schemas.RegistryDescriptor},
            400: {"model": schemas.RequestRefusal},
            500: {"model": schemas.Refusal},
            503: {"model": schemas.Refusal},
        },
    )
    async def get_registry_descriptor_route(
        request: Request,
        admitted: Any = Depends(admission(_get_registry_descriptor_declaration)),
    ) -> Any:
        return await get_registry_descriptor(
            request,
            admitted,
        )

    @router.get(
        "/filter-spec",
        operation_id="get_filter_spec_filter_spec_get",
        summary="Read the listing shape and the filters the registry honours.",
        tags=["discovery"],
        response_model=None,
        responses={
            200: {"model": schemas.FilterSpecification},
            400: {"model": schemas.RequestRefusal},
            401: {"model": schemas.AuthenticationRefusal},
            403: {"model": schemas.Refusal},
            409: {"model": schemas.ConflictRefusal},
            421: {"model": schemas.AudienceRefusal},
            500: {"model": schemas.Refusal},
            503: {"model": schemas.UnavailableRefusal},
        },
    )
    async def get_filter_spec_route(
        request: Request,
        admitted: Any = Depends(admission(_get_filter_spec_declaration)),
    ) -> Any:
        return await get_filter_spec(
            request,
            admitted,
        )

    @router.get(
        "/listings",
        operation_id="query_listings_listings_get",
        summary="Search the registry's listings.",
        tags=["discovery"],
        response_model=None,
        responses={
            200: {"model": schemas.ListingPage},
            400: {"model": schemas.RequestRefusal},
            401: {"model": schemas.AuthenticationRefusal},
            403: {"model": schemas.Refusal},
            409: {"model": schemas.ConflictRefusal},
            412: {"model": schemas.FilterSpecificationStale},
            421: {"model": schemas.AudienceRefusal},
            422: {"model": schemas.ParameterRefusal},
            500: {"model": schemas.Refusal},
            503: {"model": schemas.UnavailableRefusal},
        },
    )
    async def list_listings_route(
        request: Request,
        admitted: Any = Depends(admission(_list_listings_declaration)),
        status: str = Query('open', alias="status"),
        publisher_scheme: Optional[str] = Query(None, alias="publisher_scheme"),
        publisher_identifier: Optional[str] = Query(None, alias="publisher_identifier"),
        limit: int = Query(50, alias="limit", ge=1, le=200),
        offset: int = Query(0, alias="offset", ge=0),
        filter_spec_etag: Optional[str] = Query(None, alias="filter_spec_etag"),
    ) -> Any:
        named = (
            "status",
            "publisher_scheme",
            "publisher_identifier",
            "limit",
            "offset",
            "filter_spec_etag",
        )
        filters = {name: value for name, value in request.query_params.items() if name not in named}
        return await list_listings(
            request,
            admitted,
            status=status,
            publisher_scheme=publisher_scheme,
            publisher_identifier=publisher_identifier,
            limit=limit,
            offset=offset,
            filter_spec_etag=filter_spec_etag,
            filters=filters,
        )

    @router.get(
        "/listings/{listing_id}",
        operation_id="get_listing_listings__listing_id__get",
        summary="Read one listing.",
        tags=["discovery"],
        response_model=None,
        responses={
            200: {"model": schemas.ListingDetail},
            400: {"model": schemas.RequestRefusal},
            401: {"model": schemas.AuthenticationRefusal},
            403: {"model": schemas.Refusal},
            404: {"model": schemas.Refusal},
            409: {"model": schemas.ConflictRefusal},
            421: {"model": schemas.AudienceRefusal},
            500: {"model": schemas.Refusal},
            503: {"model": schemas.UnavailableRefusal},
        },
    )
    async def get_listing_route(
        request: Request,
        admitted: Any = Depends(admission(_get_listing_declaration)),
        listing_id: str = Path(alias="listing_id"),
    ) -> Any:
        return await get_listing(
            request,
            admitted,
            listing_id=listing_id,
        )

    return router
