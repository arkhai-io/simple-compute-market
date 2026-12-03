"""A storefront's admission over injected collaborators.

The admission core is installed over an application assembled here, on a
database the family's chain migrated and a neutral storefront's signer,
administrators and seller principal; each storefront's own suite exercises its
routes through its bindings.
"""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from market_authenticated_requests import (
    Admitted,
    AuthenticatedRequestsSettings,
    RouteAdmission,
    Unauthenticated,
    install,
)
from market_identity import Ed25519Signer, TrustedIdentitySet
from storefront_client import StorefrontClient
from storefront_client.client import StorefrontClientError

from arkhai_api_selling.admission import ALL_UNAUTHENTICATED_PATHS, ROUTES, StorefrontAdmission
from arkhai_api_selling.migrations import migrate_storefront_database
from tests.bundles import example_chain

# Deterministic development keys for these tests only; never used on any network.
ADMIN = Ed25519Signer(bytes.fromhex("44" * 32))
ROTATED_ADMIN = Ed25519Signer(bytes.fromhex("55" * 32))
STRANGER = Ed25519Signer(bytes.fromhex("66" * 32))
STOREFRONT = Ed25519Signer(bytes.fromhex("77" * 32))


@pytest.fixture
def storefront(tmp_path):
    """An application admitting its administrators' pause and its seller's close."""
    db_path = tmp_path / "admission.db"
    migrate_storefront_database(example_chain(), db_path)
    state = {"admins": (ADMIN.identity,)}
    admission = StorefrontAdmission(
        signer=lambda: STOREFRONT,
        database_path=lambda: db_path,
        administrators=lambda: TrustedIdentitySet(identities=state["admins"]),
        seller_principal=lambda: STOREFRONT.identity,
        settings=AuthenticatedRequestsSettings(),
    )
    app = FastAPI()
    runs: list[str] = []

    @app.post("/api/v1/admin/pause")
    async def pause(admitted: Admitted = admission.admission("admin_pause")) -> dict:
        runs.append("pause")
        return {"paused": True}

    @app.post("/api/v1/listings/{listing_id}/close")
    async def close(
        listing_id: str, admitted: Admitted = admission.admission("close_listing")
    ) -> dict:
        runs.append(listing_id)
        return {"listing_id": listing_id, "status": "closed"}

    wrapped = install(
        app, admission.core, unauthenticated=Unauthenticated.of(*ALL_UNAUTHENTICATED_PATHS)
    )
    return wrapped, state, runs


def _client(app, signer: Ed25519Signer, role: str) -> StorefrontClient:
    # A seller's client must list its own principal among the publishers.
    publishers = {STOREFRONT.identity, signer.identity} if role == "seller" else {STOREFRONT.identity}
    return StorefrontClient(
        "http://seller",
        signer=signer,
        caller_role=role,
        expected_publishers=TrustedIdentitySet(identities=tuple(publishers)),
        transport=httpx.ASGITransport(app=app),
    )


def test_every_declared_operation_builds_its_route_admission(tmp_path) -> None:
    admission = StorefrontAdmission(
        signer=lambda: STOREFRONT,
        database_path=lambda: tmp_path / "unused.db",
        administrators=lambda: TrustedIdentitySet(identities=()),
        seller_principal=lambda: STOREFRONT.identity,
        settings=AuthenticatedRequestsSettings(),
    )

    for operation, declaration in ROUTES.items():
        built = admission.route_admission(operation)
        assert isinstance(built, RouteAdmission)
        assert (built.operation, built.roles, built.exact_retry) == (
            operation, declaration.roles, declaration.exact_retry,
        )


async def test_the_configured_administrators_are_admitted_as_configured_now(storefront) -> None:
    app, state, runs = storefront

    async with _client(app, ADMIN, "admin") as admin:
        assert (await admin.admin_pause()).paused is True
    async with _client(app, ROTATED_ADMIN, "admin") as rotated:
        with pytest.raises(StorefrontClientError) as refused:
            await rotated.admin_pause()
        assert refused.value.status_code == 403
        state["admins"] = (ROTATED_ADMIN.identity,)
        assert (await rotated.admin_pause()).paused is True

    assert runs == ["pause", "pause"]


async def test_the_seller_role_admits_the_storefronts_own_principal_alone(storefront) -> None:
    app, _state, runs = storefront

    async with _client(app, STOREFRONT, "seller") as seller:
        closed = await seller.close_listing("L-1")
    async with _client(app, STRANGER, "seller") as stranger:
        with pytest.raises(StorefrontClientError) as refused:
            await stranger.close_listing("L-2")

    assert closed.status == "closed"
    assert refused.value.status_code == 403
    assert runs == ["L-1"]
