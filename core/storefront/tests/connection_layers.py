"""Resolvers the connection tests judge a candidate overlay through.

``storefront_resolver`` resolves over ``market_config``'s explicit-layers
construction, which both storefronts' settings sources call, with a small
packaged-defaults file and a validator double standing in for a storefront's own
validation. ``replacing_resolver`` is a double whose higher layer replaces a lower
list whole, which no storefront's loader does today.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from market_config.explicit_layers import StorefrontLayers, storefront_settings

from core_storefront.connection.installation import install_prepared, prepare_installation
from core_storefront.connection.judgement import ConfigurationRefused, ConfigurationResolver
from core_storefront.connection.overlay import OverlayWrite
from core_storefront.connection.settings import ConnectionValues

PREFIX = "CONNTEST"

Validator = Callable[[Mapping[str, Any]], None]


def write_defaults(directory: Path) -> Path:
    path = directory / "packaged-defaults.toml"
    path.write_text('agent_id = "packaged"\npolicies = ["packaged"]\n', encoding="utf-8")
    return path


def _section(settings: Mapping[str, Any], *names: str) -> Any:
    current: Any = settings
    for name in names:
        if not isinstance(current, Mapping):
            return None
        current = next(
            (value for key, value in current.items() if str(key).lower() == name.lower()), None
        )
    return current


def payments_forms_exclusive(settings: Mapping[str, Any]) -> None:
    """A storefront's refusal of a Payments key stated in both forms."""
    section = _section(settings, "Settlement", "arkhai_payments")
    if isinstance(section, Mapping) and {"api_key", "api_key_env"} <= {
        str(key).lower() for key in section
    }:
        raise ConfigurationRefused(
            "Settlement.arkhai_payments: api_key and api_key_env are mutually exclusive"
        )


def storefront_resolver(
    *, defaults: Path, public: Path, validator: Validator | None = payments_forms_exclusive
) -> ConfigurationResolver:
    def resolve(overlay: bytes | None, *, validate: bool) -> Mapping[str, Any]:
        settings = storefront_settings(
            defaults_file=defaults,
            envvar_prefix=PREFIX,
            envvar_separator="__",
            layers=StorefrontLayers(public=(public,), overlay=overlay),
        )
        resolved = settings.as_dict()
        if validate and validator is not None:
            validator(resolved)
        return resolved

    return resolve


def _replaced(lower: dict[str, Any], higher: Mapping[str, Any]) -> dict[str, Any]:
    merged = dict(lower)
    for key, value in higher.items():
        existing = next((k for k in merged if k.lower() == key.lower()), None)
        if existing is not None and isinstance(value, Mapping) and isinstance(merged[existing], dict):
            merged[existing] = _replaced(merged[existing], value)
        else:
            if existing is not None:
                del merged[existing]
            merged[key] = value
    return merged


def replacing_resolver(*, defaults: Path, public: Path) -> ConfigurationResolver:
    def resolve(overlay: bytes | None, *, validate: bool) -> Mapping[str, Any]:
        resolved: dict[str, Any] = {}
        for layer in (defaults.read_bytes(), public.read_bytes(), overlay):
            if layer is not None:
                resolved = _replaced(resolved, tomllib.loads(layer.decode("utf-8")))
        return resolved

    return resolve


def install(
    overlay: Path,
    values: ConnectionValues,
    *,
    public: Mapping[str, Any],
    resolve: ConfigurationResolver,
    replace_manual: bool = False,
) -> OverlayWrite:
    """Prepare and make an installation, as a caller keeping no record would."""
    return install_prepared(
        prepare_installation(
            overlay, values, public=public, resolve=resolve, replace_manual=replace_manual
        )
    )
