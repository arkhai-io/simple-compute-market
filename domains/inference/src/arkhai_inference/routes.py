"""The inference route resource: what one route of an inference provider serves.

Its fields are the model card's served facts, which a listing takes from the
route. ``served_model_name`` is the route's service identity: the name a grant
is scoped to and the model server answers under.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from arkhai_api_contracts.models import RouteResource
from pydantic import Field, field_validator

from arkhai_inference.listings.models import (
    INFERENCE_KIND,
    MODEL_ID_PATTERN,
    OPENAI_V1_API_STYLE,
    SHA256_PATTERN,
    InferenceArchitecture,
    Provenance,
    Quantization,
)


class InferenceRouteResource(RouteResource):
    KIND: ClassVar[str] = INFERENCE_KIND

    kind: Literal["inference.v1"]
    model_id: str = Field(pattern=MODEL_ID_PATTERN)
    served_model_name: str = Field(min_length=1)
    artifact_ref: str = Field(min_length=1)
    artifact_digest: str | None = Field(default=None, pattern=SHA256_PATTERN)
    api_style: Literal["openai.v1"] = OPENAI_V1_API_STYLE
    context_length: int = Field(gt=0)
    max_completion_tokens: int | None = Field(default=None, gt=0)
    quantization: Quantization
    architecture: InferenceArchitecture
    supported_parameters: list[str]
    provenance: Provenance

    @field_validator("served_model_name", "artifact_ref")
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
