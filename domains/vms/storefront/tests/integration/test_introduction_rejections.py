"""The VM storefront refuses a malformed introduction request on its own.

The storefront's typed client refuses a malformed obligation reference before
signing anything, but the storefront cannot rely on its counterparty running it:
it refuses such a request, and a contact over its bounds, as 422 before the route
service looks anything up. A well-formed reference naming no introduction keeps
the absent-record outcome.
"""

from __future__ import annotations

import sqlite3

import pytest
from market_contact_exchange import (
    DELETE_INTRODUCTION_PAYLOADS_OPERATION,
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_PAYLOADS_ROUTE,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTE,
)
from vm_storefront_client import RefusalError, VmStorefrontClient

from tests.admission import client_of, send_signed, served
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.introduction_deals import (
    BUYER_CONTACT,
    CONTACT_PUBLISHABLE,
    accept_introduction,
    offer_introduction,
    publish,
    reveal,
)
from tests.publication_app import ADMIN_SIGNER, BUYER_SIGNER, SITE, SITE_CONTACTS, pool, publication_app

pytestmark = pytest.mark.asyncio

#: Uppercase, and one character short: each refused by the reference's pattern.
_MALFORMED = ["AB" * 32, "ab" * 31 + "a"]

#: Well formed, and naming no deal the storefront accepted.
_UNKNOWN = "ee" * 32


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


def _buyer(world) -> VmStorefrontClient:
    """The buyer's storefront client, over the in-process application."""
    return client_of(world.app, BUYER_SIGNER, "buyer", publisher=TEST_MARKETPLACE_SIGNER.identity)


def _custody_rows(db_path: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM custody_introductions").fetchone()[0]


@pytest.mark.parametrize("reference", _MALFORMED)
async def test_a_malformed_reference_is_refused_before_any_lookup(world, reference) -> None:
    # Rejection-path test: the typed clients refuse this reference before
    # signing, so the requests are built by hand to prove the storefront's own
    # binding. Status codes only. The route service and the operator's handler
    # answer no 422, so the status shows the refusal came before them.
    async def status(method, path, *, signer, role, operation, **sent) -> int:
        answer = await send_signed(
            served(world.app), method, path, signer=signer, role=role, operation=operation,
            resource=reference, audience=TEST_MARKETPLACE_SIGNER.identity, refused=(422, None), **sent,
        )
        return answer.status_code

    seller = {"signer": TEST_MARKETPLACE_SIGNER, "role": "seller"}
    read = await status(
        "GET", INTRODUCTION_ROUTE.format(obligation_ref=reference), operation=INTRODUCTION_READ_OPERATION, **seller,
    )
    end = await status(
        "POST", INTRODUCTION_END_ROUTE.format(obligation_ref=reference), operation=INTRODUCTION_END_OPERATION,
        body={"negotiation_id": "neg-1"}, **seller,
    )
    deletion = await status(
        "DELETE", INTRODUCTION_PAYLOADS_ROUTE.format(obligation_ref=reference),
        operation=DELETE_INTRODUCTION_PAYLOADS_OPERATION, signer=ADMIN_SIGNER, role="admin",
    )

    assert (read, end, deletion) == (422, 422, 422)


async def test_a_well_formed_unknown_reference_keeps_the_absent_record_outcome(world) -> None:
    with pytest.raises(RefusalError) as read:
        await world.seller.read_introduction(_UNKNOWN)
    with pytest.raises(RefusalError) as end:
        await world.seller.end_introduction(_UNKNOWN, {"negotiation_id": "neg-1"})
    deleted = await world.client.delete_introduction_payloads(_UNKNOWN)

    assert (read.value.status, end.value.status) == (404, 404)
    assert deleted.redacted is False
    assert deleted.payloads_deleted_at is None
    assert _custody_rows(world.db.db_path) == 0


async def test_an_over_bound_start_is_refused_with_nothing_persisted(world) -> None:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    over_bound = {**BUYER_CONTACT, **{f"channel_{index}": "x" for index in range(16)}}
    # A start that reached
    # the route service would be refused by custody, not answered 422, and the
    # admission core reserves every request it admits, so the 422 and the empty
    # custody show the storefront refused it first.
    async with _buyer(world) as buyer:
        with pytest.raises(RefusalError) as start:
            await reveal(buyer, negotiation_id, obligation_ref, contact=over_bound)
        refused = _custody_rows(world.db.db_path)
        # The control: the same deal's start within the bounds, through the
        # buyer's typed client, reveals it.
        await reveal(buyer, negotiation_id, obligation_ref)

    assert len(over_bound) == 17
    assert start.value.status == 422
    assert refused == 0
    assert _custody_rows(world.db.db_path) == 1
