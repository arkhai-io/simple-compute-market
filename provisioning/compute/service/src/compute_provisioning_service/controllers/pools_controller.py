"""The handlers of the resource pool operations, over ``ResourcePoolService``."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import market_resource_pools_contracts as contracts
from compute_provisioning.relays import ManagementRouteRefused, RelayRebindingRefused
from compute_provisioning.route_errors import ProvisioningRouteError, require_composed
from fastapi import Response
from market_resource_pools import (
    PoolAlreadyExistsError,
    PoolNotFoundError,
    PoolValidationError,
    ResourcePoolService,
)
from market_resource_pools_contracts import (
    PoolImportRequest,
    PoolImportResponse,
    PoolListResponse,
    PoolResponse,
    PoolValidateResponse,
)

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.controllers.bodies import body_as
from compute_provisioning_service.generated.models import PoolCreate, PoolReplace, PoolUpdate


def _service() -> ResourcePoolService:
    return require_composed(
        lambda: _container_module.resolved_resource_pool_service, "the resource pools"
    )


@contextmanager
def _refusals() -> Iterator[None]:
    """Report the pool authority's refusal of a write with the status it is answered with.

    A write the relays' rules refuse is a conflict, not a malformed request: it is
    accepted once the pool is drained, or its host is reached another way.
    """
    try:
        yield
    except PoolNotFoundError as exc:
        raise ProvisioningRouteError(404, str(exc)) from exc
    except PoolValidationError as exc:
        raise ProvisioningRouteError(400, str(exc)) from exc
    except (PoolAlreadyExistsError, RelayRebindingRefused, ManagementRouteRefused) as exc:
        raise ProvisioningRouteError(409, str(exc)) from exc


def list_pools(include_disabled: bool = True) -> PoolListResponse:
    """Disabled pools are listed unless left out, unlike disabled hosts: pools are few,
    and an operator auditing them wants to see those too."""
    pools = [
        PoolResponse.model_validate(pool)
        for pool in _service().list_pools(enabled_only=not include_disabled)
    ]
    return PoolListResponse(pools=pools, total=len(pools))


def export_pools_yaml() -> Response:
    return Response(content=_service().export_pools_yaml(), media_type="application/yaml")


def get_pool(pool_id: str) -> PoolResponse:
    pool = _service().get_pool(pool_id)
    if pool is None:
        raise ProvisioningRouteError(404, f"Pool '{pool_id}' not found")
    return PoolResponse.model_validate(pool)


def create_pool(body: PoolCreate) -> PoolResponse:
    with _refusals():
        return PoolResponse.model_validate(_service().create_pool(body_as(contracts.PoolCreate, body)))


def replace_pool(pool_id: str, body: PoolReplace) -> PoolResponse:
    with _refusals():
        return PoolResponse.model_validate(
            _service().replace_pool(pool_id, body_as(contracts.PoolReplace, body))
        )


def patch_pool(pool_id: str, body: PoolUpdate) -> PoolResponse:
    with _refusals():
        return PoolResponse.model_validate(
            _service().update_pool(pool_id, body_as(contracts.PoolUpdate, body))
        )


def delete_pool(pool_id: str) -> PoolResponse:
    """Disable the pool: it is never deleted, so a host or a settlement record naming it
    still resolves."""
    with _refusals():
        return PoolResponse.model_validate(_service().disable_pool(pool_id))


def import_pools(body: PoolImportRequest) -> PoolImportResponse:
    with _refusals():
        diff = _service().import_pools(body.yaml_text, validate_only=False)
    return PoolImportResponse(diff=diff, applied=True)


def validate_pools(body: PoolImportRequest) -> PoolValidateResponse:
    return _service().validate_pools(body.yaml_text)
