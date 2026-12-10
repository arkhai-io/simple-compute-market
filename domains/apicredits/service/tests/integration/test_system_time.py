"""The credits service's time: its setting, its signed time route and status.

The real `main.app`, composed fresh from configuration written for each test,
as `composition` composes it, with ``time.source`` stated through the
loader's override layer: an injected composition mounts the time route, a wall
one mounts none. Every request goes through the family's authority client,
signed as the operator's `admin` or as another role. The client and the service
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
from arkhai_api_client import AuthorityClient, AuthorityError
from arkhai_api_contracts import operations
from arkhai_api_contracts.routes import ADMIN_ROLE
from injected_time import InjectedTime
from market_identity import MarketRequest, canonical_json, sign_market_request

from .composition import (
    AUTHORITY,
    BASE_URL,
    GATED_SIGNER,
    OPERATOR_SIGNER,
    compose,
    forget_modules,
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


def _client(app, *, signer, role: str) -> AuthorityClient:
    # Read after the composition, which imports the configuration module afresh.
    from apicredits_service.config import ISSUANCE_LABEL

    return AuthorityClient(
        BASE_URL,
        label=ISSUANCE_LABEL,
        transport=httpx.ASGITransport(app=app),
        signer=signer,
        expected_authorities=AUTHORITY,
        caller_role=role,
    )


async def test_an_injected_service_is_set_by_its_administrator_and_reports_it(composed):
    """`api-credits`' "The lane sets the credits service's time"."""
    main = composed("injected")
    # The composition installed an injected source frozen at the wall instant
    # it started and mounted the route; the scenario's own source, at T,
    # replaces it, read by the route and the client alike.
    injected_time.install(InjectedTime(start=T))
    admin = _client(main.app, signer=OPERATOR_SIGNER, role=ADMIN_ROLE)

    before = await admin.get_system_status()
    answer = await admin.set_time(T + 900)
    after = await admin.get_system_status()
    with pytest.raises(AuthorityError) as backward:
        await admin.set_time(T)
    with pytest.raises(AuthorityError) as invalid:
        await admin.set_time(True)  # type: ignore[arg-type]
    held = await admin.get_system_status()

    assert before == {"time": {"source": "injected", "now": T}, "last_unaddressed_issuance_at": None}
    assert answer == {"source": "injected", "now": T + 900}
    assert after == {"time": {"source": "injected", "now": T + 900}, "last_unaddressed_issuance_at": None}
    assert (backward.value.status_code, backward.value.reason) == (409, "time_moves_forward")
    assert (invalid.value.status_code, invalid.value.reason) == (422, "invalid_time")
    assert held == {"time": {"source": "injected", "now": T + 900}, "last_unaddressed_issuance_at": None}


async def test_a_gated_service_cannot_set_the_time(composed):
    """`api-credits`' "A gated service tries to set the time"."""
    main = composed("injected")
    injected_time.install(InjectedTime(start=T))
    gated = _client(main.app, signer=GATED_SIGNER, role="service")

    with pytest.raises(AuthorityError) as refused:
        await gated.set_time(T + 900)
    with pytest.raises(AuthorityError) as unread:
        await gated.get_system_status()

    assert refused.value.status_code == 403
    assert unread.value.status_code == 403
    assert injected_time.now() == T


def _skewed_admin_request(operation: str, body: bytes, at: int) -> dict[str, str]:
    """A request signed by the operator at ``at``, as a harness that has moved
    its own source signs it: the canonical client signs at this process's
    instant, the service's own, and cannot sign at another."""
    request = MarketRequest(
        method="POST" if body else "GET",
        role=ADMIN_ROLE,
        operation=operation,
        request_id=f"skewed-{operation}",
        origin=at,
    )
    signed = sign_market_request(signer=OPERATOR_SIGNER, request=request, body=body, created=at, audience=AUTHORITY)
    return {**signed.headers, **({"Content-Type": "application/json"} if body else {})}


async def test_the_composed_service_admits_the_time_setting_alone_outside_the_skew(
    composed,
):
    """The time-setting operation, the one request admitted outside the signing
    skew, as the composition wires it: a setting signed 900 s ahead of the
    service is admitted and moves it; a status read signed there is refused.
    Raw requests, as a rejection-path test's are, asserting statuses only."""
    main = composed("injected")
    injected_time.install(InjectedTime(start=T))
    setting_body = canonical_json({"now": T + 900})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url=BASE_URL) as raw:
        status = await raw.get(
            "/api/v1/system/status",
            headers=_skewed_admin_request(operations.SYSTEM_STATUS, b"", T + 900),
        )
        setting = await raw.post(
            "/api/v1/system/time",
            content=setting_body,
            headers=_skewed_admin_request(operations.SYSTEM_TIME, setting_body, T + 900),
        )

    assert status.status_code == 401
    assert setting.status_code == 200
    assert injected_time.now() == T + 900


async def test_a_wall_time_service_serves_no_time_route_and_reports_wall(composed):
    main = composed(None)
    admin = _client(main.app, signer=OPERATOR_SIGNER, role=ADMIN_ROLE)

    status = await admin.get_system_status()
    with pytest.raises(AuthorityError) as missing:
        await admin.set_time(T)

    assert status == {"time": {"source": "wall"}, "last_unaddressed_issuance_at": None}
    assert missing.value.status_code == 404


async def test_an_injected_service_announces_its_time_at_startup(composed, caplog):
    main = composed("injected")
    with caplog.at_level(logging.INFO, logger=main.logger.name):
        async with main.api.router.lifespan_context(main.api):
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
