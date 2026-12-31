"""The storefront's routes, built from its packaged specification."""

from __future__ import annotations

from market_authenticated_requests import ServiceRoutes, handlers_named, load_specification
from market_contact_exchange_storefront.handlers import introduction_handlers
from market_deal_servicing import lifecycle_handlers
from market_pool_overrides.handlers import pool_override_handlers
from market_storefront_kit.handlers import storefront_handlers

import market_storefront.container as _container
from market_storefront import lifecycle
from market_storefront.controllers import (
    admin_controller,
    deals_controller,
    lease_reports,
    listings_controller,
    negotiate_controller,
    negotiations_controller,
    settle_controller,
    system_controller,
)

SPECIFICATION = load_specification("market_storefront")

#: The function that handles each operation of the specification, which says everything
#: else about its route: the storefront's own, by the operation's name, and those of the
#: capabilities it composes.
HANDLERS = handlers_named(
    SPECIFICATION,
    admin_controller,
    deals_controller,
    lease_reports,
    listings_controller,
    negotiate_controller,
    negotiations_controller,
    settle_controller,
    system_controller,
)
CAPABILITY_HANDLERS = (
    storefront_handlers(
        get_trading_pause=lifecycle.trading_pause,
        get_loops=lifecycle.controller,
        get_repository=_container.repository,
    ),
    lifecycle_handlers(lambda: _container.resolved_settlement_composition.lifecycle.routes()),
    introduction_handlers(lambda: _container.resolved_contact_exchange),
    pool_override_handlers(lambda: _container.resolved_pool_override_service),
)


def storefront_routes(*, injected_time: bool) -> ServiceRoutes:
    """The routes of a storefront whose time is, or is not, injected: its time is set by
    request only where it is."""

    return ServiceRoutes(
        SPECIFICATION, HANDLERS, *CAPABILITY_HANDLERS, conditions={"injected-time": injected_time}
    )
