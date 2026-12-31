"""The API-credit storefront's administrator: admitted as itself, never as a party.

The administrator reads a listing's negotiations and drives a round only
through its own operations, which the storefront's client signs and the
storefront verifies; the round is recorded as the administrator's. On every
route that binds its caller to a deal as a party -- a buyer's, the seller's own
counterparty routes -- a request signed under the ``admin`` role by an active
administrator principal, over the operation and resource that party signs, is
refused. The negotiation runs through the real
API-credit runtime over a temporary SQLite database; only the capacity snapshot
and key lookups are faked, at the seams the runtime resolves them through.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from apicredits_storefront_client import CreditsStorefrontClient, RefusalError
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.negotiation_runtime import (
    build_api_credit_negotiation_runtime,
)
from core_storefront.services.negotiation_service import NegotiationService
from core_storefront.stage_log import set_stage_event_db_path, stage_event
from market_authenticated_requests import Access
from market_identity import EMPTY_BODY, Ed25519Signer
from market_signed_http.fixtures.answer_check import rejection_test

import apicredits_storefront.container as container
from apicredits_storefront.routes import SPECIFICATION
from tests.admission import BASE_URL, application, client_of, send_refused, served, trust_administrators
from tests._settings_overrides import settings_overrides
from tests.integration.credit_negotiation import (
    BUYER_PRINCIPAL,
    BUYER_SIGNER,
    LISTING_ID,
    SELLER_PRINCIPAL,
    SELLER_SIGNER,
    proposal,
    terms,
)

# A deterministic development key for this test only; never used on any network.
ADMIN_SIGNER = Ed25519Signer(bytes.fromhex("44" * 32))
ADMIN = ADMIN_SIGNER.identity
_DOMAIN = get_market_domain_contract()


@pytest.fixture
async def storefront(db, fake_capacity, key_records, monkeypatch):
    """Every operation the storefront serves, over the real negotiation runtime,
    with ``ADMIN`` its one configured administrator."""
    runtime = build_api_credit_negotiation_runtime(_DOMAIN)
    monkeypatch.setattr(container, "resolved_sqlite_client", db)
    monkeypatch.setattr(container, "resolved_negotiation_runtime", runtime)
    monkeypatch.setattr(
        container,
        "resolved_negotiation_service",
        NegotiationService(
            sqlite_client=db,
            continue_negotiation=runtime.continue_negotiation,
            stage_event=stage_event,
        ),
    )
    monkeypatch.setattr(container, "resolved_marketplace_signer", SELLER_SIGNER)
    trust_administrators(monkeypatch, ADMIN)
    set_stage_event_db_path(db.db_path)
    app = application()
    try:
        with settings_overrides(
            **{
                "negotiation.policies": ["bisection"],
                "identity.scheme": SELLER_PRINCIPAL.scheme.value,
                "identity.identifier": SELLER_PRINCIPAL.identifier,
            }
        ):
            yield app, db, runtime
    finally:
        set_stage_event_db_path(None)


def _client(app, signer: Ed25519Signer, role: str) -> CreditsStorefrontClient:
    return client_of(app, signer, role, publisher=SELLER_PRINCIPAL)


async def _open_countered(runtime, db, *, buyer=BUYER_PRINCIPAL) -> str:
    """Open a negotiation the bisection policy counters, as a buyer would."""
    opened = await runtime.start(
        repository=db,
        listing_id=LISTING_ID,
        buyer_principal=buyer,
        seller_principal=SELLER_PRINCIPAL,
        proposal=proposal(250),
        terms=terms(3),
        seller_agent_url="http://seller:8002",
        buyer_agent_url="http://buyer:9000",
        actor_principal=buyer,
    )
    assert opened["action"] == "counter"
    return opened["negotiation_id"]


# -- the administrator's negotiation reads and controls ------------------------


async def test_the_administrator_reads_a_listings_negotiations_through_the_client(
    storefront,
):
    app, db, runtime = storefront
    negotiation_id = await _open_countered(runtime, db)

    async with _client(app, ADMIN_SIGNER, "admin") as admin:
        listed = await admin.list_negotiations(LISTING_ID)
        filtered = await admin.list_negotiations(
            LISTING_ID,
            buyer_scheme=ADMIN.scheme.value,
            buyer_identifier=ADMIN.identifier,
            terminal_state="success",
        )
        detail = await admin.get_negotiation(LISTING_ID, negotiation_id)

    assert [thread.negotiation_id for thread in listed.negotiations] == [negotiation_id]
    assert filtered.negotiations == []
    assert detail.negotiation_id == negotiation_id
    assert detail.buyer_principal == BUYER_PRINCIPAL.model_dump(mode="json")
    assert [message.sender_role for message in detail.messages] == ["buyer", "seller"]


async def test_negotiation_reads_are_refused_unsigned_and_signed_by_a_buyer(storefront):
    app, db, runtime = storefront
    negotiation_id = await _open_countered(runtime, db)
    detail_path = f"/api/v1/listings/{LISTING_ID}/negotiations/{negotiation_id}"

    # Rejection path: the typed client signs every read as its operation declares it. A
    # request carrying no signature states no profile the storefront accepts; a buyer's
    # is admitted under no administrator route's roles.
    async with httpx.AsyncClient(transport=served(app), base_url=BASE_URL) as unsigned:
        for path in (f"/api/v1/listings/{LISTING_ID}/negotiations", detail_path):
            await unsigned.get(path, extensions=rejection_test(400, "unsupported_protocol"))

    async with _client(app, BUYER_SIGNER, "buyer") as buyer:
        with pytest.raises(RefusalError) as listed:
            await buyer.list_negotiations(LISTING_ID)
        with pytest.raises(RefusalError) as read:
            await buyer.get_negotiation(LISTING_ID, negotiation_id)

    assert (listed.value.status, read.value.status) == (403, 403)


async def test_an_administrators_advance_is_recorded_as_the_administrators(storefront):
    app, db, runtime = storefront
    negotiation_id = await _open_countered(runtime, db)

    async with _client(app, ADMIN_SIGNER, "admin") as admin:
        advanced = await admin.advance_negotiation(
            LISTING_ID, negotiation_id, {"action": "exit", "reason": "operator_decision"}
        )
        detail = await admin.get_negotiation(LISTING_ID, negotiation_id)

    assert advanced.action == "exit"
    assert detail.terminal_state == "failure"
    last = detail.messages[-1]
    assert (last.sender_role, last.sender_principal.to_dict()) == ("admin", ADMIN.model_dump(mode="json"))
    assert BUYER_PRINCIPAL.identifier not in {
        message.sender_principal.identifier
        for message in detail.messages
        if message.sender_role == "admin"
    }


async def test_a_negotiation_list_whose_buyer_filter_was_altered_after_signing_is_refused(
    storefront,
):
    """Rejection path: the typed client sends exactly the query it signed."""
    app, db, runtime = storefront
    await _open_countered(runtime, db)
    signed = f"?buyer_scheme={BUYER_PRINCIPAL.scheme.value}&buyer_identifier={BUYER_PRINCIPAL.identifier}"

    await send_refused(
        served(app),
        "GET",
        f"/api/v1/listings/{LISTING_ID}/negotiations",
        signer=ADMIN_SIGNER,
        role="admin",
        operation="admin_list_negotiations",
        resource=LISTING_ID,
        audience=SELLER_PRINCIPAL,
        query=signed,
        sent_query=signed.replace(BUYER_PRINCIPAL.identifier, ADMIN.identifier),
        status=401,
    )


async def test_a_half_or_malformed_buyer_filter_is_refused(storefront):
    app, _db, _runtime = storefront

    async with _client(app, ADMIN_SIGNER, "admin") as admin:
        with pytest.raises(RefusalError) as half_filter:
            await admin.list_negotiations(LISTING_ID, buyer_scheme="ed25519")
        with pytest.raises(RefusalError) as malformed:
            await admin.list_negotiations(LISTING_ID, buyer_scheme="nope", buyer_identifier="x")

    assert (half_filter.value.status, malformed.value.status) == (422, 422)


# -- the party routes ----------------------------------------------------------


@dataclass(frozen=True)
class PartyRoute:
    """One route binding its caller to a deal as a party, with the operation
    and resource that party's client signs for it."""

    method: str
    path: str
    role: str
    operation: str
    resource: str | None
    body: Any = field(default=EMPTY_BODY)

    @property
    def id(self) -> str:
        return f"{self.method} {self.path}"


# Replaced by the thread the test opens, which the deal-bound routes name.
_THREAD = "{thread}"

_ADMIN_AS_BUYER = ADMIN.model_dump(mode="json")

PARTY_ROUTES = (
    PartyRoute(
        "POST", "/api/v1/listings/publish-from-quota", "seller", "create_listing",
        None, {"resource_id": "svc-quota"},
    ),
    PartyRoute(
        "POST", "/api/v1/listings/{listing_id}/close", "seller", "close_listing",
        LISTING_ID,
    ),
    PartyRoute(
        "POST", "/api/v1/negotiate/new", "buyer", "negotiate_new", LISTING_ID,
        {
            "listing_id": LISTING_ID,
            "buyer_principal": _ADMIN_AS_BUYER,
            "provision_terms": terms(3).model_dump(mode="json"),
            "proposal": proposal(250).model_dump(mode="json", exclude_none=True),
        },
    ),
    PartyRoute(
        "POST", "/api/v1/negotiate/{neg_id}", "buyer", "negotiate_continue", _THREAD,
        {"action": "exit", "buyer_principal": _ADMIN_AS_BUYER},
    ),
    PartyRoute(
        "POST", "/api/v1/settle/{escrow_uid}", "buyer", "settle_escrow", _THREAD,
        {"negotiation_id": _THREAD, "buyer_principal": _ADMIN_AS_BUYER},
    ),
    PartyRoute(
        "GET", "/api/v1/settle/{escrow_uid}/status", "buyer", "settle_status", _THREAD,
    ),
    PartyRoute(
        "POST", "/api/v1/settlements/{negotiation_id}/refund", "seller",
        "refund_settlement", _THREAD,
    ),
)

#: The administrator's own routes.
ADMINISTRATOR_ROUTES = frozenset(
    {
        ("GET", "/api/v1/system/status"),
        ("GET", "/api/v1/system/events"),
        ("POST", "/api/v1/listings/{listing_id}/pause"),
        ("POST", "/api/v1/listings/{listing_id}/resume"),
        ("GET", "/api/v1/listings/{listing_id}/negotiations"),
        ("GET", "/api/v1/listings/{listing_id}/negotiations/{neg_id}"),
        ("POST", "/api/v1/listings/{listing_id}/negotiations/{neg_id}/advance"),
        ("POST", "/api/v1/listings/{listing_id}/negotiations/{neg_id}/force-accept"),
        ("GET", "/api/v1/admin/settle/{escrow_uid}/wait"),
        ("POST", "/api/v1/admin/lifecycle/pause"),
        ("POST", "/api/v1/admin/lifecycle/resume"),
        ("POST", "/api/v1/admin/lifecycle/{loop}/run-cycle"),
        ("POST", "/api/v1/admin/lifecycle/{loop}/dry-run"),
        ("POST", "/api/v1/admin/pause"),
        ("POST", "/api/v1/admin/resume"),
        # Served only while the process's time source is injected.
        ("POST", "/api/v1/admin/time"),
    }
)


def test_every_signed_operation_is_a_partys_or_the_administrators():
    """Each signed operation is classified once, so a new one is placed here, and a
    party's is swept below, before it ships."""
    signed = {
        (operation.method, operation.path): operation
        for operation in SPECIFICATION.operations
        if operation.access is Access.SIGNED
    }
    party = {(route.method, route.path): route for route in PARTY_ROUTES}

    assert signed.keys() == party.keys() | ADMINISTRATOR_ROUTES
    assert not party.keys() & ADMINISTRATOR_ROUTES
    assert {route: (signed[route].signed_operation, signed[route].roles) for route in party} == {
        route: (stated.operation, {stated.role}) for route, stated in party.items()
    }


def _concrete(value: Any, thread: str) -> Any:
    if isinstance(value, str):
        return value.replace(_THREAD, thread)
    if isinstance(value, dict):
        return {key: _concrete(item, thread) for key, item in value.items()}
    return value


@pytest.mark.parametrize("route", PARTY_ROUTES, ids=lambda route: route.id)
async def test_a_party_route_refuses_the_administrator(storefront, route):
    """Signed under ``admin`` by the active administrator, over the operation
    and resource the party's own client signs and a body the route reads up to
    its authentication, naming the administrator as the buyer where the body
    names one: refused, and no negotiation is opened.

    A rejection path: the request is refused by its role before its body is held to
    the operation's schema, so some of these bodies no typed client sends."""
    app, db, runtime = storefront
    thread = await _open_countered(runtime, db, buyer=ADMIN)
    path = (
        route.path.replace("{listing_id}", LISTING_ID)
        .replace("{neg_id}", thread)
        .replace("{escrow_uid}", thread)
        .replace("{negotiation_id}", thread)
    )
    before = await db.list_negotiations_for_listing(
        listing_id=LISTING_ID, terminal_state=None, buyer_principal=None,
        limit=200, offset=0,
    )

    await send_refused(
        served(app),
        route.method,
        path,
        signer=ADMIN_SIGNER,
        role="admin",
        operation=route.operation,
        resource=_concrete(route.resource, thread),
        body=_concrete(route.body, thread),
        audience=SELLER_PRINCIPAL,
        status=403,
    )

    after = await db.list_negotiations_for_listing(
        listing_id=LISTING_ID, terminal_state=None, buyer_principal=None,
        limit=200, offset=0,
    )
    assert after == before
