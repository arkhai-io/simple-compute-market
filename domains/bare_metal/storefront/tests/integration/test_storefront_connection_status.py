"""The bare-metal storefront's installed storefront connection, through its real app
and lifespan.

The storefront is composed from its configuration files alone, the installed
marker in its secret overlay; only the site's transport is replaced, and the loops start held. Its signed system status, read
through the typed client signed as an administrator, names the connection the
marker holds while the settings it lists resolve to the values it installed, or
none; the storefront's principal alone, admitted as ``seller``, is refused it.

Every key and principal here is a development fixture, never used on a public
network.
"""

from __future__ import annotations

import hashlib
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import pytest
from market_identity import Signer, TrustedIdentitySet
from market_identity.credential_file import RETIRED_CREDENTIAL_VARIABLE
from storefront_client import StorefrontClient, StorefrontClientError
from storefront_client.fixtures.system_status import validate_storefront_connection

from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from arkhai_bare_metal_storefront.runtime import build_runtime_from_configuration
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from held_loops import held_loop_controller
from signed_sites import SignedSite, SignedSites
from storefront_configuration import (
    ADMIN,
    REGISTRY_URL,
    SELLER,
    SITE,
    publishable_configuration,
    write_configuration,
)

pytestmark = pytest.mark.asyncio

CONNECTION = "sc_01JF8Q2W7KEXAMPLE"
#: The overlay: the registry write key the connection installed, and the marker
#: listing it.
_MARKER = (
    "[registry.auth]\n"
    f'"{REGISTRY_URL}" = "rk_example"\n\n'
    "[StorefrontConnection.installed]\n"
    f'connection = "{CONNECTION}"\n'
    'case = "introductions"\n'
    "owns = [{ setting = 'registry.auth.\"" + REGISTRY_URL + "\"', "
    f'sha256 = "{hashlib.sha256(b"rk_example").hexdigest()}" }}]\n'
)


def _client(app, signer: Signer) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=signer,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=httpx.ASGITransport(app=app),
    )


@pytest.fixture
def storefront(monkeypatch, tmp_path):
    """Starts the storefront over a migrated database, its overlay holding the
    given marker, or none."""
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)
    database = tmp_path / "storefront.db"
    migrate_storefront_database(database)

    @asynccontextmanager
    async def start(marker: str | None):
        write_configuration(
            monkeypatch, tmp_path, publishable_configuration(database), secrets=marker
        )
        sites = SignedSites({"site-a.test": SignedSite(SITE)})
        domain = get_market_domain_contract()
        app = build_bare_metal_storefront_app(
            registry=build_bare_metal_storefront_registry(domain=domain),
            runtime_factory=lambda: replace(
                build_runtime_from_configuration(domain=domain, site_clients=sites.factories()),
                loop_controller_factory=held_loop_controller,
            ),
        )
        async with app.router.lifespan_context(app):
            yield app

    return start


async def test_the_status_names_the_installed_connection(storefront):
    async with storefront(_MARKER) as app:
        async with _client(app, ADMIN) as admin:
            status = await admin.get_system_status()

    assert status.storefront_connection == CONNECTION
    assert validate_storefront_connection(status.to_dict()) == CONNECTION


async def test_a_storefront_resolving_another_value_than_installed_reports_none(
    storefront, caplog
):
    async with storefront(_MARKER.replace("rk_example", "rk_overridden")) as app:
        async with _client(app, ADMIN) as admin:
            status = await admin.get_system_status()

    assert validate_storefront_connection(status.to_dict()) is None
    assert f'registry.auth."{REGISTRY_URL}"' in caplog.text
    assert "rk_overridden" not in caplog.text


async def test_a_storefront_with_no_connection_reports_none(storefront):
    async with storefront(None) as app:
        async with _client(app, ADMIN) as admin:
            status = await admin.get_system_status()

    assert "storefront_connection" in status.to_dict()
    assert validate_storefront_connection(status.to_dict()) is None


async def test_the_storefront_principal_alone_is_refused_the_status(storefront):
    # The configuration lists only the operator as an administrator, so the
    # storefront's own principal is admitted as `seller` alone.
    async with storefront(_MARKER) as app:
        async with _client(app, SELLER) as seller:
            with pytest.raises(StorefrontClientError) as refused:
                await seller.get_system_status()

    assert refused.value.status_code == 403
