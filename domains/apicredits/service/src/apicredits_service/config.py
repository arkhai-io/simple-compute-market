"""
The application's configuration: the layered settings, with its secrets resolved.

The settings resolve as ``apicredits_service.settings_source`` describes; a
mounted storefront TOML is a further fallback for `storefront_admin_key`, below
every configured source (see below). Everything here resolves at import, so an
unreadable secret fails while an operator is watching.

storefront_admin_key resolution:
  ``storefront_admin_key_file`` selects one exact role-scoped secret file.
  Inline and file values are mutually exclusive. The historical mounted
  storefront-TOML fallback remains for non-Compose deployments that have not
  selected either explicit source.
"""

from __future__ import annotations

import os
import stat
import tomllib
from pathlib import Path
from typing import List

from arkhai_api.labels import IssuanceLabel
from arkhai_api_authority import AuthorityConfig, CapacityProfile
from arkhai_apicredits.routes import ApiCreditsRouteResource
from dynaconf import Dynaconf
from market_authenticated_requests import AuthenticatedRequestsSettings
from market_resource_pools import DEFAULT_POOL_ID
from market_resource_pools_contracts import BACKED

from apicredits_service.settings_source import load_settings_source

_dynaconf = load_settings_source()


def _resolve_storefront_admin_key_from_mount() -> str:
    """Read `admin_api_key` from a mounted storefront TOML, if present.

    Returns the value or "" if no candidate file exists or the key is
    missing. Errors (malformed TOML, permission denied) fall back
    silently so a misconfigured mount can't crash service startup.
    """
    candidates: List[Path] = []
    override = os.environ.get("STOREFRONT_TOML_PATH", "").strip()
    if override:
        candidates.append(Path(override))
    candidates.append(Path("/etc/arkhai/storefront.toml"))

    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = tomllib.loads(path.read_text())
        except (OSError, tomllib.TOMLDecodeError):
            continue
        key = data.get("admin_api_key")
        if isinstance(key, str) and key:
            return key
    return ""


def _read_admin_key_file(file_name: str) -> str:
    path = Path(file_name)
    try:
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode):
            raise RuntimeError("storefront_admin_key_file must be a regular file")
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError("storefront_admin_key_file cannot be read") from exc
    if not value:
        raise RuntimeError("storefront_admin_key_file is empty")
    return value


_inline_key = str(_dynaconf.get("storefront_admin_key", "") or "")
_key_file = str(_dynaconf.get("storefront_admin_key_file", "") or "")
if _inline_key and _key_file:
    raise RuntimeError(
        "storefront_admin_key and storefront_admin_key_file are mutually exclusive"
    )
if _key_file:
    _dynaconf.set("storefront_admin_key", _read_admin_key_file(_key_file))
elif not _inline_key:
    _fallback_key = _resolve_storefront_admin_key_from_mount()
    if _fallback_key:
        _dynaconf.set("storefront_admin_key", _fallback_key)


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


# The API-credits deployment of the family authority: its label, the one
# capacity profile its pool and reservations carry, and its key namespace.
ISSUANCE_LABEL = IssuanceLabel("api-credits", "api-credit-fulfillment.v1")

CAPACITY_PROFILE = CapacityProfile(
    offering_mode="api_credits",
    pool_provider="api_credits",
    pool_id=DEFAULT_POOL_ID,
    pool_label="Default Pool",
    deliverable_modes=frozenset({"api_credits"}),
    advertisable_modes=frozenset({"api_credits"}),
    backing=BACKED,
    route_resource=ApiCreditsRouteResource,
)

authority_config = AuthorityConfig(
    label=ISSUANCE_LABEL,
    profile=CAPACITY_PROFILE,
    database_url=str(settings.database_url),
    distribution="arkhai-apicredits-service",
    key_prefix="ak",
)
