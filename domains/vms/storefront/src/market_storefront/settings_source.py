"""The VM storefront's layered settings, as Dynaconf merges them, read when asked.

The packaged ``settings.toml`` first, then each storefront configuration file
present (``market_config.config_loader.storefront_config_files``), or the files
a caller names (``market_config.explicit_layers``), then the ``STOREFRONT_``
environment. Loading validates nothing and opens no file a
setting names, so the migration command, which needs only the database path
and the log level, reads them here without the storefront's chains, identity,
or base URL being resolved; ``market_storefront.utils.config`` resolves those
for the application.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from dynaconf import Dynaconf
from market_config.explicit_layers import StorefrontLayers, storefront_settings

DEFAULTS_FILE = Path(__file__).resolve().parent / "settings.toml"


#: The layers ``named_layers`` states for the process, or None for the fixed files.
_named: StorefrontLayers | None = None


@contextmanager
def named_layers(layers: StorefrontLayers) -> Iterator[None]:
    """Make :func:`settings_source` read ``layers``, not the fixed files, when
    it is given none.

    For a command working on named files: ``market_storefront.utils.config``
    loads settings when first imported, and imported inside this context it
    loads the named files rather than the fixed ones.
    """
    global _named
    previous = _named
    _named = layers
    try:
        yield
    finally:
        _named = previous


def settings_source(layers: StorefrontLayers | None = None) -> Dynaconf:
    """The layered settings, read from disk now.

    ``layers`` names the configuration files, and may hold the secret overlay
    in memory, in place of the fixed files a running storefront reads; they
    merge as the fixed files do.
    """
    return storefront_settings(
        defaults_file=DEFAULTS_FILE,
        envvar_prefix="STOREFRONT",
        envvar_separator="__",
        layers=_named if layers is None else layers,
    )
