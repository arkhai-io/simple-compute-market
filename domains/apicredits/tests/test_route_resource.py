"""The API-credits route resource: the service a route serves, which is its identity."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from arkhai_apicredits.routes import API_CREDITS_ROUTE_KIND, ApiCreditsRouteResource

BLOCK = {
    "kind": "apicredits.v1",
    "service": "weather",
    "openapi_url": "https://api.provider.example/openapi.json",
}


def test_a_block_names_its_service_as_its_service_identity():
    resource = ApiCreditsRouteResource.model_validate(BLOCK, strict=True)

    assert resource.service_identity == "weather"
    assert ApiCreditsRouteResource.KIND == API_CREDITS_ROUTE_KIND == resource.kind
    assert resource.model_dump(mode="json", exclude_none=True) == BLOCK


def test_the_interface_description_may_be_omitted():
    resource = ApiCreditsRouteResource.model_validate({"kind": "apicredits.v1", "service": "weather"}, strict=True)

    assert resource.openapi_url is None


@pytest.mark.parametrize(
    "block",
    [
        {**BLOCK, "kind": "inference.v1"},
        {**BLOCK, "service": " "},
        {**BLOCK, "service": 7},
        {**BLOCK, "base_url": "https://api.provider.example"},
        {"kind": "apicredits.v1"},
        {"service": "weather"},
    ],
)
def test_a_block_that_is_not_an_api_credits_resource_is_refused(block):
    with pytest.raises(ValidationError):
        ApiCreditsRouteResource.model_validate(block, strict=True)
