"""Contact exchange's introduction route contract: paths, operations and wire models.

One module holds what a storefront composing contact exchange binds and what
every typed client of its routes sends and reads, so the two sides cannot name
a route, an operation or a field differently. A storefront binds these models
and refuses on its own whatever sent the request; each client builds the same
models before signing, so a request the route would refuse for its own content
is refused before it is sent. See
openspec/specs/contact-exchange-settlement/spec.md, "The mechanism owns the
buyer's introduction commands".
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from market_introduction_custody_contracts import (
    INTRODUCTION_PAYLOADS_DELETED,
    validate_contact_payload,
)
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, field_validator

#: An accepted contact-exchange deal's obligation reference: the 64 lowercase
#: hexadecimal characters of the settlement obligation's digest. A reference of
#: any other form names no obligation, so a client refuses it before signing
#: and a storefront binding it at a path answers 422 before any lookup.
ObligationRef = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

_OBLIGATION_REF = TypeAdapter(ObligationRef)


def validate_obligation_ref(value: str) -> str:
    """``value`` when it is a well-formed obligation reference.

    Raises pydantic's ``ValidationError`` otherwise, the refusal a route
    binding the type answers as 422.
    """

    return _OBLIGATION_REF.validate_python(value)


#: The route, under ``POST``, a buyer starts an introduction on; its body is an
#: :class:`IntroductionStart`.
INTRODUCTION_START_ROUTE = "/api/v1/introductions"
#: The signed operation a buyer starts an introduction under; the resource is
#: the obligation ref.
INTRODUCTION_START_OPERATION = "introduction_start"
#: The route, under ``GET``, a party re-reads a revealed introduction on.
INTRODUCTION_ROUTE = "/api/v1/introductions/{obligation_ref}"
#: The semantic operation the read authenticates; the resource is the obligation ref.
INTRODUCTION_READ_OPERATION = "introduction_read"
#: The route, under ``POST``, a party ends an introduction on; its body is an
#: :class:`IntroductionEnd`.
INTRODUCTION_END_ROUTE = "/api/v1/introductions/{obligation_ref}/end"
#: The signed operation a party ends an introduction's contact access by; the
#: resource is the obligation ref.
INTRODUCTION_END_OPERATION = "introduction_end"
#: The route, under ``DELETE``, an operator deletes one introduction's contact
#: payloads on.
INTRODUCTION_PAYLOADS_ROUTE = "/api/v1/admin/introductions/{obligation_ref}/payloads"
#: The semantic operation the operator's deletion authenticates; the resource
#: is the obligation ref.
DELETE_INTRODUCTION_PAYLOADS_OPERATION = "admin_delete_introduction_payloads"


class IntroductionStart(BaseModel):
    """The complete caller-controlled input admitted by the start route.

    The buyer's contact payload accompanies start, so "available to both
    parties" is a well-defined terminal condition.
    """

    model_config = ConfigDict(extra="forbid")

    negotiation_id: str = Field(min_length=1)
    obligation_ref: ObligationRef
    contact_payload: dict[str, str] = Field(min_length=1)

    @field_validator("contact_payload")
    @classmethod
    def bound_contact_payload(cls, value: dict[str, str]) -> dict[str, str]:
        return validate_contact_payload(value)


class IntroductionEnd(BaseModel):
    """The complete caller-controlled input admitted by the end route, beside its path.

    The deal is named by its negotiation, as a start names it, because an
    introduction never started has no settlement obligation to find it by: the
    end must still find the deal to authorize its parties and refuse the end as
    not revealed.
    """

    model_config = ConfigDict(extra="forbid")

    negotiation_id: str = Field(min_length=1)


class IntroductionReveal(BaseModel):
    """One party's view of a revealed introduction: the counterparty's contact."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    obligation_ref: str
    mechanism: str
    revealed: bool
    introduction: dict[str, Any]
    counterparty_contact: dict[str, Any]
    retention: dict[str, Any] | None = None


class IntroductionDeletedOutcome(BaseModel):
    """The deleted outcome: an introduction's contacts are gone, and since when.

    ``code`` is :data:`INTRODUCTION_PAYLOADS_DELETED`, custody's one code for
    every deletion, written out because a ``Literal`` admits only a literal.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: Literal["introduction_payloads_deleted"]
    payloads_deleted_at: str


class IntroductionPayloadsDeletion(BaseModel):
    """The outcome of an operator deleting one introduction's contact payloads.

    ``redacted`` says whether this call deleted them. ``payloads_deleted_at`` is when
    they were deleted, by this call or an earlier one, and None when the deal never
    revealed an introduction.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    obligation_ref: str
    redacted: bool
    payloads_deleted_at: str | None


__all__ = [
    "DELETE_INTRODUCTION_PAYLOADS_OPERATION",
    "INTRODUCTION_PAYLOADS_DELETED",
    "INTRODUCTION_END_OPERATION",
    "INTRODUCTION_END_ROUTE",
    "INTRODUCTION_PAYLOADS_ROUTE",
    "INTRODUCTION_READ_OPERATION",
    "INTRODUCTION_ROUTE",
    "INTRODUCTION_START_OPERATION",
    "INTRODUCTION_START_ROUTE",
    "IntroductionDeletedOutcome",
    "IntroductionEnd",
    "IntroductionPayloadsDeletion",
    "IntroductionReveal",
    "IntroductionStart",
    "ObligationRef",
    "validate_obligation_ref",
]
