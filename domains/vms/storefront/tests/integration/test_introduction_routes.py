"""The introduction routes' exact retry and early end on the VM storefront.

Every exact retry of an introduction start, read or end runs the route again
under current authorization, and the outcome recorded for it holds no contact;
either party may end a revealed introduction for both. The buyer's requests go
through the production buyer's ``IntroductionTransport``, or, where a test
resends one request identity, the buyer's signing helper, which the transport
signs through; the seller's through the contact-exchange kit's seller client;
the operator's deletion through the kit's admin client.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from typing import Any

import pytest
from core_buyer import signed_storefront_json
from core_buyer.introductions import IntroductionPayloadsDeleted
from core_buyer.negotiation_client import AuthenticatedHTTPError
import market_contact_exchange
from market_contact_exchange import (
    INTRODUCTION_PAYLOADS_DELETED,
    INTRODUCTION_READ_OPERATION,
    IntroductionAdminClient,
    IntroductionSellerClient,
)
from market_contact_exchange_storefront import INTRODUCTION_NOT_REVEALED
from market_identity import Ed25519Signer, TrustedIdentitySet
from storefront_client import StorefrontClientError

from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.introduction_deals import (
    BUYER_CONTACT,
    CONTACT_PUBLISHABLE,
    accept_introduction,
    introduction_transport,
    offer_introduction,
    publish,
)
from tests.loopback import serving
from tests.publication_app import BUYER_SIGNER, SITE, SITE_CONTACTS, pool, publication_app

pytestmark = pytest.mark.asyncio

#: A principal that is neither party to any deal the storefront accepted.
OUTSIDER_SIGNER = Ed25519Signer(b"\x75" * 32)

#: Bound on one loopback request.
_TIMEOUT_SECONDS = 10.0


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


def _buyer_request(
    base_url: str,
    *,
    method: str,
    path: str,
    body: dict[str, Any] | None,
    operation: str,
    resource: str,
    request_id: str,
) -> dict[str, Any]:
    """One buyer request under a request identity the test chooses, so sending
    it again is the exact retry the storefront recognises."""
    return signed_storefront_json(
        base_url + path,
        body,
        signer=BUYER_SIGNER,
        principal=BUYER_SIGNER.identity,
        method=method,
        operation=operation,
        resource=resource,
        timeout=_TIMEOUT_SECONDS,
        request_id=request_id,
        resolve_response_principals=lambda: TrustedIdentitySet(
            identities=(TEST_MARKETPLACE_SIGNER.identity,)
        ),
    )


def _read_exactly(base_url: str, obligation_ref: str, request_id: str) -> dict[str, Any]:
    return _buyer_request(
        base_url,
        method="GET",
        path=f"/api/v1/introductions/{obligation_ref}",
        body=None,
        operation=INTRODUCTION_READ_OPERATION,
        resource=obligation_ref,
        request_id=request_id,
    )


def _recorded_outcomes(db_path: str) -> dict[str, tuple[int, Any]]:
    """Every outcome the storefront recorded for exact retry, by request identity."""
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT request_id, response_status, response_body "
            "FROM auth_replay_reservations WHERE response_status IS NOT NULL"
        ).fetchall()
    return {request_id: (status, json.loads(body)) for request_id, status, body in rows}


def _custody_rows(db_path: str, obligation_ref: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM custody_introductions WHERE introduction_id=?",
            (obligation_ref,),
        ).fetchone()[0]


async def _revealed(world, base_url: str) -> tuple[str, str]:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    introduction_transport(base_url).start(
        negotiation_id=negotiation_id,
        obligation_ref=obligation_ref,
        contact_payload=dict(BUYER_CONTACT),
    )
    return negotiation_id, obligation_ref


async def test_an_exact_retry_of_a_read_after_redaction_answers_the_deleted_outcome(
    world,
) -> None:
    with serving(world.app) as base_url:
        _, obligation_ref = await _revealed(world, base_url)
        first = _read_exactly(base_url, obligation_ref, "read-1")
        deleted = await IntroductionAdminClient(world.client).delete_introduction_payloads(
            obligation_ref
        )
        with pytest.raises(AuthenticatedHTTPError) as retried:
            _read_exactly(base_url, obligation_ref, "read-1")

    assert first["counterparty_contact"] == SITE_CONTACTS[SITE]
    assert retried.value.status_code == 410
    assert retried.value.body["detail"] == {
        "code": INTRODUCTION_PAYLOADS_DELETED,
        "payloads_deleted_at": deleted.payloads_deleted_at,
    }


async def test_a_recorded_reveal_holds_no_contact(world) -> None:
    """The start's, the buyer's read's and the seller's read's recorded
    outcomes keep the reveal's other members and no contact of either party."""
    with serving(world.app) as base_url:
        listing = (await publish(world))["broker-a"]
        negotiation_id, obligation_ref = await accept_introduction(world, listing)
        started = _buyer_request(
            base_url,
            method="POST",
            path="/api/v1/introductions",
            body={
                "negotiation_id": negotiation_id,
                "obligation_ref": obligation_ref,
                "contact_payload": dict(BUYER_CONTACT),
            },
            operation="introduction_start",
            resource=obligation_ref,
            request_id="start-1",
        )
        read = _read_exactly(base_url, obligation_ref, "read-1")
    seller_read = await IntroductionSellerClient(world.seller).read_introduction(
        obligation_ref, request_id="seller-read-1"
    )

    assert started["counterparty_contact"] == read["counterparty_contact"] == SITE_CONTACTS[SITE]
    assert seller_read.counterparty_contact == BUYER_CONTACT
    recorded = _recorded_outcomes(world.db.db_path)
    for request_id, answered in (
        ("start-1", started),
        ("read-1", read),
        ("seller-read-1", seller_read.model_dump(exclude_none=True)),
    ):
        status, body = recorded[request_id]
        assert status == 200
        assert body == {
            key: value for key, value in answered.items() if key != "counterparty_contact"
        }
    every_body = json.dumps([body for _, body in recorded.values()])
    for contact in (BUYER_CONTACT, SITE_CONTACTS[SITE]):
        for value in contact.values():
            assert value not in every_body


async def test_a_completed_start_repeated_after_the_seller_contact_changes_answers_its_reveal(
    tmp_path,
) -> None:
    """A storefront restarted with the site's contact changed answers an exact
    retry and a new start of a completed reveal with the contact revealed, not
    the one configured now."""
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: SITE_CONTACTS[SITE]},
    ) as first_app:
        first_app.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(first_app, SITE, "broker-a")
        with serving(first_app.app) as base_url:
            listing = (await publish(first_app))["broker-a"]
            negotiation_id, obligation_ref = await accept_introduction(first_app, listing)
            start = {
                "negotiation_id": negotiation_id,
                "obligation_ref": obligation_ref,
                "contact_payload": dict(BUYER_CONTACT),
            }
            started = _buyer_request(
                base_url,
                method="POST",
                path="/api/v1/introductions",
                body=start,
                operation="introduction_start",
                resource=obligation_ref,
                request_id="start-1",
            )

    rotated = {"email": "rotated@example.com"}
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: rotated},
    ) as restarted:
        with serving(restarted.app) as base_url:
            retried = _buyer_request(
                base_url,
                method="POST",
                path="/api/v1/introductions",
                body=start,
                operation="introduction_start",
                resource=obligation_ref,
                request_id="start-1",
            )
            repeated = introduction_transport(base_url).start(
                negotiation_id=negotiation_id,
                obligation_ref=obligation_ref,
                contact_payload=dict(BUYER_CONTACT),
            )

    assert started["counterparty_contact"] == SITE_CONTACTS[SITE]
    assert retried == started
    assert repeated["counterparty_contact"] == SITE_CONTACTS[SITE]


async def test_the_buyers_end_redacts_for_both_parties_and_repeats_converge(world) -> None:
    with serving(world.app) as base_url:
        negotiation_id, obligation_ref = await _revealed(world, base_url)
        buyer = introduction_transport(base_url)
        ended = buyer.end(negotiation_id=negotiation_id, obligation_ref=obligation_ref)
        with pytest.raises(IntroductionPayloadsDeleted) as buyer_read:
            buyer.read(obligation_ref=obligation_ref)
        seller = IntroductionSellerClient(world.seller)
        with pytest.raises(market_contact_exchange.IntroductionPayloadsDeleted) as seller_read:
            await seller.read_introduction(obligation_ref)
        again = buyer.end(negotiation_id=negotiation_id, obligation_ref=obligation_ref)
        by_seller = await seller.end_introduction(
            obligation_ref, negotiation_id=negotiation_id
        )

    assert ended["code"] == INTRODUCTION_PAYLOADS_DELETED
    assert again == ended
    assert by_seller.model_dump() == ended
    assert buyer_read.value.payloads_deleted_at == ended["payloads_deleted_at"]
    assert seller_read.value.payloads_deleted_at == ended["payloads_deleted_at"]
    assert seller_read.value.__cause__.status_code == 410
    record = await world.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at == ended["payloads_deleted_at"]
    assert (record.buyer_contact, record.seller_contact) == ({}, {})


async def test_a_principal_who_is_neither_party_cannot_end_an_introduction(world) -> None:
    with serving(world.app) as base_url:
        negotiation_id, obligation_ref = await _revealed(world, base_url)
        outsider = replace(
            introduction_transport(base_url),
            principal=OUTSIDER_SIGNER.identity,
            signer=OUTSIDER_SIGNER,
        )
        with pytest.raises(AuthenticatedHTTPError) as refused:
            outsider.end(negotiation_id=negotiation_id, obligation_ref=obligation_ref)
        read = introduction_transport(base_url).read(obligation_ref=obligation_ref)

    assert refused.value.status_code == 403
    assert read["counterparty_contact"] == SITE_CONTACTS[SITE]
    record = await world.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at is None
    assert record.buyer_contact == BUYER_CONTACT


async def test_ending_an_introduction_never_revealed_persists_nothing(world) -> None:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    with serving(world.app) as base_url:
        buyer = introduction_transport(base_url)
        with pytest.raises(AuthenticatedHTTPError) as by_buyer:
            buyer.end(negotiation_id=negotiation_id, obligation_ref=obligation_ref)
        with pytest.raises(StorefrontClientError) as by_seller:
            await IntroductionSellerClient(world.seller).end_introduction(
                obligation_ref, negotiation_id=negotiation_id
            )
        assert _custody_rows(world.db.db_path, obligation_ref) == 0
        assert (
            await world.composition.repository.load_settlement_obligation(obligation_ref)
            is None
        )
        revealed = buyer.start(
            negotiation_id=negotiation_id,
            obligation_ref=obligation_ref,
            contact_payload=dict(BUYER_CONTACT),
        )

    assert by_buyer.value.status_code == 409
    assert by_buyer.value.body["detail"]["code"] == INTRODUCTION_NOT_REVEALED
    assert by_seller.value.status_code == 409
    assert INTRODUCTION_NOT_REVEALED in str(by_seller.value)
    assert revealed["counterparty_contact"] == SITE_CONTACTS[SITE]
