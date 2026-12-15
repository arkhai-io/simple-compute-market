"""The API-credit storefront's administrator subjects, through its real app and
lifespan.

The storefront starts from the configuration
``tests/integration/test_alkahest_release_conditions.py`` starts it from, its
``[identity]`` replaced per test. An API-credit administrator is configuration
alone, admitted as configured, and the storefront has no service peers, so its
signed status always reports no inactive principal.

Every key and principal here is a deterministic development value, never used on
a public network.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import httpx
import pytest
from market_identity import Ed25519Signer, Signer, TrustedIdentitySet
from storefront_client import StorefrontClient
from storefront_client.client import StorefrontClientError
from storefront_client.models import IdentityReport

from apicredits_storefront.startup_refusal import StorefrontStartupError
from apicredits_storefront.utils import config as storefront_config
from apicredits_storefront.utils import sqlite_client as sqlite_module
from apicredits_storefront.utils.migrations import migrate_storefront_database
from tests.integration.test_alkahest_release_conditions import (
    ADMIN_SIGNER,
    SELLER_SIGNER,
    _app,
    _replaced,
    _settlement,
    storefront,  # noqa: F401 - a fixture the tests below request
)

pytestmark = pytest.mark.asyncio

_OPERATOR = Ed25519Signer(b"\x45" * 32)
_SECOND_OPERATOR = Ed25519Signer(b"\x46" * 32)


def _administrators(**subjects: tuple[Signer, ...]) -> dict:
    return {
        subject: {"principals": [signer.identity.model_dump(mode="json") for signer in signers]}
        for subject, signers in subjects.items()
    }


@asynccontextmanager
async def _serving(**identity):
    """The started storefront, its fixture ``[identity]`` with ``identity``
    applied."""
    migrate_storefront_database(storefront_config.settings.get("db_path"))
    app = _app()
    configured = {**dict(storefront_config.settings.get("identity")), **identity}
    with _replaced(identity=configured, settlement=_settlement()):
        async with app.router.lifespan_context(app):
            yield app


def _admin(app, signer: Signer) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=signer,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=httpx.ASGITransport(app=app),
    )


async def test_a_second_operator_is_admitted_and_the_status_reports_none_inactive(
    storefront,
):
    """Spec scenario "An API-credits storefront admits a second operator", with
    the status's report: an empty list, since none can be inactive."""
    administrators = _administrators(
        storefront=(SELLER_SIGNER,), first=(_OPERATOR,), second=(_SECOND_OPERATOR,)
    )
    statuses = []
    async with _serving(administrators=administrators) as app:
        for signer in (_OPERATOR, _SECOND_OPERATOR):
            async with _admin(app, signer) as admin:
                statuses.append(await admin.get_system_status())
        async with _admin(app, ADMIN_SIGNER) as unlisted:
            with pytest.raises(StorefrontClientError) as refused:
                await unlisted.get_system_status()

    assert [status.identity for status in statuses] == [
        IdentityReport(inactive_configured=()),
        IdentityReport(inactive_configured=()),
    ]
    assert refused.value.status_code == 403


async def test_the_retired_administrator_list_refuses_startup_naming_its_replacement(
    storefront,
):
    """Spec scenario "An API-credits storefront states the retired administrator
    list": refused before the database is opened, though the new section is
    stated beside it."""
    retired = {"identities": [ADMIN_SIGNER.identity.model_dump(mode="json")]}

    with pytest.raises(StorefrontStartupError) as refused:
        async with _serving(admin_principals=retired):
            pass

    message = str(refused.value)
    assert "identity.admin_principals" in message
    assert "[identity.administrators" in message
    assert sqlite_module._sqlite_client is None


async def test_a_principal_under_two_subjects_refuses_startup_naming_both(storefront):
    """Spec scenario "One principal under two subjects"."""
    administrators = _administrators(storefront=(SELLER_SIGNER,), operator=(_OPERATOR, SELLER_SIGNER))

    with pytest.raises(RuntimeError) as refused:
        async with _serving(administrators=administrators):
            pass

    message = str(refused.value)
    assert SELLER_SIGNER.identity.identifier in message
    assert "administrator subjects operator and storefront" in message
    assert sqlite_module._sqlite_client is None
