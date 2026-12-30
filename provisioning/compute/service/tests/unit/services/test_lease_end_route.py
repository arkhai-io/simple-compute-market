"""The lease-end callback the provisioning contracts declare is the one both compute
storefronts' specifications do, so a change to either fails here rather than in a
deployment."""

import bare_metal_storefront_client
import pytest
import vm_storefront_client
from compute_provisioning_contracts import LEASE_ENDED_CALLBACK


@pytest.mark.parametrize("storefront", [vm_storefront_client, bare_metal_storefront_client])
def test_the_storefronts_declare_the_contracts_callback(storefront) -> None:
    served = storefront.specification()["paths"][LEASE_ENDED_CALLBACK["path"]]

    declared = served[LEASE_ENDED_CALLBACK["method"].lower()]["x-scm-operation"]
    assert declared["signed_operation"] == LEASE_ENDED_CALLBACK["operation"]
    assert tuple(declared["roles"]) == LEASE_ENDED_CALLBACK["roles"]
