"""The system operations' handlers reach the workers the container composes.

Each side can be correct on its own while the wiring between them is missing,
so a control would answer that its worker is not initialised to every caller.
"""

from __future__ import annotations

import pytest

from compute_provisioning_service import container as container_module
from compute_provisioning_service.routes import HANDLERS


_DIAGNOSTICS = {"per_state": {}, "failed_count": 0, "teardown_failed_count": 0}


class _Watchdog:
    is_paused = True

    def __init__(self) -> None:
        self.cycles = 0
        self.advances = 0

    async def run_cycle(self) -> dict[str, object]:
        self.cycles += 1
        return {"before": _DIAGNOSTICS, "after": _DIAGNOSTICS}

    async def advance_cycle(self) -> dict[str, object]:
        self.advances += 1
        return {"before": _DIAGNOSTICS, "after": _DIAGNOSTICS}


class _LeaseLifecycle:
    def __init__(self) -> None:
        self.cycles = 0

    async def force_check_leases(self) -> dict[str, int]:
        self.cycles += 1
        return {"checked": 0, "released": 0, "release_failed": 0, "skipped": 0}


@pytest.fixture
def composed(monkeypatch):
    watchdog, lifecycle = _Watchdog(), _LeaseLifecycle()
    monkeypatch.setattr(
        container_module, "resolved_fulfillment_convergence_watchdog", watchdog
    )
    monkeypatch.setattr(container_module, "resolved_lease_lifecycle_service", lifecycle)
    return watchdog, lifecycle


async def test_the_convergence_controls_reach_the_composed_watchdog(composed):
    watchdog, _ = composed

    await HANDLERS["run_fulfillment_convergence_cycle"]()
    await HANDLERS["advance_fulfillment_convergence_cycle"]()

    assert (watchdog.cycles, watchdog.advances) == (1, 1)


async def test_check_leases_reaches_the_composed_lease_lifecycle(composed):
    _, lifecycle = composed

    await HANDLERS["check_leases"]()

    assert lifecycle.cycles == 1
