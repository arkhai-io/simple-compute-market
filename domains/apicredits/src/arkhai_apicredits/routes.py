"""The API-credits route resource: the plain API one route of a provider serves.

``service`` is the route's service identity, the name a grant is scoped to.
"""

from __future__ import annotations

from typing import ClassVar, Final, Literal

from arkhai_api_contracts.models import RouteResource, ServiceIdentity
from pydantic import Field

#: The block's own contract, which is not the listing's kind.
API_CREDITS_ROUTE_KIND: Final = "api_credits.route.v1"


class ApiCreditsRouteResource(RouteResource):
    KIND: ClassVar[str] = API_CREDITS_ROUTE_KIND

    kind: Literal[API_CREDITS_ROUTE_KIND]  # type: ignore[valid-type]
    service: ServiceIdentity
    openapi_url: str | None = Field(default=None, min_length=1)

    @property
    def service_identity(self) -> str:
        return self.service
