"""Pydantic model for POST /api/v1/write-access/check."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class WriteAccessCheckResponse(BaseModel):
    """A write-access check's answer for a key that grants a write.

    A key that grants none is refused, as a write presenting it is refused where
    the registry requires write keys, so this answer is only ever ``granted``.
    """

    granted: Literal[True] = Field(description="The presented key grants a write")
    scope: Literal["write"] = Field(description="The presented key's scope")
    key_id: int = Field(description="The id the registry's operator knows the key by")
    write_key_required: bool = Field(
        description="Whether the registry requires a write key for its writes; a check judges the key either way"
    )
