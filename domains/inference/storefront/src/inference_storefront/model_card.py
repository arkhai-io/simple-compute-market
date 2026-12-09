"""The model card an inference listing publishes: the route's served facts and the offer's terms."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from arkhai_api_selling.contributions import RouteSource
from arkhai_inference.listings import InferenceModelCard
from arkhai_inference.routes import InferenceRouteResource

#: The route's fields a card takes as served facts; an offer states none of them.
SERVED_FACTS = frozenset(InferenceRouteResource.model_fields) - {"kind", "served_model_name"}


def route_model_card(
    view: Mapping[str, Any], terms: Mapping[str, Any], source: RouteSource, *, escrow_settings: frozenset[str]
) -> dict[str, Any]:
    """The card a route's view and its offer's terms yield, bound to the route's resource.

    What is served is the route's; the offer states the display name, the rate
    card and the seller's own assertions, and the settings its escrow is
    built from, which the card does not carry.
    """
    served = InferenceRouteResource.model_validate(dict(view))
    card = {
        **{key: value for key, value in terms.items() if key not in escrow_settings},
        **served.model_dump(mode="json", exclude={"kind"}, exclude_none=True),
        "resource_id": source.resource_id,
        "capacity_site_id": source.site_id,
        "offering_mode": source.offering_mode,
    }
    return InferenceModelCard.model_validate(card).model_dump(mode="json", exclude_none=True)
