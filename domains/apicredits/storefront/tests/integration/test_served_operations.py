"""The storefront's application as its specification says it is served: an operator's write,
a gateway's prefix, and what a member a caller leaves out reads as.

Application integration: the composed storefront, started, or its routes behind its
admission core over the real negotiation runtime and a temporary database, called through
its client with the answer check beneath.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from apicredits_storefront_client import RefusalError

import apicredits_storefront.container as container
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.negotiation_runtime import build_api_credit_negotiation_runtime
from apicredits_storefront.utils.migrations import migrate_storefront_database
from core_storefront.services.negotiation_service import NegotiationService
from core_storefront.stage_log import stage_event
from tests._settings_overrides import settings_overrides
from tests.admission import DOCUMENT, application, client_of, trust_administrators
from tests.integration.credit_negotiation import BUYER_SIGNER, LISTING_ID, SELLER_SIGNER, proposal, terms
from tests.integration.test_alkahest_release_conditions import (
    ADMIN_SIGNER,
    _app,
    _replaced,
    _settlement,
    _started,
    _supplied_escrows,
    storefront,  # noqa: F401 - a fixture the tests below request
)

BUYER = BUYER_SIGNER.identity.model_dump(mode="json")


# -- an operator's write -------------------------------------------------------


async def test_an_operators_write_is_admitted_and_another_principals_is_refused(storefront):
    async with _started(_settlement()) as (seller, public, operator):
        created = await seller.publish_from_quota(_supplied_escrows())
        with pytest.raises(RefusalError) as as_seller:
            await seller.pause_listing(created.listing_id)
        assert (await public.get_listing(created.listing_id)).paused is False

        await operator.pause_listing(created.listing_id)
        assert (await public.get_listing(created.listing_id)).paused is True

    assert (as_seller.value.status, as_seller.value.unverified) == (403, None)


# -- a gateway's prefix --------------------------------------------------------


async def test_a_storefront_behind_a_gateways_prefix_admits_requests_beneath_it(storefront):
    migrate_storefront_database(storefront)
    base_url = "http://gateway/seller-one"
    with settings_overrides(**{"gateway.root_path": "/seller-one"}), _replaced(settlement=_settlement()):
        app = _app()
        async with app.router.lifespan_context(app):
            async with client_of(
                app, ADMIN_SIGNER, "admin", publisher=storefront_principal(), base_url=base_url
            ) as operator:
                assert (await operator.admin_pause()).paused is True
                assert (await operator.admin_resume()).paused is False
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as raw:
                document = (await raw.get(f"{base_url}/openapi.json")).json()

    assert document == {**DOCUMENT, "servers": [{"url": "/seller-one"}]}


def storefront_principal():
    return container.resolved_marketplace_signer.identity


# -- members a caller leaves out -----------------------------------------------


@pytest.fixture
async def negotiating(db, fake_capacity, key_records, monkeypatch):
    """The storefront's operations over the real negotiation runtime, countering each
    opening, and its buyer's and administrator's clients."""
    runtime = build_api_credit_negotiation_runtime(get_market_domain_contract())
    monkeypatch.setattr(container, "resolved_sqlite_client", db)
    monkeypatch.setattr(container, "resolved_negotiation_runtime", runtime)
    monkeypatch.setattr(container, "resolved_marketplace_signer", SELLER_SIGNER)
    monkeypatch.setattr(
        container,
        "resolved_negotiation_service",
        NegotiationService(
            sqlite_client=db, continue_negotiation=runtime.continue_negotiation, stage_event=stage_event
        ),
    )
    trust_administrators(monkeypatch, ADMIN_SIGNER.identity)
    app = application()
    publisher = SELLER_SIGNER.identity
    with settings_overrides(**{"negotiation.policies": ["bisection"]}):
        async with (
            client_of(app, BUYER_SIGNER, "buyer", publisher=publisher) as buyer,
            client_of(app, ADMIN_SIGNER, "admin", publisher=publisher) as operator,
        ):
            yield buyer, operator


def _opening(**members: Any) -> dict[str, Any]:
    return {
        "listing_id": LISTING_ID,
        "buyer_principal": BUYER,
        "provision_terms": terms(3).model_dump(mode="json"),
        "proposal": proposal(250).model_dump(mode="json", exclude_none=True),
        **members,
    }


@pytest.mark.parametrize("nulls", ({}, {"settlement_selection": None}), ids=("left out", "null"))
async def test_an_opening_and_a_round_read_what_is_left_out_as_nothing_said(negotiating, nulls):
    buyer, _operator = negotiating
    opened = await buyer.negotiate_new(_opening(**nulls))
    with pytest.raises(RefusalError) as nothing_proposed:
        await buyer.negotiate_continue(
            opened.negotiation_id, {"action": "counter", "buyer_principal": BUYER, **nulls}
        )
    left = await buyer.negotiate_continue(
        opened.negotiation_id, {"action": "exit", "buyer_principal": BUYER, **nulls}
    )

    assert opened.action == "counter"
    assert nothing_proposed.value.status == 400
    assert left.action == "exit"


async def test_an_opening_with_neither_a_proposal_nor_a_selection_is_refused(negotiating):
    buyer, _operator = negotiating
    opening = _opening()
    del opening["proposal"]

    with pytest.raises(RefusalError) as refused:
        await buyer.negotiate_new(opening)

    assert refused.value.status == 409


async def test_an_administrators_round_needs_neither_a_proposal_nor_a_reason(negotiating):
    buyer, operator = negotiating
    opened = await buyer.negotiate_new(_opening())

    advanced = await operator.advance_negotiation(LISTING_ID, opened.negotiation_id, {"action": "exit"})
    detail = await operator.get_negotiation(LISTING_ID, opened.negotiation_id)

    assert (advanced.action, detail.terminal_state) == ("exit", "failure")


async def test_a_publication_reads_each_optional_member_left_out_as_its_default(storefront):
    async with _started(_settlement()) as (seller, public, _operator):
        created = await seller.publish_from_quota(_supplied_escrows())
        listing = await public.get_listing(created.listing_id)
        with pytest.raises(RefusalError) as nothing_to_settle:
            await seller.publish_from_quota({"resource_id": "svc-quota", "service_name": "Acme Inference"})

    assert listing.paused is False
    assert nothing_to_settle.value.status == 400
