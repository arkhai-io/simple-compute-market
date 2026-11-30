"""Every route the service mounts has one contract, and every contract a route.

A binding repeats its contract's path, so the two can drift apart: a mounted
route with no contract is refused by the admission core, which will not start
over it, and a contract with no route is a client method that can never
succeed. The application's mounted routes and the table the core reads are
compared in both directions. Unauthenticated routes (liveness and the API
documentation) are outside the table by design.

The application compared is the service's own, with the routers it mounts only
under injected time and the mock profile included as well: the time-setting
router, the test job controller and each adapter's mock router. Its routes are read from its OpenAPI
document, the framework's public account of every route it serves, and the
core's own inventory is asked to install over it, through the routers the
framework includes lazily.
"""

from __future__ import annotations

import re

import pytest
from fastapi import APIRouter, FastAPI
from market_authenticated_requests import (
    DOCUMENTATION_PATHS,
    RouteInventoryError,
    Unauthenticated,
    install,
)

from compute_provisioning_service.admission import provisioning_core
from compute_provisioning_service.controllers import test_jobs_controller
from compute_provisioning_service.controllers.system_controller import make_time_router
from compute_provisioning_service.main import (
    _bare_metal_mock_router,
    _vm_mock_router,
    api,
    provisioning_route_table,
)
from compute_provisioning_service.route_table import AdmissionRouteTable

# Every name a contract binds its resource from in a body.
_BODY = {
    contract.body_resource: "resource-1"
    for contract in provisioning_route_table.contracts
    if contract.body_resource
}

_UNAUTHENTICATED = Unauthenticated.of("/health")


def _composed(*extra_routers) -> FastAPI:
    """The service's application with every optional router mounted.

    It serves the service's own route objects, as the service's application
    holds them, beside its own documentation routes.
    """

    composed = FastAPI()
    composed.router.routes.extend(
        route for route in api.router.routes if getattr(route, "path", None) not in DOCUMENTATION_PATHS
    )
    optional = (
        make_time_router(),
        test_jobs_controller.router,
        _vm_mock_router(),
        _bare_metal_mock_router(),
    )
    for router in (*optional, *extra_routers):
        composed.include_router(router)
    return composed


_SERVED = _composed()


def _mounted() -> list[tuple[str, str]]:
    routes = set()
    for path, operations in _SERVED.openapi()["paths"].items():
        if _UNAUTHENTICATED.marks(path):
            continue
        for method in operations:
            if method in {"get", "put", "post", "delete", "patch"}:
                routes.add((method.upper(), path))
    return sorted(routes)


def _concrete(template: str) -> str:
    # The rotation route's role is a closed set its contract names.
    template = template.replace("/identity/rotations/{role}", "/identity/rotations/admin")
    return re.sub(r"\{[^}]+\}", "resource-1", template)


def _contract_path(pattern: str) -> str:
    path = pattern.replace("(?P<trust_role>admin|seller)", "admin")
    path = re.sub(r"\(\?P<[^>]+>\[\^/\]\+\)", "resource-1", path)
    return path.replace("/?", "")


@pytest.mark.parametrize(("method", "template"), _mounted(), ids=lambda value: str(value))
def test_every_mounted_route_resolves_to_exactly_one_contract(method, template):
    # Composing the table refuses two contributions that could claim one
    # path, so the single answer is the only contract that claims it.
    contract, _resource = provisioning_route_table.resolve(method, _concrete(template), dict(_BODY))

    assert contract.method == method


@pytest.mark.parametrize(
    "contract", provisioning_route_table.contracts, ids=lambda contract: contract.operation
)
def test_every_contract_resolves_to_a_mounted_route(contract):
    path = _contract_path(contract.pattern.pattern)
    mounted = [
        (method, template)
        for method, template in _mounted()
        if method == contract.method
        and re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", template.rstrip("/")) + "/?", path)
    ]

    assert mounted, f"{contract.operation}: no mounted {contract.method} route serves {path}"


def test_the_core_installs_over_every_route_the_service_can_mount():
    install(
        _SERVED,
        provisioning_core,
        routes=AdmissionRouteTable(provisioning_route_table),
        unauthenticated=_UNAUTHENTICATED,
    )


def test_the_core_refuses_to_install_over_an_undeclared_route_inside_an_included_router():
    stray = APIRouter()
    stray.add_api_route("/api/v1/undeclared", lambda: {}, methods=["POST"])

    with pytest.raises(RouteInventoryError) as refused:
        install(
            _composed(stray),
            provisioning_core,
            routes=AdmissionRouteTable(provisioning_route_table),
            unauthenticated=_UNAUTHENTICATED,
        )

    assert refused.value.routes == ["POST /api/v1/undeclared"]
