"""The bare-metal storefront refuses a malformed introduction request on its own.

The contact-exchange kit refuses a malformed obligation reference or an
over-bound contact before a buyer signs anything, but the storefront cannot rely
on its counterparty running it: it binds the same models and refuses such a
request as 422 before it looks anything up. The rejection-path tests here send
what the kit refuses to build, through the storefront's client alone; a
well-formed reference naming no introduction keeps the absent-record outcome.
"""

from __future__ import annotations

import sqlite3

import pytest
from market_identity import TrustedIdentitySet
from market_settlement_runtime import derive_obligation_ref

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
from bare_metal_storefront_client import BareMetalStorefrontClient, RefusalError, signed_client
from served_storefront import open_negotiation, served

pytestmark = pytest.mark.asyncio

#: Uppercase, and one character short: each refused by the reference's pattern.
_MALFORMED = ["AB" * 32, "ab" * 31 + "a"]

#: Well formed, and naming no deal the storefront accepted.
_UNKNOWN = "ee" * 32


def _typed(app, signer, role: str) -> BareMetalStorefrontClient:
    """The canonical storefront client over the in-process app."""
    return signed_client(
        "http://seller",
        signer=signer,
        role=role,
        trusted=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=served(app),
    )


async def _accepted(buyer: BareMetalStorefrontClient, option: dict) -> tuple[str, str]:
    """Accept the contact listing through the buyer's typed client."""
    opening = _opening(option)
    payload = await open_negotiation(
        buyer,
        listing_id=opening["listing_id"],
        initial_amount=None,
        provision_terms=opening["provision_terms"],
        proposal_fields=opening["proposal"]["fields"],
        settlement_selection=opening["proposal"]["settlement_selection"],
        buyer_agent_url=opening["buyer_agent_url"],
    )
    assert payload["action"] == "accept"
    negotiation_id = payload["negotiation_id"]
    obligation = payload["settlement_plan"]["obligations"][0]
    return negotiation_id, derive_obligation_ref(negotiation_id, 0, obligation)


def _custody_rows(db_path: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM custody_introductions").fetchone()[0]


@pytest.mark.parametrize("reference", _MALFORMED)
async def test_a_malformed_reference_is_refused_before_any_lookup(tmp_path, reference) -> None:
    app = _app(_runtime(str(tmp_path / "storefront.db")))
    # Rejection-path test: the kit's own calls refuse this reference before
    # signing, so the storefront's client is called without them, to prove the
    # storefront's own binding. Status codes only. No introduction handler
    # answers 422, so the status shows the refusal came before them.
    async with app.router.lifespan_context(app), _typed(
        app, SELLER_SIGNER, "seller"
    ) as seller, _typed(app, ADMIN_SIGNER, "admin") as admin:
        with pytest.raises(RefusalError) as read:
            await seller.read_introduction(reference)
        with pytest.raises(RefusalError) as end:
            await seller.end_introduction(reference, {"negotiation_id": "neg-1"})
        with pytest.raises(RefusalError) as deletion:
            await admin.delete_introduction_payloads(reference)

    assert (read.value.status, end.value.status) == (422, 422)
    assert deletion.value.status == 422


async def test_a_well_formed_unknown_reference_keeps_the_absent_record_outcome(
    tmp_path,
) -> None:
    db_path = str(tmp_path / "storefront.db")
    app = _app(_runtime(db_path))
    async with app.router.lifespan_context(app), _typed(
        app, SELLER_SIGNER, "seller"
    ) as seller, _typed(app, ADMIN_SIGNER, "admin") as admin:
        with pytest.raises(RefusalError) as read:
            await seller.read_introduction(_UNKNOWN)
        with pytest.raises(RefusalError) as end:
            await seller.end_introduction(_UNKNOWN, {"negotiation_id": "neg-1"})
        deleted = await admin.delete_introduction_payloads(_UNKNOWN)

    assert (read.value.status, end.value.status) == (404, 404)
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
        start = {"negotiation_id": negotiation_id, "obligation_ref": obligation_ref}
        # Rejection-path test: the kit's own call refuses a contact over the
        # payload bounds before signing, so the storefront's client is called
        # without it, to prove the storefront's own validation. Status codes
        # only. A start that reached the kit's service would be refused by custody,
        # not answered 422, and the admission core reserves every request it
        # admits, so the 422 and the empty custody show the storefront refused it
        # first.
        with pytest.raises(RefusalError) as refusal:
            await buyer.start_introduction({**start, "contact_payload": over_bound})
        refused = _custody_rows(db_path)
        # The control: the same deal's start within the bounds reveals it.
        await buyer.start_introduction({**start, "contact_payload": dict(_BUYER_CONTACT)})

    assert len(over_bound) == 17
    assert refusal.value.status == 422
    assert refused == 0
    assert _custody_rows(db_path) == 1
