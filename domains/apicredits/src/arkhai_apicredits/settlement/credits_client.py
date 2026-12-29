"""What an issuance of credits asks of the credits authority, and what it answers."""

from __future__ import annotations

import hashlib
import re
from typing import Literal, Protocol, Self

from market_identity import Identity, canonical_json
from pydantic import BaseModel, ConfigDict, Field, model_validator

ISSUANCE_REQUEST_SCHEMA = "arkhai.api-credits.issuance-request.v1"
ISSUANCE_RESULT_SCHEMA = "arkhai.api-credits.issuance-result.v1"
_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,254}$")


class _CreditsContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class CreditKeyTarget(_CreditsContract):
    """Immutable public key target for one issuance."""

    mode: Literal["new", "existing"]
    key_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        if self.mode == "new" and self.key_id is not None:
            raise ValueError("new key target must not provide key_id")
        if self.mode == "existing" and self.key_id is None:
            raise ValueError("existing key target requires key_id")
        return self


def derive_credit_fulfillment_id(negotiation_id: str) -> str:
    """Derive the grant key uniformly from the accepted negotiation."""

    if not isinstance(negotiation_id, str) or not _SAFE_REF.fullmatch(negotiation_id):
        raise ValueError("negotiation_id must be a safe opaque reference")
    digest = hashlib.sha256(
        canonical_json(
            {
                "domain": "api-credits",
                "negotiation_id": negotiation_id,
                "version": 1,
            }
        )
    ).hexdigest()
    return f"api-credit-fulfillment.v1:{digest}"


def credit_issuance_request_digest(
    *,
    fulfillment_id: str,
    negotiation_id: str,
    owner: Identity,
    service: str,
    resource_id: str,
    quantity: int,
    key: CreditKeyTarget,
) -> str:
    """Digest every authority-owned mutation input, excluding transient quota hints."""

    payload = {
        "fulfillment_id": fulfillment_id,
        "key": key.model_dump(mode="json"),
        "negotiation_id": negotiation_id,
        "owner": owner.model_dump(mode="json"),
        "quantity": quantity,
        "resource_id": resource_id,
        "schema": ISSUANCE_REQUEST_SCHEMA,
        "service": service,
    }
    return "sha256:" + hashlib.sha256(canonical_json(payload)).hexdigest()


class CreditIssuanceRequest(_CreditsContract):
    """Operator-authenticated immutable authorization accepted by the authority."""

    schema: Literal["arkhai.api-credits.issuance-request.v1"] = ISSUANCE_REQUEST_SCHEMA
    negotiation_id: str = Field(min_length=1, max_length=255)
    fulfillment_id: str = Field(min_length=1, max_length=320)
    owner: Identity
    service: str = Field(min_length=1, max_length=255)
    resource_id: str = Field(min_length=1, max_length=255)
    quantity: int = Field(ge=1)
    key: CreditKeyTarget
    request_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    capacity_reservation_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )

    @classmethod
    def create(
        cls,
        *,
        negotiation_id: str,
        owner: Identity,
        service: str,
        resource_id: str,
        quantity: int,
        key: CreditKeyTarget,
        capacity_reservation_id: str | None = None,
        fulfillment_id: str | None = None,
    ) -> Self:
        resolved_fulfillment_id = (
            derive_credit_fulfillment_id(negotiation_id)
            if fulfillment_id is None
            else fulfillment_id
        )
        digest = credit_issuance_request_digest(
            fulfillment_id=resolved_fulfillment_id,
            negotiation_id=negotiation_id,
            owner=owner,
            service=service,
            resource_id=resource_id,
            quantity=quantity,
            key=key,
        )
        return cls(
            negotiation_id=negotiation_id,
            fulfillment_id=resolved_fulfillment_id,
            owner=owner,
            service=service,
            resource_id=resource_id,
            quantity=quantity,
            key=key,
            request_digest=digest,
            capacity_reservation_id=capacity_reservation_id,
        )

    @model_validator(mode="after")
    def validate_identity_and_digest(self) -> Self:
        if self.fulfillment_id != derive_credit_fulfillment_id(self.negotiation_id):
            raise ValueError("fulfillment_id does not match negotiation_id")
        expected = credit_issuance_request_digest(
            fulfillment_id=self.fulfillment_id,
            negotiation_id=self.negotiation_id,
            owner=self.owner,
            service=self.service,
            resource_id=self.resource_id,
            quantity=self.quantity,
            key=self.key,
        )
        if self.request_digest != expected:
            raise ValueError("request_digest does not match issuance request")
        return self


class CreditIssuanceResult(_CreditsContract):
    """Committed grant projection; bearer material is excluded from serialization."""

    schema: Literal["arkhai.api-credits.issuance-result.v1"] = ISSUANCE_RESULT_SCHEMA
    negotiation_id: str = Field(min_length=1, max_length=255)
    fulfillment_id: str = Field(min_length=1, max_length=320)
    grant_id: str = Field(min_length=1, max_length=320)
    owner: Identity
    service: str = Field(min_length=1, max_length=255)
    resource_id: str = Field(min_length=1, max_length=255)
    quantity: int = Field(ge=1)
    key_mode: Literal["new", "existing"]
    key_id: str = Field(min_length=1, max_length=255)
    balance: int = Field(ge=0)
    request_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    committed_at_unix: int = Field(ge=0)
    capacity_reservation_id: str | None = Field(default=None, max_length=255)
    already_issued: bool = False
    secret: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        exclude=True,
        repr=False,
    )

    @model_validator(mode="after")
    def validate_result(self) -> Self:
        if self.fulfillment_id != derive_credit_fulfillment_id(self.negotiation_id):
            raise ValueError("fulfillment_id does not match negotiation_id")
        if self.grant_id != self.fulfillment_id:
            raise ValueError("grant_id must equal fulfillment_id")
        if self.key_mode == "existing" and self.secret is not None:
            raise ValueError("existing-key top-up must not return a secret")
        if self.secret is not None and not self.secret.startswith(f"{self.key_id}."):
            raise ValueError("issued credential does not match key_id")
        return self


class CreditIssuer(Protocol):
    """The credits authority, as an issuance calls it."""

    async def submit_credit_issuance(self, request: CreditIssuanceRequest) -> CreditIssuanceResult:
        """Commit or retrieve exactly ``request``'s issuance. A refusal, and an answer that
        is not verifiably the authority's, is a ``market_signed_http.RefusalError``."""
        ...
