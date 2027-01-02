"""What the storefront permits of a listing now, and what a change of its rates
leaves an open negotiation.

Application integration: a buyer negotiates through the typed storefront client
against ``tests.publication_app``, with the acceptance guard composed as the
composition root composes it, and a seller resumes through the typed client.
Negotiations are opened before the change they meet. A change no cycle has
applied is made to the held site projections, the composition's readiness or the
stored listing without stepping publication. Cases parametrized by mode run in
``operator`` and ``automatic`` mode. A changed rate reaches a listing by its
ordinary publication; a change no publication makes is written to the stored
listing.

Every key, address and account here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sqlite3
import time
from collections.abc import Callable
from functools import partial
from types import SimpleNamespace
from typing import Any

import pytest
from arkhai_vms import make_vm_provision_terms
from market_arkhai_payments import PaymentSettlementData
from market_capacity_publication import ListingLocks
from market_core.schemas import derive_settlement_option_id
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from storefront_client import StorefrontClientError

import market_storefront.container as container
from tests._settings_overrides import replaced_setting
from tests.integration.test_publication_approval import (
    _RULED_OUT,
    _UNBACKED_PUBLISHABLE,
    _UNREACHED,
    _approve,
    _cycle,
    _listings,
    _of,
    _rows,
    _store,
)
from tests.integration.test_publication_approval_journeys import _on_demand
from tests.integration.test_rate_delivery import PAYER, approve
from tests.publication_app import (
    SITE,
    SITE_CONTACTS,
    PublicationApp,
    contact_clause,
    pool,
    publication_app,
    settlement_clause,
)
from tests.recurring_world import MECHANISM, clauses, recurring_world, settlement

pytestmark = pytest.mark.asyncio

_BOUND = 5
_CLOSED = "listing_not_open (status='closed')"
_WITHDRAWN = "pinned_option_withdrawn"
_TERMS = {
    "kind": "compute.v1",
    "version": 1,
    "payload": {"duration_seconds": 3600, "ssh_public_key": ""},
}
#: The harness's listed hourly rate, which a one-hour deal is priced at.
_LISTED = "100"
#: An opening below the listed rate, which the seller counters.
_LOW = 95
_PATHS = ("counter", "accept", "force")
_MODES = ("automatic", "operator")


@contextlib.asynccontextmanager
async def _storefront(
    tmp_path, *, contacts: bool = False, mode: str = "operator", **changes: Any
):
    """A storefront in ``mode`` with a buyer, publishing one Alkahest option,
    and an introduction beside it with ``contacts``."""
    if contacts:
        changes["contacts"] = {SITE: SITE_CONTACTS[SITE]}
    changes.setdefault(
        "mechanism_fulfillment",
        {**_UNBACKED_PUBLISHABLE, "contact-exchange.v1": False},
    )
    with replaced_setting("capacity.publication_approval", mode):
        async with publication_app(tmp_path, negotiation=True, **changes) as world:
            yield world


@pytest.fixture
async def world(tmp_path):
    async with _storefront(tmp_path) as app:
        yield app


async def _published(
    world: PublicationApp, *, hinted: bool = False, clauses: list | None = None
) -> str:
    """One approved, published listing. ``hinted`` prices it by its pool's hint
    alone, so removing the hint removes every settlement choice."""
    clauses = clauses or [settlement_clause()]
    if hinted:
        world.set_settlement_clauses([])
        world.pools.append(_pool({"settlements": clauses}))
    else:
        world.set_settlement_clauses(clauses)
        world.pools.append(_pool())
    await _approve_change(world)
    (listing_id,) = await _listings(world)
    return listing_id


def _pool(pricing: dict | None = None, **changes: Any) -> dict:
    return pool("broker-a", backing="unbacked", pricing=pricing or {}, **changes)


async def _approve_change(world: PublicationApp) -> None:
    """Publish what is configured, approving it where approval is asked."""
    for entry in _of(await _cycle(world), "awaiting_approval"):
        await _approve(world, entry)
    await _cycle(world)


def _alkahest_option(listing: dict, rate: str | None = None) -> dict:
    """The listing's Alkahest option, the one at ``rate`` where it has several."""
    (option,) = [
        option for option in listing["settlement_options"]
        if option["settlement"]["schema"] == "alkahest.v1"
        and (rate is None or option["price"]["rates"][0]["value"] == rate)
    ]
    return option


async def _open(
    world: PublicationApp, listing_id: str, *, amount: int = _LOW,
    selected: bool = True, seen: dict | None = None, rate: str | None = None,
) -> dict:
    """A buyer's opening on the listing's Alkahest option, as ``seen`` or else
    as stored now."""
    listing = seen or await world.db.load_listing(listing_id=listing_id)
    option = _alkahest_option(listing, rate)
    escrow = option["settlement"]["accepted_escrow"]
    return await world.buyer.negotiate_new(
        listing_id=listing_id,
        initial_amount=amount,
        provision_terms=_TERMS,
        chain_name=escrow["chain_name"],
        escrow_address=escrow["escrow_address"],
        literal_fields=escrow["literal_fields"],
        rates=escrow["rates"],
        demands=listing["demands"],
        escrow_expiration_unix=1_900_000_000,
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": "alkahest.v1"},
            "expiration_unix": 1_900_000_000,
        } if selected else None,
    )


async def _countered(
    world: PublicationApp, listing_id: str, *, rate: str | None = None
) -> dict:
    """An open thread the seller has countered."""
    reply = await _open(world, listing_id, rate=rate)
    assert reply["action"] == "counter", reply
    return reply


async def _take(world: PublicationApp, listing_id: str, countered: dict, path: str):
    """The acceptance of ``countered`` over one path: the seller accepting the
    buyer's counter at the listed rate, the buyer accepting the seller's, or an
    administrator's force-accept."""
    negotiation_id = countered["negotiation_id"]
    if path == "accept":
        return await world.buyer.negotiate_continue(negotiation_id, action="accept")
    if path == "force":
        return await world.client.force_accept_negotiation(
            listing_id, negotiation_id, amount=int(countered["proposal"]["fields"]["amount"])
        )
    proposal = {**countered["proposal"], "fields": {"amount": _LISTED}}
    return await world.buyer.negotiate_continue(
        negotiation_id, action="counter", proposal=proposal
    )


def _agreed(world: PublicationApp, negotiation_id: str) -> tuple:
    ((agreed_at, price, state),) = _rows(
        world,
        "SELECT agreed_at, negotiated_scalar, terminal_state FROM negotiation_threads "
        f"WHERE negotiation_id = '{negotiation_id}'",
    )
    return agreed_at, price, state


async def _refused_for_good(
    world: PublicationApp, listing_id: str, countered: dict, path: str, reason: str
) -> None:
    """The acceptance is refused naming ``reason``, with no agreement recorded,
    and nothing later accepts the thread.

    A refused request leaves the thread to be exited. A round that itself
    rejects the buyer's counter ends the thread, so ``reason`` is then in its
    signed reply.
    """
    negotiation_id = countered["negotiation_id"]
    try:
        reply = await _take(world, listing_id, countered, path)
    except StorefrontClientError as refused:
        assert refused.status_code == 409, refused
        assert reason in str(refused)
    else:
        assert path == "counter" and reply["action"] != "accept", reply
        assert reason in reply["reason"]
        assert _agreed(world, negotiation_id)[:2] == (None, None)
        return
    # Final: a retry is refused too.
    with pytest.raises(StorefrontClientError):
        await _take(world, listing_id, countered, path)
    assert _agreed(world, negotiation_id) == (None, None, None)
    reply = await world.buyer.negotiate_continue(negotiation_id, action="exit")
    assert reply["action"] == "exit"


# -- an opening on terms since changed ----------------------------------------


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        (None, "invalid_settlement_selection"),
        ({"literal_fields": {"token": "0x" + "44" * 20}}, "escrow_field_mismatch"),
        ({"demand_data": {"recipient": "0x" + "55" * 20}}, "selected_demand_not_allowed"),
        ({"escrow_address": "0x" + "66" * 20}, "escrow_not_in_accepted_set"),
    ],
    ids=["repriced", "token", "release-condition", "contract"],
)
async def test_an_opening_on_terms_since_changed_is_refused_each_time(
    world, changes, reason
):
    """``None`` approves and publishes a changed rate; each other case restates
    the stored escrow or release condition."""
    listing_id = await _published(world)
    seen = await world.db.load_listing(listing_id=listing_id)
    if changes is None:
        world.set_settlement_clauses([settlement_clause(rate="250")])
        await _approve_change(world)
    else:
        await _restate_escrow(world, listing_id, **changes)

    reasons = []
    for _ in range(2):
        try:
            reply = await _open(world, listing_id, amount=int(_LISTED), seen=seen)
        except StorefrontClientError as refused:
            reasons.append(str(refused))
        else:
            assert reply["action"] != "accept", reply
            reasons.append(reply["reason"])

    assert len(reasons) == 2
    assert all(reason in refusal for refusal in reasons), reasons
    assert _rows(
        world, "SELECT agreed_at FROM negotiation_threads WHERE agreed_at IS NOT NULL"
    ) == []


# -- the price an open and a new negotiation start from -------------------------


async def _counter(world, countered: dict, amount: int) -> dict:
    """The buyer's further counter naming ``amount``."""
    proposal = {**countered["proposal"], "fields": {"amount": str(amount)}}
    return await world.buyer.negotiate_continue(
        countered["negotiation_id"], action="counter", proposal=proposal
    )


@pytest.mark.parametrize("named_by", ["buyer", "administrator"])
async def test_an_open_negotiation_keeps_its_price_basis_and_an_explicit_amount(
    world, named_by
):
    """With the selected option unchanged, a later round is not priced from the
    escrow entry's new rate, and an amount the buyer counters with and the seller
    takes, or an administrator force-accepts, is the one agreed."""
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)
    await _restate_escrow(
        world, listing_id,
        rates=[{"field": "amount", "per": "hour", "value": "250"}],
    )
    stored = await world.db.load_listing(listing_id=listing_id)
    assert stored["accepted_escrows"][0]["rates"][0]["value"] == "250"

    later = await _counter(world, countered, 96)

    # Midway to the rate the negotiation opened on; midway to 250 would be 173.
    assert (later["action"], later["proposal"]["fields"]["amount"]) == ("counter", "98")

    if named_by == "buyer":
        agreed = await _counter(world, countered, 150)
        assert agreed["action"] == "accept", agreed
    else:
        await world.client.force_accept_negotiation(
            listing_id, countered["negotiation_id"], amount=150
        )
    agreed_at, price, _state = _agreed(world, countered["negotiation_id"])
    assert agreed_at is not None and int(price) == 150


async def test_a_new_negotiation_is_priced_at_the_newly_approved_rate(world):
    listing_id = await _published(world)
    old = await _countered(world, listing_id)
    world.set_settlement_clauses([settlement_clause(rate="250")])
    await _approve_change(world)

    new = await _open(world, listing_id, amount=237)

    assert old["proposal"]["fields"]["amount"] == "97"
    assert (new["action"], new["proposal"]["fields"]["amount"]) == ("counter", "243")


# -- acceptance of an open thread, over each path ----------------------------
# The fourth path, an opening the seller accepts, has no thread to take.


@pytest.mark.parametrize("path", _PATHS)
async def test_an_unchanged_listing_is_accepted_over_each_path(world, path):
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)

    await _take(world, listing_id, countered, path)

    assert _agreed(world, countered["negotiation_id"])[0] is not None


@pytest.mark.parametrize("path", _PATHS)
async def test_a_closed_listing_refuses_a_thread_opened_before(world, path):
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)

    await world.seller.close_listing(listing_id)

    await _refused_for_good(world, listing_id, countered, path, "listing_not_open")


@pytest.mark.parametrize("path", _PATHS)
async def test_a_proven_removal_no_cycle_has_applied_refuses(world, path):
    listing_id = await _published(world, hinted=True)
    countered = await _countered(world, listing_id)

    world.pools[:] = [_pool({"settlements": []})]
    await world.client.admin_run_lifecycle_cycle("site-projections")

    await _refused_for_good(world, listing_id, countered, path, _CLOSED)
    assert (await world.db.load_listing(listing_id=listing_id))["status"] == "open"


@pytest.mark.parametrize("path", _PATHS)
async def test_a_ruling_out_no_cycle_has_applied_refuses(tmp_path, path):
    async with _storefront(tmp_path, contacts=True) as world:
        listing_id = await _published(
            world, clauses=[settlement_clause(), contact_clause()]
        )
        countered = await _countered(world, listing_id)

        world.composition.alkahest_blocker = _RULED_OUT

        await _refused_for_good(world, listing_id, countered, path, _WITHDRAWN)


@pytest.mark.parametrize("path", _PATHS)
async def test_a_narrowing_a_cycle_applied_refuses(tmp_path, path):
    async with _storefront(tmp_path, contacts=True) as world:
        listing_id = await _published(
            world, clauses=[settlement_clause(), contact_clause()]
        )
        countered = await _countered(world, listing_id)

        world.composition.alkahest_blocker = _RULED_OUT
        await _cycle(world)

        narrowed = await world.db.load_listing(listing_id=listing_id)
        assert narrowed["status"] == "open" and narrowed["accepted_escrows"] == []
        await _refused_for_good(world, listing_id, countered, path, _WITHDRAWN)


async def _restate_escrow(world: PublicationApp, listing_id: str, **changes: Any) -> None:
    """Change the stored accepted escrow, or release condition, and leave the
    listing's options as they are, so the escrow comparison alone decides."""
    listing = await world.db.load_listing(listing_id=listing_id)
    (escrow,) = listing["accepted_escrows"]
    if "demand_data" in changes:
        (demand,) = listing["demands"]
        await world.db.update_listing(
            listing_id=listing_id,
            demands=[{**demand, "demand_data": changes["demand_data"]}],
        )
        return
    await world.db.update_listing(
        listing_id=listing_id, accepted_escrows=[{**escrow, **changes}]
    )


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize(
    "changes, reasons",
    [
        (
            {"literal_fields": {"token": "0x" + "44" * 20}},
            ("escrow_field_mismatch", "escrow_field_mismatch"),
        ),
        (
            {"demand_data": {"recipient": "0x" + "55" * 20}},
            ("selected_demand_not_allowed", "release_condition_not_authorized"),
        ),
        (
            {"escrow_address": "0x" + "66" * 20},
            ("escrow_not_in_accepted_set", "accepted escrows"),
        ),
    ],
    ids=["token", "release-condition", "contract"],
)
async def test_a_changed_escrow_entry_refuses(world, path, changes, reasons):
    """Each path's own existing check of the escrow names the refusal: a
    round's on the buyer's counter, and the accepted terms' otherwise."""
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)

    await _restate_escrow(world, listing_id, **changes)

    on_round, on_terms = reasons
    await _refused_for_good(
        world, listing_id, countered, path,
        on_round if path == "counter" else on_terms,
    )


@pytest.mark.parametrize(
    "change, reason",
    [("removal", _CLOSED), ("ruling-out", _WITHDRAWN), ("marked", _CLOSED)],
)
async def test_an_opening_the_seller_would_accept_is_refused(tmp_path, change, reason):
    async with _storefront(tmp_path, contacts=True) as world:
        listing_id = await _published(
            world,
            hinted=change == "removal",
            clauses=[settlement_clause(), contact_clause()],
        )
        if change == "removal":
            world.pools[:] = [_pool({"settlements": []})]
            await world.client.admin_run_lifecycle_cycle("site-projections")
        elif change == "ruling-out":
            world.composition.alkahest_blocker = _RULED_OUT
        else:
            # A stop between the mark and the close leaves an open marked listing.
            binding = await world.db.load_listing_binding(listing_id=listing_id)
            await _store(world).raise_epoch(binding.derivation_key, close=True)

        with pytest.raises(StorefrontClientError) as refused:
            await _open(world, listing_id, amount=int(_LISTED))

        assert refused.value.status_code == 409
        assert reason in str(refused.value)
        assert _rows(
            world, "SELECT agreed_at FROM negotiation_threads WHERE agreed_at IS NOT NULL"
        ) == []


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


#: Every acceptance: the three over an open thread, and an accepted opening.
_ACCEPTANCES = (*_PATHS, "opening")


async def _accept(
    world: PublicationApp, listing_id: str, countered: dict | None, path: str
):
    if path == "opening":
        return await _open(world, listing_id, amount=int(_LISTED))
    return await _take(world, listing_id, countered, path)


def _agreements(world: PublicationApp) -> list:
    return _rows(
        world, "SELECT agreed_at FROM negotiation_threads WHERE agreed_at IS NOT NULL"
    )


@pytest.mark.parametrize("path", _ACCEPTANCES)
async def test_a_withdrawal_waits_until_the_agreed_terms_are_recorded(world, path):
    """The acceptance is judged first: the seller's close is granted the state
    lock only after the agreement is recorded."""
    listing_id = await _published(world)
    countered = None if path == "opening" else await _countered(world, listing_id)
    locks = container.resolved_listing_locks = _Watched()
    judging, release = asyncio.Event(), asyncio.Event()
    readiness = world.composition.readiness

    async def held_readiness(**kwargs):
        judging.set()
        await asyncio.wait_for(release.wait(), _BOUND)
        return await readiness(**kwargs)

    world.composition.readiness = held_readiness
    accepting = asyncio.create_task(_accept(world, listing_id, countered, path))
    await asyncio.wait_for(judging.wait(), _BOUND)
    world.composition.readiness = readiness
    agreed_as_granted: list[int] = []
    locks.entered = lambda: agreed_as_granted.append(len(_agreements(world)))
    locks.asked.clear()
    closing = asyncio.create_task(world.seller.close_listing(listing_id))
    await asyncio.wait_for(locks.asked.wait(), _BOUND)
    release.set()
    await asyncio.wait_for(accepting, _BOUND)
    await asyncio.wait_for(closing, _BOUND)

    assert agreed_as_granted[0] == 1
    assert (await world.db.load_listing(listing_id=listing_id))["status"] == "closed"


async def _while_waiting_to_record(
    world: PublicationApp, listing_id: str, countered: dict | None, path: str,
    change: Callable[[], Any],
) -> pytest.ExceptionInfo:
    """The refusal of an acceptance whose existing checks passed and which then
    waits for the state lock while ``change`` commits under it."""
    locks = container.resolved_listing_locks = _Watched()
    async with locks.state(listing_id):
        locks.asked.clear()
        accepting = asyncio.create_task(_accept(world, listing_id, countered, path))
        await asyncio.wait_for(locks.asked.wait(), _BOUND)
        await change()

    with pytest.raises(StorefrontClientError) as refused:
        await asyncio.wait_for(accepting, _BOUND)
    assert refused.value.status_code == 409
    assert _agreements(world) == []
    return refused


@pytest.mark.parametrize("path", _ACCEPTANCES)
async def test_an_acceptance_waits_for_a_withdrawal_and_is_refused(world, path):
    listing_id = await _published(world)
    countered = None if path == "opening" else await _countered(world, listing_id)

    refused = await _while_waiting_to_record(
        world, listing_id, countered, path,
        partial(
            world.db.update_listing,
            listing_id=listing_id, status="closed", closed_by="seller",
        ),
    )

    assert "listing_not_open" in str(refused.value)


async def _withdraw_options(world: PublicationApp, listing_id: str) -> None:
    await world.db.update_listing(listing_id=listing_id, settlement_options=[])


@pytest.mark.parametrize(
    "changes, reason",
    [
        (None, _WITHDRAWN),
        ({"literal_fields": {"token": "0x" + "44" * 20}}, "escrow_field_mismatch"),
        (
            {"demand_data": {"recipient": "0x" + "55" * 20}},
            "selected_demand_not_allowed",
        ),
        ({"escrow_address": "0x" + "66" * 20}, "not in listing's accepted_escrows"),
    ],
    ids=["option", "token", "release-condition", "contract"],
)
async def test_the_recorded_acceptance_matches_the_listing_as_then_stored(
    world, changes, reason
):
    """A change committed after the existing checks read the listing, and before
    the agreement is recorded, is refused by the guard's own comparison."""
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)
    change = (
        partial(_withdraw_options, world, listing_id) if changes is None
        else partial(_restate_escrow, world, listing_id, **changes)
    )

    refused = await _while_waiting_to_record(
        world, listing_id, countered, "accept", change
    )
    assert reason in str(refused.value)


async def _restate_option(
    world: PublicationApp, listing_id: str, change: Callable[[dict], None]
) -> None:
    """Restate the stored listing's Alkahest option and its escrow entry, under
    the option's new ID."""
    listing = await world.db.load_listing(listing_id=listing_id)
    option = json.loads(json.dumps(_alkahest_option(listing)))
    change(option)
    option.pop("option_id")
    option = {"option_id": derive_settlement_option_id(**option), **option}
    await world.db.update_listing(
        listing_id=listing_id,
        settlement_options=[option],
        accepted_escrows=[option["settlement"]["accepted_escrow"]],
    )


def _reprice_option(option: dict) -> None:
    option["price"]["rates"][0]["value"] = "250"
    option["settlement"]["accepted_escrow"]["rates"][0]["value"] = "250"


@pytest.mark.parametrize("mode", _MODES)
async def test_an_escrow_thread_naming_no_option_keeps_its_entrys_rate(tmp_path, mode):
    """The entry the proposal matches takes the opening entry's rates."""
    async with _storefront(tmp_path, mode=mode) as world:
        listing_id = await _published(world)
        countered = await _open(world, listing_id, selected=False)
        assert countered["action"] == "counter", countered
        await _republish(world, settlement_clause(rate="250"))

        await _later_round(world, countered)


@pytest.mark.parametrize("path", _PATHS)
async def test_an_option_repriced_after_the_continuation_resolved_is_accepted(
    world, path
):
    """The guard matches the counterpart in the listing as then stored."""
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)
    locks = container.resolved_listing_locks = _Watched()

    async with locks.state(listing_id):
        locks.asked.clear()
        accepting = asyncio.create_task(_accept(world, listing_id, countered, path))
        await asyncio.wait_for(locks.asked.wait(), _BOUND)
        await _restate_option(world, listing_id, _reprice_option)
    await asyncio.wait_for(accepting, _BOUND)

    assert _agreed(world, countered["negotiation_id"])[0] is not None


async def test_an_option_repriced_while_its_opening_is_decided_is_refused(world):
    """An opening is not yet an open negotiation: its selection is matched by ID."""
    listing_id = await _published(world)

    refused = await _while_waiting_to_record(
        world, listing_id, None, "opening",
        partial(_restate_option, world, listing_id, _reprice_option),
    )

    assert _WITHDRAWN in str(refused.value)


# -- a change of rates meeting an open negotiation, in both modes -------------

@contextlib.asynccontextmanager
async def _published_in(
    tmp_path, mode: str, *clauses: dict, contacts: bool = False
):
    """A storefront in ``mode`` and its one published listing under ``clauses``."""
    async with _storefront(tmp_path, contacts=contacts, mode=mode) as world:
        yield world, await _published(world, clauses=list(clauses) or None)


async def _republish(world: PublicationApp, *clauses: dict) -> None:
    """Publish ``clauses``, and see that the listing offers exactly their terms."""
    world.set_settlement_clauses(list(clauses))
    await _approve_change(world)
    (listing_id,) = await _listings(world)
    stored = await world.db.load_listing(listing_id=listing_id)
    offered = sorted(
        option["price"]["rates"][0]["value"]
        if option["settlement"]["schema"] == "alkahest.v1"
        else option["settlement"]["schema"]
        for option in stored["settlement_options"]
    )
    assert offered == sorted(
        clause["rate"] if clause["mechanism"] == "alkahest.v1" else clause["mechanism"]
        for clause in clauses
    )


async def _later_round(world: PublicationApp, countered: dict) -> None:
    """A further counter is decided against the opening's rate: midway to it
    from 96, where midway to 250 would be 173."""
    later = await _counter(world, countered, 96)
    assert (later["action"], later["proposal"]["fields"]["amount"]) == ("counter", "98")


@pytest.mark.parametrize("changes", ["once", "twice", "restart"])
@pytest.mark.parametrize("mode", _MODES)
async def test_an_open_negotiation_keeps_its_opening_rate(tmp_path, mode, changes):
    async with _published_in(tmp_path, mode) as (world, listing_id):
        countered = await _countered(world, listing_id)
        await _republish(world, settlement_clause(rate="250"))
        if changes == "twice":
            await _republish(world, settlement_clause(rate="400"))
        if changes != "restart":
            await _later_round(world, countered)
            return
    async with _storefront(tmp_path, mode=mode) as restarted:
        restarted.set_settlement_clauses([settlement_clause(rate="250")])
        restarted.pools.append(_pool())
        await restarted.client.admin_run_lifecycle_cycle("site-projections")
        stored = await restarted.db.load_listing(listing_id=listing_id)
        assert _alkahest_option(stored)["price"]["rates"][0]["value"] == "250"
        await _later_round(restarted, countered)


@pytest.mark.parametrize("mode", _MODES)
async def test_a_new_negotiation_is_priced_at_the_new_rate_once_it_takes_effect(
    tmp_path, mode
):
    async with _published_in(tmp_path, mode) as (world, listing_id):
        world.set_settlement_clauses([settlement_clause(rate="250")])
        if mode == "operator":
            for entry in _of(await _cycle(world), "awaiting_approval"):
                await _approve(world, entry)
            # Approved, and the loops held: the listing still offers the old rate.
            held = await _open(world, listing_id)
            assert held["proposal"]["fields"]["amount"] == "97"
        await _cycle(world)

        new = await _open(world, listing_id, amount=237)

        assert (new["action"], new["proposal"]["fields"]["amount"]) == (
            "counter", "243",
        )


@pytest.mark.parametrize("named_by", ["buyer", "administrator", "accept"])
@pytest.mark.parametrize("mode", _MODES)
async def test_the_amount_named_across_a_rate_change_is_the_one_agreed(
    tmp_path, mode, named_by
):
    """The new rate's amount named by the buyer and taken by the seller, another
    force-accepted, and the buyer's accept of the seller's last counter."""
    async with _published_in(tmp_path, mode) as (world, listing_id):
        countered = await _countered(world, listing_id)
        await _republish(world, settlement_clause(rate="250"))
        negotiation_id = countered["negotiation_id"]

        if named_by == "buyer":
            agreed, expected = await _counter(world, countered, 250), 250
            assert agreed["action"] == "accept", agreed
        elif named_by == "administrator":
            await world.client.force_accept_negotiation(
                listing_id, negotiation_id, amount=150
            )
            expected = 150
        else:
            await world.buyer.negotiate_continue(negotiation_id, action="accept")
            expected = 97

        agreed_at, price, _state = _agreed(world, negotiation_id)
        assert agreed_at is not None and int(price) == expected


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("mode", _MODES)
async def test_a_removed_option_refuses_a_thread_opened_on_it(tmp_path, mode, path):
    async with _published_in(
        tmp_path, mode, settlement_clause(), contact_clause(), contacts=True
    ) as (world, listing_id):
        countered = await _countered(world, listing_id)

        await _republish(world, contact_clause())

        await _refused_for_good(world, listing_id, countered, path, _WITHDRAWN)


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("change", ["closed", "ruled-out"])
async def test_a_repriced_thread_is_refused_what_no_cycle_has_applied(
    tmp_path, change, path
):
    """``operator`` mode alone judges a close and a ruling-out at acceptance."""
    async with _published_in(
        tmp_path, "operator", settlement_clause(), contact_clause(), contacts=True
    ) as (world, listing_id):
        countered = await _countered(world, listing_id)
        await _republish(world, settlement_clause(rate="250"), contact_clause())

        if change == "closed":
            await world.seller.close_listing(listing_id)
        else:
            world.composition.alkahest_blocker = _RULED_OUT

        await _refused_for_good(
            world, listing_id, countered, path,
            "listing_not_open" if change == "closed" else _WITHDRAWN,
        )


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("mode", _MODES)
async def test_withdrawing_an_option_of_other_terms_refuses_nothing(
    tmp_path, mode, path
):
    async with _published_in(
        tmp_path, mode, settlement_clause(), contact_clause(), contacts=True
    ) as (world, listing_id):
        countered = await _countered(world, listing_id)

        await _republish(world, settlement_clause(rate="250"))
        await _take(world, listing_id, countered, path)

        assert _agreed(world, countered["negotiation_id"])[0] is not None


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize("mode", _MODES)
async def test_withdrawing_a_repriced_options_rate_only_sibling_refuses(
    tmp_path, mode, path
):
    async with _published_in(
        tmp_path, mode, settlement_clause(), settlement_clause(rate="200")
    ) as (world, listing_id):
        countered = await _countered(world, listing_id, rate=_LISTED)

        await _republish(world, settlement_clause(rate="300"))

        await _refused_for_good(world, listing_id, countered, path, _WITHDRAWN)


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize(
    "after", [("200",), ("300", "400")],
    ids=["selected-removed-beside-a-sibling", "both-repriced"],
)
@pytest.mark.parametrize("mode", _MODES)
async def test_options_differing_in_rate_alone_cannot_be_told_apart(
    tmp_path, mode, after, path
):
    async with _published_in(
        tmp_path, mode, settlement_clause(), settlement_clause(rate="200")
    ) as (world, listing_id):
        countered = await _countered(world, listing_id, rate=_LISTED)

        await _republish(world, *(settlement_clause(rate=rate) for rate in after))

        await _refused_for_good(world, listing_id, countered, path, _WITHDRAWN)


def _set(*path_and_value: Any) -> Callable[[dict], None]:
    def change(option: dict) -> None:
        *path, key, value = path_and_value
        target = option
        for part in path:
            target = target[part]
        target[key] = value

    return change


def _per_day(option: dict) -> None:
    option["price"]["rates"][0]["per"] = "day"
    option["settlement"]["accepted_escrow"]["rates"][0]["per"] = "day"


@pytest.mark.parametrize("path", _PATHS)
@pytest.mark.parametrize(
    "change",
    [
        _set("settlement", "payee_account", "acct_other"),
        _set("settlement", "setup_amount", "5"),
        _set("price", "asset", "0x" + "99" * 20),
        _per_day,
        _set("lifecycle", {"cancel": "buyer"}),
    ],
    ids=["payee", "setup-amount", "asset", "unit", "lifecycle"],
)
@pytest.mark.parametrize("mode", _MODES)
async def test_an_option_changed_beyond_its_rate_refuses(tmp_path, mode, change, path):
    async with _published_in(tmp_path, mode) as (world, listing_id):
        countered = await _countered(world, listing_id)

        await _restate_option(world, listing_id, change)

        await _refused_for_good(world, listing_id, countered, path, _WITHDRAWN)


@pytest.mark.parametrize("mode", _MODES)
async def test_an_accepted_rental_is_unchanged_by_a_later_rate_change(tmp_path, mode):
    with replaced_setting("capacity.publication_approval", mode):
        async with recurring_world(tmp_path) as world, settlement(world) as settled:
            app = world.app
            await _approve_change(app)
            (listing,) = (await _listings(app)).values()
            option = _on_demand(listing)
            negotiation_id, data = await _rented(app, listing, option)
            agreed = await app.db.load_negotiation_thread_row(
                negotiation_id=negotiation_id
            )

            repriced = clauses()
            repriced[2] = {**repriced[2], "rate": "5"}
            app.set_settlement_clauses(repriced)
            await _approve_change(app)

            (current,) = (await _listings(app)).values()
            assert option["option_id"] not in {
                item["option_id"] for item in current["settlement_options"]
            }
            after = await app.db.load_negotiation_thread_row(
                negotiation_id=negotiation_id
            )
            assert after["agreement_bytes"] == agreed["agreement_bytes"]
            await _delivered_and_ended(app, settled, negotiation_id, data)


# -- what the guard leaves alone ----------------------------------------------


@pytest.mark.parametrize("path", _PATHS)
async def test_an_escrow_entrys_rate_alone_refuses_nothing(world, path):
    """The entry's rate changes and the option the buyer selected does not: the
    seller's countered amount and the proposal's pinned rate are what is
    agreed."""
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)

    await _restate_escrow(
        world, listing_id,
        rates=[{"field": "amount", "per": "hour", "value": "250"}],
    )
    await _take(world, listing_id, countered, path)

    agreed_at, price, _state = _agreed(world, countered["negotiation_id"])
    assert agreed_at is not None
    # A further counter names the listed amount; the other paths take the
    # seller's counter.
    assert int(price) == int(
        _LISTED if path == "counter" else countered["proposal"]["fields"]["amount"]
    )
    ((data,),) = _rows(
        world,
        "SELECT settlement_data FROM negotiation_threads WHERE negotiation_id = "
        f"'{countered['negotiation_id']}'",
    )
    assert '"value": "100"' in data or '"value":"100"' in data


async def _pending_change(world: PublicationApp) -> None:
    world.set_settlement_clauses([settlement_clause(rate="250")])
    assert _of(await _cycle(world), "awaiting_approval")


async def _unknown_mechanism(world: PublicationApp) -> None:
    world.composition.alkahest_blocker = _UNREACHED


async def _unreadable_settlements(world: PublicationApp) -> None:
    world.pools[:] = [_pool({"settlements": "unreadable"})]
    await world.client.admin_run_lifecycle_cycle("site-projections")


async def _unreadable_declaration(world: PublicationApp) -> None:
    world.pools[:] = [_pool(capacity={"gpu_count": "unreadable"})]
    await world.client.admin_run_lifecycle_cycle("site-projections")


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
async def test_a_hold_or_pending_change_refuses_nothing(world, change, hinted, path):
    listing_id = await _published(world, hinted=hinted)
    countered = await _countered(world, listing_id)

    await change(world)
    await _take(world, listing_id, countered, path)

    assert _agreed(world, countered["negotiation_id"])[0] is not None


async def test_an_unreadable_declaration_is_left_to_the_source_check(world):
    """The guard reads no availability, so the listing-source check refuses on
    its own ground and reason."""
    listing_id = await _published(world)
    countered = await _countered(world, listing_id)

    await _unreadable_declaration(world)

    with pytest.raises(StorefrontClientError) as refused:
        await _take(world, listing_id, countered, "accept")
    assert "no_matching_declaration" in str(refused.value)


async def test_automatic_mode_accepts_a_thread_as_without_approval(tmp_path):
    """Without the guard, a thread opened before a close is accepted."""
    async with publication_app(
        tmp_path, negotiation=True,
        mechanism_fulfillment=_UNBACKED_PUBLISHABLE,
    ) as world:
        world.pools.append(_pool())
        await _cycle(world)
        (listing_id,) = await _listings(world)
        countered = await _countered(world, listing_id)

        await world.seller.close_listing(listing_id)
        await _take(world, listing_id, countered, "accept")

        assert _agreed(world, countered["negotiation_id"])[0] is not None


async def _rented(app: PublicationApp, listing: dict, option: dict) -> tuple:
    """An on-demand rental accepted at the listed rate, and its settlement data."""
    reply = await app.buyer.negotiate_new(
        listing_id=listing["listing_id"],
        # One period at the clause's 2.5 an hour, in base units.
        initial_amount=625_000,
        provision_terms=make_vm_provision_terms(
            duration_seconds=3600, ssh_public_key="ssh-ed25519 test",
        ).model_dump(mode="json"),
        settlement_selection={
            "option_id": option["option_id"],
            "expiration_unix": 2_147_483_647,
            "settlement": {"schema": MECHANISM, "payer_account": PAYER},
        },
        selection_only=True,
    )
    assert reply["action"] == "accept", reply
    negotiation_id = reply["agreement"]["negotiation_id"]
    thread = await app.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
    raw = thread["settlement_data"]
    return negotiation_id, PaymentSettlementData.parse(
        json.loads(raw) if isinstance(raw, str) else raw
    )


async def _delivered_and_ended(
    app: PublicationApp, settled: Any, negotiation_id: str, data: Any
) -> None:
    """The accepted rental is delivered, and the buyer's stop at the payment
    authority ends it at a servicing pass."""
    approve(settled, data)
    await app.buyer.settle_agreement(negotiation_id)
    await settled.delivered(negotiation_id)
    settled.payments.observed_at = int(time.time())
    settled.payments.engine.submit(data.transaction_id, {
        "account": PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
    })
    await app.client.admin_run_lifecycle_cycle("deal-servicing")
    read = await settled.buyer_lifecycle.read(negotiation_id)
    assert read.delivery.recorded_end.cause == "payer"
    with transaction(app.db.db_path) as conn:
        assert EndSession(conn).read(negotiation_id).available_at is not None


def _unread_registry(composition: Any) -> None:
    """One registry whose recommended authorities the storefront has not read."""
    disputes = composition.disputes

    class _Unread:
        config = SimpleNamespace(use_registry_dispute_authorities=True)

        def __getattr__(self, name):
            return getattr(disputes, name)

        def unread_registries(self):
            return [SimpleNamespace(public=lambda: {"url": "http://registry.invalid"})]

    # The real composition is frozen; the stand-in replaces its dispute policy.
    object.__setattr__(composition, "disputes", _Unread())


async def test_an_accepted_rental_outlives_its_option_and_listing(tmp_path):
    """An unread registry refuses nothing at the approved terms. The accepted
    rental is then delivered, serviced and ended after its listing's close and
    its option's withdrawal."""
    with replaced_setting("capacity.publication_approval", "operator"):
        async with recurring_world(tmp_path) as world, settlement(world) as settled:
            app = world.app
            for entry in _of(await _cycle(app), "awaiting_approval"):
                await _approve(app, entry)
            await _cycle(app)
            (listing,) = (await _listings(app)).values()
            option = _on_demand(listing)
            _unread_registry(app.composition)

            negotiation_id, data = await _rented(app, listing, option)

            world.declare(frozenset({"charged"}))
            await _cycle(app)
            (narrowed,) = (await _listings(app)).values()
            assert option["option_id"] not in {
                item["option_id"] for item in narrowed["settlement_options"]
            }
            await app.seller.close_listing(listing["listing_id"])
            assert await _listings(app) == {}
            await _delivered_and_ended(app, settled, negotiation_id, data)
            assert await _listings(app) == {}


# -- a seller's resume and reopen ----------------------------------------------


async def _paused(world: PublicationApp, listing_id: str) -> None:
    await world.client.pause_listing(listing_id)
    world.registries.sent.clear()


async def _closed_by_resume(world: PublicationApp, listing_id: str) -> None:
    with pytest.raises(StorefrontClientError) as refused:
        await world.client.resume_listing(listing_id)
    assert refused.value.status_code == 409
    assert "listing_closed_by_reconciliation" in str(refused.value)


async def _reopened_on_fresh_approval(
    world: PublicationApp, listing_id: str
) -> None:
    """A cycle leaves the listing closed until its terms are approved again."""
    awaiting = _of(await _cycle(world), "awaiting_approval")
    assert awaiting
    assert (await world.db.load_listing(listing_id=listing_id))["status"] == "closed"
    for entry in awaiting:
        await _approve(world, entry)
    await _cycle(world)
    assert (await world.db.load_listing(listing_id=listing_id))["status"] == "open"


def _sent_open(world: PublicationApp, listing_id: str) -> list:
    return [
        body for op, _url, listing, body in world.registries.sent
        if listing == listing_id and (op == "publish" or body.get("status") == "open")
    ]


@pytest.mark.parametrize(
    "state", ["open", "paused", "unknown-first-outcome", "seller-closed"]
)
async def test_a_resume_withdraws_a_ruled_out_option_before_sending(tmp_path, state):
    async with _storefront(tmp_path, contacts=True) as world:
        listing_id = await _published(
            world, clauses=[settlement_clause(), contact_clause()]
        )
        if state == "seller-closed":
            await world.seller.close_listing(listing_id)
        elif state in ("paused", "unknown-first-outcome"):
            await _paused(world, listing_id)
        if state == "unknown-first-outcome":
            _forget_outcome(world, listing_id)
        world.registries.sent.clear()
        key = (await world.db.load_listing_binding(listing_id=listing_id)).derivation_key
        before = (await _store(world).withdrawal(key)).epoch
        world.composition.alkahest_blocker = _RULED_OUT

        await world.client.resume_listing(listing_id)

        listing = await world.db.load_listing(listing_id=listing_id)
        assert listing["status"] == "open" and listing["accepted_escrows"] == []
        assert (await _store(world).withdrawal(key)).epoch == before + 1
        sent = _sent_open(world, listing_id)
        assert sent
        assert all(not body.get("accepted_escrows") for body in sent)


@pytest.mark.parametrize(
    "state", ["paused", "unknown-first-outcome", "seller-closed"]
)
async def test_a_resume_meeting_a_removal_is_refused_and_sends_no_term(tmp_path, state):
    async with _storefront(tmp_path) as world:
        listing_id = await _published(world, hinted=True)
        key = (await world.db.load_listing_binding(listing_id=listing_id)).derivation_key
        if state == "seller-closed":
            await world.seller.close_listing(listing_id)
        else:
            await _paused(world, listing_id)
        if state == "unknown-first-outcome":
            _forget_outcome(world, listing_id)
        world.registries.sent.clear()
        world.pools[:] = [_pool({"settlements": []})]
        await world.client.admin_run_lifecycle_cycle("site-projections")

        await _closed_by_resume(world, listing_id)

        listing = await world.db.load_listing(listing_id=listing_id)
        assert (listing["status"], listing["closed_by"]) == ("closed", "reconciliation")
        assert (await _store(world).withdrawal(key)).closed
        assert _sent_open(world, listing_id) == []
        # Its close alone is sent.
        assert {
            body.get("status") for _op, _url, listing, body in world.registries.sent
            if listing == listing_id
        } == {"closed"}
        # The cycle, not the seller's resume, reopens it, on a fresh approval.
        await _closed_by_resume(world, listing_id)
        world.pools[:] = [_pool({"settlements": [settlement_clause()]})]
        await _reopened_on_fresh_approval(world, listing_id)


class _HeldBeforeReopen(ListingLocks):
    """Holds the second request for a listing's state lock, before it is
    granted, until ``release``: a resume asks once to be judged and again to
    reopen."""

    def __init__(self) -> None:
        super().__init__()
        self.requests = 0
        self.reached = asyncio.Event()
        self.release = asyncio.Event()

    @contextlib.asynccontextmanager
    async def state(self, listing_id: str):
        self.requests += 1
        if self.requests == 2:
            self.reached.set()
            await asyncio.wait_for(self.release.wait(), _BOUND)
        async with super().state(listing_id):
            yield


async def test_a_reopen_judged_before_a_withdrawal_is_refused_and_sends_no_term(
    tmp_path,
):
    async with _storefront(tmp_path) as world:
        listing_id = await _published(world, hinted=True)
        key = (await world.db.load_listing_binding(listing_id=listing_id)).derivation_key
        await world.seller.close_listing(listing_id)
        world.registries.sent.clear()
        locks = container.resolved_listing_locks = _HeldBeforeReopen()
        first = asyncio.create_task(_closed_by_resume(world, listing_id))
        await asyncio.wait_for(locks.reached.wait(), _BOUND)

        world.pools[:] = [_pool({"settlements": []})]
        await world.client.admin_run_lifecycle_cycle("site-projections")
        await _closed_by_resume(world, listing_id)
        locks.release.set()
        await asyncio.wait_for(first, _BOUND)

        listing = await world.db.load_listing(listing_id=listing_id)
        assert (listing["status"], listing["closed_by"]) == ("closed", "reconciliation")
        assert (await _store(world).withdrawal(key)).closed
        assert _sent_open(world, listing_id) == []


def _forget_outcome(world: PublicationApp, listing_id: str) -> None:
    """Leave the listing's first publication with no known answer."""
    with sqlite3.connect(world.db.db_path) as conn:
        conn.execute(
            "UPDATE publications SET status = 'failed' WHERE listing_id = ?",
            (listing_id,),
        )
        conn.execute(
            "DELETE FROM publication_acceptances WHERE listing_id = ?", (listing_id,)
        )


async def test_a_resume_publishes_a_withheld_listing_at_its_permitted_terms(world):
    listing_id = await _published(world)
    await _paused(world, listing_id)
    _forget_outcome(world, listing_id)

    await world.client.resume_listing(listing_id)

    assert _sent_open(world, listing_id)
    assert (await world.db.load_listing(listing_id=listing_id))["paused"] in (0, False)


async def test_a_seller_closed_listing_marked_closed_returns_to_the_cycle(world):
    """A withdrawal's mark outlives a seller's close, and only a cycle lifts it:
    the seller's reopen hands the listing back to reconciliation."""
    listing_id = await _published(world)
    key = (await world.db.load_listing_binding(listing_id=listing_id)).derivation_key
    await world.seller.close_listing(listing_id)
    await _store(world).raise_epoch(key, close=True)
    world.registries.sent.clear()

    await _closed_by_resume(world, listing_id)

    listing = await world.db.load_listing(listing_id=listing_id)
    assert (listing["status"], listing["closed_by"]) == ("closed", "reconciliation")
    assert _sent_open(world, listing_id) == []
    await _reopened_on_fresh_approval(world, listing_id)
    assert not (await _store(world).withdrawal(key)).closed


async def test_automatic_mode_resumes_as_without_approval(tmp_path):
    async with publication_app(
        tmp_path, negotiation=True, mechanism_fulfillment=_UNBACKED_PUBLISHABLE
    ) as world:
        world.pools.append(_pool())
        await _cycle(world)
        (listing_id,) = await _listings(world)
        await _paused(world, listing_id)
        world.composition.alkahest_blocker = _RULED_OUT

        await world.client.resume_listing(listing_id)

        listing = await world.db.load_listing(listing_id=listing_id)
        assert listing["accepted_escrows"] and _sent_open(world, listing_id)


# -- a cycle's reopen decided before a resume's withdrawal ----------------------


async def test_a_reopen_decided_before_a_withdrawal_is_given_up(world):
    """Another path withdraws the key after the cycle decides to reopen and
    before it writes the reopen: the listing stays closed and marked."""
    listing_id = await _published(world)
    key = (await world.db.load_listing_binding(listing_id=listing_id)).derivation_key
    enabled = world.pools[0]
    world.pools[:] = [_pool(enabled=False)]
    await _cycle(world)
    assert await _listings(world) == {}
    world.pools[:] = [enabled]
    write = world.db.update_listing

    async def withdrawing_write(**changes):
        """The refresh the cycle writes between its decision and its reopen."""
        world.db.update_listing = write
        await _store(world).raise_epoch(key, close=True)
        await write(**changes)

    world.db.update_listing = withdrawing_write

    report = await _cycle(world)

    assert await _listings(world) == {}
    assert (await _store(world).withdrawal(key)).closed
    assert [item["reason"] for item in _of(report, "hold")] == ["withdrawn_during_cycle"]
    assert _of(report, "reopen") == []
