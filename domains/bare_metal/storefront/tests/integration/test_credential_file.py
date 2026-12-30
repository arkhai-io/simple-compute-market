"""The bare-metal storefront and its in-pod CLI sign with the credential its file holds.

The real app and lifespan compose the storefront from its configuration files
alone, ``[Identity] credential_file`` naming its credential's file; only the
site's transport is replaced, and the loops start held. Its signed system status
is read through the typed client, which verifies the answer under
``[Identity.principal]``. The in-pod CLI signing from the same file is
``tests/test_pool_override_cli.py``'s.

Every key and principal here is a development fixture, never used on a public
network.
"""

from __future__ import annotations

import logging
from dataclasses import replace

import pytest
from market_identity import TrustedIdentitySet
from market_identity.credential_file import RETIRED_CREDENTIAL_VARIABLE

from arkhai_bare_metal_storefront.config import load_storefront_settings
from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from arkhai_bare_metal_storefront.runtime import build_runtime_from_configuration
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from arkhai_bare_metal_storefront.startup_refusal import BareMetalStartupError
from held_loops import held_loop_controller
from signed_sites import SignedSite, SignedSites
from storefront_configuration import (
    ADMIN,
    SELLER,
    SELLER_CREDENTIAL,
    SITE,
    credential_file,
    publishable_configuration,
    write_configuration,
)
from bare_metal_storefront_client import BareMetalStorefrontClient, signed_client
from served_storefront import served, system_status

pytestmark = pytest.mark.asyncio

#: Another development key: a file holding it signs as another principal.
_OTHER_CREDENTIAL = "0x" + "22" * 32


@pytest.fixture(autouse=True)
def _no_retired_variable(monkeypatch):
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)


def _app():
    sites = SignedSites({"site-a.test": SignedSite(SITE)})
    domain = get_market_domain_contract()
    return build_bare_metal_storefront_app(
        registry=build_bare_metal_storefront_registry(domain=domain),
        runtime_factory=lambda: replace(
            build_runtime_from_configuration(domain=domain, site_clients=sites.factories()),
            loop_controller_factory=held_loop_controller,
        ),
    )


def _admin(app) -> BareMetalStorefrontClient:
    return signed_client(
        "http://seller",
        signer=ADMIN,
        role="admin",
        trusted=TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=served(app),
    )


async def test_a_storefront_given_its_file_starts_and_signs_as_its_principal(
    monkeypatch, tmp_path, caplog
):
    """Spec scenario "A storefront starts from its credential file": the typed
    client verifies the signed status under ``[Identity.principal]``, and neither
    the settings nor the startup's log holds the credential."""
    document = publishable_configuration(tmp_path / "storefront.db")
    write_configuration(monkeypatch, tmp_path, document)
    migrate_storefront_database(document["db_path"])
    caplog.set_level(logging.DEBUG)
    app = _app()

    async with app.router.lifespan_context(app):
        async with _admin(app) as admin:
            status = await system_status(admin)

    settings = load_storefront_settings()
    assert status["status"] in {"ok", "degraded"}
    assert settings.identity.credential_file == document["Identity"]["credential_file"]
    assert SELLER_CREDENTIAL not in settings.model_dump_json()
    assert SELLER_CREDENTIAL not in caplog.text


async def test_a_file_holding_another_key_refuses_startup_before_serving(
    monkeypatch, tmp_path
):
    """Spec scenario "The credential file holds another key"."""
    database = tmp_path / "storefront.db"
    document = publishable_configuration(database)
    path = credential_file(tmp_path, _OTHER_CREDENTIAL)
    write_configuration(monkeypatch, tmp_path, document)
    migrate_storefront_database(database)
    app = _app()

    with pytest.raises(RuntimeError, match="another principal") as refused:
        async with app.router.lifespan_context(app):
            pass

    message = str(refused.value)
    assert path in message
    assert SELLER.identity.identifier in message
    assert _OTHER_CREDENTIAL not in message
    assert getattr(app.state, "storefront_container", None) is None


async def test_the_retired_variable_refuses_startup_naming_credential_file(
    monkeypatch, tmp_path
):
    """Spec scenario "The retired variable is still set": refused before the
    storefront opens its database, even when the file it names holds the right
    key."""
    database = tmp_path / "storefront.db"
    write_configuration(monkeypatch, tmp_path, publishable_configuration(database))
    monkeypatch.setenv(RETIRED_CREDENTIAL_VARIABLE, SELLER_CREDENTIAL)
    app = _app()

    with pytest.raises(BareMetalStartupError, match="credential_file") as refused:
        async with app.router.lifespan_context(app):
            pass

    assert RETIRED_CREDENTIAL_VARIABLE in str(refused.value)
    assert SELLER_CREDENTIAL not in str(refused.value)
    assert not database.exists()
    assert getattr(app.state, "storefront_container", None) is None

