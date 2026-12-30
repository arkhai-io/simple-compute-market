"""Each site's responses and callbacks verify against its own service peer,
through its rotation.

Application integration at the router level: the storefront's administrator
router behind both authentication middlewares, over the production capacity
runtime (``build_capacity_runtime_for``), fulfillment client
(``build_fulfillment_client``), projection state, and a seeded service-peer
trust, with only the sites' transports replaced by in-process fakes. The
storefront's lifespan does not run, because its startup steps reach a
provisioning service and the sites over the network; the trust is seeded here
as startup seeds it and injected through the container, as every other
collaborator is.

An operator rotates a site's peer through the administrator identity routes
with the typed client. A ``site-projections`` cycle, run through the
administrator route, then polls the site as the storefront does in operation;
the fulfillment client the storefront builds is called directly for a status
read and a lease termination at the site's provisioning surface, since no
storefront route makes either; and the site sends a ``capacity_released``
callback signed by each principal. Nothing is rebuilt, reconfigured, or
restarted.
"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from compute_provisioning_client import ProvisioningSite, RefusalError, Unverified
from compute_provisioning_client.fixtures.service import build_answer, requested_operation
from compute_provisioning_contracts import COMPUTE_PROVISIONING_CONTRACT_VERSION, LeaseState
from core_storefront.identity_authority import SERVICE_PEER_AUTHORITY
from core_storefront.service_peers import ServicePeerTrust
from fastapi import FastAPI
from market_capacity_publication import SiteProjectionState
import sqlite3

import injected_time
from market_authenticated_requests import REPLAY_TABLE
from request_replay.harness import DoubleDispatchCase, run_double_dispatch, sqlite_snapshot
from market_identity import (
    Ed25519Signer,
    RequestBinding,
    RotationIntent,
    TrustedIdentitySet,
    sign_market_response,
    sign_rotation,
    verify_market_request,
)
from storefront_client.client import StorefrontClient, StorefrontClientError

import market_storefront.container as container
from market_storefront.admission import install_admission
from market_storefront.controllers.admin_controller import router as admin_router
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.admission import initialize_administrator_identities
from market_storefront.services import capacity_client
from market_storefront.services.fulfillment_service import terminate_vm_lease
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient
from tests._settings_overrides import replaced_setting, settings_overrides
from tests.fake_site import FakeSite

pytestmark = pytest.mark.asyncio

# Deterministic development keys; never used on a public network.
_STOREFRONT = Ed25519Signer(b"\x81" * 32)
_ADMIN = Ed25519Signer(b"\x82" * 32)
_HOME = Ed25519Signer(b"\x83" * 32)
_HOME_NEXT = Ed25519Signer(b"\x84" * 32)
_AWAY = Ed25519Signer(b"\x85" * 32)
_NONCE = "rotate-home-1"
_OVERLAP_SECONDS = 600


def _pins(signer: Ed25519Signer) -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=(signer.identity,))


class _FulfillmentSurface:
    """One site's compute-provisioning routes, answering a fulfillment status
    read and a lease termination signed as whichever principal its fake site
    currently signs with, and recording each termination it admits.

    Each request is verified under ``kit/identity``'s version 3 profile and
    bound to its route's operation and resource; one that does not verify, or
    is not addressed to the site's current principal, is refused, signed, as
    the provisioning service's admission core refuses it.
    """

    def __init__(self, site: FakeSite) -> None:
        self.site = site
        self.terminations: list[tuple[str, Any]] = []

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        sent = json.loads(request.content) if request.content else None
        signer = self.site.signer
        operation, resource = requested_operation(request)
        binding = RequestBinding(
            method=request.method,
            operation=operation,
            resource=resource,
            request_id=request.headers["Market-Request-ID"],
        )
        raw_query = request.url.query.decode("ascii")
        verification = verify_market_request(
            method=request.method,
            headers=request.headers,
            body=request.content,
            query="?" + raw_query if raw_query else "",
        )
        verified = verification.request
        if verified is None:
            return _signed(signer, binding, 401, {"detail": verification.code.value})
        if (verified.operation, verified.resource) != (operation, resource):
            return _signed(signer, binding, 400, {"code": "operation_mismatch"})
        if not verified.addressed_to(signer.identity):
            return _signed(signer, binding, 421, {"code": "audience_mismatch"})
        if path.endswith("/terminate"):
            reservation = path.split("/")[-2]
            self.terminations.append((reservation, sent.get("reason")))
            body = build_answer(
                "Lease",
                contract_version=COMPUTE_PROVISIONING_CONTRACT_VERSION,
                capacity_reservation_id=reservation,
                deal_ref={"negotiation_id": "negotiation-1"},
                offering_mode="vm",
                executor_target="host-1",
                lease_end_utc="2030-01-01T00:00:00+00:00",
                status="releasing",
            )
        else:
            body = build_answer(
                "FulfillmentStatus",
                contract_version=COMPUTE_PROVISIONING_CONTRACT_VERSION,
                fulfillment_id=path.split("/")[-2],
                capacity_reservation_id="reservation-1",
                state="active",
            )
        return _signed(signer, binding, 200, body)


def _signed(
    signer: Ed25519Signer, binding: RequestBinding, status: int, payload: dict[str, Any]
) -> httpx.Response:
    """A JSON answer signed as ``signer`` over the request ``binding`` names."""
    content = json.dumps(payload).encode()
    signature = sign_market_response(
        signer=signer,
        status=status,
        body=content,
        request=binding,
        created=injected_time.now(),
    )
    return httpx.Response(
        status,
        content=content,
        headers={"content-type": "application/json", **signature.headers},
    )


@dataclass
class World:
    admin: StorefrontClient
    app: FastAPI
    runtime: Any
    fulfillment: Any
    sites: dict[str, FakeSite]
    surfaces: dict[str, _FulfillmentSurface]


_CONTAINER_FIELDS = (
    "resolved_domain_registry",
    "resolved_sqlite_client",
    "resolved_marketplace_signer",
    "resolved_service_peer_trust",
    "resolved_capacity_runtime",
    "resolved_site_projections",
)


@pytest.fixture
async def world(tmp_path) -> AsyncIterator[World]:
    migrate_storefront_database(tmp_path / "storefront.db")
    db = SQLiteClient(
        db_path=str(tmp_path / "storefront.db"),
        registry=build_vm_storefront_registry(build_vm_storefront_domain()),
    )
    sites = {
        "home": FakeSite(deliverable_modes={"vm"}),
        "away": FakeSite(deliverable_modes={"vm"}),
    }
    sites["home"].signer = _HOME
    sites["away"].signer = _AWAY
    for site in sites.values():
        site.trusted_callers = _pins(_STOREFRONT)
    sites["home"].add_resource("home-gpu", 4, attributes={"offering_mode": "vm"})
    surfaces = {name: _FulfillmentSurface(site) for name, site in sites.items()}
    trust = ServicePeerTrust(
        db.db_path,
        {
            "home-peer": ("service", "home", _pins(_HOME)),
            "away-peer": ("service", "away", _pins(_AWAY)),
        },
    )
    # As startup seeds it, before any route serves.
    trust.seed()
    saved = {name: getattr(container, name) for name in _CONTAINER_FIELDS}

    def site_client(site, signer):
        return ProvisioningSite(
            site.url,
            signer=signer,
            trusted=site.expected_authorities,
            transport=sites[site.site_id].transport(),
        )

    def provisioning_client(site_id, url, signer, authorities):
        return ProvisioningSite(
            url,
            signer=signer,
            trusted=authorities,
            transport=surfaces[site_id].transport(),
        )

    try:
        with settings_overrides(
            **{
                "identity.administrators": {
                    "operator": {
                        "principals": [_ADMIN.identity.model_dump(mode="json")]
                    }
                }
            }
        ), replaced_setting(
            # Replaced at its root, so no site another test configured remains.
            "capacity",
            {
                "placement": "fill_first",
                "sites": {"home": "http://home-site:8081", "away": "http://away-site:8081"},
            },
        ):
            initialize_administrator_identities(db.db_path)
            container.resolved_domain_registry = db.domain_registry
            container.resolved_sqlite_client = db
            container.resolved_marketplace_signer = _STOREFRONT
            container.resolved_service_peer_trust = trust
            # A fresh client factory keys a fresh runtime, bound to this trust.
            runtime = capacity_client.build_capacity_runtime_for(
                lambda: db,
                signer=_STOREFRONT,
                site_projections=lambda: container.resolved_site_projections,
                service_peer_trust=trust,
                site_client_factory=site_client,
            )
            container.resolved_capacity_runtime = runtime
            container.resolved_site_projections = SiteProjectionState(
                runtime.client(), on_resource_pool_change=lambda: None
            )
            fulfillment = capacity_client.build_fulfillment_client(
                runtime.client(), client_factory=provisioning_client
            )
            app = FastAPI()
            app.include_router(admin_router)
            app = install_admission(app)
            async with StorefrontClient(
                "http://test",
                transport=httpx.ASGITransport(app=app),
                signer=_ADMIN,
                caller_role="admin",
                expected_publishers=_pins(_STOREFRONT),
            ) as admin:
                yield World(
                    admin=admin,
                    app=app,
                    runtime=runtime,
                    fulfillment=fulfillment,
                    sites=sites,
                    surfaces=surfaces,
                )
    finally:
        for name, value in saved.items():
            setattr(container, name, value)


async def _responses_verify(world: World, site_id: str, signer: Ed25519Signer) -> bool:
    """Whether the site's answers to a ``site-projections`` cycle, signed by
    ``signer``, verify: the cycle reports the site's resource-pool projection
    `loaded` only when the poll's response verified."""
    world.sites[site_id].signer = signer
    cycle = await world.admin.admin_run_lifecycle_cycle("site-projections")
    family = cycle["sites"][site_id]["resource_pool"]
    return family["state"] == "loaded" and family["last_error"] is None


async def _fulfillment_verifies(
    world: World, site_id: str, signer: Ed25519Signer
) -> bool:
    """Whether the site's fulfillment status answer, signed by ``signer``, verifies."""
    world.sites[site_id].signer = signer
    try:
        status = await world.fulfillment.get_fulfillment_status("fulfillment-1", site_id=site_id)
    except RefusalError as refusal:
        assert refusal.unverified is Unverified.PROOF_FAILED
        return False
    assert status.state == "active"
    return True


async def _callback_accepted(world: World, signer: Ed25519Signer, reservation: str) -> bool:
    """Whether the home site's ``capacity_released`` callback, signed by
    ``signer``, is authenticated and applied."""
    async with StorefrontClient(
        "http://test",
        transport=httpx.ASGITransport(app=world.app),
        signer=signer,
        caller_role="service",
        expected_publishers=_pins(_STOREFRONT),
    ) as service:
        try:
            released = await service.notify_capacity_released(reservation, site_id="home")
        except StorefrontClientError as exc:
            # Refused before any handler: a signed 403 the client reports.
            assert exc.status_code == 403, exc
            return False
    assert released["state"] == "released"
    return True


async def _reservation(world: World) -> str:
    world.sites["home"].signer = _HOME_NEXT
    reserved = await world.runtime.site_client("home").reserve(
        placement_key="neg-1:hold",
        claim={"offering_mode": "vm", "resource_id": "home-gpu", "gpu_count": 1},
        deal_ref={"escrow_uid": "escrow-1"},
    )
    return str(reserved["capacity_reservation_id"])


def _rotation(expires_at: int):
    return sign_rotation(
        current_signer=_HOME,
        replacement_signer=_HOME_NEXT,
        intent=RotationIntent(
            current=_HOME.identity,
            replacement=_HOME_NEXT.identity,
            subject="home-peer",
            authority=SERVICE_PEER_AUTHORITY,
            nonce=_NONCE,
            overlap_seconds=_OVERLAP_SECONDS,
            expires_at=expires_at,
        ),
    )


async def test_a_sites_responses_and_callbacks_follow_its_rotation(world: World):
    """Spec scenario "A site's responses follow its rotation"."""
    assert await _responses_verify(world, "home", _HOME)
    assert await _fulfillment_verifies(world, "home", _HOME)
    assert not await _responses_verify(world, "home", _HOME_NEXT)
    assert not await _fulfillment_verifies(world, "home", _HOME_NEXT)

    expires_at = int(time.time()) + 300
    await world.admin.admin_initiate_identity_rotation(
        authority=SERVICE_PEER_AUTHORITY,
        subject="home-peer",
        current_signer=_HOME,
        replacement_signer=_HOME_NEXT,
        nonce=_NONCE,
        overlap_seconds=_OVERLAP_SECONDS,
        expires_at=expires_at,
    )
    # During the overlap either principal verifies.
    assert await _responses_verify(world, "home", _HOME_NEXT)
    assert await _fulfillment_verifies(world, "home", _HOME_NEXT)
    assert await _responses_verify(world, "home", _HOME)
    assert await _fulfillment_verifies(world, "home", _HOME)

    await world.admin.admin_complete_identity_rotation(rotation=_rotation(expires_at))
    # The overlap has ended: only the replacement verifies, through the same
    # runtime and clients, nothing reconfigured or restarted.
    assert await _responses_verify(world, "home", _HOME_NEXT)
    assert await _fulfillment_verifies(world, "home", _HOME_NEXT)
    assert not await _responses_verify(world, "home", _HOME)
    assert not await _fulfillment_verifies(world, "home", _HOME)
    # Callbacks follow the same trust: the retired principal is refused and
    # the replacement's callback is applied.
    reservation = await _reservation(world)
    assert not await _callback_accepted(world, _HOME, reservation)
    assert await _callback_accepted(world, _HOME_NEXT, reservation)
    # The other site's trust is its own peer's, untouched by the rotation.
    assert await _responses_verify(world, "away", _AWAY)
    assert await _fulfillment_verifies(world, "away", _AWAY)


async def test_one_sites_principal_verifies_no_other_sites_responses(world: World):
    assert await _responses_verify(world, "home", _HOME)
    assert await _responses_verify(world, "away", _AWAY)
    assert not await _responses_verify(world, "home", _AWAY)
    assert not await _responses_verify(world, "away", _HOME)
    assert await _fulfillment_verifies(world, "home", _HOME)
    assert await _fulfillment_verifies(world, "away", _AWAY)
    assert not await _fulfillment_verifies(world, "home", _AWAY)
    assert not await _fulfillment_verifies(world, "away", _HOME)


async def test_a_lease_terminates_only_at_its_sites_and_verifies_against_its_peer(
    world: World,
):
    """Early termination goes to the site the reservation is recorded at, and
    that site's answer is trusted only under that site's own peer."""
    lease = await terminate_vm_lease(
        world.fulfillment,
        capacity_reservation_id="reservation-9",
        site_id="away",
        reason="buyer requested early termination",
    )

    assert lease.capacity_reservation_id == "reservation-9"
    assert lease.status is LeaseState.RELEASING
    assert world.surfaces["away"].terminations == [
        ("reservation-9", "buyer requested early termination")
    ]
    assert world.surfaces["home"].terminations == []

    # The home site's principal does not verify the away site's answer.
    world.sites["away"].signer = _HOME
    with pytest.raises(RefusalError) as unverified:
        await terminate_vm_lease(
            world.fulfillment, capacity_reservation_id="reservation-9", site_id="away"
        )
    assert unverified.value.unverified is Unverified.PROOF_FAILED


async def test_a_capacity_released_notification_resent_hours_later_converges(world: World):
    """compute-provisioning-contract "The storefront's acknowledgement is lost";
    marketplace-identity "A notification is retried after its reservation
    expired": the provisioning service resends a notification hours later under
    its request identity and origin, re-signed, and the storefront, the route
    re-running, dispatches it again and answers the reservation released."""
    previous = injected_time.installed()
    source = injected_time.install(injected_time.InjectedTime(int(time.time())))
    try:
        world.sites["home"].signer = _HOME
        reserved = await world.runtime.site_client("home").reserve(
            placement_key="neg-1:hold",
            claim={"offering_mode": "vm", "resource_id": "home-gpu", "gpu_count": 1},
            deal_ref={"escrow_uid": "escrow-1"},
        )
        reservation = str(reserved["capacity_reservation_id"])
        origin = source.now()
        async with StorefrontClient(
            "http://test",
            transport=httpx.ASGITransport(app=world.app),
            signer=_HOME,
            caller_role="service",
            expected_publishers=_pins(_STOREFRONT),
        ) as service:
            first = await service.notify_capacity_released(
                reservation, site_id="home", request_id="release-once", origin=origin
            )
            source.set(origin + 4 * 3600)
            resent = await service.notify_capacity_released(
                reservation, site_id="home", request_id="release-once", origin=origin
            )
    finally:
        injected_time.install(previous)

    assert first["state"] == resent["state"] == "released"


async def test_a_malformed_callback_is_refused_signed(world: World):
    """A provisioning callback naming no site is refused with an answer the
    sender can verify. A rejection-path test: the typed client builds no such
    body, so it is sent through its generic signed request, status asserted."""
    answers: list[httpx.Response] = []

    class Recording(httpx.ASGITransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            answers.append(await super().handle_async_request(request))
            return answers[-1]

    async with StorefrontClient(
        "http://test",
        transport=Recording(app=world.app),
        signer=_HOME,
        caller_role="service",
        expected_publishers=_pins(_STOREFRONT),
    ) as service:
        with pytest.raises(StorefrontClientError) as refused:
            await service.authenticated_request(
                "POST",
                "/api/v1/admin/fulfillment/events/capacity-released",
                role="service",
                operation="fulfillment_capacity_released",
                resource="reservation-1",
                body={"capacity_reservation_id": "reservation-1"},
            )

    assert refused.value.status_code == 422
    # The client judges a signed answer's status only once it verified, so a
    # signed refusal names its status without calling the answer unsigned.
    assert "Signature" in answers[-1].headers
    assert "unsigned" not in str(refused.value).lower()


async def test_a_capacity_released_notification_retried_after_a_later_hold_changes_nothing(
    world: World, tmp_path
):
    """The capacity-released callback's double-dispatch case: it names the
    reservation it reports, so its exact retry after a later hold on the same
    capacity leaves the storefront as the hold left it, answering the
    reservation released as the route answers it now."""
    world.sites["home"].signer = _HOME
    site = world.runtime.site_client("home")

    async def reserve(placement_key: str) -> str:
        reserved = await site.reserve(
            placement_key=placement_key,
            claim={"offering_mode": "vm", "resource_id": "home-gpu", "gpu_count": 1},
            deal_ref={"escrow_uid": placement_key},
        )
        return str(reserved["capacity_reservation_id"])

    reservation = await reserve("neg-1:hold")

    def snapshot() -> dict:
        with sqlite3.connect(tmp_path / "storefront.db") as conn:
            return sqlite_snapshot(conn, exclude={REPLAY_TABLE, "stage_events"})

    async with StorefrontClient(
        "http://test",
        transport=httpx.ASGITransport(app=world.app),
        signer=_HOME,
        caller_role="service",
        expected_publishers=_pins(_STOREFRONT),
    ) as service:
        async def released(request_id: str | None) -> str:
            answer = await service.notify_capacity_released(
                reservation, site_id="home", request_id=request_id
            )
            return answer["state"]

        await run_double_dispatch(
            DoubleDispatchCase(
                operation="fulfillment_capacity_released",
                request=lambda: released("release-once"),
                later_write=lambda: reserve("neg-2:hold"),
                exact_retry=lambda: released("release-once"),
                current_answer=lambda: released(None),
            ),
            snapshot=snapshot,
        )


_HOME_THIRD = Ed25519Signer(b"\x86" * 32)


def _storefront_snapshot(tmp_path) -> dict:
    with sqlite3.connect(tmp_path / "storefront.db") as conn:
        return sqlite_snapshot(conn, exclude={REPLAY_TABLE, "stage_events"})


class _Rotations:
    """The administrator's rotations and retirements of the home site's peer,
    over injected time, so a retry can follow its proofs' expiry."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.previous = injected_time.installed()
        self.source = injected_time.install(injected_time.InjectedTime(int(time.time())))
        self.expires_at = self.source.now() + 300

    async def rotate(self, current, replacement, nonce, request_id=None, *, expires_at=None):
        return await self.world.admin.admin_initiate_identity_rotation(
            authority=SERVICE_PEER_AUTHORITY, subject="home-peer",
            current_signer=current, replacement_signer=replacement, nonce=nonce,
            overlap_seconds=_OVERLAP_SECONDS, expires_at=expires_at or self.expires_at,
            request_id=request_id,
        )

    async def retire(self, request_id=None):
        return await self.world.admin.admin_complete_identity_rotation(
            rotation=_rotation(self.expires_at), request_id=request_id
        )

    def expire(self) -> None:
        self.source.set(self.source.now() + 301)

    def close(self) -> None:
        injected_time.install(self.previous)


async def test_an_identity_rotation_retried_after_its_retirement_and_expiry_changes_nothing(
    world: World, tmp_path
):
    """The rotation's double-dispatch case, with the variant whose retry follows
    the precondition its domain answers an applied rotation before
    (marketplace-identity "An applied rotation is retried after its proofs
    expired"): retried after its retirement and once its proofs expired, it is
    answered as applied and writes nothing."""
    rotations = _Rotations(world)

    async def retire_then_expire():
        await rotations.retire()
        rotations.expire()

    try:
        await run_double_dispatch(
            DoubleDispatchCase(
                operation="admin_rotate_identity",
                request=lambda: rotations.rotate(_HOME, _HOME_NEXT, _NONCE, "rotate-once"),
                later_write=retire_then_expire,
                exact_retry=lambda: rotations.rotate(_HOME, _HOME_NEXT, _NONCE, "rotate-once"),
                current_answer=lambda: rotations.rotate(_HOME, _HOME_NEXT, _NONCE),
            ),
            snapshot=lambda: _storefront_snapshot(tmp_path),
        )
    finally:
        rotations.close()


async def test_an_identity_retirement_retried_after_a_later_rotation_and_expiry_changes_nothing(
    world: World, tmp_path
):
    """The retirement's double-dispatch case, with its moved-precondition
    variant: retried after a later rotation made another principal primary and
    once its proofs expired, it is answered already retired and writes
    nothing."""
    rotations = _Rotations(world)

    async def rotate_again_then_expire():
        await rotations.rotate(
            _HOME_NEXT, _HOME_THIRD, "rotate-home-2", expires_at=rotations.source.now() + 300
        )
        rotations.expire()

    try:
        await rotations.rotate(_HOME, _HOME_NEXT, _NONCE)
        await run_double_dispatch(
            DoubleDispatchCase(
                operation="admin_retire_identity",
                request=lambda: rotations.retire("retire-once"),
                later_write=rotate_again_then_expire,
                exact_retry=lambda: rotations.retire("retire-once"),
                current_answer=lambda: rotations.retire(),
            ),
            snapshot=lambda: _storefront_snapshot(tmp_path),
        )
    finally:
        rotations.close()
