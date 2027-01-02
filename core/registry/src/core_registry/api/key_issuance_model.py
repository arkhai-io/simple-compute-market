"""The issuance's request class written by hand, which stands in for its schema of the
registry's specification: it strips a name's surrounding whitespace, as the name it
admits is the one stored and compared."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints


class ApiKeyIssuanceRequest(BaseModel):
    """An issuance's input: no field defaults, and none but these is admitted, so
    a repeat's input hides nothing the registry did not compare."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    scope: Literal["read", "write"]
