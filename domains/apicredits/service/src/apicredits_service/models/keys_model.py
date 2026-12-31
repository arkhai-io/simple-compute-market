"""What identifies an issuance: the ID its negotiation gives it, and the digest of its command."""

from __future__ import annotations

import hashlib
import re
from typing import Final, Literal, Optional, Self

from market_identity import Identity, canonical_json
from pydantic import BaseModel, ConfigDict, Field, model_validator

ISSUANCE_REQUEST_SCHEMA: Final = "arkhai.api-credits.issuance-request.v1"
_SAFE_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,254}$")


def derive_credit_fulfillment_id(negotiation_id: str) -> str:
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


class KeyDisposition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    mode: Literal["new", "existing"]
    key_id: Optional[str] = Field(default=None, min_length=1, max_length=255)

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        if self.mode == "new" and self.key_id is not None:
            raise ValueError("new key target must not provide key_id")
        if self.mode == "existing" and self.key_id is None:
            raise ValueError("existing key target requires key_id")
        return self


def issuance_request_digest(
    *,
    fulfillment_id: str,
    negotiation_id: str,
    owner: Identity,
    service: str,
    resource_id: str,
    quantity: int,
    key: KeyDisposition,
) -> str:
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


def require_issuance_identity(
    *,
    fulfillment_id: str,
    negotiation_id: str,
    owner: Identity,
    service: str,
    resource_id: str,
    quantity: int,
    key: KeyDisposition,
    request_digest: str,
) -> None:
    """Raise ``ValueError`` for an issuance whose ID its negotiation does not give, or
    whose digest is not the command's."""

    if fulfillment_id != derive_credit_fulfillment_id(negotiation_id):
        raise ValueError("fulfillment_id does not match negotiation_id")
    expected = issuance_request_digest(
        fulfillment_id=fulfillment_id,
        negotiation_id=negotiation_id,
        owner=owner,
        service=service,
        resource_id=resource_id,
        quantity=quantity,
        key=key,
    )
    if request_digest != expected:
        raise ValueError("request_digest does not match issuance request")
