"""The API-credit storefront signs with the credential its file holds.

The real app and lifespan compose the storefront from the configuration
``tests/integration/test_alkahest_release_conditions.py`` starts it from, whose
``[identity] credential_file`` names the seller's credential file; its signed
system status is read through the typed client, which verifies the answer under
the configured principal.

Every key and principal here is a deterministic development value, never used on
a public network.
"""

from __future__ import annotations

import base64
import json
import logging

import pytest
from market_identity.credential_file import (
    RETIRED_CREDENTIAL_VARIABLE,
    CredentialFileError,
)

from apicredits_storefront.startup_refusal import StorefrontStartupError
from apicredits_storefront.utils import config as storefront_config
from apicredits_storefront.utils import sqlite_client as sqlite_module
from tests.credential_files import credential_file
from tests.integration.test_alkahest_release_conditions import (
    SEED,
    SELLER_SIGNER,
    _app,
    _settlement,
    _started,
    storefront,  # noqa: F401 - a fixture the tests below request
)

pytestmark = pytest.mark.asyncio

_CREDENTIAL = base64.urlsafe_b64encode(SEED).rstrip(b"=").decode()
#: Another development key: a file holding it signs as another principal.
_OTHER_SEED = b"\x23" * 32


@pytest.fixture(autouse=True)
def _no_retired_variable(monkeypatch):
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)


async def test_a_storefront_given_its_file_starts_and_signs_as_its_principal(
    storefront, caplog
):
    """Spec scenario "A storefront starts from its credential file": the typed
    client verifies the signed status under the configured principal, and neither
    the settings nor the startup's log holds the credential."""
    caplog.set_level(logging.DEBUG)
    settings_read = json.dumps(storefront_config.settings.as_dict(), default=str)

    async with _started(_settlement()) as (_listings, _public, admin):
        status = await admin.get_system_status()

    assert status.status in {"ok", "degraded"}
    assert "credential_file" in settings_read
    assert _CREDENTIAL not in settings_read
    assert _CREDENTIAL not in caplog.text


async def test_a_file_holding_another_key_refuses_startup_before_serving(
    storefront, tmp_path
):
    """Spec scenario "The credential file holds another key"."""
    path = credential_file(tmp_path, _OTHER_SEED)

    with pytest.raises(CredentialFileError, match="another principal") as refused:
        async with _started(_settlement()):
            pass

    message = str(refused.value)
    assert path in message
    assert SELLER_SIGNER.identity.identifier in message
    assert base64.urlsafe_b64encode(_OTHER_SEED).rstrip(b"=").decode() not in message


async def test_the_retired_variable_refuses_startup_naming_credential_file(
    storefront, monkeypatch
):
    """Spec scenario "The retired variable is still set": refused before the
    storefront opens its database, even when its file holds the right key."""
    monkeypatch.setenv(RETIRED_CREDENTIAL_VARIABLE, _CREDENTIAL)
    app = _app()

    with pytest.raises(StorefrontStartupError, match="credential_file") as refused:
        async with app.router.lifespan_context(app):
            pass

    assert RETIRED_CREDENTIAL_VARIABLE in str(refused.value)
    assert _CREDENTIAL not in str(refused.value)
    assert sqlite_module._sqlite_client is None
    assert not storefront.exists()
