"""The time-setting operation's freshness under the admission core.

A service hosting the site declares its time-setting route beside the capacity
routes and names its operation to the core, which exempts that operation alone
from both freshness bounds, and only while the installed time source is settable.
Library integration over a real ledger and a real SQLite replay store.

The time route is the hosting service's own, which the site's typed client does
not serve, so its requests are signed here; the refused capacity read is a
rejection path the typed client does not construct, since it signs at the
current instant.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import injected_time
import pytest
from fastapi import FastAPI
from injected_time import InjectedTime
from market_identity import ExactRetry
from market_site.auth import SiteRouteContract

from .site_authority import (
    OPERATOR,
    admission_core,
    migrated_ledger,
    migrated_replay_database,
    send_signed,
    signed_by_authority,
    site_application,
    site_identity,
)

pytestmark = pytest.mark.asyncio

TIME_PATH = "/api/v1/system/time"
TIME_OPERATION = "system_time"

#: The time-setting route as a hosting service declares it: the operator's alone,
#: and re-run, since setting the time to an instant twice sets it once.
TIME_CONTRACT = SiteRouteContract(
    method="POST",
    pattern=re.compile(re.escape(TIME_PATH)),
    operation=TIME_OPERATION,
    allowed_roles=frozenset(),
    exact_retry=ExactRetry.RERUN,
)

SKEW_BEYOND_BOUND = 900


@pytest.fixture
def wall_time() -> Iterator[None]:
    before = injected_time.installed()
    injected_time.install(injected_time.WallTime())
    yield
    injected_time.install(before)


def _authority(tmp_path: Path, calls: list[int]) -> Any:
    def extend(app: FastAPI) -> None:
        @app.post(TIME_PATH)
        def set_time(body: dict[str, Any]) -> dict[str, Any]:
            calls.append(1)
            return {"now": body["now"]}

    ledger = migrated_ledger(tmp_path / "ledger.sqlite3")
    core = admission_core(
        migrated_replay_database(tmp_path / "replay.sqlite3"),
        site_identity(),
        time_setting_operation=TIME_OPERATION,
    )
    return site_application(lambda: ledger, core, extra_contracts=(TIME_CONTRACT,), extend=extend)


async def _set_time(app: Any, instant: int) -> Any:
    return await send_signed(
        app,
        "POST",
        TIME_PATH,
        operation=TIME_OPERATION,
        request_id="set-time-1",
        body={"now": instant},
        role="admin",
        signer=OPERATOR,
        created=instant,
    )


@pytest.mark.parametrize("skew", (SKEW_BEYOND_BOUND, -SKEW_BEYOND_BOUND))
async def test_under_injected_time_the_time_setting_operation_alone_is_admitted_outside_the_skew(
    tmp_path: Path, source: InjectedTime, skew: int
):
    calls: list[int] = []
    app = _authority(tmp_path, calls)
    skewed = source.now() + skew

    setting = await _set_time(app, skewed)
    reading = await send_signed(
        app,
        "GET",
        "/api/v1/capacity/snapshot",
        operation="capacity_snapshot",
        request_id="read-1",
        role="admin",
        signer=OPERATOR,
        created=skewed,
    )

    assert setting.status_code == 200
    assert signed_by_authority(setting, method="POST", operation=TIME_OPERATION, request_id="set-time-1")
    assert reading.status_code == 401
    assert signed_by_authority(reading, method="GET", operation="capacity_snapshot", request_id="read-1")
    assert calls == [1]


@pytest.mark.usefixtures("wall_time")
async def test_under_wall_time_the_time_setting_operation_keeps_its_freshness(tmp_path: Path):
    calls: list[int] = []
    app = _authority(tmp_path, calls)

    setting = await _set_time(app, injected_time.now() + SKEW_BEYOND_BOUND)

    assert setting.status_code == 401
    assert signed_by_authority(setting, method="POST", operation=TIME_OPERATION, request_id="set-time-1")
    assert calls == []
