"""A storefront's layered settings over files named explicitly.

A storefront reads its packaged defaults, then its layer files — its own
``storefront.toml``, a rendered ``storefront.json``, then the secret overlay
``storefront.secrets.toml``, which wins — then its environment. Run as the
storefront, the layer files are the fixed ones under the XDG configuration
directory (``config_loader.storefront_config_files``). A tool working on a
storefront's own files names them instead, and may hold the overlay in memory,
such as an overlay it has not yet written; either way the settings are merged
exactly as the storefront merges its fixed files, so what the tool judges is
what the storefront would read. The one difference is that a tool naming its
files refuses what would have the loader read something else than the files
named: its controls, a value naming a file for it to read, and a hooks file beside
a named file, which it would execute.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from dynaconf import Dynaconf
from dynaconf.loaders import env_loader
from dynaconf.loaders.base import BaseLoader
from dynaconf.vendor import tomllib

from .config_loader import storefront_config_files


#: What the settings' history names an overlay held in memory as its source.
HELD_OVERLAY_SOURCE = "secret overlay (in memory)"


#: The settings loader's own controls are named ``*_FOR_DYNACONF``, with a few
#: exceptions. Among them are ones that read other files or sources than those
#: the loader is built with, or skip those, and its releases differ in which.
#: Every one is refused, from the environment or a named file.
_CONTROL_SUFFIX = "_FOR_DYNACONF"
_OTHER_CONTROLS = frozenset(
    {"DYNACONF_INCLUDE", "DYNACONF_SETTINGS", "DYNACONF_SETTINGS_MODULE", "SETTINGS_MODULE"}
)

#: The value token by which some releases of the loader read the file a value
#: names.
_READS_A_FILE = "@read_file"

#: A character written as an escape, which a value's decoding turns back.
_ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|U([0-9a-fA-F]{8})|x([0-9a-fA-F]{2}))")


def _is_control(name: str) -> bool:
    """Whether ``name``, a variable's or a top-level key's, is a loader control."""
    base = name.upper().split("__")[0]
    return base.endswith(_CONTROL_SUFFIX) or base in _OTHER_CONTROLS


def _reads_a_file(value: object) -> bool:
    """Whether a string anywhere in ``value`` names a file for the loader to
    read, however many times it is escaped."""
    if isinstance(value, dict):
        return any(_reads_a_file(item) for pair in value.items() for item in pair)
    if isinstance(value, list):
        return any(_reads_a_file(item) for item in value)
    if not isinstance(value, str):
        return False
    while True:
        decoded = _ESCAPE.sub(
            lambda found: chr(min(int(next(filter(None, found.groups())), 16), 0x10FFFF)),
            value,
        )
        if decoded == value:
            return _READS_A_FILE in value
        value = decoded


class StorefrontLayerError(ValueError):
    """The named layers cannot be read as named; names a path or a variable,
    never a value."""


def _as_toml(value: str) -> object:
    """An environment value as the loader parses it, or as stated where it is no
    TOML value."""
    try:
        return tomllib.loads(f"value={value}")["value"]
    except ValueError:
        return value


def _refuse_source_controls(envvar_prefix: str) -> None:
    # The loader takes the environment under its own prefix too.
    prefixes = (f"{envvar_prefix}_", "DYNACONF_")

    def controls(name: str, value: str) -> bool:
        upper = name.upper()
        if _is_control(upper):
            return True
        return any(
            upper.startswith(prefix)
            and (
                _is_control(upper.removeprefix(prefix))
                # Both, since TOML can spell the token across a line break.
                or _reads_a_file(value)
                or _reads_a_file(_as_toml(value))
            )
            for prefix in prefixes
        )

    stated = sorted(name for name, value in os.environ.items() if controls(name, value))
    if stated:
        raise StorefrontLayerError(
            f"unset {', '.join(stated)}: the settings loader would read something "
            "else than the files named"
        )


@dataclass(frozen=True, slots=True)
class StorefrontLayers:
    """A storefront's layer files, lowest first, named explicitly.

    ``public`` are the public layers in load order. ``overlay`` is the secret
    overlay, which wins over them: its path, its TOML bytes held in memory, or
    ``None`` for no overlay.
    """

    public: tuple[Path, ...]
    overlay: Path | bytes | None = None


#: The file the settings loader executes when it finds one beside a file it
#: loads, taking values from it.
_HOOKS_FILE = "dynaconf_hooks.py"


def _refuse_hooks(layers: StorefrontLayers) -> None:
    named = list(layers.public)
    if isinstance(layers.overlay, Path):
        named.append(layers.overlay)
    for path in named:
        hooks = path.absolute().parent / _HOOKS_FILE
        if os.path.lexists(hooks):
            raise StorefrontLayerError(
                f"move {hooks} away: the settings loader would run it beside {path.name}"
            )


def _refuse_in_layer(content: bytes, *, json_layer: bool, name: str) -> None:
    """Refuse a layer whose own keys or values would have the loader read
    something else than the files named."""
    try:
        text = content.decode("utf-8")
        document = json.loads(text) if json_layer else tomllib.loads(text)
    except ValueError:
        # A parser's message quotes the text it stopped at, a secret among it.
        raise StorefrontLayerError(f"{name} cannot be parsed") from None
    if isinstance(document, dict):
        controls = sorted(key for key in document if _is_control(key))
        if controls:
            raise StorefrontLayerError(
                f"{name} states {', '.join(controls)}, by which the settings loader "
                "would read something else than the files named"
            )
    if _reads_a_file(document):
        raise StorefrontLayerError(
            f"{name} uses {_READS_A_FILE}, which would have the settings loader read "
            "a file that is not named"
        )


def _named_file(path: Path) -> str:
    resolved = path.absolute()
    if not resolved.is_file() or not os.access(resolved, os.R_OK):
        raise StorefrontLayerError(f"configuration layer {resolved} is not a readable file")
    _refuse_in_layer(
        resolved.read_bytes(), json_layer=resolved.suffix == ".json", name=str(resolved)
    )
    return str(resolved)


class _HeldOverlayLoader(BaseLoader):
    """Dynaconf's TOML loading of text, its source named by a fixed label:
    Dynaconf otherwise names a text's source by the text itself, which holds the
    overlay's secrets."""

    def get_source_data(self, files):
        (text,) = files
        content = self.string_reader(text)
        return {HELD_OVERLAY_SOURCE: content} if content else {}


def _load_held_overlay(settings: Dynaconf, overlay: bytes) -> None:
    """Merge ``overlay`` into ``settings`` as an included TOML file is merged,
    leaving none of its text or values in the settings' history."""
    _HeldOverlayLoader(
        obj=settings,
        env=settings.current_env,
        identifier="toml",
        extensions=(".toml",),
        file_reader=tomllib.load,
        string_reader=tomllib.loads,
    ).load(filename=[overlay.decode("utf-8")], silent=False)
    history = settings.loaded_by_loaders
    for source in [key for key in history if key.identifier == HELD_OVERLAY_SOURCE]:
        history[source] = {}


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
    the last layer either way. With ``layers``, a loader control, or a value
    naming a file to read, in the environment or a layer, and a hooks file beside
    a named file are refused before the loader reads any file.
    """

    if layers is not None:
        _refuse_source_controls(envvar_prefix)
        _refuse_hooks(layers)

    held = layers.overlay if layers is not None and isinstance(layers.overlay, bytes) else None
    if held is not None:
        _refuse_in_layer(held, json_layer=False, name="the secret overlay")
    if layers is None:
        includes = [str(path) for path in storefront_config_files() if Path(path).exists()]
    else:
        includes = [_named_file(path) for path in layers.public]
        if isinstance(layers.overlay, Path):
            includes.append(_named_file(layers.overlay))
    settings = Dynaconf(
        settings_file=[str(defaults_file)],
        includes=[] if held is not None else includes,
        envvar_prefix=envvar_prefix,
        envvar_separator=envvar_separator,
        load_dotenv=False,
        environments=False,
        merge_enabled=True,
    )
    if held is not None:
        # The sequence Dynaconf runs for includes, with the held overlay the
        # last of them: the environment is loaded again only once they have all
        # merged. Loading it between them would order a value the environment
        # merges into a list differently than files do.
        if includes:
            settings.load_file(path=includes)
        _load_held_overlay(settings, held)
        env_loader.load(settings, settings.current_env, silent=True)
    return settings


__all__ = ["StorefrontLayerError", "StorefrontLayers", "storefront_settings"]
