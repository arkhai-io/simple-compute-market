"""The VM storefront's administrator: admitted as itself, never as a party.

On every route that binds its caller to a deal as a party -- a buyer's, the
seller's own counterparty routes, a site's callbacks -- a request signed under
the ``admin`` role by an active administrator principal, over the operation and
resource that party's client signs and a body the route reads up to its
authentication, is refused. The administrator's advance is
recorded as the administrator's round, not the buyer's. The lifecycle operations,
which the deal-servicing kit handles, are held by that kit's own tests.

Every principal here is a deterministic development fixture; never use one on
a public network.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Any

import pytest
from compute_provisioning_contracts import LeaseEndedEvent, sign_lease_end
from core_storefront.service_peers import ServicePeerTrust
from market_authenticated_requests import Access
from market_core.schemas import ProvisionTerms
from market_identity import EMPTY_BODY, Ed25519Signer, TrustedIdentitySet
from vm_storefront_client import RefusalError

import market_storefront.container as _container
import market_storefront.admission as _admission
from market_storefront.routes import SPECIFICATION
from tests.admission import application, client_of, identity_of, send_signed, served
from tests.integration.test_negotiations_api import (  # noqa: F401 - fixtures
    _seed_order,
    _seed_thread,
    api,
    client,
    db,
)
from tests.integration.test_negotiations_api import _ADMIN_SIGNER as _NEGOTIATIONS_ADMIN
from tests.integration.test_payment_settlement import LISTING, NEGOTIATION, SELLER
from tests.integration.test_settle_controller import ADMIN_SIGNER, ADMINISTRATORS
from tests.integration.test_vm_delivery_path import payment_rig  # noqa: F401 - fixture
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.introduction_deals import (
    CONTACT_PUBLISHABLE,
    accept_introduction,
    offer_introduction,
    publish,
    reveal,
)
from tests.publication_app import SITE as SITE_A
from tests.publication_app import SITE_CONTACTS, pool, publication_app

ADMIN = ADMIN_SIGNER.identity
_ADMIN_AS_PARTY = ADMIN.model_dump(mode="json")
SITE = Ed25519Signer(b"\x52" * 32)
_SITE_ID = "site-test"
_RESERVATION = "fixture-admin-reach-reservation"


# -- the administrator's advance -----------------------------------------------


async def test_an_administrators_advance_is_recorded_as_the_administrators(client):
    admin, db = client
    await _seed_order(db, "ord-admin-advance")
    await _seed_thread(db, "neg-admin-advance", "ord-admin-advance")

    advanced = await admin.advance_negotiation(
        "ord-admin-advance",
        "neg-admin-advance",
        {
            "action": "exit",
            "reason": "operator_decision",
        },
    )
    detail = await admin.get_negotiation("ord-admin-advance", "neg-admin-advance")

    assert advanced.action == "exit"
    last = detail.messages[-1]
    assert (last.sender_role, identity_of(last.sender_principal)) == (
        "admin",
        _NEGOTIATIONS_ADMIN.identity,
    )
    assert identity_of(detail.buyer_principal) != _NEGOTIATIONS_ADMIN.identity


# -- the party routes ----------------------------------------------------------


@dataclass(frozen=True)
class PartyRoute:
    """One route binding its caller to a deal as a party, with the operation
    and resource that party's client signs for it."""

    method: str
    path: str
    role: str
    operation: str
    resource: str
    body: Any = field(default=EMPTY_BODY)

    @property
    def id(self) -> str:
        return f"{self.method} {self.path}"


def _lease_ended_report() -> dict:
    """A site's signed report that the reservation's lease ended."""
    event = LeaseEndedEvent(
        event_id="fixture-admin-reach-end", capacity_reservation_id=_RESERVATION,
        site_id=_SITE_ID, effective_at=1_800_000_000, cause="force_release",
        source_state="leased", reason="development failure", caller=SITE.identity,
    )
    return sign_lease_end(event, SITE).model_dump(mode="json")


PARTY_ROUTES = (
    PartyRoute("POST", "/api/v1/listings/create", "seller", "create_listing", None, {}),
    PartyRoute(
        "POST", "/api/v1/listings/{listing_id}/close", "seller", "close_listing", LISTING
    ),
    PartyRoute(
        "POST", "/api/v1/listings/{listing_id}/refund", "seller", "refund_listing",
        LISTING, {"buyer_principal": _ADMIN_AS_PARTY},
    ),
    PartyRoute(
        "POST", "/api/v1/listings/{listing_id}/claim", "seller", "claim_listing",
        LISTING, {"claimant_principal": _ADMIN_AS_PARTY},
    ),
    PartyRoute(
        "POST", "/api/v1/listings/{listing_id}/arbitrate", "seller", "arbitrate_listing",
        LISTING, {},
    ),
    PartyRoute(
        "POST", "/api/v1/listings/{listing_id}/reclaim", "buyer", "reclaim_listing",
        LISTING, {"payer_principal": _ADMIN_AS_PARTY},
    ),
    PartyRoute(
        "POST", "/api/v1/negotiate/new", "buyer", "negotiate_new", LISTING,
        {
            "listing_id": LISTING,
            "buyer_principal": _ADMIN_AS_PARTY,
            "provision_terms": ProvisionTerms(
                kind="vm.v1", version=1, payload={}
            ).model_dump(mode="json"),
        },
    ),
    PartyRoute(
        "POST", "/api/v1/negotiate/{neg_id}", "buyer", "negotiate_continue",
        NEGOTIATION, {"action": "exit", "buyer_principal": _ADMIN_AS_PARTY},
    ),
    PartyRoute(
        "POST", "/api/v1/settle/{escrow_uid}", "buyer", "settle_escrow", NEGOTIATION,
        {"negotiation_id": NEGOTIATION, "buyer_principal": _ADMIN_AS_PARTY},
    ),
    PartyRoute(
        "GET", "/api/v1/settle/{escrow_uid}/status", "buyer", "settle_status",
        NEGOTIATION,
    ),
    PartyRoute(
        "POST", "/api/v1/settlements/{negotiation_id}/refund", "seller",
        "refund_settlement", NEGOTIATION,
    ),
    PartyRoute(
        "POST", "/api/v1/deals/{escrow_uid}/heartbeat", "buyer", "deal_heartbeat",
        NEGOTIATION,
        {"buyer_principal": _ADMIN_AS_PARTY, "seller_principal": SELLER.identity.model_dump(mode="json")},
    ),
    PartyRoute(
        "POST", "/api/v1/admin/fulfillment/events/capacity-released", "service",
        "fulfillment_capacity_released", _RESERVATION,
        {"capacity_reservation_id": _RESERVATION, "site_id": _SITE_ID},
    ),
    PartyRoute(
        "POST", "/api/v1/capacity/reservations/{capacity_reservation_id}/lease-ended",
        "service", "lease_ended", _RESERVATION, _lease_ended_report(),
    ),
)

#: Party routes swept against an accepted introduction below, since only a
#: deal settled by contact exchange reaches their authentication.
INTRODUCTION_ROUTES = frozenset(
    {
        ("POST", "/api/v1/introductions"),
        ("GET", "/api/v1/introductions/{obligation_ref}"),
        ("POST", "/api/v1/introductions/{obligation_ref}/end"),
    }
)

#: The buyer's lifecycle routes, handled by the deal-servicing kit and held
#: there: `kit/deal-servicing/tests/integration/test_routes.py`.
KIT_PARTY_ROUTES = frozenset(
    {
        ("POST", "/api/v1/negotiations/{negotiation_id}/lifecycle"),
        ("GET", "/api/v1/negotiations/{negotiation_id}/lifecycle"),
        ("GET", "/api/v1/negotiations/{negotiation_id}/lifecycle/delivery"),
    }
)


def test_every_operation_closed_to_the_administrator_is_swept():
    """An operation that does not admit the administrator is swept here or by the kit
    that handles it, so a new one is placed before it ships."""
    closed = {
        (operation.method, operation.path)
        for operation in SPECIFICATION.operations
        if operation.access is Access.SIGNED and "admin" not in operation.roles
    }

    swept = {(route.method, route.path) for route in PARTY_ROUTES}
    assert swept | INTRODUCTION_ROUTES | KIT_PARTY_ROUTES == closed


@pytest.fixture
async def storefront(payment_rig, monkeypatch):  # noqa: F811 - the imported fixture
    """The storefront's operations behind its admission core, over a settled
    payments deal; ``ADMIN`` is its one active administrator, and the site's service peer is trusted."""
    rig = await payment_rig()
    await rig.settle()
    await rig.delivered()
    monkeypatch.setattr(
        _admission,
        "administrator_configs",
        lambda: {"integration-admin": ADMINISTRATORS},
    )
    _admission.initialize_administrator_identities(rig.db.db_path)
    trust = ServicePeerTrust(rig.db.db_path, {
        "fixture-provisioner": ("service", _SITE_ID, TrustedIdentitySet(identities=(SITE.identity,))),
    })
    trust.seed()
    monkeypatch.setattr(_container, "resolved_service_peer_trust", trust)
    app = application()
    yield app, rig


@pytest.mark.parametrize("route", PARTY_ROUTES, ids=lambda route: route.id)
async def test_a_party_route_refuses_the_administrator(storefront, route):
    """Signed under ``admin`` by the active administrator, naming the
    administrator as the party where the body names one: refused, no
    negotiation opened and the deal's thread unchanged.

    Several of these bodies are ones no typed client builds, so each is signed by hand."""
    app, rig = storefront
    path = (
        route.path.replace("{listing_id}", LISTING)
        .replace("{neg_id}", NEGOTIATION)
        .replace("{escrow_uid}", NEGOTIATION)
        .replace("{negotiation_id}", NEGOTIATION)
        .replace("{capacity_reservation_id}", _RESERVATION)
    )
    before = await rig.db.load_negotiation_thread_row(negotiation_id=NEGOTIATION)
    threads = _thread_count(rig.db.db_path)

    refused = await send_signed(
        served(app), route.method, path, signer=ADMIN_SIGNER, role="admin",
        operation=route.operation, resource=route.resource, audience=SELLER.identity,
        body=route.body, refused=(403, None),
    )

    assert refused.status_code == 403, refused.text
    assert await rig.db.load_negotiation_thread_row(negotiation_id=NEGOTIATION) == before
    assert _thread_count(rig.db.db_path) == threads


def _thread_count(db_path: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM negotiation_threads").fetchone()[0]


async def test_the_introduction_routes_refuse_the_administrator(tmp_path, monkeypatch):
    """An accepted introduction's start, and its read and end once the buyer
    has started it, each signed under ``admin`` by the storefront's active
    administrator over the party's own operation and resource: refused, and the
    administrator's start reveals nothing."""
    monkeypatch.setattr(
        _admission,
        "administrator_configs",
        lambda: {"integration-admin": ADMINISTRATORS},
    )
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE_A: SITE_CONTACTS[SITE_A]},
    ) as world:
        _admission.initialize_administrator_identities(world.db.db_path)
        world.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(world, SITE_A, "broker-a")
        listing = (await publish(world))["broker-a"]
        negotiation_id, obligation_ref = await accept_introduction(world, listing)
        publisher = TEST_MARKETPLACE_SIGNER.identity
        async with client_of(world.app, ADMIN_SIGNER, "admin", publisher=publisher) as admin:
            with pytest.raises(RefusalError) as started:
                await reveal(
                    admin, negotiation_id, obligation_ref, contact={"email": "administrator@example.com"}
                )
            # A reveal is read only once its buyer has started it.
            revealed = await reveal(world.buyer, negotiation_id, obligation_ref)
            with pytest.raises(RefusalError) as read:
                await admin.read_introduction(obligation_ref)
            with pytest.raises(RefusalError) as ended:
                await admin.end_introduction(obligation_ref, {"negotiation_id": negotiation_id})

    assert (started.value.status, read.value.status, ended.value.status) == (403, 403, 403)
    # The buyer's start was the first: the administrator's revealed nothing.
    assert revealed.counterparty_contact == SITE_CONTACTS[SITE_A]
