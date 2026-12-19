"""What the compute storefronts' CLIs print for ``status`` and ``create-key``.

The statuses are the canonical client's ``HealthResponse``, built from its
contract fixture, so these tests are also its fit to the ``SystemStatus`` port.
"""

from __future__ import annotations

from market_identity import CredentialReference, Ed25519Signer
from storefront_client.fixtures.system_status import (
    build_identity_report,
    build_inactive_configured_entry,
)
from storefront_client.models import HealthResponse

from core_storefront.administrator_key import CreatedAdministratorKey
from core_storefront.administrator_output import created_key_document, status_document

# A deterministic development key; never used on any network.
_OPERATOR = Ed25519Signer(b"\x61" * 32).identity


def test_a_reported_list_is_printed_entry_by_entry() -> None:
    entry = build_inactive_configured_entry(cause="not_active")
    status = HealthResponse.from_dict(
        {"status": "healthy", "paused": True, "identity": build_identity_report(entry)}
    )

    assert status_document(status) == {
        "status": "healthy",
        "paused": True,
        "identity": {"inactive_configured": [entry]},
        "storefront_connection": None,
    }


def test_the_whole_status_is_printed_its_diagnostics_and_domain_fields_among_it() -> None:
    reported = {
        "status": "degraded",
        "checks": {"database": "ok"},
        "paused": False,
        "chain_id": 31337,
        "publication_derivation": {"site-a": {"holds": [{"reason": "no_capacity"}]}},
        "lifecycle": {"publication": {"state": "running", "last_outcome": None}},
        "settlement": [{"mechanism": "escrow", "ready": True}],
        "time": {"source": "injected", "now": 1794822300},
        "disclosures": {},
        "identity": build_identity_report(),
        "storefront_connection": "sc_01JF8Q2W7KEXAMPLE",
        "sites": {"site-a": {"reachable": True}},
    }

    assert status_document(HealthResponse.from_dict(reported)) == reported


def test_an_omitted_report_and_connection_are_printed_as_none() -> None:
    document = status_document(HealthResponse.from_dict({"status": "healthy"}))

    assert document["identity"] is None
    assert document["storefront_connection"] is None


def test_a_created_key_is_printed_as_its_principal_and_entry() -> None:
    created = CreatedAdministratorKey(
        reference=CredentialReference(provider="keyring.v1", locator="arkhai/operator"),
        principal=_OPERATOR,
    )

    assert created_key_document(created) == {
        "principal": _OPERATOR.model_dump(mode="json"),
        "administrator": {"principals": [_OPERATOR.model_dump(mode="json")]},
    }
