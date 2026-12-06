"""The API-credits route resource: the plain API one route of a provider serves.

``service`` is the route's service identity, the name a grant is scoped to.
"""

from __future__ import annotations

from typing import ClassVar, Literal

from arkhai_api_contracts.models import RouteResource
from pydantic import Field, field_validator

API_CREDITS_ROUTE_KIND = "apicredits.v1"


class ApiCreditsRouteResource(RouteResource):
    KIND: ClassVar[str] = API_CREDITS_ROUTE_KIND

    kind: Literal["apicredits.v1"]
    service: str = Field(min_length=1, max_length=255)
    openapi_url: str | None = Field(default=None, min_length=1)

    @field_validator("service")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must be non-empty")
        return value

    @property
    def service_identity(self) -> str:
        return self.service
