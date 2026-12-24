"""The signed status read: a malformed identity report is a broken contract."""

from __future__ import annotations

import asyncio

import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet

from storefront_client.client import (
    StorefrontClient,
    StorefrontClientError,
    SyncStorefrontClient,
)
from storefront_client.fixtures.system_status import (
    build_identity_report,
    build_inactive_configured_entry,
)
from storefront_double import AsyncStorefront, SyncStorefront

# Deterministic development keys; never used on any network.
_SIGNER = Ed25519Signer(bytes(range(32)))
_PUBLISHER = Ed25519Signer(bytes(range(1, 33)))
_EXPECTED = TrustedIdentitySet(identities=(_PUBLISHER.identity,))

_MALFORMED = {
    "status": "healthy",
    "identity": build_identity_report(build_inactive_configured_entry(cause="pending")),
}
_REFUSAL = (
    "storefront response broke its contract: the status's identity field is "
    "malformed: identity.inactive_configured[0].cause is 'pending', not "
    "never_bound or not_active"
)


def test_the_async_status_read_refuses_a_malformed_identity_report() -> None:
    async def read():
        async with StorefrontClient(
            "http://storefront",
            signer=_SIGNER,
            caller_role="admin",
            expected_publishers=_EXPECTED,
            transport=AsyncStorefront(_PUBLISHER, _MALFORMED),
        ) as client:
            return await client.get_system_status()

    with pytest.raises(StorefrontClientError) as refused:
        asyncio.run(read())

    assert _REFUSAL in str(refused.value)


def test_the_sync_status_read_refuses_a_malformed_identity_report() -> None:
    with SyncStorefrontClient(
        "http://storefront",
        signer=_SIGNER,
        caller_role="admin",
        expected_publishers=_EXPECTED,
        transport=SyncStorefront(_PUBLISHER, _MALFORMED),
    ) as client:
        with pytest.raises(StorefrontClientError) as refused:
            client.get_system_status()

    assert _REFUSAL in str(refused.value)


def test_a_well_formed_identity_report_is_read_through_the_status_read() -> None:
    entry = build_inactive_configured_entry()
    with SyncStorefrontClient(
        "http://storefront",
        signer=_SIGNER,
        caller_role="admin",
        expected_publishers=_EXPECTED,
        transport=SyncStorefront(
            _PUBLISHER, {"status": "healthy", "identity": build_identity_report(entry)}
        ),
    ) as client:
        status = client.get_system_status()

    assert [item.subject for item in status.identity.inactive_configured] == [
        entry["subject"]
    ]


@pytest.mark.parametrize("mode", [None, "automatic", "operator"])
def test_the_status_read_types_the_publication_approval_mode(mode) -> None:
    status = {"status": "healthy"}
    if mode is not None:
        status["publication_approval"] = mode
    with SyncStorefrontClient(
        "http://storefront",
        signer=_SIGNER,
        caller_role="admin",
        expected_publishers=_EXPECTED,
        transport=SyncStorefront(_PUBLISHER, status),
    ) as client:
        read = client.get_system_status()

    assert read.publication_approval == mode
    assert "publication_approval" not in read.extra
    assert read.to_dict() == status
