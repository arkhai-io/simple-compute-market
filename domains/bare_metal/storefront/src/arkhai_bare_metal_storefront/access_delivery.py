"""Reading how to reach a delivered host from provisioning's fulfillment result.

An active fulfillment's result carries the compute family's ``AccessDelivery``,
which the delivery library reads. Bare metal delivers SSH access to the whole
host, so its delivery names one SSH endpoint with the tenant account; the buyer
connects with the key it already holds, so no credential is expected.
"""

from __future__ import annotations

from compute_provisioning_contracts import AccessDelivery, AccessEndpoint


def ssh_endpoint(delivery: AccessDelivery) -> AccessEndpoint:
    """The SSH endpoint and tenant account a bare-metal delivery names."""
    for endpoint in delivery.endpoints:
        if endpoint.protocol == "ssh" and endpoint.user:
            return endpoint
    raise ValueError("the delivery names no SSH endpoint with a tenant account")


__all__ = ["ssh_endpoint"]
