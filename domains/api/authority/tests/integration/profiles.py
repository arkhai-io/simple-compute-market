"""Test profiles, labels, and chain; nothing here names a deployed domain's values."""

from typing import ClassVar, Literal

from arkhai_api.labels import IssuanceLabel
from arkhai_api_authority import AuthorityConfig, CapacityProfile, authority_chain
from arkhai_api_contracts.models import RouteResource
from market_resource_pools_contracts import BACKED
from market_schema_migrations import Floor


class ExampleRouteResource(RouteResource):
    """A domain's block with the least a route needs: its kind and its service identity."""

    KIND: ClassVar[str] = "example.v1"

    kind: Literal["example.v1"]
    service: str
    note: str | None = None

    @property
    def service_identity(self) -> str:
        return self.service


LABEL = IssuanceLabel("example")
PROFILE = CapacityProfile(
    offering_mode="example",
    pool_provider="example",
    pool_id="default",
    pool_label="Default Pool",
    deliverable_modes=frozenset({"example"}),
    advertisable_modes=frozenset({"example"}),
    backing=BACKED,
    route_resource=ExampleRouteResource,
)
COMMAND = "example-service-migrate"
CHAIN = authority_chain(service="the example service", command=COMMAND, floor=Floor("0.0.0"))
CONFIG = AuthorityConfig(
    label=LABEL, profile=PROFILE, database_url="sqlite:///:memory:", distribution="example-service",
    key_prefix="ak",
)


def config_for(offering_mode: str) -> AuthorityConfig:
    profile = CapacityProfile(
        offering_mode=offering_mode,
        pool_provider=offering_mode,
        pool_id="default",
        pool_label="Default Pool",
        deliverable_modes=frozenset({offering_mode}),
        advertisable_modes=frozenset({offering_mode}),
        backing=BACKED,
        route_resource=ExampleRouteResource,
    )
    return AuthorityConfig(
        label=IssuanceLabel(offering_mode.replace("_", "-")), profile=profile,
        database_url="sqlite:///:memory:", distribution="example-service", key_prefix="ex",
    )
