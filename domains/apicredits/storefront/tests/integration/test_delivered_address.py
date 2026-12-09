"""A paid API-credit purchase is delivered with the address the authority resolved from its route.

The payment-settlement harness's real routes, admission and SQLite persistence,
driven through the canonical typed client, with the storefront's own domain
fulfillment in place of the harness's issuer. The authority is doubled at the
family client the fulfillment calls, answering the result version that carries
the route's address; the accepted listing states another address.
"""

from __future__ import annotations

import json

from arkhai_api.issuance import issuance_result_model
from arkhai_api_client import AuthorityError
from arkhai_apicredits.label import API_CREDITS_LABEL

import apicredits_storefront.container as _container
from apicredits_storefront.domain_runtime import get_market_domain_contract
from tests.integration.test_payment_settlement import NEGOTIATION, harness  # noqa: F401

IssuanceResult = issuance_result_model(API_CREDITS_LABEL)
ROUTE_ADDRESS = "http://sample-app.test:8085"
AWAITING = "route_not_registered"


class RouteAuthority:
    """The authority as the fulfillment's client sees it: awaiting the route while
    ``registered`` is false, then granting with the route's address."""

    def __init__(self) -> None:
        self.registered = False
        self.route_address = ROUTE_ADDRESS
        self.requests: list = []

    async def submit_issuance(self, request):
        self.requests.append(request)
        if not self.registered:
            raise AuthorityError(AWAITING, "the resource awaits its route", status_code=503)
        return IssuanceResult(
            schema=API_CREDITS_LABEL.addressed_issuance_result_schema, base_url=self.route_address,
            fulfillment_id=request.fulfillment_id, grant_id=request.fulfillment_id,
            negotiation_id=request.negotiation_id, owner=request.owner, service=request.service,
            resource_id=request.resource_id, quantity=request.quantity, key_mode=request.key.mode,
            key_id="ak_new", balance=request.quantity, request_digest=request.request_digest,
            committed_at_unix=1_790_000_000, already_issued=False, secret="ak_new.test-secret",
        )


async def test_a_paid_purchase_awaits_its_route_then_is_delivered_with_the_routes_address(harness):  # noqa: F811
    h = await harness()
    authority = RouteAuthority()
    composition = _container.resolved_settlement_composition
    composition.domain = get_market_domain_contract()
    composition.credits_client = authority
    h.serve()

    awaiting = await h.buyer.settle_agreement(NEGOTIATION)
    authority.registered = True
    delivered = await h.buyer.settle_agreement(NEGOTIATION)
    authority.route_address = "http://moved.test:8085"
    read_again = await h.buyer.settle_agreement(NEGOTIATION)

    assert (awaiting.status, awaiting.retryable) == ("provisioning", True)
    assert [request.result_versions for request in authority.requests] == [[2], [2]]
    for answer in (delivered, read_again):
        assert answer.status == "ready"
        assert answer.extra["tenant_credentials"]["base_url"] == ROUTE_ADDRESS
        assert json.loads(answer.extra["connection_details"])["base_url"] == ROUTE_ADDRESS
