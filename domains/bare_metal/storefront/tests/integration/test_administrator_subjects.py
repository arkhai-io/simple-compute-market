"""The bare-metal storefront's administrator subjects, through its real app and
lifespan.

The storefront is composed from its configuration files alone; only the site's
transport is replaced, and the loops start held. Each administrator read is
signed through the typed client and verified under the storefront's principal.
A bare-metal administrator is configuration alone, admitted as configured, while
a site's service peer is a durable subject, so a restart over the same database
reports a configured peer principal durable state does not hold as active.

Every key and principal here is a development fixture, never used on a public
network.
"""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
import pytest
from core_storefront.identity_authority import (
    ADMINISTRATOR_AUTHORITY,
    SERVICE_PEER_AUTHORITY,
)
from market_identity import Eip191Signer, Signer, TrustedIdentitySet
from market_identity.credential_file import RETIRED_CREDENTIAL_VARIABLE
from storefront_client import StorefrontClient, StorefrontClientError
from storefront_client.models import InactiveConfiguredPrincipal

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
    SELLER,
    SITE,
    publishable_configuration,
    write_configuration,
)

pytestmark = pytest.mark.asyncio

_OPERATOR = Eip191Signer(bytes.fromhex("61" * 32))
_SECOND_OPERATOR = Eip191Signer(bytes.fromhex("62" * 32))
_REPLACEMENT = Eip191Signer(bytes.fromhex("63" * 32))
_UNBOUND_PEER = Eip191Signer(bytes.fromhex("64" * 32))


def _principal(signer: Signer) -> dict:
    return signer.identity.model_dump(mode="json")


def _administrators(**subjects: tuple[Signer, ...]) -> dict:
    return {
        subject: {"principals": [_principal(signer) for signer in signers]}
        for subject, signers in subjects.items()
    }


def _inactive(status) -> list[InactiveConfiguredPrincipal]:
    return list(status.identity.inactive_configured)


def _admin(app, signer: Signer) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=signer,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(SELLER.identity,)),
        transport=httpx.ASGITransport(app=app),
    )


@pytest.fixture
def storefront(monkeypatch, tmp_path):
    """Starts the storefront, as often as a test restarts it, over one migrated
    database, its configuration naming the administrators and the site peer's
    principals each start gives."""
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)
    database = tmp_path / "storefront.db"
    migrate_storefront_database(database)

    @asynccontextmanager
    async def start(administrators: dict, *, peer: tuple[Signer, ...] = (SITE,)):
        document = publishable_configuration(database)
        document["Identity"]["administrators"] = administrators
        document["Identity"]["service_peers"]["site_a_authority"]["principals"] = [
            _principal(signer) for signer in peer
        ]
        write_configuration(monkeypatch, tmp_path, document)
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


async def _status(app, signer: Signer):
    async with _admin(app, signer) as admin:
        return await admin.get_system_status()


async def _refused(app, signer: Signer) -> int:
    with pytest.raises(StorefrontClientError) as refused:
        await _status(app, signer)
    return refused.value.status_code


async def test_three_administrators_are_each_admitted(storefront):
    """Spec scenario "Three administrators on a bare-metal storefront"."""
    async with storefront(
        _administrators(
            storefront=(SELLER,), first=(_OPERATOR,), second=(_SECOND_OPERATOR,)
        )
    ) as app:
        statuses = [await _status(app, signer) for signer in (SELLER, _OPERATOR, _SECOND_OPERATOR)]
        refusal = await _refused(app, ADMIN)

    assert [_inactive(status) for status in statuses] == [[], [], []]
    assert refusal == 403


async def test_a_principal_under_two_subjects_is_refused_naming_both(storefront):
    """Spec scenario "One principal under two subjects"."""
    with pytest.raises(RuntimeError) as refused:
        async with storefront(
            _administrators(operator=(ADMIN,), second=(_OPERATOR, ADMIN))
        ):
            pass

    message = str(refused.value)
    assert ADMIN.identity.identifier in message
    assert "administrator subjects operator and second" in message


async def test_an_administrators_key_is_replaced_through_configuration(storefront):
    """Spec scenario "A bare-metal administrator's key is replaced through
    configuration"."""
    async with storefront(_administrators(operator=(ADMIN, _REPLACEMENT))) as app:
        during = [await _status(app, signer) for signer in (ADMIN, _REPLACEMENT)]

    async with storefront(_administrators(operator=(_REPLACEMENT,))) as app:
        after = await _status(app, _REPLACEMENT)
        refusal = await _refused(app, ADMIN)

    assert [_inactive(status) for status in (*during, after)] == [[], [], []]
    assert refusal == 403


async def test_a_rotation_naming_an_administrator_is_refused_as_not_registered(storefront):
    """Spec scenario "A rotation names a bare-metal administrator": no
    administrator is a durable subject, so nothing is rotated and the configured
    principal alone is still admitted."""
    async with storefront(_administrators(operator=(ADMIN,))) as app:
        async with _admin(app, ADMIN) as admin:
            with pytest.raises(StorefrontClientError) as refused:
                await admin.admin_initiate_identity_rotation(
                    authority=ADMINISTRATOR_AUTHORITY,
                    subject="operator",
                    current_signer=ADMIN,
                    replacement_signer=_REPLACEMENT,
                    nonce="rotate-operator-1",
                    overlap_seconds=60,
                    expires_at=int(time.time()) + 300,
                )
        still = await _status(app, ADMIN)
        replacement = await _refused(app, _REPLACEMENT)

    assert refused.value.status_code == 409
    assert "not registered" in str(refused.value)
    assert _inactive(still) == []
    assert replacement == 403


async def test_the_signed_status_lists_a_never_bound_service_peer_principal(
    storefront, caplog
):
    """Spec scenario "A second principal is configured under an initialized
    administrator", as "Storefront authorization bindings are durable" states it for
    a bare-metal storefront's service peer: a second principal configured under the
    seeded peer is warned about at startup and listed as ``never_bound``."""
    async with storefront(_administrators(operator=(ADMIN,))):
        pass

    caplog.set_level(logging.WARNING, logger="arkhai_bare_metal_storefront.server")
    async with storefront(
        _administrators(operator=(ADMIN,)), peer=(SITE, _UNBOUND_PEER)
    ) as app:
        status = await _status(app, ADMIN)

    entry = InactiveConfiguredPrincipal(
        authority=SERVICE_PEER_AUTHORITY,
        subject="site_a_authority",
        principal=_UNBOUND_PEER.identity,
        cause="never_bound",
    )
    assert _inactive(status) == [entry]
    (warning,) = [
        record.getMessage()
        for record in caplog.records
        if "is not an active principal" in record.getMessage()
    ]
    assert _UNBOUND_PEER.identity.identifier in warning
    assert "'site_a_authority'" in warning
