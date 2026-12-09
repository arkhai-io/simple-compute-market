"""The storefront client's lease-end report method addresses the route the
provisioning contracts declare and the storefronts serve, so a change to either
fails here rather than in a deployment."""

from compute_provisioning_contracts import LEASE_ENDED_CALLBACK
from storefront_client import client


def test_the_client_sends_lease_end_reports_to_the_declared_route() -> None:
    assert LEASE_ENDED_CALLBACK["method"] == "POST"
    assert client.LEASE_ENDED_PATH == LEASE_ENDED_CALLBACK["path"]
    assert client.LEASE_ENDED_OPERATION == LEASE_ENDED_CALLBACK["operation"]
    assert LEASE_ENDED_CALLBACK["roles"] == ("service",)
