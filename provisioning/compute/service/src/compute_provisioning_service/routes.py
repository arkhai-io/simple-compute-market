"""The service's routes, built from its packaged specification."""

from __future__ import annotations

from collections.abc import Mapping

from bare_metal_provisioning_adapter.handlers import bare_metal_handlers
from compute_provisioning.route_errors import require_composed
from compute_provisioning_ansible.handlers import host_import_handlers
from market_authenticated_requests import (
    Access,
    ServiceRoutes,
    Specification,
    handlers_named,
    load_specification,
)
from market_site import CapacityLedgerService
from market_site.handlers import capacity_handlers
from vm_provisioning_adapter.handlers import vm_handlers

from compute_provisioning_service import container as _container_module
from compute_provisioning_service.container import container
from compute_provisioning_service.controllers import (
    capacity_definitions_controller,
    events_controller,
    fulfillment_controller,
    hosts_controller,
    identity_controller,
    jobs_controller,
    leases_controller,
    pools_controller,
    relays_controller,
    system_controller,
)
from compute_provisioning_service.services.capacity_inventory import (
    load_capacity_pool_metadata,
    load_capacity_resource_inventory,
)

SPECIFICATION = load_specification("compute_provisioning_service")


def _capacity_ledger() -> CapacityLedgerService:
    return require_composed(
        lambda: _container_module.resolved_capacity_ledger_service, "the capacity ledger"
    )


def _inventory_views():
    return require_composed(lambda: _container_module.resolved_inventory_views, "the inventory views")


def _capacity_resource_inventory() -> list[dict[str, object]]:
    # The offered read, so the projected ``enabled`` and every domain view built
    # from a declaration state what admission would admit against.
    return load_capacity_resource_inventory(
        _capacity_ledger().list_offered_resources(), _inventory_views(), container.session_factory()
    )


def _capacity_pool_directory() -> dict[str, dict[str, object]]:
    return load_capacity_pool_metadata(
        container.session_factory(), _inventory_views(), container.delivery_deadlines()
    )


#: The function that handles each operation of the specification, which says everything
#: else about its route: the service's own, by the operation's name.
HANDLERS = handlers_named(
    SPECIFICATION,
    capacity_definitions_controller,
    events_controller,
    fulfillment_controller,
    hosts_controller,
    identity_controller,
    jobs_controller,
    leases_controller,
    pools_controller,
    relays_controller,
    system_controller,
)

#: And those of the components composed into it. The routes are built before startup
#: composes the collaborators, so each takes accessors read per request.
CONTRIBUTIONS = (
    host_import_handlers(lambda: _container_module.resolved_host_authority),
    vm_handlers(
        vm_operations=lambda: _container_module.resolved_vm_operations_service,
        host_operations=lambda: _container_module.resolved_host_operations_service,
        vm_runner=lambda: _container_module.resolved_ansible_service,
        host_authority=lambda: _container_module.resolved_host_authority,
    ),
    bare_metal_handlers(
        mock_executor=lambda: _container_module.resolved_bare_metal_mock_executor,
        host_authority=lambda: _container_module.resolved_host_authority,
    ),
    capacity_handlers(
        _capacity_ledger,
        get_resource_inventory=_capacity_resource_inventory,
        get_pool_directory=_capacity_pool_directory,
    ),
)


class AdministratorRefused(ValueError):
    """A specification with a signed operation the administrator may not call."""


def require_administrator(specification: Specification) -> None:
    """Refuse a specification in which a signed operation omits the administrator, naming
    each: the operator's own client signs in that role whatever it calls."""

    omitting = [
        operation.operation_id
        for operation in specification.operations
        if operation.access is Access.SIGNED and "admin" not in operation.roles
    ]
    if omitting:
        raise AdministratorRefused(f"signed operations that do not admit admin: {', '.join(omitting)}")


def provisioning_routes(conditions: Mapping[str, bool]) -> ServiceRoutes:
    """The routes of the operations whose condition holds, as ``conditions`` says of each,
    or which have none."""

    require_administrator(SPECIFICATION)
    return ServiceRoutes(SPECIFICATION, HANDLERS, *CONTRIBUTIONS, conditions=conditions)
