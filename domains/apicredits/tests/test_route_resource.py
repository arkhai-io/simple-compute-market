"""The API-credits route resource: the service a route serves, which is its identity."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from arkhai_apicredits.listings.models import API_CREDITS_KIND
from arkhai_apicredits.routes import API_CREDITS_ROUTE_KIND, ApiCreditsRouteResource

BLOCK = {
    "kind": "api_credits.route.v1",
    "service": "weather",
    "openapi_url": "https://api.provider.example/openapi.json",
}


def test_a_block_names_its_service_as_its_service_identity():
    resource = ApiCreditsRouteResource.model_validate(BLOCK, strict=True)

    assert resource.service_identity == "weather"
    assert ApiCreditsRouteResource.KIND == API_CREDITS_ROUTE_KIND == resource.kind
    assert resource.model_dump(mode="json", exclude_none=True) == BLOCK


def test_the_interface_description_may_be_omitted():
    resource = ApiCreditsRouteResource.model_validate({"kind": API_CREDITS_ROUTE_KIND, "service": "weather"}, strict=True)

    assert resource.openapi_url is None


@pytest.mark.parametrize(
    "block",
    [
        {**BLOCK, "kind": "inference.route.v1"},
        {**BLOCK, "kind": API_CREDITS_KIND},
        {**BLOCK, "service": ""},
        {**BLOCK, "service": "s" * 256},
        {**BLOCK, "service": 7},
        {**BLOCK, "base_url": "https://api.provider.example"},
        {"kind": "api_credits.route.v1"},
        {"service": "weather"},
    ],
)
def test_a_block_that_is_not_an_api_credits_resource_is_refused(block):
    with pytest.raises(ValidationError):
        ApiCreditsRouteResource.model_validate(block, strict=True)


def test_a_service_identity_is_bounded_and_its_form_is_left_to_the_authority():
    # Surrounding whitespace is refused at registration, and only where no grant records the identity.
    assert ApiCreditsRouteResource.model_validate({**BLOCK, "service": " weather "}).service_identity == " weather "
    assert ApiCreditsRouteResource.model_validate({**BLOCK, "service": "s" * 255}).service_identity == "s" * 255
