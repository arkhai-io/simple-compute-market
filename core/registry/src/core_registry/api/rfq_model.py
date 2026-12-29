"""The RFQ operations' request classes written by hand, which stand in for their schemas
of the registry's specification: each refuses a member its schema does not state, and a
contact is judged by introduction custody's own validator."""

from __future__ import annotations

from typing import Literal, Optional

from market_introduction_custody_contracts import validate_contact_payload
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator


class RfqDeadlineMove(BaseModel):
    """A deadline move: the RFQ version its owner read, and the new deadline."""

    model_config = ConfigDict(extra="forbid")

    version: StrictInt = Field(ge=1)
    respond_by: StrictStr


class RfqClose(BaseModel):
    """A close, naming the RFQ that replaces it, if any."""

    model_config = ConfigDict(extra="forbid")

    replacement: Optional[StrictStr] = None


def _literal_true(value: object) -> object:
    # Only the JSON literal true is consent; a lax literal would take 1 for it.
    if value is not True:
        raise ValueError("consent must be the literal true")
    return value


class RfqRetentionShown(BaseModel):
    """The retention disclosure a consenting party was shown, as the registry's
    descriptor states it."""

    model_config = ConfigDict(extra="forbid")

    window_seconds: StrictInt
    basis: StrictStr
    scope: StrictStr


class RfqResponseDisclosed(BaseModel):
    """What a respondent consents under: the retention disclosure and the RFQ's
    latest deadline, which bounds how long its response may stay pending."""

    model_config = ConfigDict(extra="forbid")

    retention: RfqRetentionShown
    latest_respond_by: StrictStr


class RfqSelectionDisclosed(BaseModel):
    """What an owner consents under when it selects: the retention disclosure."""

    model_config = ConfigDict(extra="forbid")

    retention: RfqRetentionShown


class RfqResponseSubmission(BaseModel):
    """A response: the RFQ's buyer reference as its counterparty, the literal
    consent, what its sender was shown, its contact, and the node count it
    offers, if any."""

    model_config = ConfigDict(extra="forbid")

    counterparty: StrictStr
    consent: Literal[True]
    disclosed: RfqResponseDisclosed
    contact: dict[StrictStr, StrictStr]
    node_count: Optional[StrictInt] = Field(default=None, ge=1, le=1_000_000)

    @field_validator("consent", mode="before")
    @classmethod
    def validate_consent(cls, value: object) -> object:
        return _literal_true(value)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: dict[str, str]) -> dict[str, str]:
        # Introduction custody's one validator, so a contact admitted here is
        # one custody holds.
        return validate_contact_payload(value)


class RfqSelection(BaseModel):
    """A selection: the respondent's reference as its counterparty, the literal
    consent, what the owner was shown, and the owner's contact."""

    model_config = ConfigDict(extra="forbid")

    counterparty: StrictStr
    consent: Literal[True]
    disclosed: RfqSelectionDisclosed
    contact: dict[StrictStr, StrictStr]

    @field_validator("consent", mode="before")
    @classmethod
    def validate_consent(cls, value: object) -> object:
        return _literal_true(value)

    @field_validator("contact")
    @classmethod
    def validate_contact(cls, value: dict[str, str]) -> dict[str, str]:
        # Introduction custody's one validator, so a contact admitted here is
        # one custody holds.
        return validate_contact_payload(value)


class RfqAction(BaseModel):
    """A body stating nothing but what its path names: a withdrawal, a dismissal,
    or an introduction's end."""

    model_config = ConfigDict(extra="forbid")
