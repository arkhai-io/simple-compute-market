"""The VM storefront's time: its setting, its time route, its status and its warning.

The real app and lifespan compose the storefront from configuration, as
``test_degraded_startup`` does, with its registry, site and chain unreachable,
and every request goes through the canonical storefront client. The process's
source is installed before the application is built, as the composition root
installs it: an injected source mounts the time-setting route, a wall source
mounts none. The client and the storefront share this process's source, so a
setting moves both, and a response signed at the instant set verifies; the test of
a harness ahead of the storefront gives each its own clock.

Every key, address, and principal here is a deterministic development value,
never used on a public network.
"""

from __future__ import annotations

import re

from request_replay.harness import DoubleDispatchCase, run_double_dispatch

import logging
import os
import subprocess
import sys
from contextlib import ExitStack, asynccontextmanager
from unittest.mock import patch

import httpx
import injected_time
import pytest
from injected_time import InjectedTime, WallTime
from vm_storefront_client import RefusalError, request_identity

import market_storefront.server as server
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils import sqlite_client as sqlite_module
from market_storefront.utils.migrations import migrate_storefront_database
from tests.admission import client_of, send_signed, served, system_status
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file
from tests.integration.test_degraded_startup import (
    _CHAINS,
    _CONFIGURATION,
    _SEED,
    ADMIN,
    SIGNER,
    _Chain,
    lifecycle_registry,  # noqa: F401 - a fixture this module's tests take
)

T = 1794822300


class _Recording(httpx.AsyncBaseTransport):
    """The app's transport, keeping each response's signing time, its
    signature's ``created``."""

    def __init__(self, app, base_url: str = "http://seller") -> None:
        self.app = app
        self._inner = served(app, raise_app_exceptions=False, base_url=base_url)
        self.timestamps: list[int] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self._inner.handle_async_request(request)
        created = re.search(r";created=(\d+)", response.headers.get("signature-input", ""))
        if created is not None:
            self.timestamps.append(int(created.group(1)))
        return response


@pytest.fixture
def installed_source():
    """Restore the process's source after a test installs one."""
    before = injected_time.installed()
    yield
    injected_time.install(before)


@asynccontextmanager
async def _started(tmp_path, monkeypatch, *, source, settlement=None, base_url="http://seller"):
    """The composed storefront, started over ``source``, and its administrator, who
    reaches it at ``base_url``."""
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    injected_time.install(source)
    chain = _Chain()
    app = server.build_vm_storefront_app(
        registry=build_vm_storefront_registry(build_vm_storefront_domain()),
        seams=server.VmCompositionSeams(
            alkahest_client_constructor=chain.constructor,
            alkahest_json_rpc=chain.rpc,
        ),
    )
    configuration = {
        **_CONFIGURATION,
        "db_path": str(tmp_path / "storefront.db"),
        "identity.credential_file": credential_file(tmp_path, _SEED),
    }
    if settlement is not None:
        configuration["settlement"] = settlement
    migrate_storefront_database(configuration["db_path"])
    transport = _Recording(app, base_url)
    with ExitStack() as stack:
        for key, value in configuration.items():
            stack.enter_context(replaced_setting(key, value))
        stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))
        async with app.router.lifespan_context(app):
            async with client_of(
                None, ADMIN, "admin", publisher=SIGNER.identity, transport=transport, base_url=base_url
            ) as admin:
                yield admin, transport


async def test_an_injected_storefront_is_set_through_its_route_and_reports_it(
    tmp_path, monkeypatch, lifecycle_registry, installed_source
):
    async with _started(tmp_path, monkeypatch, source=InjectedTime(start=T)) as (
        admin,
        transport,
    ):
        before = await system_status(admin)
        answer = await admin.set_time({"now": T + 900})
        signed_at = transport.timestamps[-1]
        after = await system_status(admin)
        with pytest.raises(RefusalError) as backward:
            await admin.set_time({"now": T})
        # The typed client refuses to send an instant that is not a number.
        await send_signed(
            transport, "POST", "/api/v1/admin/time", signer=ADMIN, role="admin", operation="admin_time",
            resource=None, audience=SIGNER.identity, body={"now": True}, refused=(422, "invalid_time"),
        )
        held = await system_status(admin)

    assert before["time"] == {"source": "injected", "now": T}
    assert (answer.source, answer.now) == ("injected", T + 900)
    assert signed_at == T + 900
    assert after["time"] == {"source": "injected", "now": T + 900}
    assert transport.timestamps[-1] == T + 900
    assert backward.value.status == 409
    assert held["time"] == {"source": "injected", "now": T + 900}


class _TwoClocks(httpx.AsyncBaseTransport):
    """The client and the storefront as two processes, each reading its own clock.

    A harness moves its own time before it sets an authority's, so it signs the
    time-set at an instant the authority has not reached. In one process both read
    the installed source, so this transport installs the storefront's source while
    the storefront handles a request and the caller's again before the client reads
    the answer. It keeps each answer's status and whether it was signed."""

    def __init__(self, inner: httpx.AsyncBaseTransport, *, caller, storefront) -> None:
        self._inner = inner
        self.caller = caller
        self.storefront = storefront
        self.answers: list[tuple[int, bool]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        injected_time.install(self.storefront)
        try:
            response = await self._inner.handle_async_request(request)
            await response.aread()
        finally:
            injected_time.install(self.caller)
        self.answers.append((response.status_code, "signature-input" in response.headers))
        return response


async def test_a_time_set_signed_beyond_the_skew_moves_the_storefront_and_nothing_else_is_admitted(
    tmp_path, monkeypatch, lifecycle_registry, installed_source
):
    """The harness has moved its own clock 900 s ahead, three times the signing
    skew, and sets the storefront to its instant: the time-set, signed with
    ``created`` and origin at that instant, is admitted, moves the storefront, and
    is answered signed at the new instant; another operation signed 900 s ahead of
    the storefront is refused (marketplace-identity "The harness advances past the
    skew", "Another operation arrives skewed")."""
    storefront = InjectedTime(start=T)
    async with _started(tmp_path, monkeypatch, source=storefront) as (admin, recording):
        caller = InjectedTime(start=T + 900)
        clocks = _TwoClocks(recording, caller=caller, storefront=storefront)
        injected_time.install(caller)
        try:
            async with client_of(
                None, ADMIN, "admin", publisher=SIGNER.identity, transport=clocks,
                base_url="http://seller",
            ) as harness:
                answer = await harness.set_time({"now": T + 900})
                signed_at = recording.timestamps[-1]
                # The same read is admitted signed within the skew and refused
                # signed 900 s ahead, so the refusal is the skew's.
                admitted = await system_status(harness)
                caller.set(T + 1800)
                with pytest.raises(RefusalError):
                    await system_status(harness)
        finally:
            injected_time.install(storefront)

    assert (answer.source, answer.now) == ("injected", T + 900)
    assert signed_at == T + 900
    assert clocks.answers[0] == (200, True)
    assert clocks.answers[1] == (200, True)
    assert admitted["time"] == {"source": "injected", "now": T + 900}
    # The skewed read is refused with a signed 401, and the storefront's clock stays
    # where the time-set left it.
    assert clocks.answers[2] == (401, True)
    assert storefront.now() == T + 900


async def test_a_wall_time_storefront_serves_no_time_route_and_reports_wall(
    tmp_path, monkeypatch, lifecycle_registry, installed_source
):
    async with _started(tmp_path, monkeypatch, source=WallTime()) as (admin, _):
        status = await system_status(admin)
        with pytest.raises(RefusalError) as missing:
            await admin.set_time({"now": T})

    assert status["time"] == {"source": "wall"}
    assert missing.value.status == 404


async def test_an_injected_storefront_announces_its_time_and_warns_beside_live_payments(
    tmp_path, monkeypatch, lifecycle_registry, installed_source, caplog
):
    settlement = {
        **_CONFIGURATION["settlement"],
        "arkhai_payments": {"enabled": False, "livemode": True},
    }
    with caplog.at_level(logging.INFO, logger=server.logger.name):
        async with _started(
            tmp_path, monkeypatch, source=InjectedTime(start=T), settlement=settlement
        ) as (admin, _):
            status = await system_status(admin)

    messages = [(record.levelno, record.getMessage()) for record in caplog.records]
    assert status["time"] == {"source": "injected", "now": T}
    assert any(
        level == logging.INFO and "[Time] source" in text and str(T) in text
        for level, text in messages
    ), messages
    assert any(
        level == logging.WARNING
        and "[Time] source" in text
        and "[Settlement.arkhai_payments] livemode" in text
        for level, text in messages
    ), messages


def test_a_storefront_started_with_a_misspelled_source_refuses_naming_it():
    """The composition root itself, started in a process of its own with
    ``[Time] source`` set through the loader's override layer."""
    started = subprocess.run(
        [sys.executable, "-c", "import market_storefront.server"],
        env={**os.environ, "STOREFRONT_TIME__SOURCE": "injectd"},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert started.returncode != 0
    assert "InvalidTimeSource" in started.stderr
    assert "[Time] source" in started.stderr and "injectd" in started.stderr


async def test_a_time_setting_retried_after_a_later_one_changes_nothing(
    tmp_path, monkeypatch, lifecycle_registry, installed_source
):
    """The time-setting's double-dispatch case: a time-set only moves forward,
    so its exact retry after a later set leaves the storefront at the later
    instant, and is refused as a first request to that instant is now."""
    async with _started(tmp_path, monkeypatch, source=InjectedTime(start=T)) as (admin, _):

        async def status_of(call) -> int:
            try:
                await call
            except RefusalError as exc:
                return exc.status
            return 200

        once = request_identity(request_id="set-once", origin=injected_time.now())
        await run_double_dispatch(
            DoubleDispatchCase(
                operation="admin_time",
                request=lambda: status_of(admin.set_time({"now": T + 900}, _headers=once)),
                later_write=lambda: status_of(admin.set_time({"now": T + 1800})),
                exact_retry=lambda: status_of(admin.set_time({"now": T + 900}, _headers=once)),
                current_answer=lambda: status_of(admin.set_time({"now": T + 900})),
            ),
            # The storefront's state a time-set writes is its injected instant.
            snapshot=lambda: injected_time.installed().now(),
        )
        assert injected_time.installed().now() == T + 1800
