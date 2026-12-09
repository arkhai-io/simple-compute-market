"""The card a route's view and its offer's terms yield, bound to the route's resource."""

from __future__ import annotations

import pytest
from arkhai_api_selling.contributions import RouteSource
from arkhai_api_selling.offers import OFFER_STATES_SERVED_FACT, read_offers
from arkhai_api_selling_alkahest.publication import OFFER_ESCROW_SETTINGS
from arkhai_inference.listings import InferenceModelCard

from inference_storefront.container import SELLING_CONTRIBUTIONS
from inference_storefront.model_card import route_model_card
from tests.cards import rate_card, route_view

SOURCE = RouteSource(site_id="tokens", pool_id="default", resource_id="svc-quota", offering_mode="inference")
TERMS = {"display_name": "Stub Instruct", "rate_card": rate_card(3)}


def _card(view=None, terms=None) -> dict:
    return route_model_card(
        route_view() if view is None else view,
        TERMS if terms is None else terms,
        SOURCE,
        escrow_settings=OFFER_ESCROW_SETTINGS,
    )


def test_the_route_serves_the_facts_and_the_offer_states_the_terms() -> None:
    card = InferenceModelCard.model_validate(_card())

    assert (card.resource_id, card.capacity_site_id, card.offering_mode) == (
        "svc-quota",
        "tokens",
        "inference",
    )
    assert (card.served_model_name, card.model_id, card.api_style) == (
        "stub-instruct",
        "arkhai/stub-instruct",
        "openai.v1",
    )
    assert card.display_name == "Stub Instruct"
    assert card.rate_card.request_credits == 3


def test_the_card_states_no_address() -> None:
    card = _card()

    assert "endpoint" not in card and "base_url" not in card


def test_a_served_fact_in_the_terms_yields_to_the_routes() -> None:
    card = _card(terms={**TERMS, "context_length": 1})

    assert card["context_length"] == route_view()["context_length"]


def test_the_escrow_settings_stay_out_of_the_card() -> None:
    card = _card(terms={**TERMS, "token": "0x" + "01" * 20, "chain": "anvil", "price_per_token": "1"})

    assert not OFFER_ESCROW_SETTINGS & card.keys()


def test_a_view_that_is_not_a_route_is_refused() -> None:
    with pytest.raises(ValueError, match="context_length"):
        _card(view=route_view(context_length=0))


def test_terms_the_card_does_not_read_are_refused() -> None:
    with pytest.raises(ValueError, match="endpoint"):
        _card(terms={**TERMS, "endpoint": {"base_url": "http://gateway.test/v1"}})


@pytest.mark.parametrize("fact", ["api_style", "model_id", "context_length"])
def test_an_offer_stating_a_served_fact_is_refused(fact) -> None:
    stated = {"served_model_name": "stub-instruct", **TERMS, fact: route_view()[fact]}

    offers = read_offers([stated], SELLING_CONTRIBUTIONS.route_publication)

    assert offers.offer("stub-instruct") is None
    (problem,) = offers.refused("stub-instruct")
    assert problem.reason == OFFER_STATES_SERVED_FACT
    assert fact in problem.detail
