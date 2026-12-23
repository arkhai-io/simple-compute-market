"""The explicit inputs a connection command works on, checked before it starts.

A connection command works on the storefront's own source files — its public
configuration, its secret overlay and its credential — at paths the operator
names, never on a running container's read-only mounts. Before anything is
asked of the connection service, each input is checked where the command runs:
a public configuration it cannot read or parse, an overlay or the directory
beside it it cannot write (a missing overlay is fine while its directory is
writable, since the installation creates it), a directory beside it that
another user owns or that its group or others can write, since the client key
and device code are kept there, a configuration or overlay the settings loader
would not read as exactly that file, a configuration and an overlay that are one
file, a credential it cannot read, any path-valued setting the run reads that
names no readable file here, and another operation on the overlay not yet ended
— its backup or its state record still beside the overlay — are each refused,
all named at once, so no approval is asked for what could not be installed or
checked. The check changes nothing.

A command that only reads, such as ``check``, installs nothing, so what a write
needs — a writable overlay and directory, no other operation on it — is not
asked of its inputs; its overlay must instead exist, since the command judges
what that file holds.
"""

from __future__ import annotations

import json
import os
import stat
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core_storefront.connection.overlay import open_operation_backups
from core_storefront.connection.settings import lookup
from core_storefront.connection.state import ConnectionState, state_record_path


class ConnectionInputError(RuntimeError):
    """A connection command's inputs cannot be used; names every problem and
    each path, never a file's content."""

    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("refused before starting: " + "; ".join(self.problems))


@dataclass(frozen=True, slots=True)
class ConnectionInputs:
    """The checked inputs: the three paths, and the public configuration's own
    settings as its file states them."""

    config: Path
    secrets_file: Path
    credential: Path
    public: Mapping[str, Any] = field(repr=False)


def _readable_file(path: Path) -> bool:
    return path.is_file() and os.access(path, os.R_OK)


def _parse_public(path: Path) -> Mapping[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        parsed = json.loads(text)
        if not isinstance(parsed, Mapping):
            raise ValueError("not a JSON object")
        return parsed
    return tomllib.loads(text)


def _loaded_as_named(path: Path, problems: list[str]) -> None:
    """Refuse a path the settings loader would not read as exactly this file.

    The loader expands ``*``, ``?`` and ``[`` as a pattern, and reads a file's
    ``<name>.local.<suffix>`` sibling over it, a file the storefront's
    deployment does not mount.
    """
    if any(character in str(path.absolute()) for character in "*?["):
        problems.append(
            f"{path} has *, ? or [ in its path, which the settings loader reads as a pattern"
        )
    sibling = path.with_name(f"{path.stem}.local{path.suffix}")
    if sibling.exists():
        problems.append(f"{sibling} would be read over {path}: move it away")


def _public_configuration(path: Path, problems: list[str]) -> Mapping[str, Any]:
    # The settings loader chooses a file's parser by its name, case included,
    # and passes over one it cannot place, which would leave the run judging
    # defaults.
    if path.suffix not in (".toml", ".json"):
        problems.append(f"the configuration {path} must be named .toml or .json")
        return {}
    if not _readable_file(path):
        problems.append(f"the configuration {path} is not a readable file")
        return {}
    try:
        return _parse_public(path)
    except (OSError, UnicodeDecodeError, ValueError):
        # A parser's message quotes the text it stopped at, which is not repeated.
        problems.append(f"the configuration {path} cannot be parsed as {_format(path)}")
        return {}


def _format(path: Path) -> str:
    return "JSON" if path.suffix == ".json" else "TOML"


def _writable_overlay(path: Path, problems: list[str]) -> None:
    directory = path.parent
    if not directory.is_dir():
        problems.append(f"the secret overlay's directory {directory} does not exist")
        return
    if not os.access(directory, os.W_OK | os.X_OK):
        problems.append(
            f"the secret overlay's directory {directory} is not writable, and the "
            "overlay's backup, the state record and the client key are kept there"
        )
    # The identity kit's rule for the directory of a secret file, which the
    # client key's creation applies: held here so it is refused before approval.
    held = directory.stat()
    if held.st_uid != os.getuid() or stat.S_IMODE(held.st_mode) & 0o022:
        problems.append(
            f"the secret overlay's directory {directory} must be owned by the user "
            "running the command and deny group and other writes"
        )
    try:
        status = path.lstat()
    except FileNotFoundError:
        return
    # A symlink is refused as the installation refuses it: its atomic
    # replacement would put a file where the link was.
    if not stat.S_ISREG(status.st_mode):
        problems.append(f"the secret overlay {path} is not a regular file")
    elif not os.access(path, os.R_OK | os.W_OK):
        problems.append(f"the secret overlay {path} is not readable and writable")


def _overlay_content(path: Path, problems: list[str]) -> None:
    """The overlay's name and syntax, which the settings loader depends on."""
    if path.suffix != ".toml":
        problems.append(f"the secret overlay {path} must be named .toml")
        return
    if not _readable_file(path):
        return
    try:
        tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        # A parser's message quotes the text it stopped at, a secret among it.
        problems.append(f"the secret overlay {path} cannot be parsed as TOML")


def _layer_files(
    config: Path, secrets_file: Path, *, read_only: bool, problems: list[str]
) -> Mapping[str, Any]:
    public = _public_configuration(config, problems)
    if not read_only:
        _writable_overlay(secrets_file, problems)
    elif not _readable_file(secrets_file):
        problems.append(f"the secret overlay {secrets_file} is not a readable file")
    _overlay_content(secrets_file, problems)
    _loaded_as_named(config, problems)
    _loaded_as_named(secrets_file, problems)
    _same_file(config, secrets_file, problems)
    return public


def check_layer_files(*, config: Path, secrets_file: Path) -> None:
    """Refuse a configuration and overlay a read-only command cannot read.

    Run before the settings are resolved from them; the inputs those settings
    name are then checked by :func:`check_connection_inputs`. Raises
    ``ConnectionInputError``.
    """
    problems: list[str] = []
    _layer_files(config, secrets_file, read_only=True, problems=problems)
    if problems:
        raise ConnectionInputError(problems)


def configured_path_settings(
    settings: Mapping[str, Any], patterns: Iterable[str]
) -> list[tuple[str, str]]:
    """The stated path-valued settings ``patterns`` name in resolved ``settings``,
    each as ``(setting, path)``.

    A pattern is a dotted setting path, matched in any case, whose ``*`` stands
    for every key of a table or every entry of a list. Which settings a run
    reads is its composition's to name. An unset or empty path is left out.
    Raises ``ConnectionInputError``, naming each setting stated as anything but
    text and never its value, which may be a table holding a credential.
    """

    found: list[tuple[str, str]] = []
    problems: list[str] = []

    def walk(value: Any, parts: list[str], name: str) -> None:
        if not parts:
            if value is None or value == "":
                return
            if isinstance(value, str):
                found.append((name, value))
            else:
                problems.append(f"{name} must be written as text")
            return
        part, rest = parts[0], parts[1:]
        if part != "*":
            walk(lookup(value, part), rest, f"{name}.{part}" if name else part)
        elif isinstance(value, Mapping):
            for key, item in value.items():
                walk(item, rest, f"{name}.{key}")
        elif isinstance(value, (list, tuple)):
            for position, item in enumerate(value):
                walk(item, rest, f"{name}[{position}]")

    for pattern in patterns:
        walk(settings, pattern.split("."), "")
    if problems:
        raise ConnectionInputError(problems)
    return found


def _same_file(config: Path, secrets_file: Path, problems: list[str]) -> None:
    """A public configuration that is the overlay, by any path or link to it,
    would take the connection's secrets."""
    try:
        same = config.samefile(secrets_file)
    except OSError:
        return
    if same:
        problems.append(
            f"the configuration {config} and the secret overlay {secrets_file} are one "
            "file: name the public configuration and the overlay separately"
        )


def _open_operations(
    overlay: Path, resuming: ConnectionState | None, problems: list[str]
) -> None:
    if not overlay.parent.is_dir():
        return
    record = state_record_path(overlay)
    if resuming is None and (record.exists() or record.is_symlink()):
        problems.append(
            f"another operation's state record {record} exists; resume or resolve it first"
        )
    own_backup = None
    if resuming is not None and resuming.overlay is not None and resuming.overlay.backup:
        own_backup = Path(resuming.overlay.backup)
    for backup in open_operation_backups(overlay, own_backup=own_backup):
        problems.append(
            f"another operation on {overlay} has not ended: its backup {backup} remains"
        )


def check_connection_inputs(
    *,
    config: Path,
    secrets_file: Path,
    credential: Path | None,
    path_settings: Iterable[tuple[str, str | Path]] = (),
    resuming: ConnectionState | None = None,
    read_only: bool = False,
) -> ConnectionInputs:
    """Check a connection command's inputs, refusing every problem at once.

    ``credential`` is the storefront's credential file, from ``[Identity]
    credential_file`` or named explicitly, or ``None`` where neither names one,
    which is refused. ``read_only`` is for a command that writes nothing: it
    asks the overlay to be readable rather than writable, and ignores other
    operations on it. ``path_settings`` are the path-valued
    settings the run reads, each as ``(setting, path)``: each must name a readable
    file where the command runs. ``resuming`` is the record of the operation a
    resumption continues, whose own record and the backup it names refuse
    nothing; without it, any state record or operation backup beside the overlay
    is another operation's. Raises ``ConnectionInputError``.
    """

    problems: list[str] = []
    public = _layer_files(config, secrets_file, read_only=read_only, problems=problems)
    if not read_only:
        _open_operations(secrets_file, resuming, problems)
    if credential is None:
        problems.append(
            "[Identity] credential_file is not set: set it, or pass --credential-file"
        )
    elif not _readable_file(credential):
        problems.append(f"the storefront's credential {credential} is not a readable file")
    for setting, value in path_settings:
        path = Path(value)
        if not _readable_file(path):
            problems.append(f"{setting} names {path}, which is not a readable file here")
    if problems:
        raise ConnectionInputError(problems)
    return ConnectionInputs(
        config=config, secrets_file=secrets_file, credential=credential, public=public
    )


__all__ = [
    "ConnectionInputError",
    "ConnectionInputs",
    "check_connection_inputs",
    "check_layer_files",
    "configured_path_settings",
]
