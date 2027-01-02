"""Construct the registry descriptor from authoritative runtime inputs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from market_core import RegistryDescriptor
from market_identity import AccountIssuer, Identity
from market_deal_lifecycle.configuration import DisputeEntry
from market_introduction_custody import RetentionPolicy, retention_disclosure

from core_registry.api.filter_spec import FilterSpec


def _served_recommendation(item: Mapping[str, Any]) -> dict[str, Any]:
    """An operator's recommendation as the descriptor serves it: validated as a
    role's own entry is, with each optional key present only where it is stated."""

    entry = DisputeEntry.model_validate(item).model_dump(
        mode="json", exclude={"not_offered", "not_accepted"}
    )
    return {key: value for key, value in entry.items() if value is not None}


def build_registry_descriptor(
    *,
    base_url: str | None,
    display_name: str | None,
    operator_identity: str | None,
    authority_name: str | None,
    authority_principal: Identity,
    filter_spec: FilterSpec,
    require_read_api_key: bool,
    acquisition_pointer: str | None,
    account_issuers: Sequence[AccountIssuer],
    require_write_api_key: bool,
    rfqs_enabled: bool,
    introduction_retention_seconds: int,
    recommended_dispute_authorities: list[dict] | None = None,
) -> RegistryDescriptor:
    """Build one descriptor without duplicating signer, schema, or gate state.

    Its ``accountIssuers`` are the issuers of the entries the registry's admission
    core authenticates accounts from, its ``writeAdmission`` states the write
    gate, and its ``rfqs`` whether the RFQ routes are served, so each is the
    registry's own configuration rather than a copy of it. A registry offering
    RFQs states introduction custody's disclosure of its retention window, the
    value every reveal carries.
    """

    required = {
        "REGISTRY_DESCRIPTOR_BASE_URL": base_url,
        "REGISTRY_DESCRIPTOR_DISPLAY_NAME": display_name,
        "REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY": operator_identity,
        "REGISTRY_AUTHORITY_ID": authority_name,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(
            "registry descriptor configuration is incomplete: " + ", ".join(missing)
        )
    if filter_spec.schema_identity is None:
        raise RuntimeError("registry descriptor requires a filter-spec schema identity")
    if require_read_api_key and not acquisition_pointer:
        raise RuntimeError(
            "a key-gated registry descriptor requires "
            "REGISTRY_DESCRIPTOR_ACCESS_ACQUISITION_POINTER"
        )
    if not require_read_api_key and acquisition_pointer:
        raise RuntimeError(
            "a public registry descriptor must not configure "
            "REGISTRY_DESCRIPTOR_ACCESS_ACQUISITION_POINTER"
        )

    access: dict[str, str]
    if require_read_api_key:
        access = {
            "posture": "key-gated",
            "acquisitionPointer": acquisition_pointer or "",
        }
    else:
        access = {"posture": "public"}
    return RegistryDescriptor.model_validate(
        {
            "recommendedDisputeAuthorities": [
                _served_recommendation(item)
                for item in recommended_dispute_authorities or []
            ],
            "access": access,
            "authority": {
                "name": authority_name,
                "principals": [authority_principal.model_dump(mode="json")],
            },
            "baseUrl": base_url,
            "displayName": display_name,
            "operatorIdentity": operator_identity,
            "schema": {
                "id": filter_spec.schema_identity.id,
                "version": str(filter_spec.schema_identity.version),
            },
            "accountIssuers": [entry.issuer for entry in account_issuers],
            "writeAdmission": {"gated": require_write_api_key},
            "rfqs": (
                {
                    "offered": True,
                    "retention": retention_disclosure(RetentionPolicy(window_seconds=introduction_retention_seconds)),
                }
                if rfqs_enabled
                else {"offered": False}
            ),
        }
    )
