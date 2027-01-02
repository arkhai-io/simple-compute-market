"""The introduction routes' exact retry and early end on the VM storefront.

Every exact retry of an introduction start, read or end runs the route again
under current authorization, and none of their answers is recorded, so no
contact is kept for replay;
either party may end a revealed introduction for both. Every request goes
through the storefront's client, signed by the party it is from.
"""

from __future__ import annotations

import sqlite3

import injected_time
import pytest
from market_contact_exchange import INTRODUCTION_PAYLOADS_DELETED
from market_contact_exchange_storefront import INTRODUCTION_NOT_REVEALED
from market_identity import Ed25519Signer
from vm_storefront_client import RefusalError, request_identity

from tests.admission import client_of
from tests.introduction_deals import (
    BUYER_CONTACT,
    CONTACT_PUBLISHABLE,
    accept_introduction,
    deleted_at,
    offer_introduction,
    publish,
    reveal,
)
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.publication_app import SITE, SITE_CONTACTS, pool, publication_app

pytestmark = pytest.mark.asyncio

#: A principal that is neither party to any deal the storefront accepted.
OUTSIDER_SIGNER = Ed25519Signer(b"\x75" * 32)


@pytest.fixture
async def world(tmp_path):
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: SITE_CONTACTS[SITE]},
    ) as app:
        app.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(app, SITE, "broker-a")
        yield app


def _reservations(db_path: str) -> dict[str, tuple[str, bytes | None]]:
    """Every reservation the storefront's admission core holds, by request
    identity: how its exact retry is resolved and the response body it recorded."""
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT request_id, resolution, outcome_body FROM authenticated_request_replay"
        ).fetchall()
    return {request_id: (resolution, body) for request_id, resolution, body in rows}


def _repeatable(request_id: str) -> dict[str, str]:
    """One request's identity, for the calls that send it again exactly."""
    return request_identity(request_id=request_id, origin=injected_time.now())


def _custody_rows(db_path: str, obligation_ref: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM custody_introductions WHERE introduction_id=?",
            (obligation_ref,),
        ).fetchone()[0]


async def _revealed(world) -> tuple[str, str]:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    await reveal(world.buyer, negotiation_id, obligation_ref)
    return negotiation_id, obligation_ref


async def test_an_exact_retry_of_a_read_after_redaction_answers_the_deleted_outcome(
    world,
) -> None:
    _, obligation_ref = await _revealed(world)
    once = _repeatable("read-1")
    first = await world.buyer.read_introduction(obligation_ref, _headers=once)
    deleted = await world.client.delete_introduction_payloads(obligation_ref)
    with pytest.raises(RefusalError) as retried:
        await world.buyer.read_introduction(obligation_ref, _headers=once)

    assert first.counterparty_contact == SITE_CONTACTS[SITE]
    assert deleted_at(retried.value) == deleted.payloads_deleted_at


async def test_a_reveal_is_reserved_with_no_answer_recorded(world) -> None:
    """The start's, the buyer's read's and the seller's read's reservations
    re-run on an exact retry and record no answer, so the replay table holds no
    contact of either party."""
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    started = await reveal(world.buyer, negotiation_id, obligation_ref, headers=_repeatable("start-1"))
    read = await world.buyer.read_introduction(obligation_ref, _headers=_repeatable("read-1"))
    seller_read = await world.seller.read_introduction(
        obligation_ref, _headers=_repeatable("seller-read-1")
    )

    assert started.counterparty_contact == read.counterparty_contact == SITE_CONTACTS[SITE]
    assert seller_read.counterparty_contact == BUYER_CONTACT
    reservations = _reservations(world.db.db_path)
    for request_id in ("start-1", "read-1", "seller-read-1"):
        assert reservations[request_id] == ("rerun", None)
    every_row = repr(sorted(reservations.items()))
    for contact in (BUYER_CONTACT, SITE_CONTACTS[SITE]):
        for value in contact.values():
            assert value not in every_row


async def test_a_completed_start_repeated_after_the_seller_contact_changes_answers_its_reveal(
    tmp_path,
) -> None:
    """A storefront restarted with the site's contact changed answers an exact
    retry and a new start of a completed reveal with the contact revealed, not
    the one configured now."""
    once = _repeatable("start-1")
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: SITE_CONTACTS[SITE]},
    ) as first_app:
        first_app.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(first_app, SITE, "broker-a")
        listing = (await publish(first_app))["broker-a"]
        negotiation_id, obligation_ref = await accept_introduction(first_app, listing)
        started = await reveal(first_app.buyer, negotiation_id, obligation_ref, headers=once)

    rotated = {"email": "rotated@example.com"}
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: rotated},
    ) as restarted:
        retried = await reveal(restarted.buyer, negotiation_id, obligation_ref, headers=once)
        repeated = await reveal(restarted.buyer, negotiation_id, obligation_ref)

    assert started.counterparty_contact == SITE_CONTACTS[SITE]
    assert retried == started
    assert repeated.counterparty_contact == SITE_CONTACTS[SITE]


async def test_the_buyers_end_redacts_for_both_parties_and_repeats_converge(world) -> None:
    negotiation_id, obligation_ref = await _revealed(world)
    end = {"negotiation_id": negotiation_id}
    ended = await world.buyer.end_introduction(obligation_ref, end)
    with pytest.raises(RefusalError) as buyer_read:
        await world.buyer.read_introduction(obligation_ref)
    with pytest.raises(RefusalError) as seller_read:
        await world.seller.read_introduction(obligation_ref)
    again = await world.buyer.end_introduction(obligation_ref, end)
    by_seller = await world.seller.end_introduction(obligation_ref, end)

    assert ended.code == INTRODUCTION_PAYLOADS_DELETED
    assert again == ended
    assert by_seller == ended
    assert deleted_at(buyer_read.value) == ended.payloads_deleted_at
    assert deleted_at(seller_read.value) == ended.payloads_deleted_at
    record = await world.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at == ended.payloads_deleted_at
    assert (record.buyer_contact, record.seller_contact) == ({}, {})


async def test_a_principal_who_is_neither_party_cannot_end_an_introduction(world) -> None:
    negotiation_id, obligation_ref = await _revealed(world)
    publisher = TEST_MARKETPLACE_SIGNER.identity
    async with client_of(world.app, OUTSIDER_SIGNER, "buyer", publisher=publisher) as outsider:
        with pytest.raises(RefusalError) as refused:
            await outsider.end_introduction(obligation_ref, {"negotiation_id": negotiation_id})
    read = await world.buyer.read_introduction(obligation_ref)

    assert refused.value.status == 403
    assert read.counterparty_contact == SITE_CONTACTS[SITE]
    record = await world.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at is None
    assert record.buyer_contact == BUYER_CONTACT


async def test_ending_an_introduction_never_revealed_persists_nothing(world) -> None:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    end = {"negotiation_id": negotiation_id}
    with pytest.raises(RefusalError) as by_buyer:
        await world.buyer.end_introduction(obligation_ref, end)
    with pytest.raises(RefusalError) as by_seller:
        await world.seller.end_introduction(obligation_ref, end)
    assert _custody_rows(world.db.db_path, obligation_ref) == 0
    assert await world.composition.repository.load_settlement_obligation(obligation_ref) is None
    revealed = await reveal(world.buyer, negotiation_id, obligation_ref)

    for refused in (by_buyer.value, by_seller.value):
        assert refused.status == 409
        assert refused.body["detail"]["code"] == INTRODUCTION_NOT_REVEALED
    assert revealed.counterparty_contact == SITE_CONTACTS[SITE]
