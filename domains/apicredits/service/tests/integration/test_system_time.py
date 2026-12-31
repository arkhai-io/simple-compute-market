"""The credits service's time: its setting, its signed time route and status.

The real `main.app`, composed fresh from configuration written for each test,
as `composition` composes it, with ``time.source`` stated through the
loader's override layer: an injected composition serves the time operation, a wall
one serves none. Requests go through the service's generated client, signed as the
operator's `admin` or as another role, but for those it cannot send: of an invalid
time, or signed at another instant than its process's. The client and the service
read this process's one time source, so a setting moves both, and the answer,
signed at the instant set, verifies.

Keys and principals are deterministic development fixtures, never used on a
public network.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
from apicredits_service_client import RefusalError
from fastapi.testclient import TestClient
from injected_time import InjectedTime
from market_identity import MarketRequest, canonical_json, sign_market_request

from .composition import (
    AUTHORITY,
    BASE_URL,
    OPERATOR_SIGNER,
    compose,
    forget_modules,
    gated_client,
    operator_client,
    served,
)

T = 1794822300


@pytest.fixture
def composed(tmp_path: Path, monkeypatch):
    """Compose the service under ``time.source``, restoring the process source."""
    before = injected_time.installed()

    def composing(source: str | None) -> Any:
        if source is None:
            monkeypatch.delenv("APICREDITS_TIME__SOURCE", raising=False)
        else:
            monkeypatch.setenv("APICREDITS_TIME__SOURCE", source)
        return compose(tmp_path, monkeypatch)

    yield composing
    forget_modules()
    injected_time.install(before)


async def test_an_injected_service_is_set_by_its_administrator_and_reports_it(composed):
    """`api-credits`' "The lane sets the credits service's time"."""
    main = composed("injected")
    # The composition installed an injected source frozen at the wall instant it
    # started; the scenario's own source, at T,
    # replaces it, read by the service and the client alike.
    injected_time.install(InjectedTime(start=T))
    admin = operator_client(main.app)

    before = await admin.get_system_status()
    answer = await admin.set_time({"now": T + 900})
    after = await admin.get_system_status()
    with pytest.raises(RefusalError) as backward:
        await admin.set_time({"now": T})
    invalid = await _setting(main.app, {"now": True}, at=T + 900)
    held = await admin.get_system_status()

    assert before.to_dict() == {"time": {"source": "injected", "now": T}}
    assert answer.to_dict() == {"source": "injected", "now": T + 900}
    assert after.to_dict() == {"time": {"source": "injected", "now": T + 900}}
    assert (backward.value.status, backward.value.code) == (409, "time_moves_forward")
    assert (invalid.status_code, invalid.json()["code"]) == (422, "invalid_time")
    assert held == after


async def test_a_gated_service_cannot_set_the_time(composed):
    """`api-credits`' "A gated service tries to set the time"."""
    main = composed("injected")
    injected_time.install(InjectedTime(start=T))
    gated = gated_client(main.app)

    with pytest.raises(RefusalError) as refused:
        await gated.set_time({"now": T + 900})
    with pytest.raises(RefusalError) as unread:
        await gated.get_system_status()

    assert refused.value.status == 403
    assert unread.value.status == 403
    assert injected_time.now() == T


def _skewed_admin_request(operation: str, body: bytes, at: int) -> dict[str, str]:
    """A request signed by the operator at ``at``, as a harness that has moved
    its own source signs it: the generated client signs at this process's
    instant, the service's own, and cannot sign at another."""
    request = MarketRequest(
        method="POST" if body else "GET",
        role="admin",
        operation=operation,
        request_id=f"skewed-{operation}",
        origin=at,
    )
    signed = sign_market_request(signer=OPERATOR_SIGNER, request=request, body=body, created=at, audience=AUTHORITY)
    return {**signed.headers, **({"Content-Type": "application/json"} if body else {})}


async def _setting(app: Any, body: dict[str, Any], *, at: int) -> httpx.Response:
    """A time setting the generated client cannot send: of an invalid time, or signed
    at another instant than this process's."""
    content = canonical_json(body)
    async with httpx.AsyncClient(transport=served(app), base_url=BASE_URL) as raw:
        return await raw.post(
            "/api/v1/system/time", content=content, headers=_skewed_admin_request("credits_system_time", content, at)
        )


async def test_the_composed_service_admits_the_time_setting_alone_outside_the_skew(
    composed,
):
    """The time-setting operation, the one request admitted outside the signing
    skew, as the composition wires it: a setting signed 900 s ahead of the
    service is admitted and moves it; a status read signed there is refused.
    Raw requests, as a rejection-path test's are, asserting statuses only."""
    main = composed("injected")
    injected_time.install(InjectedTime(start=T))
    async with httpx.AsyncClient(transport=served(main.app), base_url=BASE_URL) as raw:
        status = await raw.get(
            "/api/v1/system/status",
            headers=_skewed_admin_request("credits_system_status", b"", T + 900),
        )

    setting = await _setting(main.app, {"now": T + 900}, at=T + 900)

    assert status.status_code == 401
    assert setting.status_code == 200
    assert injected_time.now() == T + 900


async def test_a_wall_time_service_serves_no_time_route_and_reports_wall(composed):
    main = composed(None)
    admin = operator_client(main.app)

    status = await admin.get_system_status()
    with pytest.raises(RefusalError) as missing:
        await admin.set_time({"now": T})

    assert status.to_dict() == {"time": {"source": "wall"}}
    assert (missing.value.status, missing.value.code) == (404, "operation_not_served")


def test_an_injected_service_announces_its_time_at_startup(composed, caplog):
    main = composed("injected")
    with caplog.at_level(logging.INFO, logger=main.logger.name):
        with TestClient(main.app):
            pass

    assert any(
        "time.source" in record.getMessage() and "injected" in record.getMessage()
        for record in caplog.records
    ), [record.getMessage() for record in caplog.records]


def test_a_service_started_with_a_misspelled_source_refuses_naming_it():
    """The composition root itself, started in a process of its own with
    ``time.source`` set through the loader's override layer."""
    started = subprocess.run(
        [sys.executable, "-c", "import apicredits_service.main"],
        env={**os.environ, "APICREDITS_TIME__SOURCE": "injectd"},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode != 0
    assert "InvalidTimeSource: time.source is \"wall\" or \"injected\", not 'injectd'" in (
        started.stderr
    )
