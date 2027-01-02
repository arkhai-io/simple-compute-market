"""What the bare-metal storefront permits of a listing now, and what a negotiation
open across a change of it is held to.

Application integration: a buyer negotiates through the typed storefront client
against the real app over its database, with the acceptance guard composed as
the composition root composes it in ``operator`` mode, and an administrator
resumes through the typed client. The listing is published by stepped
publication cycles. A case runs in ``operator`` mode, where each publication is
approved, unless it names the mode. Negotiations are opened before the change
they meet. A change no cycle has applied is made to the held site projections,
the settlement composition or the stored listing without stepping publication.
The site and the registry are the in-process doubles the cycle tests use.

An accepted option is chosen only at an opening, so a thread carried across a
change is an escrow negotiation over an accepted escrow entry.

Every principal, wallet and seller contact here is a development value that
must never be used on a public network.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import sqlite3
import time
from collections.abc import Callable
from functools import partial
from typing import Any

import httpx
import pytest
from custody_keysets import custody_store
from core_storefront.identity_config import administrator_trust
from market_arkhai_payments import PaymentSettlementData
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_capacity_publication import (
    ListingLocks,
    PublicationApprovalMode,
    SQLitePublicationApprovalStore,
)
from market_capacity_publication.approval_client import PublicationApprovalClient
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_core.schemas import derive_settlement_option_id
from market_identity import TrustedIdentitySet
from storefront_client import StorefrontClient, StorefrontClientError

from arkhai_bare_metal_storefront.pool_overrides import (
    compile_publication_clauses,
)
from arkhai_bare_metal_storefront.settlement_composition import (
    BareMetalStorefrontSettlementComposition,
)
from integration.test_publication_approval_journeys import (
    _operator_changes,
    _payments_world,
)
from integration.test_rate_delivery import PAYER, approve
from recurring_world import MECHANISM, PAYMENTS_SERVICE, recurring_world
from settlement_compositions import ALKAHEST_SECTION
from test_http_system import (
    ADMIN_SIGNER,
    SELLER_SIGNER,
    _admin_client,
    _app,
    _derivation_runtime,
)
from test_publication_approval import CONTACT_HERE, _both_clauses
from test_publication_cycle import (
    ALKAHEST_ADDRESS_BOOK,
    CONFIGURED_CLAUSES_RAW,
    CONTACT_CLAUSE,
    CONTACT_ELSEWHERE,
    DEAL_CHAIN_ID,
    SELLER_WALLET,
    RecordingRegistries,
    Site,
    _alkahest_and_contact,
    member,
    pool,
    unprobed_chain,
)
from test_http_settlement import BUYER_SIGNER

pytestmark = pytest.mark.asyncio

SITE = "site-a"
_BOUND = 5
_CLOSED = "listing_not_open (status='closed')"
_WITHDRAWN = "pinned_option_withdrawn"
_DURATION = 3600
_TERMS = {
    "kind": "bare_metal.v2",
    "version": 1,
    "payload": {
        "duration_seconds": _DURATION,
        "access_method": "ssh",
        "ssh_public_key": "ssh-ed25519 buyer-key",
    },
}
_PATHS = ("counter", "accept", "force")
_OPERATOR_MODE = PublicationApprovalMode.OPERATOR
_MODES = pytest.mark.parametrize(
    "mode",
    [PublicationApprovalMode.AUTOMATIC, _OPERATOR_MODE],
    ids=["automatic", "operator"],
)


def _composition(
    *, alkahest: bool = True, contact: Any = CONTACT_HERE, chain_probe: Any = None
) -> BareMetalStorefrontSettlementComposition:
    """Alkahest beside contact exchange; ``alkahest=False`` disables it, which
    rules its option and accepted escrow out."""
    if alkahest:
        return _alkahest_and_contact(
            SELLER_SIGNER, contact=contact, chain_probe=chain_probe
        )
    return BareMetalStorefrontSettlementComposition.from_raw_config(
        {
            "schema_version": 1,
            "priority": ["contact-exchange.v1"],
            "alkahest": {
                **ALKAHEST_SECTION,
                "enabled": False,
                "address_books": {"anvil": ALKAHEST_ADDRESS_BOOK},
            },
            "contact": contact,
        },
        resources={
            "marketplace_signer": SELLER_SIGNER,
            "claimant_principal": SELLER_SIGNER.identity,
            "wallet": SELLER_WALLET,
            "clients": {"anvil": object()},
            "chains": {
                "anvil": {"rpc_url": "http://anvil.test", "chain_id": DEAL_CHAIN_ID}
            },
        },
    )


def _pool(*, settlements: Any = None, **changes: Any) -> dict[str, Any]:
    tags = (
        {} if settlements is None else {"pricing": {"settlements": settlements}}
    )
    return pool(
        "pool-1", member("r1", "pool-1", **changes), policy_tags=tags
    )


class _World:
    def __init__(self, runtime, app, site, admin, seller, buyer) -> None:
        self.runtime = runtime
        self.app = app
        self.site = site
        self.admin = admin
        self.seller = seller
        self.buyer = buyer
        self.db = runtime.db
        self.registries: RecordingRegistries = (
            runtime.registry_configuration.recording
        )
        self.listing_id = ""
        #: What an hourly rate of one asks for the hour an opening requests.
        self.unit = 0

    def compose(self, composition: Any) -> None:
        """Replace the settlement composition, as a changed configuration does,
        with no cycle run."""
        object.__setattr__(self.runtime, "settlement_composition", composition)

    async def poll(self, *pools: dict[str, Any]) -> None:
        self.site.serve(*pools)
        await self.admin.admin_run_lifecycle_cycle("site-projections")

    async def cycle(self) -> dict[str, Any]:
        await self.admin.admin_run_lifecycle_cycle("site-projections")
        return await self.admin.admin_run_lifecycle_cycle("publication")

    async def approve_awaiting(self) -> None:
        approvals = PublicationApprovalClient(self.admin)
        for entry in _awaiting(await self.cycle()):
            await approvals.approve_publication(
                entry["derivation_key"],
                entry.get("pending_digest") or entry["terms_digest"],
                epoch=entry["epoch"],
            )
        await self.cycle()

    async def listing(self) -> dict[str, Any]:
        return await self.db.load_listing(listing_id=self.listing_id)

    def query(self, statement: str) -> list[tuple]:
        with sqlite3.connect(self.db.db_path) as conn:
            return conn.execute(statement).fetchall()


def _awaiting(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in report["actions"] if item["action"] == "awaiting_approval"]


@contextlib.asynccontextmanager
async def _storefront(
    tmp_path,
    monkeypatch,
    *,
    hinted: bool = False,
    contacts: bool = False,
    mode: PublicationApprovalMode = _OPERATOR_MODE,
    publish: bool = True,
    **changes: Any,
):
    """A started storefront with one published listing under Alkahest, with an
    introduction beside it under ``contacts``. ``hinted`` states its clauses by
    its pool's hint alone, so removing the hint removes every choice."""
    clauses = [CONFIGURED_CLAUSES_RAW[0], *([CONTACT_CLAUSE] if contacts else [])]
    site = Site(_pool(settlements=clauses if hinted else None))
    fields: dict[str, Any] = {
        "publication_approval_mode": mode,
        "admin_principals": administrator_trust(
            {"operator": (ADMIN_SIGNER.identity,)}
        ),
        "negotiation_policies": ["escrow_shape_guard", "bisection"],
        "chain_config_paths": {"anvil": ALKAHEST_ADDRESS_BOOK},
    }
    if hinted:
        fields["publication_clauses"] = ()
    runtime = _derivation_runtime(
        tmp_path, monkeypatch, {SITE: site}, **{**fields, **changes}
    )
    if contacts:
        # Custody opens over the database the runtime's construction migrated.
        runtime = dataclasses.replace(
            runtime,
            publication_clauses=_both_clauses(),
            settlement_composition=_composition(),
            introduction_custody=custody_store(runtime.db.db_path),
        )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _admin_client(app) as admin, _client(
            app, SELLER_SIGNER, "seller"
        ) as seller, _client(app, BUYER_SIGNER, "buyer") as buyer:
            world = _World(runtime, app, site, admin, seller, buyer)
            if publish:
                if mode is _OPERATOR_MODE:
                    await world.approve_awaiting()
                else:
                    await world.cycle()
                (listing,) = (await admin.list_listings(status="open")).listings
                world.listing_id = listing.listing_id
                (escrow,) = (await world.listing())["accepted_escrows"]
                world.unit = _listed(escrow)
            yield world


def _client(app, signer, role: str) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=signer,
        caller_role=role,
        expected_publishers=TrustedIdentitySet(
            identities=tuple(
                dict.fromkeys((SELLER_SIGNER.identity, signer.identity))
            )
        ),
        transport=httpx.ASGITransport(app=app),
    )


async def _entry(world: _World) -> dict[str, Any]:
    (escrow,) = (await world.listing())["accepted_escrows"]
    return escrow


def _listed(escrow: dict[str, Any]) -> int:
    """What the listed hourly rate asks for the hour every opening requests."""
    (rate,) = escrow["rates"]
    return int(rate["value"])


async def _open(
    world: _World, *, listed: bool = False, seen: dict[str, Any] | None = None
) -> dict[str, Any]:
    """A buyer's escrow opening on the listing as stored now: below the listed
    rate, which the seller counters, or at it, which the seller accepts."""
    listing = seen or await world.listing()
    (escrow,) = listing["accepted_escrows"]
    amount = _listed(escrow) if listed else _listed(escrow) * 95 // 100
    return await world.buyer.negotiate_new(
        listing_id=world.listing_id,
        initial_amount=amount,
        provision_terms=_TERMS,
        token=escrow["literal_fields"]["token"],
        chain_name=escrow["chain_name"],
        escrow_address=escrow["escrow_address"],
        proposal_fields={"token": escrow["literal_fields"]["token"]},
        demands=listing["demands"],
    )


async def _countered(world: _World) -> dict[str, Any]:
    listed = _listed(await _entry(world))
    reply = await _open(world)
    assert reply["action"] == "counter", reply
    return {**reply, "listed": str(listed)}


async def _take(world: _World, countered: dict[str, Any], path: str) -> Any:
    """The acceptance of ``countered`` over one path: the seller accepting the
    buyer's counter at the listed rate, the buyer accepting the seller's, or an
    administrator's force-accept."""
    negotiation_id = countered["negotiation_id"]
    if path == "accept":
        return await world.buyer.negotiate_continue(negotiation_id, action="accept")
    amount = int(countered["proposal"]["fields"]["amount"])
    if path == "force":
        return await world.admin.force_accept_negotiation(
            world.listing_id, negotiation_id, amount=amount
        )
    fields = countered["proposal"]["fields"]
    proposal = {
        **countered["proposal"],
        "fields": {**fields, "amount": countered["listed"]},
    }
    return await world.buyer.negotiate_continue(
        negotiation_id, action="counter", proposal=proposal
    )


def _agreed(world: _World, negotiation_id: str) -> tuple:
    ((agreed_at, price, state),) = world.query(
        "SELECT agreed_at, negotiated_scalar, terminal_state FROM negotiation_threads "
        f"WHERE negotiation_id = '{negotiation_id}'"
    )
    return agreed_at, price, state


def _agreements(world: _World) -> list[tuple]:
    return world.query(
        "SELECT agreed_at FROM negotiation_threads WHERE agreed_at IS NOT NULL"
    )


async def _refused_for_good(
    world: _World, countered: dict[str, Any], path: str, reason: str
) -> None:
    """The acceptance is refused naming ``reason``, with no agreement recorded,
    and nothing later accepts the thread.

    A refused request leaves the thread to be exited. A round that itself
    rejects the buyer's counter ends the thread, so ``reason`` is then in its
    reply.
    """
    negotiation_id = countered["negotiation_id"]
    try:
        reply = await _take(world, countered, path)
    except StorefrontClientError as refused:
        assert refused.status_code == 409, refused
        assert reason in str(refused)
    else:
        assert path == "counter" and reply["action"] != "accept", reply
        assert reason in reply["reason"]
        assert _agreed(world, negotiation_id)[0] is None
        return
    with pytest.raises(StorefrontClientError):
        await _take(world, countered, path)
    assert _agreed(world, negotiation_id)[0] is None
    reply = await world.buyer.negotiate_continue(negotiation_id, action="exit")
    assert reply["action"] == "exit"


# -- an opening on terms since changed ----------------------------------------


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"literal_fields": {"token": "0x" + "44" * 20}}, "escrow_field_mismatch"),
        ({"demand_data": {"recipient": "0x" + "55" * 20}}, "selected_demand_not_allowed"),
        ({"escrow_address": "0x" + "66" * 20}, "escrow_not_in_accepted_set"),
    ],
    ids=["token", "release-condition", "contract"],
)
async def test_an_opening_on_terms_since_changed_is_refused_each_time(
    tmp_path, monkeypatch, changes, reason
):
    async with _storefront(tmp_path, monkeypatch) as world:
        seen = await world.listing()
        await _restate(world, **changes)

        reasons = []
        for _ in range(2):
            try:
                reply = await _open(world, listed=True, seen=seen)
            except StorefrontClientError as refused:
                reasons.append(str(refused))
            else:
                assert reply["action"] != "accept", reply
                reasons.append(reply["reason"])

        assert len(reasons) == 2
        assert all(reason in refusal for refusal in reasons), reasons
        assert _agreements(world) == []


# -- a further counter ----------------------------------------------------------


async def _counter(
    world: _World, countered: dict[str, Any], amount: int
) -> dict[str, Any]:
    """The buyer's further counter naming ``amount``."""
    fields = countered["proposal"]["fields"]
    proposal = {
        **countered["proposal"], "fields": {**fields, "amount": str(amount)}
    }
    return await world.buyer.negotiate_continue(
        countered["negotiation_id"], action="counter", proposal=proposal
    )


# -- a rate change -------------------------------------------------------------
# Each is made by the listing's ordinary publication.


def _at(rate: str) -> dict[str, Any]:
    """The Alkahest clause at ``rate`` an hour."""
    return {**CONFIGURED_CLAUSES_RAW[0], "rate": rate}


def _configure(world: _World, *clauses: dict[str, Any]) -> None:
    object.__setattr__(
        world.runtime,
        "publication_clauses",
        compile_publication_clauses(list(clauses)),
    )


async def _republish(world: _World, *clauses: dict[str, Any]) -> None:
    """Publish ``clauses``, and see that the listing offers exactly their terms."""
    _configure(world, *clauses)
    await world.approve_awaiting()
    listing = await world.listing()
    assert listing["status"] == "open"
    assert sorted(_listed(entry) for entry in listing["accepted_escrows"]) == sorted(
        world.unit * int(clause["rate"]) for clause in clauses if "rate" in clause
    )
    assert {
        option["settlement"]["schema"] for option in listing["settlement_options"]
    } == {clause["mechanism"] for clause in clauses}


async def _later_round(
    world: _World, countered: dict[str, Any], *, priced_from: int
) -> None:
    """A further counter is decided against ``priced_from``, midway to it."""
    offer = int(countered["listed"]) * 96 // 100

    later = await _counter(world, countered, offer)

    assert later["action"] == "counter", later
    assert int(later["proposal"]["fields"]["amount"]) == (offer + priced_from) // 2


@pytest.mark.parametrize("changes", ["once", "twice", "restart"])
@_MODES
async def test_an_open_negotiation_keeps_its_opening_rate(
    tmp_path, monkeypatch, mode, changes
):
    async with _storefront(tmp_path, monkeypatch, mode=mode) as world:
        countered = await _countered(world)
        listed = int(countered["listed"])
        await _republish(world, _at("3"))
        if changes == "twice":
            await _republish(world, _at("4"))
        if changes != "restart":
            await _later_round(world, countered, priced_from=listed)
            return
    async with _storefront(
        tmp_path, monkeypatch, mode=mode, publish=False
    ) as restarted:
        restarted.listing_id = world.listing_id
        _configure(restarted, _at("3"))
        await restarted.admin.admin_run_lifecycle_cycle("site-projections")
        assert _listed(await _entry(restarted)) == 3 * listed
        await _later_round(restarted, countered, priced_from=listed)


@_MODES
async def test_a_new_negotiation_is_priced_at_the_new_rate_once_it_takes_effect(
    tmp_path, monkeypatch, mode
):
    async with _storefront(tmp_path, monkeypatch, mode=mode) as world:
        listed = _listed(await _entry(world))
        _configure(world, _at("3"))
        if mode is _OPERATOR_MODE:
            approvals = PublicationApprovalClient(world.admin)
            for entry in _awaiting(await world.cycle()):
                await approvals.approve_publication(
                    entry["derivation_key"],
                    entry.get("pending_digest") or entry["terms_digest"],
                    epoch=entry["epoch"],
                )
            # Approved, and the loops held: the listing still offers the old rate.
            held = await _open(world)
            assert int(held["proposal"]["fields"]["amount"]) == (
                listed * 95 // 100 + listed
            ) // 2
        await world.cycle()

        new = await _open(world)

        rate = 3 * listed
        assert new["action"] == "counter", new
        assert int(new["proposal"]["fields"]["amount"]) == (
            rate * 95 // 100 + rate
        ) // 2


@pytest.mark.parametrize("named_by", ["buyer", "administrator", "accept"])
@_MODES
async def test_the_amount_named_across_a_rate_change_is_the_one_agreed(
    tmp_path, monkeypatch, mode, named_by
):
    """The new rate's amount named by the buyer and taken by the seller, another
    force-accepted, and the buyer's accept of the seller's last counter."""
    async with _storefront(tmp_path, monkeypatch, mode=mode) as world:
        countered = await _countered(world)
        listed = int(countered["listed"])
        await _republish(world, _at("3"))
        negotiation_id = countered["negotiation_id"]

        if named_by == "buyer":
            expected = 3 * listed
            agreed = await _counter(world, countered, expected)
            assert agreed["action"] == "accept", agreed
        elif named_by == "administrator":
            expected = listed * 3 // 2
            await world.admin.force_accept_negotiation(
                world.listing_id, negotiation_id, amount=expected
            )
        else:
            expected = int(countered["proposal"]["fields"]["amount"])
            await world.buyer.negotiate_continue(negotiation_id, action="accept")

        agreed_at, price, _state = _agreed(world, negotiation_id)
        assert agreed_at is not None and int(price) == expected


@pytest.mark.parametrize("path", _PATHS)
@_MODES
async def test_a_removed_option_refuses_a_thread_opened_on_it(
    tmp_path, monkeypatch, mode, path
):
    async with _storefront(tmp_path, monkeypatch, mode=mode, contacts=True) as world:
        countered = await _countered(world)

        await _republish(world, CONTACT_CLAUSE)

        await _refused_for_good(world, countered, path, _WITHDRAWN)


@pytest.mark.parametrize("path", _PATHS)
@_MODES
async def test_a_replaced_token_refuses_a_thread_opened_on_the_entry(
    tmp_path, monkeypatch, mode, path
):
    async with _storefront(tmp_path, monkeypatch, mode=mode) as world:
        countered = await _countered(world)
        await _republish(world, _at("3"))

        await _restate(world, **_CHANGED_ENTRY[0])

        await _refused_for_good(world, countered, path, _WITHDRAWN)


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("change", ["closed", "ruled-out", "release-condition"])
async def test_a_repriced_thread_is_refused_what_no_cycle_has_applied(
    tmp_path, monkeypatch, change, path
):
    """``operator`` mode alone judges these at acceptance."""
    async with _storefront(tmp_path, monkeypatch, contacts=True) as world:
        countered = await _countered(world)
        await _republish(world, _at("3"), CONTACT_CLAUSE)

        if change == "closed":
            await world.seller.close_listing(world.listing_id)
            reason = "listing_not_open"
        elif change == "ruled-out":
            world.compose(_composition(alkahest=False))
            reason = _WITHDRAWN
        else:
            await _restate(world, **_CHANGED_ENTRY[1])
            reason = "selected_demand_not_allowed"

        await _refused_for_good(world, countered, path, reason)


@pytest.mark.parametrize("path", _PATHS)
@_MODES
async def test_withdrawing_an_option_of_other_terms_refuses_nothing(
    tmp_path, monkeypatch, mode, path
):
    async with _storefront(tmp_path, monkeypatch, mode=mode, contacts=True) as world:
        countered = await _countered(world)

        await _republish(world, _at("3"))
        await _take(world, countered, path)

        assert _agreed(world, countered["negotiation_id"])[0] is not None


@pytest.mark.parametrize("path", _PATHS)
@_MODES
async def test_withdrawing_a_repriced_options_rate_only_sibling_refuses_nothing(
    tmp_path, monkeypatch, mode, path
):
    """An accepted escrow entry has no identity a proposal names, so the entry
    left on the same contract and token is the one the thread is held to."""
    async with _storefront(tmp_path, monkeypatch, mode=mode) as world:
        listed = _listed(await _entry(world))
        await _republish(world, _at("1"), _at("2"))
        listing = await world.listing()
        (opening,) = [
            entry for entry in listing["accepted_escrows"] if _listed(entry) == listed
        ]
        countered = await _open(
            world, seen={**listing, "accepted_escrows": [opening]}
        )
        assert countered["action"] == "counter", countered

        _configure(world, _at("3"))
        await world.approve_awaiting()
        (left,) = (await world.listing())["accepted_escrows"]
        assert _listed(left) == 3 * listed
        await _take(world, {**countered, "listed": str(listed)}, path)

        assert _agreed(world, countered["negotiation_id"])[0] is not None


@_MODES
async def test_a_thread_with_no_recorded_opening_is_priced_from_the_current_listing(
    tmp_path, monkeypatch, mode
):
    async with _storefront(tmp_path, monkeypatch, mode=mode) as world:
        countered = await _countered(world)
        listed = int(countered["listed"])
        # No API removes an opening's record.
        with sqlite3.connect(world.db.db_path) as conn:
            removed = conn.execute(
                "DELETE FROM bare_metal_opening_listings WHERE negotiation_id = ?",
                (countered["negotiation_id"],),
            ).rowcount
        assert removed == 1

        await _republish(world, _at("3"))
        offer = 3 * listed * 96 // 100

        later = await _counter(world, countered, offer)

        assert later["action"] == "counter", later
        assert int(later["proposal"]["fields"]["amount"]) == (
            offer + 3 * listed
        ) // 2


async def _publish_rentals(world: Any, mode: PublicationApprovalMode) -> None:
    """Publish the payments world's configured clauses, approving them where
    ``mode`` asks."""
    report = await world.publish()
    if mode is not _OPERATOR_MODE:
        return
    approvals = PublicationApprovalClient(world.admin)
    for entry in _awaiting(report):
        await approvals.approve_publication(
            entry["derivation_key"],
            entry.get("pending_digest") or entry["terms_digest"],
            epoch=entry["epoch"],
        )
    await world.publish()


@_MODES
async def test_an_accepted_rental_is_unchanged_by_a_later_rate_change(
    tmp_path, monkeypatch, mode
):
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    changes = (
        _operator_changes(RecordingRegistries()) if mode is _OPERATOR_MODE else {}
    )
    async with recurring_world(
        tmp_path, payments=payments, runtime_changes=changes
    ) as world:
        await _publish_rentals(world, mode)
        (listing,) = (await world.buyer.list_listings(status="open")).listings
        stored = await world.db.load_listing(listing_id=listing.listing_id)
        reply = await _select_on_demand(world, stored)
        negotiation_id = reply["agreement"]["negotiation_id"]
        agreed = await world.db.load_negotiation_thread_row(
            negotiation_id=negotiation_id
        )

        object.__setattr__(
            world.runtime,
            "publication_clauses",
            tuple(
                clause.model_copy(update={"rate": "5"})
                if clause.mechanism == MECHANISM else clause
                for clause in world.runtime.publication_clauses
            ),
        )
        await _publish_rentals(world, mode)

        repriced = await world.db.load_listing(listing_id=listing.listing_id)
        selected = agreed["buyer_escrow_proposal"]["settlement_selection"]["option_id"]
        assert selected not in {
            option["option_id"] for option in repriced["settlement_options"]
        }
        after = await world.db.load_negotiation_thread_row(
            negotiation_id=negotiation_id
        )
        assert after["agreement_bytes"] == agreed["agreement_bytes"]

        raw = after["settlement_data"]
        data = PaymentSettlementData.parse(
            json.loads(raw) if isinstance(raw, str) else raw
        )
        approve(payments, data)
        await world.buyer.settle_agreement(negotiation_id)
        payments.observed_at = int(time.time())
        payments.engine.submit(data.transaction_id, {
            "account": PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
        })
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")

        read = await world.buyer_lifecycle.read(negotiation_id)
        assert read.delivery.recorded_end.cause == "payer"
        with transaction(world.db.db_path) as conn:
            assert EndSession(conn).read(negotiation_id).available_at is not None


# -- acceptance of an open thread, over each path ----------------------------
# The fourth path, an opening the seller accepts, has no thread to take.


@pytest.mark.parametrize("path", _PATHS)
async def test_an_unchanged_listing_is_accepted_over_each_path(
    tmp_path, monkeypatch, path
):
    async with _storefront(tmp_path, monkeypatch) as world:
        countered = await _countered(world)

        await _take(world, countered, path)

        assert _agreed(world, countered["negotiation_id"])[0] is not None


@pytest.mark.parametrize("path", _PATHS)
async def test_a_closed_listing_refuses_a_thread_opened_before(
    tmp_path, monkeypatch, path
):
    async with _storefront(tmp_path, monkeypatch) as world:
        countered = await _countered(world)

        await world.seller.close_listing(world.listing_id)

        await _refused_for_good(world, countered, path, "listing_not_open")


@pytest.mark.parametrize("path", _PATHS)
async def test_a_proven_removal_no_cycle_has_applied_refuses(
    tmp_path, monkeypatch, path
):
    async with _storefront(tmp_path, monkeypatch, hinted=True) as world:
        countered = await _countered(world)

        await world.poll(_pool(settlements=[]))

        await _refused_for_good(world, countered, path, _CLOSED)
        assert (await world.listing())["status"] == "open"


@pytest.mark.parametrize("path", _PATHS)
async def test_a_ruling_out_no_cycle_has_applied_refuses(tmp_path, monkeypatch, path):
    async with _storefront(tmp_path, monkeypatch, contacts=True) as world:
        countered = await _countered(world)

        world.compose(_composition(alkahest=False))

        await _refused_for_good(world, countered, path, _WITHDRAWN)


@pytest.mark.parametrize("path", _PATHS)
async def test_a_narrowing_a_cycle_applied_refuses(tmp_path, monkeypatch, path):
    async with _storefront(tmp_path, monkeypatch, contacts=True) as world:
        countered = await _countered(world)

        world.compose(_composition(alkahest=False))
        await world.cycle()

        narrowed = await world.listing()
        assert narrowed["status"] == "open" and narrowed["accepted_escrows"] == []
        await _refused_for_good(world, countered, path, _WITHDRAWN)


async def _restate(world: _World, **changes: Any) -> None:
    """Change the stored accepted escrow, or release condition, alone."""
    listing = await world.listing()
    if "demand_data" in changes:
        (demand,) = listing["demands"]
        await world.db.update_listing(
            listing_id=world.listing_id,
            demands=[{**demand, "demand_data": changes["demand_data"]}],
        )
        return
    await world.db.update_listing(
        listing_id=world.listing_id,
        accepted_escrows=[{**(await _entry(world)), **changes}],
    )


_CHANGED_ENTRY = [
    {"literal_fields": {"token": "0x" + "44" * 20}},
    {"demand_data": {"recipient": "0x" + "55" * 20}},
    {"escrow_address": "0x" + "66" * 20},
]
_CHANGED_IDS = ["token", "release-condition", "contract"]


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("changes", _CHANGED_ENTRY, ids=_CHANGED_IDS)
async def test_a_changed_escrow_entry_refuses(tmp_path, monkeypatch, path, changes):
    """The thread continues on the record it opened on, so the guard's
    comparison with the listing as stored is what refuses it."""
    async with _storefront(tmp_path, monkeypatch) as world:
        countered = await _countered(world)

        await _restate(world, **changes)

        with pytest.raises(StorefrontClientError) as refused:
            await _take(world, countered, path)

        assert refused.value.status_code == 409
        assert _agreements(world) == []
        reply = await world.buyer.negotiate_continue(
            countered["negotiation_id"], action="exit"
        )
        assert reply["action"] == "exit"


async def _select_introduction(world: _World) -> dict[str, Any]:
    (option,) = [
        item for item in (await world.listing())["settlement_options"]
        if item["settlement"]["schema"] == "contact-exchange.v1"
    ]
    return await world.buyer.negotiate_new(
        listing_id=world.listing_id,
        initial_amount=None,
        provision_terms=_TERMS,
        proposal_fields={},
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": "contact-exchange.v1"},
            "expiration_unix": int(time.time()) + 3600,
        },
        selection_only=True,
        buyer_agent_url="https://buyer.example",
    )


@pytest.mark.parametrize("opening", ["escrow", "introduction"])
async def test_an_opening_on_an_unchanged_listing_is_accepted(
    tmp_path, monkeypatch, opening
):
    async with _storefront(tmp_path, monkeypatch, contacts=True) as world:
        if opening == "escrow":
            reply = await _open(world, listed=True)
        else:
            reply = await _select_introduction(world)

        assert reply["action"] == "accept", reply
        assert len(_agreements(world)) == 1


@pytest.mark.parametrize("opening", ["escrow", "introduction"])
@pytest.mark.parametrize("change", ["removal", "ruling-out", "marked"])
async def test_an_opening_the_seller_would_accept_is_refused(
    tmp_path, monkeypatch, change, opening
):
    async with _storefront(
        tmp_path, monkeypatch, contacts=True, hinted=change == "removal"
    ) as world:
        if change == "removal":
            await world.poll(_pool(settlements=[]))
        elif change == "ruling-out":
            # Rules out the option this opening commits.
            world.compose(
                _composition(alkahest=False)
                if opening == "escrow"
                else _composition(contact=CONTACT_ELSEWHERE)
            )
        else:
            # A stop between the mark and the close leaves an open marked listing.
            binding = await world.db.load_listing_binding(
                listing_id=world.listing_id
            )
            await SQLitePublicationApprovalStore(world.db.db_path).raise_epoch(
                binding.derivation_key, close=True
            )

        with pytest.raises(StorefrontClientError) as refused:
            if opening == "escrow":
                await _open(world, listed=True)
            else:
                await _select_introduction(world)

        assert refused.value.status_code == 409
        assert _agreements(world) == []


# -- a withdrawal concurrent with an acceptance -------------------------------


class _Watched(ListingLocks):
    """Signals each request for a listing's state lock, and calls ``entered``
    as each request is granted."""

    def __init__(self) -> None:
        super().__init__()
        self.asked = asyncio.Event()
        self.entered: Callable[[], Any] = lambda: None

    @contextlib.asynccontextmanager
    async def state(self, listing_id: str):
        self.asked.set()
        async with super().state(listing_id):
            self.entered()
            yield


class _HeldReadiness:
    """The composition with its readiness held, which only the judgement an
    acceptance waits on reads."""

    def __init__(self, composition: Any) -> None:
        self._composition = composition
        self.asked = asyncio.Event()
        self.release = asyncio.Event()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._composition, name)

    async def readiness(self, **kwargs: Any) -> Any:
        self.asked.set()
        await asyncio.wait_for(self.release.wait(), _BOUND)
        return await self._composition.readiness(**kwargs)


_ACCEPTANCES = (*_PATHS, "opening")


async def _accept(world: _World, countered: dict[str, Any] | None, path: str) -> Any:
    if path == "opening":
        return await _open(world, listed=True)
    return await _take(world, countered, path)


@pytest.mark.parametrize("path", _ACCEPTANCES)
async def test_a_withdrawal_waits_until_the_agreed_terms_are_recorded(
    tmp_path, monkeypatch, path
):
    """The acceptance is judged first: the seller's close is granted the state
    lock only after the agreement is recorded."""
    locks = _Watched()
    async with _storefront(tmp_path, monkeypatch, listing_locks=locks) as world:
        countered = None if path == "opening" else await _countered(world)
        composition = world.runtime.settlement_composition
        held = _HeldReadiness(composition)
        world.compose(held)
        judging, release = held.asked, held.release
        accepting = asyncio.create_task(_accept(world, countered, path))
        await asyncio.wait_for(judging.wait(), _BOUND)
        world.compose(composition)
        agreed_as_granted: list[int] = []
        locks.entered = lambda: agreed_as_granted.append(len(_agreements(world)))
        locks.asked.clear()
        closing = asyncio.create_task(world.seller.close_listing(world.listing_id))
        await asyncio.wait_for(locks.asked.wait(), _BOUND)
        release.set()
        await asyncio.wait_for(accepting, _BOUND)
        await asyncio.wait_for(closing, _BOUND)

        assert agreed_as_granted[0] == 1
        assert (await world.listing())["status"] == "closed"


async def _while_waiting_to_record(
    world: _World,
    locks: _Watched,
    countered: dict[str, Any] | None,
    path: str,
    change: Callable[[], Any],
) -> StorefrontClientError:
    """The refusal of an acceptance whose existing checks passed and which then
    waits for the state lock while ``change`` commits under it."""
    async with locks.state(world.listing_id):
        locks.asked.clear()
        accepting = asyncio.create_task(_accept(world, countered, path))
        await asyncio.wait_for(locks.asked.wait(), _BOUND)
        await change()

    with pytest.raises(StorefrontClientError) as refused:
        await asyncio.wait_for(accepting, _BOUND)
    assert refused.value.status_code == 409
    assert _agreements(world) == []
    return refused.value


@pytest.mark.parametrize("path", _ACCEPTANCES)
async def test_an_acceptance_waits_for_a_withdrawal_and_is_refused(
    tmp_path, monkeypatch, path
):
    locks = _Watched()
    async with _storefront(tmp_path, monkeypatch, listing_locks=locks) as world:
        countered = None if path == "opening" else await _countered(world)

        refused = await _while_waiting_to_record(
            world, locks, countered, path,
            partial(
                world.db.update_listing,
                listing_id=world.listing_id, status="closed", closed_by="seller",
            ),
        )

        assert "listing_not_open" in str(refused)


@pytest.mark.parametrize(
    "changes, reason",
    [
        (_CHANGED_ENTRY[0], "escrow_field_mismatch"),
        (_CHANGED_ENTRY[1], "selected_demand_not_allowed"),
        (_CHANGED_ENTRY[2], _WITHDRAWN),
    ],
    ids=_CHANGED_IDS,
)
async def test_the_recorded_acceptance_matches_the_listing_as_then_stored(
    tmp_path, monkeypatch, changes, reason
):
    locks = _Watched()
    async with _storefront(tmp_path, monkeypatch, listing_locks=locks) as world:
        countered = await _countered(world)

        refused = await _while_waiting_to_record(
            world, locks, countered, "accept", partial(_restate, world, **changes)
        )

        assert reason in str(refused)


def _restated(option: dict[str, Any]) -> dict[str, Any]:
    """``option`` on other terms, and so under another ID."""
    settlement = {**option["settlement"], "terms": "Other terms."}
    return {
        **option,
        "settlement": settlement,
        "option_id": derive_settlement_option_id(
            settlement=settlement,
            price=option.get("price"),
            lifecycle=option.get("lifecycle"),
        ),
    }


async def test_a_selection_repriced_while_its_opening_waits_is_refused(
    tmp_path, monkeypatch
):
    """The kit's judgement finds nothing to withdraw, so the guard's match of
    the selected option's ID is what refuses."""
    locks = _Watched()
    async with _storefront(
        tmp_path, monkeypatch, contacts=True, listing_locks=locks
    ) as world:
        options = (await world.listing())["settlement_options"]
        repriced = [
            _restated(item)
            if item["settlement"]["schema"] == "contact-exchange.v1"
            else item
            for item in options
        ]

        async with locks.state(world.listing_id):
            locks.asked.clear()
            opening = asyncio.create_task(_select_introduction(world))
            await asyncio.wait_for(locks.asked.wait(), _BOUND)
            await world.db.update_listing(
                listing_id=world.listing_id, settlement_options=repriced
            )

        with pytest.raises(StorefrontClientError) as refused:
            await asyncio.wait_for(opening, _BOUND)

        assert _WITHDRAWN in str(refused.value)
        assert _agreements(world) == []


def _at_another_rate(option: dict[str, Any]) -> dict[str, Any]:
    """``option`` with its rate doubled, and so under another ID."""
    (rate,) = option["price"]["rates"]
    price = {
        **option["price"],
        "rates": [{**rate, "value": str(2 * int(rate["value"]))}],
    }
    return {
        **option,
        "price": price,
        "option_id": derive_settlement_option_id(
            settlement=option["settlement"],
            price=price,
            lifecycle=option.get("lifecycle"),
        ),
    }


async def test_an_option_repriced_while_its_opening_is_decided_is_refused(tmp_path):
    locks = _Watched()
    changes = {**_operator_changes(RecordingRegistries()), "listing_locks": locks}
    async with recurring_world(tmp_path, runtime_changes=changes) as world:
        await _publish_rentals(world, _OPERATOR_MODE)
        (listing,) = (await world.buyer.list_listings(status="open")).listings
        stored = await world.db.load_listing(listing_id=listing.listing_id)

        async with locks.state(listing.listing_id):
            locks.asked.clear()
            opening = asyncio.create_task(_select_on_demand(world, stored))
            await asyncio.wait_for(locks.asked.wait(), _BOUND)
            await world.db.update_listing(
                listing_id=listing.listing_id,
                settlement_options=[
                    _at_another_rate(item) if "period" in item["settlement"] else item
                    for item in stored["settlement_options"]
                ],
            )

        with pytest.raises(StorefrontClientError) as refused:
            await asyncio.wait_for(opening, _BOUND)

        assert _WITHDRAWN in str(refused.value)
        with sqlite3.connect(world.db.db_path) as conn:
            assert conn.execute(
                "SELECT agreed_at FROM negotiation_threads "
                "WHERE agreed_at IS NOT NULL"
            ).fetchall() == []


# -- what the guard leaves alone ----------------------------------------------


@pytest.mark.parametrize("path", _PATHS)
async def test_an_escrow_entrys_rate_alone_refuses_nothing(
    tmp_path, monkeypatch, path
):
    """The seller's countered amount is what is agreed."""
    async with _storefront(tmp_path, monkeypatch) as world:
        countered = await _countered(world)
        entry = await _entry(world)
        (rate,) = entry["rates"]

        await _restate(world, rates=[{**rate, "value": str(2 * int(rate["value"]))}])
        await _take(world, countered, path)

        agreed_at, price, _state = _agreed(world, countered["negotiation_id"])
        assert agreed_at is not None
        # A further counter names the listed amount; the other paths take the
        # seller's counter.
        assert price == (
            countered["listed"] if path == "counter"
            else countered["proposal"]["fields"]["amount"]
        )


async def _pending_change(world: _World) -> None:
    object.__setattr__(
        world.runtime,
        "publication_clauses",
        compile_publication_clauses([{**CONFIGURED_CLAUSES_RAW[0], "rate": "3"}]),
    )
    assert _awaiting(await world.cycle())


async def _unknown_mechanism(world: _World) -> None:
    world.compose(_composition(chain_probe=unprobed_chain()))


async def _unreadable_settlements(world: _World) -> None:
    await world.poll(_pool(settlements="unreadable"))


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize(
    "change, hinted",
    [
        (_pending_change, False),
        (_unknown_mechanism, False),
        (_unreadable_settlements, True),
    ],
    ids=["pending", "unknown", "unreadable-settlements"],
)
async def test_a_hold_or_pending_change_refuses_nothing(
    tmp_path, monkeypatch, change, hinted, path
):
    async with _storefront(tmp_path, monkeypatch, hinted=hinted) as world:
        countered = await _countered(world)

        await change(world)
        await _take(world, countered, path)

        assert _agreed(world, countered["negotiation_id"])[0] is not None


async def test_an_unreadable_declaration_is_left_to_the_source_check(
    tmp_path, monkeypatch
):
    """The guard reads no availability, so the listing-source check refuses on
    its own ground and reason."""
    async with _storefront(tmp_path, monkeypatch) as world:
        countered = await _countered(world)

        await world.poll(_pool(attributes={}))

        with pytest.raises(StorefrontClientError) as refused:
            await _take(world, countered, "accept")
        assert "listing_not_open" not in str(refused.value)
        assert _WITHDRAWN not in str(refused.value)
        assert _agreements(world) == []


@pytest.mark.parametrize("path", _PATHS)
async def test_automatic_mode_accepts_a_thread_on_its_openings_record(
    tmp_path, monkeypatch, path
):
    """With no guard, a thread opened before its listing's release condition
    changed and its listing closed is accepted as it opened."""
    async with _storefront(
        tmp_path, monkeypatch, mode=PublicationApprovalMode.AUTOMATIC
    ) as world:
        countered = await _countered(world)

        await _restate(world, **_CHANGED_ENTRY[1])
        await world.seller.close_listing(world.listing_id)
        await _take(world, countered, path)

        assert _agreed(world, countered["negotiation_id"])[0] is not None


async def _select_on_demand(world, listing: dict[str, Any]) -> dict[str, Any]:
    option = next(
        item for item in listing["settlement_options"]
        if "period" in item["settlement"]
        and "payee" not in item["lifecycle"]["early_termination"]["entitlements"]
    )
    reply = await world.buyer.negotiate_new(
        listing_id=listing["listing_id"],
        # One period at the approved 2.5 an hour, in base units.
        initial_amount=625_000,
        provision_terms=_TERMS,
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": MECHANISM, "payer_account": PAYER},
        },
        selection_only=True,
    )
    assert reply["action"] == "accept", reply
    return reply


async def test_an_accepted_rental_outlives_its_option_and_listing(
    tmp_path, monkeypatch
):
    """A rental accepted at the approved price is delivered, serviced and ended
    after its option's withdrawal and its listing's close."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    async with _payments_world(tmp_path, monkeypatch, payments=payments) as (
        world, operator
    ):
        operator.approve_all()
        operator.report()
        (listing,) = (await world.buyer.list_listings(status="open")).listings
        stored = await world.db.load_listing(listing_id=listing.listing_id)
        reply = await _select_on_demand(world, stored)
        negotiation_id = reply["agreement"]["negotiation_id"]
        thread = await world.db.load_negotiation_thread_row(
            negotiation_id=negotiation_id
        )
        raw = thread["settlement_data"]
        data = PaymentSettlementData.parse(
            json.loads(raw) if isinstance(raw, str) else raw
        )

        world.declare(frozenset({"charged"}))
        operator.report()
        narrowed = await world.db.load_listing(listing_id=listing.listing_id)
        assert not [
            item for item in narrowed["settlement_options"]
            if "period" in item["settlement"]
        ]
        async with StorefrontClient(
            world.url,
            signer=SELLER_SIGNER,
            caller_role="seller",
            expected_publishers=TrustedIdentitySet(
                identities=(SELLER_SIGNER.identity,)
            ),
        ) as seller:
            await seller.close_listing(listing.listing_id)
        approve(payments, data)
        await world.buyer.settle_agreement(negotiation_id)
        # The buyer stops at the payment authority, and a servicing pass reads
        # that end.
        payments.observed_at = int(time.time())
        payments.engine.submit(data.transaction_id, {
            "account": PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
        })
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        read = await world.buyer_lifecycle.read(negotiation_id)

        assert read.delivery.recorded_end.cause == "payer"
        assert (await world.buyer.list_listings(status="open")).listings == []
        with transaction(world.db.db_path) as conn:
            assert EndSession(conn).read(negotiation_id).available_at is not None


# -- a seller's resume ---------------------------------------------------------


async def _paused(world: _World) -> None:
    await world.admin.pause_listing(world.listing_id)
    world.registries.sent.clear()


async def _refused_as_closed(world: _World) -> None:
    with pytest.raises(StorefrontClientError) as refused:
        await world.admin.resume_listing(world.listing_id)
    assert refused.value.status_code == 409
    assert "listing_closed_by_reconciliation" in str(refused.value)


def _sent_options(world: _World) -> list[list[str]]:
    return [
        sorted(item["settlement"]["schema"] for item in body["settlement_options"])
        for operation, _, _, body in world.registries.sent
        if operation == "publish"
    ]


async def _epoch(world: _World) -> list[tuple]:
    return world.query("SELECT epoch FROM publication_withdrawals")


async def _closed_by_seller(world: _World) -> None:
    await world.seller.close_listing(world.listing_id)
    world.registries.sent.clear()


@pytest.mark.parametrize("before", [_paused, _closed_by_seller], ids=["paused", "closed"])
async def test_a_resume_narrows_a_ruled_out_option_before_it_sends(
    tmp_path, monkeypatch, before
):
    async with _storefront(tmp_path, monkeypatch, contacts=True) as world:
        await before(world)
        world.compose(_composition(alkahest=False))

        resumed = await world.admin.resume_listing(world.listing_id)

        assert resumed.paused is False
        assert _sent_options(world) == [["contact-exchange.v1"]]
        assert (await world.listing())["status"] == "open"
        assert await _epoch(world) == [(1,)]


@pytest.mark.parametrize("before", [_paused, _closed_by_seller], ids=["paused", "closed"])
async def test_a_removal_refuses_the_resume_as_reconciliations_close(
    tmp_path, monkeypatch, before
):
    async with _storefront(tmp_path, monkeypatch, hinted=True) as world:
        await before(world)
        await world.poll(_pool(settlements=[]))

        await _refused_as_closed(world)

        listing = await world.listing()
        assert (listing["status"], listing["closed_by"]) == ("closed", "reconciliation")
        assert _sent_options(world) == []
        assert ("closed", world.listing_id) in world.registries.operations()
        assert await _epoch(world) == [(1,)]
        # A cycle leaves it closed until its terms are approved again.
        await world.poll(_pool(settlements=[CONFIGURED_CLAUSES_RAW[0]]))
        assert _awaiting(await world.cycle())
        assert (await world.listing())["status"] == "closed"
        await world.approve_awaiting()
        assert (await world.listing())["status"] == "open"


async def test_a_reopen_decided_before_a_withdrawal_is_given_up(tmp_path, monkeypatch):
    """Another path withdraws the key after the cycle decides to reopen and
    before it writes the reopen: the listing stays closed and marked."""
    async with _storefront(tmp_path, monkeypatch) as world:
        key = (
            await world.db.load_listing_binding(listing_id=world.listing_id)
        ).derivation_key
        store = SQLitePublicationApprovalStore(world.db.db_path)
        await world.poll(_pool(available=False))
        await world.cycle()
        assert (await world.listing())["status"] == "closed"
        world.site.serve(_pool())
        write = world.db.update_listing

        async def withdrawing_write(**changes):
            """The refresh the cycle writes between its decision and its reopen."""
            world.db.update_listing = write
            await store.raise_epoch(key, close=True)
            await write(**changes)

        world.db.update_listing = withdrawing_write

        report = await world.cycle()

        assert (await world.listing())["status"] == "closed"
        assert (await store.withdrawal(key)).closed
        assert [
            item["reason"] for item in report["actions"] if item["action"] == "hold"
        ] == ["withdrawn_during_cycle"]
        assert not [
            item for item in report["actions"] if item["action"] == "reopen"
        ]


class _HeldBeforeReopen(ListingLocks):
    """Once armed, holds the second request for a listing's state lock, before
    it is granted, until ``release``: a resume asks once to be judged and again
    to reopen."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: int | None = None
        self.reached = asyncio.Event()
        self.release = asyncio.Event()

    @contextlib.asynccontextmanager
    async def state(self, listing_id: str):
        if self.requests is not None:
            self.requests += 1
            if self.requests == 2:
                self.reached.set()
                await asyncio.wait_for(self.release.wait(), _BOUND)
        async with super().state(listing_id):
            yield


async def test_a_reopen_judged_before_a_withdrawal_is_refused_and_sends_no_term(
    tmp_path, monkeypatch
):
    locks = _HeldBeforeReopen()
    async with _storefront(
        tmp_path, monkeypatch, hinted=True, listing_locks=locks
    ) as world:
        await _closed_by_seller(world)
        locks.requests = 0
        first = asyncio.create_task(_refused_as_closed(world))
        await asyncio.wait_for(locks.reached.wait(), _BOUND)

        await world.poll(_pool(settlements=[]))
        await _refused_as_closed(world)
        locks.release.set()
        await asyncio.wait_for(first, _BOUND)

        listing = await world.listing()
        assert (listing["status"], listing["closed_by"]) == ("closed", "reconciliation")
        assert _sent_options(world) == []
        # Its close alone is sent.
        assert {operation for operation, *_ in world.registries.sent} == {"closed"}


async def test_a_resume_reopens_a_listing_its_seller_closed(tmp_path, monkeypatch):
    async with _storefront(tmp_path, monkeypatch) as world:
        await _closed_by_seller(world)

        resumed = await world.admin.resume_listing(world.listing_id)

        assert resumed.registry_status == "published"
        assert (await world.listing())["status"] == "open"
        assert _sent_options(world) == [["alkahest.v1"]]


async def test_a_resume_in_automatic_mode_sends_the_stored_terms(
    tmp_path, monkeypatch
):
    async with _storefront(
        tmp_path, monkeypatch, contacts=True, mode=PublicationApprovalMode.AUTOMATIC
    ) as world:
        await _paused(world)
        world.compose(_composition(alkahest=False))

        await world.admin.resume_listing(world.listing_id)

        assert _sent_options(world) == [["alkahest.v1", "contact-exchange.v1"]]
