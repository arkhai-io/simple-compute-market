"""Portable registry self-description carriers."""

from __future__ import annotations

import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

_ED25519_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]")
_EIP191_IDENTIFIER = re.compile(r"0x[0-9a-f]{40}")
_AUTHORITY_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]*")
_SCHEMA_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]*")

#: The most account issuers a descriptor states, and so a registry trusts.
MAX_ACCOUNT_ISSUERS = 64


class _StrictCarrier(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RegistryPrincipal(_StrictCarrier):
    """Canonical public principal carried by a registry descriptor."""

    scheme: Literal["ed25519", "eip191"]
    identifier: str

    @model_validator(mode="after")
    def validate_identifier(self) -> RegistryPrincipal:
        pattern = (
            _ED25519_IDENTIFIER if self.scheme == "ed25519" else _EIP191_IDENTIFIER
        )
        if pattern.fullmatch(self.identifier) is None:
            raise ValueError(f"invalid {self.scheme} registry principal")
        return self


class RegistryAuthorityDescriptor(_StrictCarrier):
    """Stable authority name and its ordered active trust pins."""

    name: str = Field(min_length=1, max_length=64, pattern=_AUTHORITY_NAME.pattern)
    principals: tuple[RegistryPrincipal, ...] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def validate_unique_principals(self) -> RegistryAuthorityDescriptor:
        identities = {(item.scheme, item.identifier) for item in self.principals}
        if len(identities) != len(self.principals):
            raise ValueError("registry authority principals must be unique")
        return self


class PublicRegistryAccess(_StrictCarrier):
    posture: Literal["public"] = "public"


class KeyGatedRegistryAccess(_StrictCarrier):
    posture: Literal["key-gated"] = "key-gated"
    acquisition_pointer: str = Field(alias="acquisitionPointer", max_length=2_048)

    @field_validator("acquisition_pointer")
    @classmethod
    def validate_acquisition_pointer(cls, value: str) -> str:
        return _http_url(value, "registry access acquisition pointer")


RegistryAccess = Annotated[
    PublicRegistryAccess | KeyGatedRegistryAccess,
    Field(discriminator="posture"),
]


class RegistrySchemaDescriptor(_StrictCarrier):
    id: str = Field(min_length=1, max_length=128, pattern=_SCHEMA_TOKEN.pattern)
    version: str = Field(min_length=1, max_length=64, pattern=_SCHEMA_TOKEN.pattern)


class RegistryWriteAdmission(_StrictCarrier):
    """Whether the registry's writes need a grant: an operator's write key, or an
    account on a route that grants to accounts."""

    gated: StrictBool


class RegistryRfqRetention(_StrictCarrier):
    """How long the registry keeps an introduction's contacts once revealed:
    introduction custody's disclosure of its retention window, which every reveal
    carries too. ``basis`` and ``scope`` are custody's enumerated terms, carried
    here as tokens so the descriptor states the host's value without restating
    custody's vocabulary."""

    window_seconds: StrictInt = Field(ge=1)
    basis: str = Field(min_length=1, max_length=64, pattern=_SCHEMA_TOKEN.pattern)
    scope: str = Field(min_length=1, max_length=64, pattern=_SCHEMA_TOKEN.pattern)


class RegistryRfqs(_StrictCarrier):
    """Whether the registry offers RFQs; ``offered`` fixes which fields follow.

    A registry offering RFQs states the retention of the introductions they
    lead to, so a party learns the window before it signs a write; one that does
    not states nothing else.
    """

    offered: StrictBool
    retention: RegistryRfqRetention | None = None

    @model_validator(mode="after")
    def validate_retention_follows_offered(self) -> RegistryRfqs:
        if self.offered and self.retention is None:
            raise ValueError("a registry offering RFQs states their introductions' retention")
        if not self.offered and "retention" in self.model_fields_set:
            raise ValueError("a registry not offering RFQs states no retention")
        return self


class RegistryDescriptor(_StrictCarrier):
    """One operator-authored registry description on the public wire.

    ``accountIssuers``, ``writeAdmission`` and ``rfqs`` are each the registry's own
    statement, always present and kept apart: the issuers it authenticates accounts
    from, an empty list when it trusts none; whether its writes need a grant; and
    whether it offers RFQs.
    """

    access: RegistryAccess
    authority: RegistryAuthorityDescriptor
    base_url: str = Field(alias="baseUrl", max_length=2_048)
    display_name: str = Field(alias="displayName", min_length=1, max_length=256)
    operator_identity: str = Field(
        alias="operatorIdentity",
        min_length=1,
        max_length=256,
    )
    schema_identity: RegistrySchemaDescriptor = Field(alias="schema")
    account_issuers: tuple[str, ...] = Field(alias="accountIssuers", max_length=MAX_ACCOUNT_ISSUERS)
    write_admission: RegistryWriteAdmission = Field(alias="writeAdmission")
    rfqs: RegistryRfqs
    # Interface-owned public advertisement copies are opaque to core.
    recommended_dispute_authorities: list[dict[str, JsonValue]] | None = Field(
        default=None, alias="recommendedDisputeAuthorities"
    )

    @field_validator("recommended_dispute_authorities")
    @classmethod
    def omit_empty_recommendations(
        cls, value: list[dict[str, JsonValue]] | None
    ) -> list[dict[str, JsonValue]] | None:
        return value or None

    @field_validator("account_issuers")
    @classmethod
    def validate_account_issuers(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for issuer in value:
            parsed = urlsplit(issuer)
            if parsed.scheme != "https" or not parsed.netloc or len(issuer) > 2_048:
                raise ValueError("a registry account issuer must be an https URL")
        if len(set(value)) != len(value):
            raise ValueError("registry account issuers must be unique")
        return value

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        return _http_url(value, "registry base URL").rstrip("/")

    @field_validator("display_name", "operator_identity")
    @classmethod
    def normalize_bounded_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("registry descriptor text must be nonempty")
        return normalized

    def to_wire(self) -> dict[str, object]:
        """Return the exact camel-case JSON object carried over HTTP."""

        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


def _http_url(value: str, label: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{label} must use HTTP or HTTPS")
    return value
