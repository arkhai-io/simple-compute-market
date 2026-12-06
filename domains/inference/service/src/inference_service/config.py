"""The service's settings and the inference deployment of the family authority.

The settings resolve as ``inference_service.settings_source`` describes.
"""

from __future__ import annotations

from pathlib import Path

from arkhai_api_authority import AuthorityConfig, CapacityProfile
from arkhai_inference.label import INFERENCE_LABEL
from arkhai_inference.listings import INFERENCE_OFFERING_MODE
from arkhai_inference.routes import InferenceRouteResource
from dynaconf import Dynaconf
from market_authenticated_requests import AuthenticatedRequestsSettings
from market_resource_pools import DEFAULT_POOL_ID
from market_resource_pools_contracts import BACKED

from inference_service.settings_source import load_settings_source

_dynaconf = load_settings_source()


class Settings:
    """Thin wrapper around dynaconf that adds typed accessors."""

    def __init__(self, source: Dynaconf) -> None:
        self._source = source

    def __getattr__(self, name: str):  # type: ignore[override]
        return getattr(self._source, name)

    @property
    def is_sqlite(self) -> bool:
        return str(self._source.database_url).startswith("sqlite")

    @property
    def authenticated_requests(self) -> AuthenticatedRequestsSettings:
        """The admission core's retention of recorded outcomes and its sweep
        interval, each 24 hours unless ``authenticated_requests`` states it.

        A value that is not a positive whole number of seconds is refused,
        naming the key.
        """
        section = self._source.get("authenticated_requests")
        stated = {str(key).lower(): value for key, value in section.items()} if hasattr(section, "items") else {}
        return AuthenticatedRequestsSettings.model_validate(stated)

    @property
    def configured_time_source(self) -> object | None:
        """The value ``time.source`` states, or ``None`` when no layer states it.

        Returned as stated, for the composition root to install or refuse; a
        ``time`` that is not a table states no source.
        """
        section = self._source.get("time")
        if not hasattr(section, "items"):
            return None
        return {str(key).lower(): item for key, item in section.items()}.get("source")

    @property
    def resolved_route_definitions_path(self) -> Path | None:
        """The mounted route-definitions document, or ``None`` when none is configured."""
        raw = str(self._source.get("route_definitions_path", "") or "").strip()
        return Path(raw).resolve() if raw else None


settings = Settings(_dynaconf)


# The label is shared with the inference storefront; the profile is the only one
# this service's pool and reservations carry.
ISSUANCE_LABEL = INFERENCE_LABEL

CAPACITY_PROFILE = CapacityProfile(
    offering_mode=INFERENCE_OFFERING_MODE,
    pool_provider="inference",
    pool_id=DEFAULT_POOL_ID,
    pool_label="Default Pool",
    deliverable_modes=frozenset({INFERENCE_OFFERING_MODE}),
    advertisable_modes=frozenset({INFERENCE_OFFERING_MODE}),
    backing=BACKED,
    route_resource=InferenceRouteResource,
)

authority_config = AuthorityConfig(
    label=ISSUANCE_LABEL,
    profile=CAPACITY_PROFILE,
    database_url=str(settings.database_url),
    distribution="arkhai-inference-service",
    key_prefix="ik",
)
