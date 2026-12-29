"""The listing operations' request classes written by hand, which stand in for their
schemas of the registry's specification: each refuses null for a member its schema says may
be left out and is never null, which a generated class would read as the member left out."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr


class ListingCandidate(BaseModel):
    """A listing to check, with whatever other terms its document carries."""

    model_config = ConfigDict(extra="allow")

    listing_id: StrictStr
    storefront_url: StrictStr = ""
    listing_resource: dict[str, Any] = Field(default_factory=dict)
    accepted_escrows: list[dict[str, Any]] = Field(default_factory=list)
    settlement_options: list[dict[str, Any]] = Field(default_factory=list)
    demands: list[dict[str, Any]] = Field(default_factory=list)
    max_duration_seconds: Optional[StrictInt] = None


class ListingUpdate(BaseModel):
    """The fields to change, and any other a caller sent, which the handler names in its
    refusal. ``model_fields_set`` says which were sent."""

    model_config = ConfigDict(extra="allow")

    status: StrictStr = ""
    oracle_address: Optional[StrictStr] = None
