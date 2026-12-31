"""The system handlers before their workers are composed, and an advance that must wait.

Unit: the integration suite composes every worker, so it cannot reach a control whose
worker is missing. A refusal is the error the application answers with its status.
"""

from __future__ import annotations

import inspect

import pytest
from compute_provisioning.route_errors import ProvisioningRouteError

from compute_provisioning_service import container
from compute_provisioning_service.controllers import system_controller
from compute_provisioning_service.routes import HANDLERS

_WORKERS = (
    "resolved_system_status_service",
    "resolved_lease_lifecycle_service",
    "resolved_fulfillment_convergence_watchdog",
    "resolved_event_delivery_worker",
    "resolved_capacity_reservation_watchdog",
)

#: Every system operation but the time setting, which needs the process's time source alone.
_OVER_A_WORKER = sorted(
    name
    for name, handler in HANDLERS.items()
    if handler.__module__ == system_controller.__name__ and name != "set_time"
)


@pytest.fixture(autouse=True)
def nothing_composed(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _WORKERS:
        monkeypatch.setattr(container, name, None)


async def _refusal(operation: str) -> ProvisioningRouteError:
    with pytest.raises(ProvisioningRouteError) as refused:
        answer = HANDLERS[operation]()
        if inspect.isawaitable(answer):
            await answer
    return refused.value


@pytest.mark.parametrize("operation", _OVER_A_WORKER)
async def test_a_handler_whose_collaborator_is_not_composed_answers_503(operation: str) -> None:
    assert (await _refusal(operation)).status_code == 503


class _RunningWatchdog:
    is_paused = False

    def __init__(self) -> None:
        self.advanced = False

    async def advance_cycle(self):
        self.advanced = True
        return {}


async def test_an_advance_while_convergence_runs_answers_409_and_advances_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    watchdog = _RunningWatchdog()
    monkeypatch.setattr(container, "resolved_fulfillment_convergence_watchdog", watchdog)

    refused = await _refusal("advance_fulfillment_convergence_cycle")

    assert refused.status_code == 409
    assert watchdog.advanced is False
