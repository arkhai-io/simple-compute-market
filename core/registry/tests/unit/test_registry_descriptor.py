from __future__ import annotations

import pytest
from market_identity import Ed25519Signer
from market_identity.fixtures.accounts import development_account_issuer

from core_registry.api.filter_spec import FilterSpec, SchemaIdentity
from core_registry.registry_descriptor import build_registry_descriptor


def _filter_spec() -> FilterSpec:
    return FilterSpec(
        version=1,
        schema=SchemaIdentity(id="api_credits", version=1),
        listing_shape={},
        filters=[],
    )


def test_descriptor_derives_authority_schema_and_public_posture() -> None:
    signer = Ed25519Signer(bytes(range(32)))

    descriptor = build_registry_descriptor(
        base_url="https://registry.example/credits/",
        display_name="API Credits Registry",
        operator_identity="Example Operator",
        authority_name="credits-registry",
        authority_principal=signer.identity,
        filter_spec=_filter_spec(),
        require_read_api_key=False,
        acquisition_pointer=None,
        account_issuers=(),
        require_write_api_key=False,
        rfqs_enabled=False,
        introduction_retention_seconds=2_592_000,
    )

    assert descriptor.to_wire() == {
        "access": {"posture": "public"},
        "authority": {
            "name": "credits-registry",
            "principals": [signer.identity.model_dump(mode="json")],
        },
        "baseUrl": "https://registry.example/credits",
        "displayName": "API Credits Registry",
        "operatorIdentity": "Example Operator",
        "schema": {"id": "api_credits", "version": "1"},
        "accountIssuers": [],
        "writeAdmission": {"gated": False},
        "rfqs": {"offered": False},
    }

    recommendation = {
        "interface": "example.dispute.v1",
        "origin": "https://dispute.example",
        "account": "acct_example",
        "record_key": "example-public-key",
        "params": {},
        "advertisement": {
            "mechanisms": ["example.payment.v1"],
            "minimum_dispute_window_seconds": 60,
            "minimum_case_hold_seconds": None,
        },
    }
    # The optional keys an operator states are served beside the rest, and a
    # recommendation stating none carries no key for them, not even a null one.
    stating = recommendation | {
        "account": "acct_other", "rule_system": "mechanical-only",
        "dispute_window_seconds": 1_296_000, "case_hold_max_seconds": 86_400,
    }
    unbounded = {**stating, "account": "acct_third", "case_hold_max_seconds": None}
    recommended = build_registry_descriptor(
        base_url="https://registry.example/credits/",
        display_name="API Credits Registry",
        operator_identity="Example Operator",
        authority_name="credits-registry",
        authority_principal=signer.identity,
        filter_spec=_filter_spec(),
        require_read_api_key=False,
        acquisition_pointer=None,
        account_issuers=(),
        require_write_api_key=False,
        rfqs_enabled=False,
        introduction_retention_seconds=2_592_000,
        recommended_dispute_authorities=[recommendation, stating, unbounded],
    )
    served_unbounded = {k: v for k, v in unbounded.items() if k != "case_hold_max_seconds"}
    assert recommended.to_wire()["recommendedDisputeAuthorities"] == [
        recommendation, stating, served_unbounded,
    ]


def test_key_gated_descriptor_requires_acquisition_pointer() -> None:
    signer = Ed25519Signer(bytes(range(32)))

    with pytest.raises(RuntimeError, match="requires.*ACQUISITION_POINTER"):
        build_registry_descriptor(
            base_url="https://registry.example",
            display_name="Private Registry",
            operator_identity="Example Operator",
            authority_name="private-registry",
            authority_principal=signer.identity,
            filter_spec=_filter_spec(),
            require_read_api_key=True,
            acquisition_pointer=None,
            account_issuers=(),
            require_write_api_key=False,
            rfqs_enabled=False,
            introduction_retention_seconds=2_592_000,
        )


def test_public_descriptor_rejects_acquisition_pointer() -> None:
    signer = Ed25519Signer(bytes(range(32)))

    with pytest.raises(RuntimeError, match="public registry descriptor"):
        build_registry_descriptor(
            base_url="https://registry.example",
            display_name="Public Registry",
            operator_identity="Example Operator",
            authority_name="public-registry",
            authority_principal=signer.identity,
            filter_spec=_filter_spec(),
            require_read_api_key=False,
            acquisition_pointer="https://registry.example/access",
            account_issuers=(),
            require_write_api_key=False,
            rfqs_enabled=False,
            introduction_retention_seconds=2_592_000,
        )


@pytest.mark.parametrize("gated", [True, False])
@pytest.mark.parametrize("trusting", [True, False])
def test_the_issuers_and_the_write_gate_are_stated_apart(trusting: bool, gated: bool) -> None:
    signer = Ed25519Signer(bytes(range(32)))

    descriptor = build_registry_descriptor(
        base_url="https://registry.example",
        display_name="Registry",
        operator_identity="Example Operator",
        authority_name="registry",
        authority_principal=signer.identity,
        filter_spec=_filter_spec(),
        require_read_api_key=False,
        acquisition_pointer=None,
        account_issuers=(development_account_issuer(),) if trusting else (),
        require_write_api_key=gated,
        rfqs_enabled=False,
        introduction_retention_seconds=2_592_000,
    )

    assert descriptor.to_wire()["accountIssuers"] == (["https://accounts.example.net"] if trusting else [])
    assert descriptor.to_wire()["writeAdmission"] == {"gated": gated}


def _built(*, rfqs_enabled: bool, introduction_retention_seconds: int = 2_592_000):
    return build_registry_descriptor(
        base_url="https://registry.example",
        display_name="Registry",
        operator_identity="Example Operator",
        authority_name="registry",
        authority_principal=Ed25519Signer(bytes(range(32))).identity,
        filter_spec=_filter_spec(),
        require_read_api_key=False,
        acquisition_pointer=None,
        account_issuers=(),
        require_write_api_key=False,
        rfqs_enabled=rfqs_enabled,
        introduction_retention_seconds=introduction_retention_seconds,
    )


def test_a_registry_not_offering_rfqs_states_only_that() -> None:
    assert _built(rfqs_enabled=False, introduction_retention_seconds=604_800).to_wire()["rfqs"] == {"offered": False}


def test_a_registry_offering_rfqs_states_custody_s_disclosure_of_its_retention() -> None:
    assert _built(rfqs_enabled=True, introduction_retention_seconds=604_800).to_wire()["rfqs"] == {
        "offered": True,
        "retention": {"window_seconds": 604_800, "basis": "current_policy", "scope": "introduction_record"},
    }


def test_a_registry_offering_rfqs_states_no_retention_that_is_not_a_positive_window() -> None:
    with pytest.raises(ValueError, match="positive number of seconds"):
        _built(rfqs_enabled=True, introduction_retention_seconds=0)
