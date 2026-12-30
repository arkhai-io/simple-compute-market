"""The VM storefront and its in-pod CLI sign with the credential its file holds.

The real app and lifespan compose the storefront from configuration naming
``[Identity] credential_file``, over the degraded startup's dependencies, which
refuse every connection, so nothing but the storefront itself answers. Its signed
system status is read through the typed client, which verifies the answer under
``[Identity.principal]``; the in-pod CLI runs against the app served on a loopback
port, as it runs beside the server in its pod.

Every key and principal here is a deterministic development value, never used on a
public network.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from contextlib import ExitStack
from unittest.mock import patch

import pytest
from market_identity.credential_file import (
    RETIRED_CREDENTIAL_VARIABLE,
    CredentialFileError,
)
from typer.testing import CliRunner

import market_storefront.server as server
from market_storefront import lifecycle
from market_storefront.cli import app as cli
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.startup_refusal import StorefrontStartupError
from market_storefront.utils import config as storefront_config
from market_storefront.utils import sqlite_client as sqlite_module
from market_storefront.utils.migrations import migrate_storefront_database
from tests.admission import system_status
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file
from tests.integration.test_degraded_startup import (
    _CHAINS,
    _CONFIGURATION,
    _SEED,
    SIGNER,
    _admin,
    _Chain,
    _principal,
    lifecycle_registry,  # noqa: F401 - a fixture the tests below request
)
from tests.loopback import served

pytestmark = pytest.mark.asyncio

_CREDENTIAL = base64.urlsafe_b64encode(_SEED).rstrip(b"=").decode()
#: Another development key: a file holding it signs as another principal.
_OTHER_SEED = b"\x7d" * 32


def _app():
    chain = _Chain()
    return server.build_vm_storefront_app(
        registry=build_vm_storefront_registry(build_vm_storefront_domain()),
        seams=server.VmCompositionSeams(
            alkahest_client_constructor=chain.constructor,
            alkahest_json_rpc=chain.rpc,
        ),
    )


def _configured(stack: ExitStack, configuration: dict) -> None:
    for key, value in configuration.items():
        stack.enter_context(replaced_setting(key, value))
    stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))


@pytest.fixture
def process(monkeypatch):
    """A process whose environment does not set the retired variable, and whose
    database client the first startup creates afresh."""
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    return monkeypatch


async def test_a_storefront_given_its_file_starts_and_signs_as_its_principal(
    tmp_path, process, lifecycle_registry, caplog
):
    """Spec scenario "A storefront starts from its credential file": the typed
    client verifies the signed status under ``[Identity.principal]``, and neither
    the settings nor the startup's log holds the credential."""
    configuration = {
        **_CONFIGURATION,
        "db_path": str(tmp_path / "storefront.db"),
        "identity.credential_file": credential_file(tmp_path, _SEED),
    }
    migrate_storefront_database(configuration["db_path"])
    caplog.set_level(logging.DEBUG)
    app = _app()
    with ExitStack() as stack:
        _configured(stack, configuration)
        settings_read = json.dumps(storefront_config.settings.as_dict(), default=str)
        async with app.router.lifespan_context(app):
            async with _admin(app) as admin:
                await admin.admin_pause_lifecycle_loops()
                status = await system_status(admin)

    assert status["status"] in {"ok", "degraded"}
    assert configuration["identity.credential_file"] in settings_read
    assert _CREDENTIAL not in settings_read
    assert _CREDENTIAL not in caplog.text


async def test_a_file_holding_another_key_refuses_startup_before_serving(
    tmp_path, process, lifecycle_registry
):
    """Spec scenario "The credential file holds another key"."""
    path = credential_file(tmp_path, _OTHER_SEED)
    configuration = {
        **_CONFIGURATION,
        "db_path": str(tmp_path / "storefront.db"),
        "identity.credential_file": path,
    }
    migrate_storefront_database(configuration["db_path"])
    app = _app()
    with ExitStack() as stack:
        _configured(stack, configuration)
        with pytest.raises(CredentialFileError, match="another principal") as refused:
            async with app.router.lifespan_context(app):
                pass

    message = str(refused.value)
    assert path in message
    assert SIGNER.identity.identifier in message
    assert base64.urlsafe_b64encode(_OTHER_SEED).rstrip(b"=").decode() not in message
    assert sqlite_module._sqlite_client is None
    assert getattr(app.state, "storefront_container", None) is None
    assert lifecycle.loop_states() == {}


async def test_the_retired_variable_refuses_startup_naming_credential_file(
    tmp_path, process, lifecycle_registry
):
    """Spec scenario "The retired variable is still set": refused before the
    storefront opens its database, even when the file it names holds the right
    key."""
    process.setenv(RETIRED_CREDENTIAL_VARIABLE, _CREDENTIAL)
    db_path = tmp_path / "storefront.db"
    configuration = {
        **_CONFIGURATION,
        "db_path": str(db_path),
        "identity.credential_file": credential_file(tmp_path, _SEED),
    }
    app = _app()
    with ExitStack() as stack:
        _configured(stack, configuration)
        with pytest.raises(StorefrontStartupError, match="credential_file") as refused:
            async with app.router.lifespan_context(app):
                pass

    assert RETIRED_CREDENTIAL_VARIABLE in str(refused.value)
    assert _CREDENTIAL not in str(refused.value)
    assert not db_path.exists()
    assert getattr(app.state, "storefront_container", None) is None


async def test_an_in_pod_administrator_command_signs_as_the_storefront(
    tmp_path, process, lifecycle_registry
):
    """An administrator command run beside the server, with only
    ``Identity.credential_file`` to sign with, signs as the storefront: the
    storefront's principal is one of its administrators, so the command is
    admitted and its answer verifies under that principal."""
    configuration = {
        **_CONFIGURATION,
        "identity": {
            **_CONFIGURATION["identity"],
            "administrators": {"storefront": {"principals": [_principal(SIGNER)]}},
        },
        "db_path": str(tmp_path / "storefront.db"),
        "identity.credential_file": credential_file(tmp_path, _SEED),
    }
    migrate_storefront_database(configuration["db_path"])
    app = _app()
    with ExitStack() as stack:
        _configured(stack, configuration)
        async with served(app) as base_url:
            listed = await asyncio.to_thread(
                CliRunner().invoke,
                cli,
                ["pool-override", "list", "--storefront-url", base_url],
            )

    assert listed.exit_code == 0, listed.output
    assert json.loads(listed.output) == {"overrides": []}
