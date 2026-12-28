"""
The application's configuration: the layered settings, with its secrets resolved.

The settings resolve as ``apicredits_service.settings_source`` describes.
Everything here resolves at import, so an unreadable secret fails while an
operator is watching.

The admin key is ``storefront_admin_key``, stated inline, or the content of the
file ``storefront_admin_key_file`` names. The two are mutually exclusive, no
other source is read, and with neither the service holds no admin key.
"""

from __future__ import annotations

import stat
from pathlib import Path

from dynaconf import Dynaconf
from market_authenticated_requests import AuthenticatedRequestsSettings

from apicredits_service.settings_source import load_settings_source

_dynaconf = load_settings_source()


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


settings = Settings(_dynaconf)
