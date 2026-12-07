"""The inference route resource: what one route of an inference provider serves.

Its fields are the model card's served facts, which a listing takes from the
route. ``served_model_name`` is the route's service identity: the name a grant
is scoped to and the model server answers under.
"""

from __future__ import annotations

from typing import ClassVar, Final, Literal

from arkhai_api_contracts.models import RouteResource, ServiceIdentity
from pydantic import Field, field_validator

from arkhai_inference.listings.models import (
    MODEL_ID_PATTERN,
    OPENAI_V1_API_STYLE,
    SHA256_PATTERN,
    InferenceArchitecture,
    Provenance,
    Quantization,
)

#: The block's own contract, which is not the listing's kind.
INFERENCE_ROUTE_KIND: Final = "inference.route.v1"


class InferenceRouteResource(RouteResource):
    KIND: ClassVar[str] = INFERENCE_ROUTE_KIND

    kind: Literal[INFERENCE_ROUTE_KIND]  # type: ignore[valid-type]
    model_id: str = Field(pattern=MODEL_ID_PATTERN)
    served_model_name: ServiceIdentity
    artifact_ref: str = Field(min_length=1)
    artifact_digest: str | None = Field(default=None, pattern=SHA256_PATTERN)
    api_style: Literal["openai.v1"] = OPENAI_V1_API_STYLE
    context_length: int = Field(gt=0)
    max_completion_tokens: int | None = Field(default=None, gt=0)
    quantization: Quantization
    architecture: InferenceArchitecture
    supported_parameters: list[str]
    provenance: Provenance

    @field_validator("artifact_ref")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must be non-empty")
        return value

    @field_validator("supported_parameters")
    @classmethod
    def _non_blank_parameters(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("supported_parameters entries must be non-empty")
        return value

    @property
    def service_identity(self) -> str:
        return self.served_model_name
