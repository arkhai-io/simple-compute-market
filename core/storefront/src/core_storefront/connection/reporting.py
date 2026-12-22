"""The connection a running storefront reports.

The installed marker records each setting the connection installed with the
digest of its value. A storefront reads each of those settings as it is
resolved, over its public configuration, its secret overlay and its environment,
and reports the connection only while every one still resolves to the value
installed: where one has been overridden, replaced or removed, the storefront is
not running on that connection, so it reports none and logs which settings
differ. The log names settings only, never a value or a digest.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from core_storefront.connection.settings import setting_at, sha256_hex
from core_storefront.connection_config import InstalledConnection

logger = logging.getLogger(__name__)


def differing_settings(
    installed: InstalledConnection, settings: Mapping[str, Any]
) -> tuple[str, ...]:
    """Each setting ``installed`` owns that resolved ``settings`` do not give the
    value installed there, by its path."""
    differing: list[str] = []
    for owned in installed.owns:
        setting = setting_at(owned.setting)
        value = None if setting is None else setting.effective_value(settings)
        if value is None or sha256_hex(str(value)) != owned.sha256:
            differing.append(owned.setting)
    return tuple(differing)


def reported_connection(
    installed: InstalledConnection | None, settings: Mapping[str, Any]
) -> str | None:
    """The id of the connection a storefront resolving ``settings`` reports,
    ``None`` when it holds none or does not run on the values it installed."""
    if installed is None:
        return None
    differing = differing_settings(installed, settings)
    if differing:
        logger.warning(
            "the storefront reports no connection: these settings no longer resolve to "
            "the values connection %s installed: %s",
            installed.connection,
            ", ".join(differing),
        )
        return None
    return installed.connection


__all__ = ["differing_settings", "reported_connection"]
