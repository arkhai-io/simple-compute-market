"""Routes API bindings: an operator registers the provider's routes, and a seller or a service reads them."""

from __future__ import annotations

from typing import Callable

from arkhai_api_authority import ProviderRouteService, RouteRefusal
from arkhai_api_contracts.models import (
    Route,
    RouteDefinitionsExportResponse,
    RouteDefinitionsImportRequest,
    RouteDefinitionsImportResponse,
    RouteDocument,
    RouteListResponse,
)
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse


def make_routes_router(get_service: Callable[[], ProviderRouteService]) -> APIRouter:
    router = APIRouter(prefix="/routes", tags=["routes"])

    @router.post(
        "/definitions/import",
        response_model=RouteDefinitionsImportResponse,
        summary="Apply or validate a route-definitions document",
    )
    def import_definitions(
        body: RouteDefinitionsImportRequest,
        service: ProviderRouteService = Depends(get_service),
    ):
        """Replace each named route whose stored form differs and keep the rest.

        One refused entry leaves the document unapplied (422, naming every
        problem). ``validate_only`` reports the same changes and problems and
        applies nothing.
        """
        try:
            return service.import_definitions(body)
        except RouteRefusal as refusal:
            return JSONResponse(status_code=refusal.status_code, content=refusal.body)

    @router.get(
        "/definitions/export",
        response_model=RouteDefinitionsExportResponse,
        summary="Export the registered routes as a route-definitions document",
    )
    def export_definitions(
        service: ProviderRouteService = Depends(get_service),
    ) -> RouteDefinitionsExportResponse:
        """Every registered route, as a document an import applies unchanged.

        A declaration with no endpoint record is no route and is not exported.
        """
        return RouteDefinitionsExportResponse(**service.export_definitions())

    @router.put(
        "/{route_id}",
        response_model=Route,
        summary="Register a route whole",
    )
    def register(
        route_id: str,
        body: RouteDocument,
        service: ProviderRouteService = Depends(get_service),
    ):
        """Write the route's capacity declaration and its address together.

        A route is withdrawn by registering it not enabled; none is deleted.
        """
        try:
            return service.register(route_id, body)
        except RouteRefusal as refusal:
            return JSONResponse(status_code=refusal.status_code, content=refusal.body)

    @router.get(
        "",
        response_model=RouteListResponse,
        summary="List the registered routes with their addresses",
    )
    def list_routes(
        service: ProviderRouteService = Depends(get_service),
    ) -> RouteListResponse:
        return RouteListResponse(**service.list_routes())

    return router
