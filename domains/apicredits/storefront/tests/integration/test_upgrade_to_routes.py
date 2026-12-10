"""A storefront database written under the earlier listing source envelope, served by a storefront deriving listings from routes.

Listings: application integration. The real app and lifespan compose the
storefront from configuration, as ``test_derived_listings`` does, over a
database holding listings bound under the listing source envelope that
preceded routes, each stating the address the earlier release stored. The
credits service is the capacity runtime double registering a route for each
resource; the registry is the recording double ``test_listing_resume`` uses;
each derivation pass is the administrator's step of ``listing-derivation``.

Purchases: a purchase accepted on a listing stating the address an earlier
release stored, whose grant's answer was lost, repeated and delivered with its
route's address. Under Arkhai payments, its listing bound under the earlier
envelope, it is driven through the settle route and the typed client over the
payment-settlement harness, as ``test_delivered_address`` drives it; under
Alkahest it is library integration, the settlement coordinator over the
storefront's real store, as ``test_settlement_retries`` drives it. The
authority is doubled at the family client the fulfillment calls.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from arkhai_api.issuance import issuance_result_model
from arkhai_api_client import AuthorityError
from arkhai_api_selling.issuance import project_progress
from arkhai_api_selling.migrations import migrate_storefront_database
from arkhai_api_selling.quota_listing import BOUND_BEFORE_ROUTES, LISTING_SOURCE_SCHEMA_VERSION

import apicredits_storefront.container as container
from apicredits_storefront.container import SELLING_CONTRIBUTIONS, storefront_sqlite_client
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.migrate import CHAIN
from arkhai_apicredits.label import API_CREDITS_LABEL
from tests.integration import test_payment_settlement
from tests.integration.credit_negotiation import SERVICE
from tests.integration.test_alkahest_release_conditions import (
    ESCROW,
    SELLER_SIGNER,
    _replaced,
    _settlement,
    _started,
    derive,
    storefront,  # noqa: F401 - a fixture this module's tests take
)
from tests.integration.test_listing_resume import registry  # noqa: F401 - a fixture
from tests.integration.test_payment_settlement import LISTING, NEGOTIATION, harness  # noqa: F401
from tests.listing_bindings import upsert_earlier_listing
from tests.unit import test_settlement_fulfillment
from tests.unit.test_settlement_fulfillment import (  # noqa: F401 - settled_db is a fixture
    _build_settlement_composition,
    _settlement_request,
    settled_db,
)

IssuanceResult = issuance_result_model(API_CREDITS_LABEL)

SECOND = "Bravo Search"
EARLIER_ADDRESS = "http://sample-app.test:8085"
ROUTE_ADDRESS = "http://route.sample-app.test:8085"
GRANTED_KEY = "ak_granted"
HOLD = "alloc-held"


def _offer(service: str) -> dict:
    return {"service": service, "accepted_escrows": [dict(ESCROW)]}


async def _earlier_listing(db, listing_id: str, resource_id: str, service: str, **state) -> None:
    now = datetime.now(timezone.utc).isoformat()
    await upsert_earlier_listing(
        db,
        listing_id=listing_id,
        created_at=now,
        updated_at=now,
        listing_resource={
            "kind": "api_credits.v1",
            "service_name": service,
            "base_url": EARLIER_ADDRESS,
            "resource_id": resource_id,
            "capacity_site_id": "quota-site",
            "offering_mode": "api_credits",
        },
        accepted_escrows=[dict(ESCROW)],
        fulfillment_resource=None,
        max_duration_seconds=None,
        storefront_url="http://seller:8002",
        seller_principal=SELLER_SIGNER.identity,
        **state,
    )


def _envelope_version(path, listing_id: str) -> int:
    with sqlite3.connect(path) as conn:
        (envelope,) = conn.execute(
            "SELECT source_envelope_json FROM storefront_listing_bindings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
    return json.loads(envelope)["schema_version"]


async def test_earlier_listings_close_and_each_route_publishes_a_successor_carrying_seller_state(
    storefront, credits_authority, registry
):
    """An open, paused listing of ``svc-quota`` and a listing of ``svc-bravo``
    its seller closed. The first derivation pass closes the open one by
    reconciliation, keeping both rows and bindings, and binds a successor for
    each route stating no address: the first paused, so unpublished until its
    seller resumes it, the second closed by its seller and unpublished. A later
    pass changes neither."""
    migrate_storefront_database(CHAIN, str(storefront))
    db = storefront_sqlite_client(db_path=str(storefront))
    await _earlier_listing(db, "L-paused", "svc-quota", SERVICE, status="open", paused=True)
    await _earlier_listing(
        db, "L-withdrawn", "svc-bravo", SECOND, status="closed", closed_by="seller"
    )
    credits_authority.route("svc-bravo", SECOND)

    with _replaced(offers=[_offer(SERVICE), _offer(SECOND)]):
        async with _started(_settlement()) as (_seller, public, admin):
            report = await derive(admin)
            sent_by_pass = list(registry.sent)
            listed = [
                *(await public.list_listings(status="open")).listings,
                *(await public.list_listings(status="closed")).listings,
            ]
            earlier = {
                listing.listing_id: listing
                for listing in listed
                if listing.listing_id in ("L-paused", "L-withdrawn")
            }
            successors = {
                listing.listing_resource["resource_id"]: listing
                for listing in listed
                if listing.listing_id not in earlier
            }
            paused, withdrawn = successors["svc-quota"], successors["svc-bravo"]
            rows = {
                listing_id: await container.resolved_sqlite_client.load_listing(listing_id=listing_id)
                for listing_id in ("L-paused", "L-withdrawn", paused.listing_id, withdrawn.listing_id)
            }

            registry.sent.clear()
            resumed = await admin.resume_listing(paused.listing_id)
            await derive(admin)
            after = {
                listing.listing_id: (listing.status, listing.paused)
                for status in ("open", "closed")
                for listing in (await public.list_listings(status=status)).listings
            }

    assert [
        (item["listing_id"], item["reason"])
        for item in report["actions"]
        if item["action"] == "close"
    ] == [("L-paused", BOUND_BEFORE_ROUTES)]
    assert (rows["L-paused"]["status"], rows["L-paused"]["closed_by"]) == ("closed", "reconciliation")
    assert (rows["L-withdrawn"]["status"], rows["L-withdrawn"]["closed_by"]) == ("closed", "seller")
    assert sorted(earlier) == ["L-paused", "L-withdrawn"]
    for listing_id, listing in earlier.items():
        assert listing.listing_resource["base_url"] == EARLIER_ADDRESS
        assert _envelope_version(storefront, listing_id) == LISTING_SOURCE_SCHEMA_VERSION

    assert (paused.status, paused.paused, paused.listing_resource["service_name"]) == (
        "open", True, SERVICE,
    )
    assert (rows[withdrawn.listing_id]["status"], rows[withdrawn.listing_id]["closed_by"]) == (
        "closed", "seller",
    )
    assert withdrawn.listing_resource["service_name"] == SECOND
    for successor in (paused, withdrawn):
        assert successor.listing_resource.get("base_url") is None
        assert _envelope_version(storefront, successor.listing_id) != LISTING_SOURCE_SCHEMA_VERSION
    assert sent_by_pass == [("closed", "L-paused")]

    assert (resumed.paused, resumed.registry_status) == (False, "published")
    assert ("publish", paused.listing_id) in registry.sent
    assert ("publish", withdrawn.listing_id) not in registry.sent
    assert after == {
        "L-paused": ("closed", True),
        "L-withdrawn": ("closed", False),
        paused.listing_id: ("open", False),
        withdrawn.listing_id: ("closed", False),
    }


def _owed(status) -> list[tuple]:
    """Each earlier listing the status reports as owed its carry-over."""
    return [
        (entry["listing_id"], entry["reason"], entry["detail"], entry["closed_by"], entry["paused"])
        for derivation in (status.publication_derivation or {}).values()
        for entry in derivation["reports"]
    ]


async def test_the_status_names_an_earlier_listing_awaiting_its_successor_until_it_is_carried(
    storefront, credits_authority, registry
):
    """A paused earlier listing whose route's pool does not resolve is held and
    reported; once the pool resolves, its successor is bound and the entry clears."""
    migrate_storefront_database(CHAIN, str(storefront))
    db = storefront_sqlite_client(db_path=str(storefront))
    await _earlier_listing(db, "L-held", "svc-quota", SERVICE, status="open", paused=True)
    credits_authority.backing = "no-such-backing"

    with _replaced(offers=[_offer(SERVICE)]):
        async with _started(_settlement()) as (_seller, _public, admin):
            await derive(admin)
            held = await admin.get_system_status()
            credits_authority.backing = "backed"
            await derive(admin)
            carried = await admin.get_system_status()

    assert _owed(held) == [("L-held", "successor_unknown", "pool_unresolvable", None, True)]
    assert _owed(carried) == []


# -- a purchase whose grant's answer was lost ---------------------------------


class LostAnswerAuthority:
    """The authority as the fulfillment's client reaches it.

    It grants the first request and that answer is lost in transit. It answers
    a repeat as an authority serving routes does: refused
    ``route_not_registered`` (503) while the resource has no route, then the
    grant already issued, under the same key, with the route's address and a
    rotated secret.
    """

    def __init__(self) -> None:
        self.registered = False
        self.requests: list = []

    async def submit_issuance(self, request):
        self.requests.append(request)
        if len(self.requests) == 1:
            raise httpx.ReadTimeout("the grant's answer was lost")
        if not self.registered:
            raise AuthorityError(
                "route_not_registered", "the resource has no registered route", status_code=503
            )
        return IssuanceResult(
            schema=API_CREDITS_LABEL.addressed_issuance_result_schema, base_url=ROUTE_ADDRESS,
            fulfillment_id=request.fulfillment_id, grant_id=request.fulfillment_id,
            negotiation_id=request.negotiation_id, owner=request.owner, service=request.service,
            resource_id=request.resource_id, quantity=request.quantity, key_mode=request.key.mode,
            key_id=GRANTED_KEY, balance=request.quantity, request_digest=request.request_digest,
            committed_at_unix=1_790_000_000, capacity_reservation_id=request.capacity_reservation_id,
            already_issued=True, secret=f"{GRANTED_KEY}.rotated",
        )

    def assert_one_grant_asked_for_its_address(self, asked: int) -> None:
        assert len(self.requests) == asked
        assert {request.fulfillment_id for request in self.requests} == {
            self.requests[0].fulfillment_id
        }
        assert {request.request_digest for request in self.requests} == {
            self.requests[0].request_digest
        }
        assert [request.result_versions for request in self.requests] == [[2]] * asked
        assert {request.capacity_reservation_id for request in self.requests} == {HOLD}


class RecordingFailurePolicy:
    """The storefront's failure policy, recording each failure it is asked to act on."""

    def __init__(self) -> None:
        self.applied: list[dict] = []

    async def apply(self, _db, context):
        self.applied.append(dict(context))
        return SimpleNamespace(actions=[], context=context)


@pytest.fixture
def failure_policy(monkeypatch):
    policy = RecordingFailurePolicy()
    monkeypatch.setattr(container, "resolved_failure_policy", policy)
    return policy


@pytest.fixture
def earlier_listing(monkeypatch):
    """The payment-settlement harness writes its accepted listing as the earlier
    release bound it, under the earlier listing source envelope."""
    monkeypatch.setattr(test_payment_settlement, "upsert_bound_listing", upsert_earlier_listing)


async def _hold(db, negotiation_id: str, listing_id: str) -> None:
    """The quota hold the purchase's acceptance placed."""
    await db.save_capacity_hold(
        negotiation_id=negotiation_id, listing_id=listing_id, capacity_reservation_id=HOLD,
        payload={"capacity_reservation_id": HOLD, "resource_id": "svc-quota"},
    )


async def test_a_paid_purchase_whose_answer_was_lost_is_delivered_with_its_routes_address(
    earlier_listing, failure_policy, harness  # noqa: F811
):
    """Arkhai payments. Each settle before the route is registered answers
    pending and keeps the hold, running no failure action; the first after it
    delivers the grant already issued, with the route's address rather than the
    one the accepted listing states."""
    h = await harness()
    await _hold(h.db, NEGOTIATION, LISTING)
    authority = LostAnswerAuthority()
    composition = container.resolved_settlement_composition
    composition.domain = get_market_domain_contract()
    composition.credits_client = authority
    h.serve()

    lost = await h.buyer.settle_agreement(NEGOTIATION)
    awaiting = await h.buyer.settle_agreement(NEGOTIATION)
    held = await h.db.load_capacity_hold(negotiation_id=NEGOTIATION)
    authority.registered = True
    delivered = await h.buyer.settle_agreement(NEGOTIATION)

    for pending in (lost, awaiting):
        assert (pending.status, pending.retryable) == ("provisioning", True)
    assert held["capacity_reservation_id"] == HOLD
    assert failure_policy.applied == []
    authority.assert_one_grant_asked_for_its_address(3)
    assert delivered.status == "ready"
    credentials = delivered.extra["tenant_credentials"]
    assert (credentials["key_id"], credentials["base_url"]) == (GRANTED_KEY, ROUTE_ADDRESS)
    assert json.loads(delivered.extra["connection_details"])["base_url"] == ROUTE_ADDRESS
    assert await h.db.load_capacity_hold(negotiation_id=NEGOTIATION) is None
    binding = await h.db.load_listing_binding(listing_id=LISTING)
    assert json.loads(binding.source_envelope_json)["schema_version"] == LISTING_SOURCE_SCHEMA_VERSION


async def test_an_escrowed_purchase_whose_answer_was_lost_is_delivered_with_its_routes_address(
    settled_db, failure_policy  # noqa: F811
):
    """Alkahest escrow, library integration. The accepted listing states the
    address an earlier release stored; it is bound to its route, since the
    storefront accepts no offer on a listing bound under the earlier envelope.
    Each start before the route is registered leaves the deal provisioning with
    its hold kept and no failure action run; the first after it delivers the
    grant already issued, with the route's address, and attests it."""
    db, negotiation_id = settled_db
    accepted = test_settlement_fulfillment._OFFER["base_url"]
    await _hold(db, negotiation_id, "L-tok")
    authority = LostAnswerAuthority()
    attested: list = []

    async def verify(**_kwargs):
        return 0

    async def attest(payload, _escrow_uid):
        attested.append(json.loads(payload))
        return "0xfulfill"

    finished: asyncio.Queue[asyncio.Task] = asyncio.Queue()
    _runtime, _worker, coordinator = _build_settlement_composition(
        db, verify_escrow=verify, on_completion=finished.put_nowait, credits_client=authority
    )
    chain = SimpleNamespace(string_obligation=SimpleNamespace(do_obligation=attest))

    async def start():
        await coordinator.start(
            escrow_uid="0xdeal", negotiation_id=negotiation_id, mechanism_client=chain,
            chain_name="anvil", request=_settlement_request(negotiation_id),
        )
        return (await asyncio.wait_for(finished.get(), timeout=5)).result()

    pending = []
    for _attempt in range(2):
        outcome = await start()
        pending.append(
            (
                outcome.status,
                (await db.load_issuance_progress(reference="0xdeal"))["status"],
                (await db.load_capacity_hold(negotiation_id=negotiation_id))["capacity_reservation_id"],
            )
        )
    authority.registered = True
    delivered = await start()

    assert pending == [("deferred", "provisioning", HOLD)] * 2
    assert failure_policy.applied == []
    assert len(attested) == 1
    authority.assert_one_grant_asked_for_its_address(3)
    assert delivered.status == "fulfilled"
    progress = await db.load_issuance_progress(reference="0xdeal")
    assert progress["status"] == "ready"
    assert accepted != ROUTE_ADDRESS
    assert json.loads(progress["public_result"]["connection_details"])["base_url"] == ROUTE_ADDRESS
    projection = await project_progress(
        SELLING_CONTRIBUTIONS, db, progress, owner=test_settlement_fulfillment._BUYER_PRINCIPAL
    )
    credentials = projection["tenant_credentials"]
    assert (credentials["key_id"], credentials["base_url"]) == (GRANTED_KEY, ROUTE_ADDRESS)
    assert await db.load_capacity_hold(negotiation_id=negotiation_id) is None
