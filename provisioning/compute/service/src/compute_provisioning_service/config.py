"""
Centralised dynaconf configuration loader.

Resolution order (highest priority wins):
  1. PROVISIONING_* environment variables, including values loaded by Dynaconf
     from its discovered .env file when the same process variable is not already set
  2. config-<profile>.yml files (in CONFIG_DIRECTORY, one per ACTIVE_PROFILES entry)
  3. config.yml  (in CONFIG_DIRECTORY)
  4. settings.toml  (committed defaults / schema documentation)

Profile selection:
  Set CONFIG_DIRECTORY to the directory containing config YAML files.
  Set ACTIVE_PROFILES to a comma-separated list of profile names, e.g.:
    ACTIVE_PROFILES=local          → loads config/config-local.yml
    ACTIVE_PROFILES=production     → loads config/config-production.yml

  In Kubernetes the ConfigMap mounts config-production.yml into CONFIG_DIRECTORY
  and the Deployment sets ACTIVE_PROFILES=production.
  Locally, copy config/config-local.yml.example to config/config-local.yml
  and set ACTIVE_PROFILES=local (or add it to .env). Dynaconf uses its normal
  .env discovery; this service does not add .env.local loading.

All includes are optional — missing files are silently skipped.  This means
a fresh checkout with no config-local.yml and no ACTIVE_PROFILES set will
load only settings.toml, which provides safe defaults for local development.
Marketplace public principals are ordinary ``identity`` and
``storefront_identity`` configuration. The matching service credential is
never a setting: ``identity.credential_file`` names the file holding it, which
the composition root reads once to build the signer.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from dynaconf import Dynaconf
from market_authenticated_requests import AuthenticatedRequestsSettings
from market_config import (
    DynaconfBootstrapOptions,
    DynaconfBootstrapResult,
    load_dynaconf,
)
from pydantic import ValidationError

# The service owns environment lookup and optional-include policy; the shared kit
# owns deterministic profile/include resolution and Dynaconf construction.
_SRC_DIR = Path(__file__).parent
_BOOTSTRAP_OPTIONS = DynaconfBootstrapOptions(
    default_config_directory=_SRC_DIR / "config",
    settings_files=(_SRC_DIR / "settings.toml",),
    envvar_prefix="PROVISIONING",
    nested_separator_keyword="envvar_separator",
    filter_missing_includes=True,
)


def _load_bootstrap(
    *, config_directory: str | None, active_profiles: str
) -> DynaconfBootstrapResult:
    """Build settings from the resolver values this composition root reads.

    With no directory the packaged one is read, and an empty profile list layers
    no profile.
    """

    return load_dynaconf(
        _BOOTSTRAP_OPTIONS,
        config_directory=config_directory,
        active_profiles=active_profiles,
    )


# Each setting the service no longer reads, with the setting that replaced it.
# A retired key is refused rather than ignored: a profile still stating the old
# VM playbook name would otherwise run the default playbook without a word, and
# one still stating an INI inventory would start with none of its hosts
# registered. Any statement is refused, an empty one included, so no packaged
# layer may state one.
RETIRED_SETTINGS: Mapping[str, str] = {
    "playbook_path": "vm_playbook_path",
    "inventory_ini": "host_definitions_path",
    "inventory_path": "host_definitions_path",
}


class RetiredSettingsError(RuntimeError):
    """The configuration states a setting the service no longer reads."""


class InvalidSettingError(ValueError):
    """The configuration states a value a setting refuses, named by its key."""


_bootstrap = _load_bootstrap(
    config_directory=os.environ.get("CONFIG_DIRECTORY"),
    active_profiles=os.environ.get("ACTIVE_PROFILES", ""),
)
_CONFIG_DIR = _bootstrap.config_directory
_active_profiles = list(_bootstrap.active_profiles)
_includes = [str(path) for path in _bootstrap.includes]
_dynaconf = _bootstrap.settings


class Settings:
    """Thin wrapper around dynaconf that adds typed path properties.

    Simple scalar values are delegated to dynaconf via ``__getattr__``.
    Path properties that require ``Path`` coercion live here as
    ``@property`` accessors.

    All filesystem paths must be supplied explicitly — there is no runtime
    path discovery. Set them via ACTIVE_PROFILES config files or
    PROVISIONING_* env vars.
    """

    def __init__(self, source: Dynaconf) -> None:
        self._source = source

    def __getattr__(self, name: str):  # type: ignore[override]
        return getattr(self._source, name)

    @property
    def is_sqlite(self) -> bool:
        return str(self._source.database_url).startswith("sqlite")

    def stated_retired_settings(self) -> tuple[str, ...]:
        """Every retired setting any configuration layer states."""
        return tuple(name for name in RETIRED_SETTINGS if self._source.exists(name))

    def refuse_retired_settings(self) -> None:
        """Raise naming each stated retired setting and its replacement."""
        stated = self.stated_retired_settings()
        if stated:
            raise RetiredSettingsError(
                "the provisioning configuration states retired settings: "
                + "; ".join(
                    f"{name} (state {RETIRED_SETTINGS[name]} instead)" for name in stated
                )
            )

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
    def authenticated_requests(self) -> AuthenticatedRequestsSettings:
        """The admission core's retention of recorded outcomes and its sweep
        interval, each 24 hours unless ``authenticated_requests`` states it.

        A value that is not a positive whole number of seconds, or a key the
        section does not hold, is refused, naming each such key in full.
        """
        section = self._source.get("authenticated_requests")
        stated = {str(key).lower(): value for key, value in section.items()} if hasattr(section, "items") else {}
        try:
            return AuthenticatedRequestsSettings.model_validate(stated)
        except ValidationError as invalid:
            refused = []
            for error in invalid.errors():
                key = "authenticated_requests." + ".".join(str(part) for part in error["loc"])
                if error["type"] == "extra_forbidden":
                    refused.append(f"{key} is not a setting")
                else:
                    refused.append(
                        f"{key} must be a positive whole number of seconds, not {error['input']!r}"
                    )
            raise InvalidSettingError(
                "the provisioning configuration states invalid settings: " + "; ".join(refused)
            ) from None

    @property
    def resolved_vm_playbook_path(self) -> Path:
        return Path(str(self._source.vm_playbook_path)).resolve()

    @property
    def resolved_bare_metal_playbook_path(self) -> Path:
        return Path(str(self._source.bare_metal_playbook_path)).resolve()

    @property
    def resolved_pool_definitions_path(self) -> Path | None:
        raw = str(getattr(self._source, "pool_definitions_path", "") or "").strip()
        return Path(raw).resolve() if raw else None

    @property
    def resolved_pool_seed_path(self) -> Path | None:
        """The fresh-site pool seed document, or ``None`` when seeding is off.

        A relative path resolves against the directory of ``settings.toml``,
        where the packaged seed document lives, so the default names it in an
        installed wheel whatever the working directory.
        """
        raw = str(getattr(self._source, "pool_seed_path", "") or "").strip()
        if not raw:
            return None
        path = Path(raw)
        return (path if path.is_absolute() else _SRC_DIR / path).resolve()

    @property
    def resolved_host_definitions_path(self) -> Path | None:
        raw = str(getattr(self._source, "host_definitions_path", "") or "").strip()
        return Path(raw).resolve() if raw else None

    @property
    def resolved_capacity_definitions_path(self) -> Path | None:
        raw = str(getattr(self._source, "capacity_definitions_path", "") or "").strip()
        return Path(raw).resolve() if raw else None

    @property
    def management_vars_path(self) -> Path:
        return Path(str(self._source.management_vars_path)).resolve()


settings = Settings(_dynaconf)
