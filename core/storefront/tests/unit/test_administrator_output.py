"""What the compute storefronts' CLIs print for ``status`` and ``create-key``."""

from __future__ import annotations

from typing import Any

import pytest
from market_identity import CredentialReference, Ed25519Signer

from core_storefront.administrator_key import CreatedAdministratorKey
from core_storefront.administrator_output import created_key_document, status_document

# A deterministic development key; never used on any network.
_OPERATOR = Ed25519Signer(b"\x61" * 32).identity


def test_a_reported_list_is_printed_entry_by_entry() -> None:
    entry = {
        "authority": "service-peer.v1",
        "subject": "site_a_authority",
        "principal": _OPERATOR.model_dump(mode="json"),
        "cause": "not_active",
    }
    status = {"status": "healthy", "paused": True, "identity": {"inactive_configured": [entry]}}

    assert status_document(status) == status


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
        "identity": {"inactive_configured": []},
        "sites": {"site-a": {"reachable": True}},
    }

    assert status_document(reported) == reported


def test_an_omitted_report_is_printed_as_none_not_an_empty_list() -> None:
    assert status_document({"status": "healthy"}) == {"status": "healthy", "identity": None}


@pytest.mark.parametrize("identity", [None, {}, {"inactive_configured": [{"cause": "never_bound"}]}])
def test_a_malformed_report_is_refused_rather_than_read_as_omitted(identity: Any) -> None:
    with pytest.raises(ValueError, match="identity field is malformed"):
        status_document({"status": "healthy", "identity": identity})


def test_a_created_key_is_printed_as_its_principal_and_entry() -> None:
    created = CreatedAdministratorKey(
        reference=CredentialReference(provider="keyring.v1", locator="arkhai/operator"),
        principal=_OPERATOR,
    )

    assert created_key_document(created) == {
        "principal": _OPERATOR.model_dump(mode="json"),
        "administrator": {"principals": [_OPERATOR.model_dump(mode="json")]},
    }
