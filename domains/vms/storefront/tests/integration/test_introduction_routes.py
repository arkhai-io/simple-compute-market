"""The introduction routes' exact retry and early end on the VM storefront.

Every exact retry of an introduction start, read or end runs the route again
under current authorization, and none of their answers is recorded, so no
contact is kept for replay;
either party may end a revealed introduction for both. Every request goes
through the contact-exchange kit's clients: the buyer's through its buyer
client over the sync storefront client the buyer's commands sign with, an exact
retry repeating its request identity on one instance; the seller's through its
seller client; the operator's deletion through its admin client.
"""

from __future__ import annotations

import sqlite3

import httpx
import pytest
from market_contact_exchange import (
    INTRODUCTION_PAYLOADS_DELETED,
    IntroductionAdminClient,
    IntroductionPayloadsDeleted,
    IntroductionSellerClient,
    SyncIntroductionBuyerClient,
)
from market_contact_exchange_storefront import INTRODUCTION_NOT_REVEALED
from market_identity import Ed25519Signer, TrustedIdentitySet
from storefront_client import StorefrontClientError, SyncStorefrontClient

from tests.introduction_deals import (
    BUYER_CONTACT,
    CONTACT_PUBLISHABLE,
    accept_introduction,
    buyer_introductions,
    offer_introduction,
    publish,
)
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.loopback import serving
from tests.publication_app import BUYER_SIGNER, SITE, SITE_CONTACTS, pool, publication_app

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


class _FollowingTransport(httpx.BaseTransport):
    """Sends each request to the storefront serving now, so one client -- with
    the request identities and origins it remembers -- outlives a storefront's
    restart, as a buyer's process does. A storefront request's signature covers
    no host, so the request is the one the client signed."""

    def __init__(self) -> None:
        self.base_url = ""
        self._http = httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        target = httpx.URL(self.base_url)
        request.url = request.url.copy_with(
            scheme=target.scheme, host=target.host, port=target.port
        )
        return self._http.handle_request(request)

    def close(self) -> None:
        self._http.close()


def _custody_rows(db_path: str, obligation_ref: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM custody_introductions WHERE introduction_id=?",
            (obligation_ref,),
        ).fetchone()[0]


async def _revealed(world, base_url: str) -> tuple[str, str]:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    buyer_introductions(base_url).start_introduction(
        obligation_ref, negotiation_id=negotiation_id, contact_payload=BUYER_CONTACT
    )
    return negotiation_id, obligation_ref


async def test_an_exact_retry_of_a_read_after_redaction_answers_the_deleted_outcome(
    world,
) -> None:
    with serving(world.app) as base_url:
        _, obligation_ref = await _revealed(world, base_url)
        buyer = buyer_introductions(base_url)
        first = buyer.read_introduction(obligation_ref, request_id="read-1")
        deleted = await IntroductionAdminClient(world.client).delete_introduction_payloads(
            obligation_ref
        )
        with pytest.raises(IntroductionPayloadsDeleted) as retried:
            buyer.read_introduction(obligation_ref, request_id="read-1")

    assert first.counterparty_contact == SITE_CONTACTS[SITE]
    assert retried.value.payloads_deleted_at == deleted.payloads_deleted_at
    assert retried.value.__cause__.status_code == 410
    assert retried.value.__cause__.body["detail"] == {
        "code": INTRODUCTION_PAYLOADS_DELETED,
        "payloads_deleted_at": deleted.payloads_deleted_at,
    }


async def test_a_reveal_is_reserved_with_no_answer_recorded(world) -> None:
    """The start's, the buyer's read's and the seller's read's reservations
    re-run on an exact retry and record no answer, so the replay table holds no
    contact of either party."""
    with serving(world.app) as base_url:
        listing = (await publish(world))["broker-a"]
        negotiation_id, obligation_ref = await accept_introduction(world, listing)
        buyer = buyer_introductions(base_url)
        started = buyer.start_introduction(
            obligation_ref,
            negotiation_id=negotiation_id,
            contact_payload=BUYER_CONTACT,
            request_id="start-1",
        )
        read = buyer.read_introduction(obligation_ref, request_id="read-1")
    seller_read = await IntroductionSellerClient(world.seller).read_introduction(
        obligation_ref, request_id="seller-read-1"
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
    following = _FollowingTransport()
    buyer = SyncIntroductionBuyerClient(
        SyncStorefrontClient(
            "http://storefront",
            signer=BUYER_SIGNER,
            caller_role="buyer",
            expected_publishers=TrustedIdentitySet(
                identities=(TEST_MARKETPLACE_SIGNER.identity,)
            ),
            transport=following,
        )
    )
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: SITE_CONTACTS[SITE]},
    ) as first_app:
        first_app.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(first_app, SITE, "broker-a")
        with serving(first_app.app) as base_url:
            following.base_url = base_url
            listing = (await publish(first_app))["broker-a"]
            negotiation_id, obligation_ref = await accept_introduction(first_app, listing)
            started = buyer.start_introduction(
                obligation_ref,
                negotiation_id=negotiation_id,
                contact_payload=BUYER_CONTACT,
                request_id="start-1",
            )

    rotated = {"email": "rotated@example.com"}
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: rotated},
    ) as restarted:
        with serving(restarted.app) as base_url:
            # The restarted storefront listens elsewhere; the buyer's client
            # follows it and repeats the request under its identity and first
            # origin.
            following.base_url = base_url
            retried = buyer.start_introduction(
                obligation_ref,
                negotiation_id=negotiation_id,
                contact_payload=BUYER_CONTACT,
                request_id="start-1",
            )
            repeated = buyer.start_introduction(
                obligation_ref, negotiation_id=negotiation_id, contact_payload=BUYER_CONTACT
            )

    assert started.counterparty_contact == SITE_CONTACTS[SITE]
    assert retried == started
    assert repeated.counterparty_contact == SITE_CONTACTS[SITE]


async def test_the_buyers_end_redacts_for_both_parties_and_repeats_converge(world) -> None:
    with serving(world.app) as base_url:
        negotiation_id, obligation_ref = await _revealed(world, base_url)
        buyer = buyer_introductions(base_url)
        ended = buyer.end_introduction(obligation_ref, negotiation_id=negotiation_id)
        with pytest.raises(IntroductionPayloadsDeleted) as buyer_read:
            buyer.read_introduction(obligation_ref)
        seller = IntroductionSellerClient(world.seller)
        with pytest.raises(IntroductionPayloadsDeleted) as seller_read:
            await seller.read_introduction(obligation_ref)
        again = buyer.end_introduction(obligation_ref, negotiation_id=negotiation_id)
        by_seller = await seller.end_introduction(
            obligation_ref, negotiation_id=negotiation_id
        )

    assert ended.code == INTRODUCTION_PAYLOADS_DELETED
    assert again == ended
    assert by_seller == ended
    assert buyer_read.value.payloads_deleted_at == ended.payloads_deleted_at
    assert seller_read.value.payloads_deleted_at == ended.payloads_deleted_at
    assert seller_read.value.__cause__.status_code == 410
    record = await world.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at == ended.payloads_deleted_at
    assert (record.buyer_contact, record.seller_contact) == ({}, {})


async def test_a_principal_who_is_neither_party_cannot_end_an_introduction(world) -> None:
    with serving(world.app) as base_url:
        negotiation_id, obligation_ref = await _revealed(world, base_url)
        outsider = buyer_introductions(base_url, signer=OUTSIDER_SIGNER)
        with pytest.raises(StorefrontClientError) as refused:
            outsider.end_introduction(obligation_ref, negotiation_id=negotiation_id)
        read = buyer_introductions(base_url).read_introduction(obligation_ref)

    assert refused.value.status_code == 403
    assert read.counterparty_contact == SITE_CONTACTS[SITE]
    record = await world.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at is None
    assert record.buyer_contact == BUYER_CONTACT


async def test_ending_an_introduction_never_revealed_persists_nothing(world) -> None:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    with serving(world.app) as base_url:
        buyer = buyer_introductions(base_url)
        with pytest.raises(StorefrontClientError) as by_buyer:
            buyer.end_introduction(obligation_ref, negotiation_id=negotiation_id)
        with pytest.raises(StorefrontClientError) as by_seller:
            await IntroductionSellerClient(world.seller).end_introduction(
                obligation_ref, negotiation_id=negotiation_id
            )
        assert _custody_rows(world.db.db_path, obligation_ref) == 0
        assert (
            await world.composition.repository.load_settlement_obligation(obligation_ref)
            is None
        )
        revealed = buyer.start_introduction(
            obligation_ref, negotiation_id=negotiation_id, contact_payload=BUYER_CONTACT
        )

    assert by_buyer.value.status_code == 409
    assert by_buyer.value.body["detail"]["code"] == INTRODUCTION_NOT_REVEALED
    assert by_seller.value.status_code == 409
    assert INTRODUCTION_NOT_REVEALED in str(by_seller.value)
    assert revealed.counterparty_contact == SITE_CONTACTS[SITE]
