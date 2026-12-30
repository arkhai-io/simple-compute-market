"""The VM storefront's installed storefront connection, through its real app and lifespan.

The storefront is composed from configuration over the degraded startup's
dependencies, which refuse every connection, so nothing but the storefront itself
answers. Its signed system status, read through the typed client signed as an
administrator, names the connection its ``[StorefrontConnection.installed]``
marker holds while the settings it lists resolve to the values it installed, or
none; the storefront's principal alone, admitted as ``seller``, is refused it. A malformed marker refuses startup naming the setting, before the
database is opened.

Every key and principal here is a deterministic development value, never used on a
public network.
"""

from __future__ import annotations

import hashlib
from contextlib import ExitStack, asynccontextmanager
from unittest.mock import patch

import pytest
from core_storefront.connection_config import StorefrontConnectionConfigError
from storefront_client import StorefrontClientError
from storefront_client.fixtures.system_status import validate_storefront_connection

import market_storefront.server as server
from market_storefront import lifecycle
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils import sqlite_client as sqlite_module
from market_storefront.utils.migrations import migrate_storefront_database
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file
from tests.integration.test_degraded_startup import (
    _CHAINS,
    _CONFIGURATION,
    _SEED,
    ADMIN,
    SIGNER,
    _admin,
    _Chain,
    lifecycle_registry,  # noqa: F401 - a fixture the tests below request
)

pytestmark = pytest.mark.asyncio

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
_INSTALLED = {
    "installed": {
        "connection": CONNECTION,
        "case": "introductions",
        "owns": [
            {
                "setting": 'registry.auth."http://127.0.0.1:9"',
                "sha256": hashlib.sha256(b"rk_example").hexdigest(),
            }
        ],
    }
}


def _app():
    chain = _Chain()
    return server.build_vm_storefront_app(
        registry=build_vm_storefront_registry(build_vm_storefront_domain()),
        seams=server.VmCompositionSeams(
            alkahest_client_constructor=chain.constructor,
            alkahest_json_rpc=chain.rpc,
        ),
    )


@pytest.fixture
def storefront(tmp_path, monkeypatch, lifecycle_registry):
    """Starts the storefront over a migrated database with the given
    ``[StorefrontConnection]``, or with none."""
    db_path = str(tmp_path / "storefront.db")
    migrate_storefront_database(db_path)
    credential = credential_file(tmp_path, _SEED)

    @asynccontextmanager
    async def start(connection: dict | None, *, key: str = "rk_example"):
        monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
        app = _app()
        configuration = {
            **_CONFIGURATION,
            "db_path": db_path,
            "identity.credential_file": credential,
            "registry.auth": {"http://127.0.0.1:9": key},
        }
        with ExitStack() as stack:
            for key, value in configuration.items():
                stack.enter_context(replaced_setting(key, value))
            if connection is not None:
                stack.enter_context(replaced_setting("StorefrontConnection", connection))
            stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))
            async with app.router.lifespan_context(app):
                async with _admin(app) as admin:
                    # Held, so no loop runs while the test reads.
                    await admin.admin_pause_lifecycle_loops()
                yield app

    return start


async def test_the_status_names_the_installed_connection(storefront):
    async with storefront(_INSTALLED) as app:
        async with _admin(app) as admin:
            status = await admin.get_system_status()

    assert status.storefront_connection == CONNECTION
    assert validate_storefront_connection(status.to_dict()) == CONNECTION


async def test_a_storefront_resolving_another_value_than_installed_reports_none(
    storefront, caplog
):
    async with storefront(_INSTALLED, key="rk_overridden") as app:
        async with _admin(app) as admin:
            status = await admin.get_system_status()

    assert validate_storefront_connection(status.to_dict()) is None
    assert 'registry.auth."http://127.0.0.1:9"' in caplog.text
    assert "rk_overridden" not in caplog.text


async def test_a_storefront_with_no_connection_reports_none(storefront):
    async with storefront(None) as app:
        async with _admin(app) as admin:
            status = await admin.get_system_status()

    assert "storefront_connection" in status.to_dict()
    assert validate_storefront_connection(status.to_dict()) is None


async def test_the_storefront_principal_alone_is_refused_the_status(storefront):
    # Signed as the storefront's own principal, which no administrator lists, so
    # the storefront admits it as `seller` alone.
    async with storefront(_INSTALLED) as app:
        async with _admin(app, SIGNER) as seller:
            with pytest.raises(StorefrontClientError) as refused:
                await seller.get_system_status()

    assert refused.value.status_code == 403


async def test_a_marker_naming_an_unknown_case_refuses_startup_naming_the_setting(
    tmp_path, monkeypatch, lifecycle_registry
):
    """Spec scenario "A malformed marker": nothing is opened before the refusal."""
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    db_path = tmp_path / "storefront.db"
    app = _app()
    configuration = {
        **_CONFIGURATION,
        "db_path": str(db_path),
        "identity.credential_file": credential_file(tmp_path, _SEED),
        "StorefrontConnection": {"installed": {"connection": CONNECTION, "case": "lapsed"}},
    }
    with ExitStack() as stack:
        for key, value in configuration.items():
            stack.enter_context(replaced_setting(key, value))
        stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))
        with pytest.raises(StorefrontConnectionConfigError) as refused:
            async with app.router.lifespan_context(app):
                pass

    assert "StorefrontConnection.installed.case" in str(refused.value)
    assert "lapsed" not in str(refused.value)
    assert getattr(app.state, "storefront_container", None) is None
    assert not db_path.exists()
    assert lifecycle.loop_states() == {}


def _scheduled(case: str) -> dict:
    """A marker of ``case`` beside an interval and budget that together reach the
    longest a payout status lives."""
    return {
        "payout_probe_interval_seconds": 50,
        "payout_probe_timeout_seconds": 10,
        "installed": {**_INSTALLED["installed"], "case": case},
    }


async def test_a_paid_schedule_that_can_renew_nothing_refuses_startup_naming_both_settings(
    tmp_path, monkeypatch, lifecycle_registry
):
    """Spec scenario "A schedule that can renew nothing": nothing is opened before
    the refusal."""

    def reached(*_args, **_kwargs):
        raise AssertionError("startup reached a boundary past its refusal")

    monkeypatch.setattr(server, "require_compatible_storefront_database", reached)
    monkeypatch.setattr(server, "get_sqlite_client", reached)
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    db_path = tmp_path / "storefront.db"
    app = _app()
    configuration = {
        **_CONFIGURATION,
        "db_path": str(db_path),
        "identity.credential_file": credential_file(tmp_path, _SEED),
        "StorefrontConnection": _scheduled("paid"),
    }
    with ExitStack() as stack:
        for key, value in configuration.items():
            stack.enter_context(replaced_setting(key, value))
        stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))
        with pytest.raises(StorefrontConnectionConfigError) as refused:
            async with app.router.lifespan_context(app):
                pass

    assert "StorefrontConnection.payout_probe_interval_seconds" in str(refused.value)
    assert "StorefrontConnection.payout_probe_timeout_seconds" in str(refused.value)
    assert getattr(app.state, "storefront_container", None) is None
    assert not db_path.exists()
    assert lifecycle.loop_states() == {}


async def test_an_introductions_storefront_starts_on_the_same_schedule(storefront):
    async with storefront(_scheduled("introductions")) as app:
        async with _admin(app) as admin:
            status = await admin.get_system_status()

    assert validate_storefront_connection(status.to_dict()) == CONNECTION
