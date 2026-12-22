"""Every lifecycle route declares its exact-retry resolution and whether it has a target."""

from market_identity import ExactRetry

from market_deal_lifecycle_contracts.routes import LIFECYCLE_ROUTES, has_target, lifecycle_route


def test_every_lifecycle_route_re_runs_an_exact_retry():
    assert {route["operation"]: route["exact_retry"] for route in LIFECYCLE_ROUTES} == {
        "lifecycle_list": ExactRetry.RERUN,
        "lifecycle_submit": ExactRetry.RERUN,
        "lifecycle_seller_read": ExactRetry.RERUN,
        "lifecycle_peer": ExactRetry.RERUN,
        "lifecycle_buyer_read": ExactRetry.RERUN,
        "lifecycle_buyer_delivery_read": ExactRetry.RERUN,
    }


def test_only_the_collection_read_has_no_target():
    assert not has_target("lifecycle_list")
    for operation in (
        "lifecycle_submit", "lifecycle_seller_read", "lifecycle_peer", "lifecycle_buyer_read",
        "lifecycle_buyer_delivery_read",
    ):
        assert has_target(operation)
        assert lifecycle_route(operation)["path_resource"] == "negotiation_id"


def test_the_delivery_read_is_the_buyers_get_beside_its_lifecycle_read():
    route = lifecycle_route("lifecycle_buyer_delivery_read")

    assert route["method"] == "GET" and route["roles"] == ("buyer",)
    assert route["path"] == lifecycle_route("lifecycle_buyer_read")["path"] + "/delivery"
