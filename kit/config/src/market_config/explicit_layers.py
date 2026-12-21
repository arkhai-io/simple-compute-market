"""A storefront's layered settings over files named explicitly.

A storefront reads its packaged defaults, then its layer files — its own
``storefront.toml``, a rendered ``storefront.json``, then the secret overlay
``storefront.secrets.toml``, which wins — then its environment. Run as the
storefront, the layer files are the fixed ones under the XDG configuration
directory (``config_loader.storefront_config_files``). A tool working on a
storefront's own files names them instead, and may hold the overlay in memory,
such as an overlay it has not yet written; either way the settings are merged
exactly as the storefront merges its fixed files, so what the tool judges is
what the storefront would read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dynaconf import Dynaconf
from dynaconf.loaders import env_loader, toml_loader

from .config_loader import storefront_config_files


class StorefrontLayerError(ValueError):
    """A named layer is not a readable file; names the path only."""


@dataclass(frozen=True, slots=True)
class StorefrontLayers:
    """A storefront's layer files, lowest first, named explicitly.

    ``public`` are the public layers in load order. ``overlay`` is the secret
    overlay, which wins over them: its path, its TOML bytes held in memory, or
    ``None`` for no overlay.
    """

    public: tuple[Path, ...]
    overlay: Path | bytes | None = None


def _named_file(path: Path) -> str:
    resolved = path.absolute()
    if not resolved.is_file() or not os.access(resolved, os.R_OK):
        raise StorefrontLayerError(f"configuration layer {resolved} is not a readable file")
    return str(resolved)


def storefront_settings(
    *,
    defaults_file: Path,
    envvar_prefix: str,
    envvar_separator: str,
    layers: StorefrontLayers | None = None,
) -> Dynaconf:
    """The storefront's settings as Dynaconf merges them, read now.

    With no ``layers``, the layer files are the fixed ones present under the
    XDG configuration directory, as a running storefront reads them. With
    ``layers``, they are the named files, each of which must exist, and the
    overlay those layers give. The environment, under ``envvar_prefix``, is
    the last layer either way.
    """

    if layers is None:
        includes = [str(path) for path in storefront_config_files() if Path(path).exists()]
    else:
        includes = [_named_file(path) for path in layers.public]
        if isinstance(layers.overlay, Path):
            includes.append(_named_file(layers.overlay))
    settings = Dynaconf(
        settings_file=[str(defaults_file)],
        includes=includes,
        envvar_prefix=envvar_prefix,
        envvar_separator=envvar_separator,
        load_dotenv=False,
        environments=False,
        merge_enabled=True,
    )
    if layers is not None and isinstance(layers.overlay, bytes):
        # An overlay held in memory goes through the loader an included file
        # does, as text, then the environment is loaded again, as Dynaconf
        # loads it again after its includes, so it stays the last layer.
        # Text ending in a newline is never read as a file name.
        text = layers.overlay.decode("utf-8")
        toml_loader.load(
            settings,
            env=settings.current_env,
            silent=False,
            filename=text if text.endswith("\n") else text + "\n",
        )
        env_loader.load(settings, settings.current_env, silent=True)
    return settings


__all__ = ["StorefrontLayerError", "StorefrontLayers", "storefront_settings"]
