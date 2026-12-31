"""The reader of `openapi-build.toml`, which states what the commands work on."""

from __future__ import annotations

import os.path
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from keyword import iskeyword
from pathlib import Path, PurePosixPath
from typing import Any

from openapi_build.errors import Refused

SETTINGS_FILE = "openapi-build.toml"
#: Where a release tag's pattern holds the release's version.
VERSION_PLACE = "{version}"


class SettingsError(Refused):
    """A settings file that cannot be read, or states what the tool does not know."""


class Kind(Enum):
    """What an output holds, by the name of its table."""

    PYTHON_CLASSES = "python-classes"
    PYTHON_CLIENT = "python-client"


@dataclass(frozen=True)
class Output:
    """One generated folder. Its paths, as every path of the settings, are relative to the
    folder of the settings file."""

    kind: Kind
    folder: str
    mapping: str | None = None


@dataclass(frozen=True)
class Service:
    """A specification, and what is generated from it."""

    name: str
    specification: str
    outputs: tuple[Output, ...] = ()

    @property
    def label(self) -> str:
        """The service as a message names it."""

        return f"{self.name} ({self.specification})"


@dataclass(frozen=True)
class Settings:
    """What a settings file states, and the folder it is in."""

    root: Path
    branch: str
    release_tags: str
    services: tuple[Service, ...] = ()
    #: Generated for a repository's own tests, and neither checked, compared nor compiled.
    test_clients: tuple[Service, ...] = ()
    rules_module: str | None = None

    def generated_folders(self) -> list[Path]:
        """Every folder the tool writes."""

        return [self.root / output.folder for service in (*self.services, *self.test_clients)
                for output in service.outputs]


#: The keys of each output's table, and whether it must state them.
_OUTPUT_KEYS: Mapping[Kind, Mapping[str, bool]] = {
    Kind.PYTHON_CLASSES: {"folder": True, "mapping": False},
    Kind.PYTHON_CLIENT: {"folder": True},
}
#: The outputs each array's tables may state, and whether they must state them. A test client
#: is only generated, so one with no output would do nothing.
_SERVICE_OUTPUTS: Mapping[Kind, bool] = {kind: False for kind in Kind}
_TEST_CLIENT_OUTPUTS: Mapping[Kind, bool] = {Kind.PYTHON_CLIENT: True}


def _known(stated: Mapping[str, Any], keys: Iterable[str], where: str) -> None:
    known = list(keys)
    for key in stated:
        if key not in known:
            raise SettingsError(f"{where} states {key}, which this version does not know; it knows {', '.join(known)}")


def _table(stated: Mapping[str, Any], key: str, where: str) -> Mapping[str, Any]:
    value = stated.get(key, {})
    if not isinstance(value, dict):
        raise SettingsError(f"{where} states {key}, which is not a table")
    return value


def _text(stated: Mapping[str, Any], key: str, where: str) -> str:
    if key not in stated:
        raise SettingsError(f"{where} states no {key}")
    value = stated[key]
    if not isinstance(value, str) or not value:
        raise SettingsError(f"{where} states {key} as {value!r}, which is not text")
    return value


def _output(kind: Kind, stated: Mapping[str, Any], where: str) -> Output:
    keys = _OUTPUT_KEYS[kind]
    _known(stated, keys, where)
    read = {key: _text(stated, key, where) for key, required in keys.items() if required or key in stated}
    return Output(kind, **read)


def _service(stated: Any, array: str, kinds: Mapping[Kind, bool]) -> Service:
    if not isinstance(stated, dict):
        raise SettingsError(f"{array} holds {stated!r}, which is not a table")
    name = _text(stated, "name", f"a table of [[{array}]]")
    where = f"{array} {name}"
    outputs = [kind.value for kind in kinds]
    _known(stated, ["name", "specification", *outputs], where)
    for kind, required in kinds.items():
        if required and kind.value not in stated:
            raise SettingsError(f"{where} states no {kind.value}")
    return Service(name, _text(stated, "specification", where), tuple(
        _output(Kind(each), _table(stated, each, where), f"{where}: {each}") for each in outputs if each in stated))


def _services(stated: Mapping[str, Any], array: str, kinds: Mapping[Kind, bool]) -> tuple[Service, ...]:
    tables = stated.get(array, [])
    if not isinstance(tables, list):
        raise SettingsError(f"{array} is not an array of tables, each written [[{array}]]")
    return tuple(_service(each, array, kinds) for each in tables)


def _refuse_unfit_folders(settings: Settings) -> None:
    """Refuse an output's folder that no module can be imported by, or that holds a file the
    settings name, their own among them, or another output: the folder is replaced whole."""

    def place(path: str) -> Path:
        return Path(os.path.normpath(settings.root / path))

    services = (*settings.services, *settings.test_clients)
    kept = {"the settings file": place(".")}
    for service in services:
        kept |= {named: place(named) for named in (
            service.specification, *(output.mapping for output in service.outputs if output.mapping))}
    seen: list[tuple[str, Path]] = []
    for service in services:
        for output in service.outputs:
            where, folder = f"{service.name}: {output.kind.value}", place(output.folder)
            for named, path in kept.items():
                if path.is_relative_to(folder):
                    raise SettingsError(f"{where} states the folder {output.folder}, which holds {named} "
                                        "and is replaced whole")
            if not folder.name.isidentifier() or iskeyword(folder.name):
                raise SettingsError(f"{where} states the folder {output.folder}, whose name no Python package can have")
            for other, another in seen:
                if folder.is_relative_to(another) or another.is_relative_to(folder):
                    raise SettingsError(f"{where} and {other} state one folder, or one within the other's, "
                                        "and each is replaced whole")
            seen.append((where, folder))


def parse(text: str, root: Path) -> Settings:
    """The settings `text` states, for a file in the folder `root`."""

    try:
        stated = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise SettingsError(f"is not TOML: {exc}") from None
    _known(stated, ["compare", "rules", "services", "test-clients"], "the file")
    compared, rules = _table(stated, "compare", "the file"), _table(stated, "rules", "the file")
    _known(compared, ["branch", "release-tags"], "compare")
    _known(rules, ["module"], "rules")
    release_tags = _text(compared, "release-tags", "compare")
    if release_tags.count(VERSION_PLACE) != 1:
        raise SettingsError(f"compare states release-tags as {release_tags!r}, which does not hold {VERSION_PLACE} once")
    settings = Settings(
        root=root,
        branch=_text(compared, "branch", "compare"),
        release_tags=release_tags,
        services=_services(stated, "services", _SERVICE_OUTPUTS),
        test_clients=_services(stated, "test-clients", _TEST_CLIENT_OUTPUTS),
        rules_module=_text(rules, "module", "rules") if "rules" in stated else None,
    )
    _refuse_unfit_folders(settings)
    return settings


def load(path: Path) -> Settings:
    """The settings of the file at `path`."""

    try:
        text = path.read_text("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SettingsError(f"{path} cannot be read: {exc}") from None
    try:
        return parse(text, path.resolve().parent)
    except SettingsError as exc:
        raise SettingsError(f"{path}: {exc}") from None


def import_name(root: Path, folder: str) -> str:
    """The import path of the package in `folder`: from it, up through each folder above it
    and beneath `root` that is a Python package itself."""

    path = PurePosixPath(folder)
    names = [path.name]
    for parent in path.parents:
        if not parent.name or not (root / parent / "__init__.py").is_file():
            break
        names.insert(0, parent.name)
    return ".".join(names)
