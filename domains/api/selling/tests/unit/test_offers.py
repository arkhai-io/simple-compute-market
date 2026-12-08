"""The offers table is read as validated offers keyed by service identity, and refused by entry."""

from __future__ import annotations

import pytest

from arkhai_api_selling.contributions import RoutePublication
from arkhai_api_selling.offers import (
    OFFER_DUPLICATE,
    OFFER_STATES_SERVED_FACT,
    OFFER_UNREADABLE,
    read_offers,
)

ROUTES = RoutePublication(
    view_kind="example.route.v1",
    identity_field="product",
    served_facts=frozenset({"weights", "context_length"}),
    listing_resource=lambda view, terms, source: {},
)


def _reasons(offers) -> list[tuple[int, str, str | None]]:
    return [(problem.index, problem.reason, problem.service_identity) for problem in offers.problems]


def test_an_offer_is_keyed_by_its_service_identity_and_keeps_its_commercial_terms():
    clause = {"mechanism": "opaque.future.v1", "asset": "usd"}
    escrow = {"chain_name": "dev"}

    offers = read_offers(
        [
            {
                "product": "alpha",
                "label": "Alpha",
                "rate": {"request": 1},
                "settlement_clauses": [clause],
                "accepted_escrows": [escrow],
            },
            {"product": "beta"},
        ],
        ROUTES,
    )

    alpha = offers.offer("alpha")
    assert alpha.terms == {"label": "Alpha", "rate": {"request": 1}}
    assert (alpha.settlement_clauses, alpha.accepted_escrows) == ((clause,), (escrow,))
    beta = offers.offer("beta")
    assert (beta.terms, beta.settlement_clauses, beta.accepted_escrows) == ({}, None, ())
    assert offers.problems == () and not offers.unattributed
    assert offers.offer("gamma") is None and not offers.unreadable("gamma")


def test_no_offers_table_states_no_offer():
    offers = read_offers(None, ROUTES)

    assert offers.by_identity == {} and offers.problems == () and not offers.unreadable("alpha")


def test_an_offer_stating_a_served_fact_is_refused_naming_the_fact_and_not_its_value():
    offers = read_offers([{"product": "alpha", "weights": "hf://private", "context_length": 8}], ROUTES)

    assert offers.offer("alpha") is None
    assert _reasons(offers) == [(0, OFFER_STATES_SERVED_FACT, "alpha")]
    assert offers.problems[0].detail == "offers[0] states what its route serves: context_length, weights"
    assert offers.unreadable("alpha") and not offers.unreadable("beta")


def test_a_second_offer_for_one_service_identity_is_refused_and_the_first_stands():
    offers = read_offers(
        [{"product": "alpha", "label": "first"}, {"product": "alpha", "label": "second"}], ROUTES
    )

    assert offers.offer("alpha").terms == {"label": "first"}
    assert _reasons(offers) == [(1, OFFER_DUPLICATE, "alpha")]
    assert [problem.index for problem in offers.duplicates("alpha")] == [1]
    assert not offers.unreadable("alpha")


@pytest.mark.parametrize("entry", ["alpha", {"label": "no identity"}, {"product": ""}, {"product": 7}, {"product": "a" * 256}])
def test_an_entry_naming_no_identity_may_be_any_listings_offer(entry):
    offers = read_offers([{"product": "alpha"}, entry], ROUTES)

    assert offers.offer("alpha") is not None
    assert _reasons(offers) == [(1, OFFER_UNREADABLE, None)]
    assert offers.unattributed and offers.unreadable("beta") and not offers.unreadable("alpha")


@pytest.mark.parametrize("raw", ["alpha", {"product": "alpha"}, 3])
def test_an_offers_value_that_is_no_list_is_unreadable(raw):
    offers = read_offers(raw, ROUTES)

    assert offers.by_identity == {} and offers.unattributed
    assert _reasons(offers) == [(-1, OFFER_UNREADABLE, None)]


@pytest.mark.parametrize("field", ["settlement_clauses", "accepted_escrows"])
def test_settlement_terms_that_are_no_list_of_tables_refuse_the_offer_without_quoting_them(field):
    offers = read_offers([{"product": "alpha", field: "0xsecret"}], ROUTES)

    assert offers.offer("alpha") is None
    assert _reasons(offers) == [(0, OFFER_UNREADABLE, "alpha")]
    assert "0xsecret" not in offers.problems[0].detail
    assert offers.unreadable("alpha")


def test_a_route_publication_refuses_its_identity_as_a_served_fact():
    with pytest.raises(ValueError, match="identity field"):
        RoutePublication(
            view_kind="example.route.v1",
            identity_field="product",
            served_facts=frozenset({"product"}),
            listing_resource=lambda view, terms, source: {},
        )
