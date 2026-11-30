"""The bare-metal storefront refuses a malformed introduction request on its own.

The mechanism's typed clients refuse a malformed obligation reference or an
over-bound contact before signing anything, but the storefront cannot rely on
its counterparty running them: it binds the same route contract and refuses
such a request as 422 before the route service looks anything up. The
rejection-path tests here send what the typed clients refuse to build, through
the storefront client's ``authenticated_request``; a well-formed reference
naming no introduction goes through the typed clients and keeps the
absent-record outcome.
"""

from __future__ import annotations

import sqlite3

import httpx
import pytest
from market_contact_exchange import (
    DELETE_INTRODUCTION_PAYLOADS_OPERATION,
    INTRODUCTION_END_OPERATION,
    INTRODUCTION_END_ROUTE,
    INTRODUCTION_PAYLOADS_ROUTE,
    INTRODUCTION_READ_OPERATION,
    INTRODUCTION_ROUTE,
    INTRODUCTION_START_OPERATION,
    INTRODUCTION_START_ROUTE,
    IntroductionAdminClient,
    IntroductionBuyerClient,
    IntroductionSellerClient,
)
from market_identity import TrustedIdentitySet
from market_settlement_runtime import derive_obligation_ref
from storefront_client import StorefrontClient, StorefrontClientError

from test_http_introductions import (
    _BUYER_CONTACT,
    ADMIN_SIGNER,
    BUYER_SIGNER,
    SELLER_SIGNER,
    _app,
    _insert_contact_listing,
    _opening,
    _runtime,
)

pytestmark = pytest.mark.asyncio

#: Uppercase, and one character short: each refused by the reference's pattern.
_MALFORMED = ["AB" * 32, "ab" * 31 + "a"]

#: Well formed, and naming no deal the storefront accepted.
_UNKNOWN = "ee" * 32


def _typed(app, signer, role: str) -> StorefrontClient:
    """The canonical storefront client over the in-process app."""
    return StorefrontClient(
        "http://seller",
        signer=signer,
        caller_role=role,
        expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=httpx.ASGITransport(app=app),
    )


async def _accepted(buyer: StorefrontClient, option: dict) -> tuple[str, str]:
    """Accept the contact listing through the buyer's typed client."""
    opening = _opening(option)
    payload = await buyer.negotiate_new(
        listing_id=opening["listing_id"],
        initial_amount=None,
        provision_terms=opening["provision_terms"],
        proposal_fields=opening["proposal"]["fields"],
        settlement_selection=opening["proposal"]["settlement_selection"],
        selection_only=True,
        buyer_agent_url=opening["buyer_agent_url"],
    )
    assert payload["action"] == "accept"
    negotiation_id = payload["negotiation_id"]
    obligation = payload["settlement_plan"]["obligations"][0]
    return negotiation_id, derive_obligation_ref(negotiation_id, 0, obligation)


def _custody_rows(db_path: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM custody_introductions").fetchone()[0]


def _reservations(db_path: str, request_id: str) -> int:
    """The replay reservations an authenticated request under ``request_id`` left."""
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM auth_replay_reservations WHERE request_id=?",
            (request_id,),
        ).fetchone()[0]


@pytest.mark.parametrize("reference", _MALFORMED)
async def test_a_malformed_reference_is_refused_before_any_lookup(tmp_path, reference) -> None:
    app = _app(_runtime(str(tmp_path / "storefront.db")))
    # Rejection-path test: the typed clients refuse this reference before
    # signing, so the requests are built by hand to prove the storefront's own
    # binding. Status codes only. The route service and the operator's handler
    # answer no 422, so the status shows the refusal came before them.
    async with app.router.lifespan_context(app), _typed(
        app, SELLER_SIGNER, "seller"
    ) as seller, _typed(app, ADMIN_SIGNER, "admin") as admin:
        with pytest.raises(StorefrontClientError) as read:
            await seller.authenticated_request(
                "GET",
                INTRODUCTION_ROUTE.format(obligation_ref=reference),
                role="seller",
                operation=INTRODUCTION_READ_OPERATION,
                resource=reference,
            )
        with pytest.raises(StorefrontClientError) as end:
            await seller.authenticated_request(
                "POST",
                INTRODUCTION_END_ROUTE.format(obligation_ref=reference),
                role="seller",
                operation=INTRODUCTION_END_OPERATION,
                resource=reference,
                body={"negotiation_id": "neg-1"},
            )
        with pytest.raises(StorefrontClientError) as deletion:
            await admin.authenticated_request(
                "DELETE",
                INTRODUCTION_PAYLOADS_ROUTE.format(obligation_ref=reference),
                role="admin",
                operation=DELETE_INTRODUCTION_PAYLOADS_OPERATION,
                resource=reference,
            )

    assert (read.value.status_code, end.value.status_code) == (422, 422)
    assert deletion.value.status_code == 422


async def test_a_well_formed_unknown_reference_keeps_the_absent_record_outcome(
    tmp_path,
) -> None:
    db_path = str(tmp_path / "storefront.db")
    app = _app(_runtime(db_path))
    async with app.router.lifespan_context(app), _typed(
        app, SELLER_SIGNER, "seller"
    ) as seller, _typed(app, ADMIN_SIGNER, "admin") as admin:
        introductions = IntroductionSellerClient(seller)
        with pytest.raises(StorefrontClientError) as read:
            await introductions.read_introduction(_UNKNOWN)
        with pytest.raises(StorefrontClientError) as end:
            await introductions.end_introduction(_UNKNOWN, negotiation_id="neg-1")
        deleted = await IntroductionAdminClient(admin).delete_introduction_payloads(_UNKNOWN)

    assert (read.value.status_code, end.value.status_code) == (404, 404)
    assert deleted.redacted is False
    assert deleted.payloads_deleted_at is None
    assert _custody_rows(db_path) == 0


async def test_an_over_bound_start_is_refused_with_nothing_persisted(tmp_path) -> None:
    db_path = str(tmp_path / "storefront.db")
    runtime = _runtime(db_path)
    option = await _insert_contact_listing(runtime)
    over_bound = {**_BUYER_CONTACT, **{f"channel_{index}": "x" for index in range(16)}}
    app = _app(runtime)
    async with app.router.lifespan_context(app), _typed(app, BUYER_SIGNER, "buyer") as buyer:
        negotiation_id, obligation_ref = await _accepted(buyer, option)
        # Rejection-path test: the buyer's typed client refuses a contact over
        # the payload bounds before signing, so the body is built by hand to
        # prove the storefront's own validation. Status codes only. A start
        # for this accepted deal that reached the route service would be
        # authorized, leaving a replay reservation, before custody refused it.
        with pytest.raises(StorefrontClientError) as start:
            await buyer.authenticated_request(
                "POST",
                INTRODUCTION_START_ROUTE,
                role="buyer",
                operation=INTRODUCTION_START_OPERATION,
                resource=obligation_ref,
                body={
                    "negotiation_id": negotiation_id,
                    "obligation_ref": obligation_ref,
                    "contact_payload": over_bound,
                },
                request_id="over-bound-start",
            )
        refused = (
            _reservations(db_path, "over-bound-start"),
            _custody_rows(db_path),
        )
        # The control: the same deal's start within the bounds, through the
        # buyer's typed client, leaves both.
        await IntroductionBuyerClient(buyer).start_introduction(
            obligation_ref,
            negotiation_id=negotiation_id,
            contact_payload=dict(_BUYER_CONTACT),
            request_id="start",
        )

    assert len(over_bound) == 17
    assert start.value.status_code == 422
    assert refused == (0, 0)
    assert (_reservations(db_path, "start"), _custody_rows(db_path)) == (1, 1)
