"""The storefront's routes, built from its packaged specification."""

from __future__ import annotations

from market_authenticated_requests import ServiceRoutes, handlers_named, load_specification
from market_contact_exchange_storefront.handlers import introduction_handlers
from market_deal_servicing import lifecycle_handlers
from market_pool_overrides.handlers import pool_override_handlers
from market_storefront_kit.handlers import storefront_handlers

from . import api
from .admission import RuntimeSlot

SPECIFICATION = load_specification("arkhai_bare_metal_storefront")

#: The function that handles each operation the storefront answers itself, by its name.
HANDLERS = handlers_named(SPECIFICATION, api)

#: The names the storefront's callers sign, over all its operations.
SIGNED_OPERATIONS = frozenset(
    operation.signed_operation
    for operation in SPECIFICATION.operations
    if operation.signed_operation is not None
)


def storefront_routes(slot: RuntimeSlot, *, injected_time: bool) -> ServiceRoutes:
    """The routes of the application whose runtime ``slot`` holds: the storefront's own
    operations and those of the capabilities it composes. Its time is set by request only
    where it is injected."""

    return ServiceRoutes(
        SPECIFICATION,
        HANDLERS,
        storefront_handlers(
            get_trading_pause=lambda: slot.runtime.trading_pause,
            get_loops=lambda: slot.runtime.loops,
            get_repository=lambda: slot.runtime.db,
        ),
        lifecycle_handlers(lambda: slot.runtime.lifecycle.routes()),
        introduction_handlers(
            lambda: slot.runtime.contact_exchange,
            get_deletion=lambda: slot.runtime.introduction_deletion(),
        ),
        pool_override_handlers(lambda: slot.runtime.pool_override_service()),
        conditions={"injected-time": injected_time},
    )
