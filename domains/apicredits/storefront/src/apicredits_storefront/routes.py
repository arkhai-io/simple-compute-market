"""The storefront's routes, built from its packaged specification."""

from __future__ import annotations

from market_authenticated_requests import ServiceRoutes, handlers_named, load_specification
from market_storefront_kit.handlers import storefront_handlers

import apicredits_storefront.container as container
from apicredits_storefront.controllers import (
    listings_controller,
    negotiate_controller,
    negotiations_controller,
    settle_controller,
    system_controller,
)

SPECIFICATION = load_specification("apicredits_storefront")

#: The function that handles each operation of the specification, which says everything
#: else about its route: the storefront's own, by the operation's name, and those every
#: storefront shares.
HANDLERS = handlers_named(
    SPECIFICATION,
    listings_controller,
    negotiate_controller,
    negotiations_controller,
    settle_controller,
    system_controller,
)
SHARED_HANDLERS = storefront_handlers(
    get_trading_pause=lambda: container.trading_pause,
    get_loops=lambda: container.resolved_loop_controller,
    get_repository=lambda: container.resolved_sqlite_client,
)


def storefront_routes(*, injected_time: bool) -> ServiceRoutes:
    """The routes of a storefront whose time is, or is not, injected: its time is set by
    request only where it is."""

    return ServiceRoutes(SPECIFICATION, HANDLERS, SHARED_HANDLERS, conditions={"injected-time": injected_time})
