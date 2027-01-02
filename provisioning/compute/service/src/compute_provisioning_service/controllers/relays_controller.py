"""The handlers of the relay administration operations, over ``RelayRouteService``."""

from __future__ import annotations

from typing import Any

from compute_provisioning.relays import RelayRouteService
from compute_provisioning.route_errors import require_composed
from compute_provisioning_contracts import (
    RelayCreate,
    RelayGrantKeyActivate,
    RelayLeaseListResponse,
    RelayListResponse,
    RelayResponse,
    RelayStagedGrantKey,
    RelayTokenRotate,
    RelayUpdate,
)
from fastapi import Body

from compute_provisioning_service import container as _container_module


def _service() -> RelayRouteService:
    return RelayRouteService(
        require_composed(lambda: _container_module.resolved_relay_service, "relay administration")
    )


def list_relays() -> RelayListResponse:
    return _service().list_relays()


def create_relay(body: RelayCreate) -> RelayResponse:
    return _service().create_relay(body)


def get_relay(relay_id: str) -> RelayResponse:
    return _service().get_relay(relay_id)


def update_relay(relay_id: str, body: RelayUpdate) -> RelayResponse:
    return _service().update_relay(relay_id, body)


def rotate_relay_token(relay_id: str, body: RelayTokenRotate) -> RelayResponse:
    return _service().rotate_token(relay_id, body)


def enable_relay(relay_id: str) -> RelayResponse:
    return _service().set_enabled(relay_id, True)


def disable_relay(relay_id: str) -> RelayResponse:
    return _service().set_enabled(relay_id, False)


def list_relay_leases(relay_id: str) -> RelayLeaseListResponse:
    return _service().list_leases(relay_id)


def stage_relay_grant_key(
    relay_id: str,
    # Taken as any JSON and validated by the route service, which refuses
    # without quoting the body: the framework's validation answer would quote
    # a private key back to the caller.
    payload: Any = Body(default=None),
) -> RelayStagedGrantKey:
    return _service().stage_grant_key(relay_id, payload)


def activate_relay_grant_key(relay_id: str, body: RelayGrantKeyActivate) -> RelayResponse:
    return _service().activate_grant_key(relay_id, body)
