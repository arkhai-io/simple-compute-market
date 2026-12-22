"""The explicit inputs a connection command works on, checked before it starts.

A connection command works on the storefront's own source files — its public
configuration, its secret overlay and its credential — at paths the operator
names, never on a running container's read-only mounts. Before anything is
asked of the connection service, each input is checked where the command runs:
a public configuration it cannot read or parse, an overlay or the directory
beside it it cannot write (a missing overlay is fine while its directory is
writable, since the installation creates it), a directory beside it that
another user owns or that its group or others can write, since the client key
and device code are kept there, a configuration and an overlay that are one
file, a credential it cannot read, any path-valued setting the run reads that
names no readable file here, and another operation on the overlay not yet ended
— its backup or its state record still beside the overlay — are each refused,
all named at once, so no approval is asked for what could not be installed or
checked. The check changes nothing.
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
    if path.suffix.lower() == ".json":
        parsed = json.loads(text)
        if not isinstance(parsed, Mapping):
            raise ValueError("not a JSON object")
        return parsed
    return tomllib.loads(text)


def _public_configuration(path: Path, problems: list[str]) -> Mapping[str, Any]:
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
    return "JSON" if path.suffix.lower() == ".json" else "TOML"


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
    credential: Path,
    path_settings: Iterable[tuple[str, str | Path]] = (),
    resuming: ConnectionState | None = None,
) -> ConnectionInputs:
    """Check a connection command's inputs, refusing every problem at once.

    ``credential`` is the storefront's credential file, from ``[Identity]
    credential_file`` or named explicitly. ``path_settings`` are the path-valued
    settings the run reads, each as ``(setting, path)``: each must name a readable
    file where the command runs. ``resuming`` is the record of the operation a
    resumption continues, whose own record and the backup it names refuse
    nothing; without it, any state record or operation backup beside the overlay
    is another operation's. Raises ``ConnectionInputError``.
    """

    problems: list[str] = []
    public = _public_configuration(config, problems)
    _writable_overlay(secrets_file, problems)
    _same_file(config, secrets_file, problems)
    _open_operations(secrets_file, resuming, problems)
    if not _readable_file(credential):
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


__all__ = ["ConnectionInputError", "ConnectionInputs", "check_connection_inputs"]
