"""Reading a descriptor from a registry not yet known."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from market_core import RegistryDescriptor
from market_identity.fixtures.messages import development_signer
from tests.support import AUTHORITY, BASE_URL, Registry

from registry_client import RefusalError, Unverified, bootstrap_descriptor, bootstrap_descriptor_sync


def _descriptor(**changed: Any) -> dict[str, Any]:
    identity = AUTHORITY.identity
    return {
        "access": {"posture": "public"},
        "authority": {
            "name": "example-registry",
            "principals": [identity.model_dump(mode="json")],
        },
        "baseUrl": BASE_URL,
        "displayName": "Example registry",
        "operatorIdentity": "example-operator",
        "schema": {"id": "example.listing", "version": "1"},
        "accountIssuers": [],
        "writeAdmission": {"gated": False},
        "rfqs": {"offered": False},
        **changed,
    }


@pytest.mark.parametrize("url", ["http://registry.example", "ftp://registry.example"])
def test_a_url_that_is_not_https_is_refused_before_sending(url: str) -> None:
    registry = Registry([(200, _descriptor())])

    with pytest.raises(ValueError, match=f"over https, not {url.partition(':')[0]}"):
        bootstrap_descriptor_sync(url, transport=httpx.MockTransport(registry))
    assert registry.sent == []


def test_a_descriptor_is_accepted_from_a_principal_it_names() -> None:
    registry = Registry([(200, _descriptor())])

    descriptor = asyncio.run(bootstrap_descriptor(BASE_URL, transport=httpx.MockTransport(registry)))

    assert isinstance(descriptor, RegistryDescriptor)
    assert descriptor.base_url == BASE_URL
    assert "Signature" not in registry.sent[0].headers


def test_a_descriptor_signed_by_a_principal_it_does_not_name_is_refused() -> None:
    registry = Registry([(200, _descriptor())], signer=development_signer("ed25519", index=7))

    with pytest.raises(RefusalError) as refused:
        bootstrap_descriptor_sync(BASE_URL, transport=httpx.MockTransport(registry))
    assert refused.value.unverified is Unverified.PROOF_FAILED


def test_a_descriptor_naming_another_address_is_refused() -> None:
    registry = Registry([(200, _descriptor(baseUrl="https://another.example"))])

    with pytest.raises(ValueError, match="names base URL https://another.example"):
        bootstrap_descriptor_sync(BASE_URL, transport=httpx.MockTransport(registry))


def test_a_refused_read_names_its_status() -> None:
    registry = Registry([(503, {"detail": "unavailable"})])

    with pytest.raises(ValueError, match="HTTP 503"):
        bootstrap_descriptor_sync(BASE_URL, transport=httpx.MockTransport(registry))
