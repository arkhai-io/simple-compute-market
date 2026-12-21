"""The OpenSpec command as this repository's own scripts reach it.

The repository pins its OpenSpec version in `scripts/openspec`, which runs it
through the machine's package runner. A script here runs that command as a process,
in the checkout it asks about, as `workflow_command` runs the workflow's, and reads
only the structured output the command prints for a program: `status --change
<change> --json`'s object. Which files hold a change's artifact is the OpenSpec
schema's to say, so they are read as the status object lists them, in
`artifactPaths.<artifact>.existingOutputPaths`: the artifact's files that exist, as
absolute paths, already expanded where the schema generates a glob, which is how
OpenSpec's own instructions direct a reader of that object to find them. Where the
command cannot be run, or refuses, the call is refused with its reason.
"""

from __future__ import annotations

import json
from pathlib import Path

from workflow_command import WorkflowRefused, run


class OpenSpecRefused(Exception):
    """The command refused, for the reason it gave, or could not be run."""


def command_of(root: Path) -> Path:
    """The pinned OpenSpec command of the checkout at `root`, `scripts/openspec`, the
    command the workflow's configuration also names for its validation."""
    return root / "scripts" / "openspec"


def artifact_files(root: Path, change: str, artifact: str,
                   command: str | Path | None = None) -> tuple[Path, ...]:
    """The files of `change`'s `artifact` that exist, as `status --change <change>
    --json` lists them in `artifactPaths.<artifact>.existingOutputPaths`, `command`,
    by default the checkout's pinned one, run in the checkout at `root`; none where
    the artifact has no file yet."""
    arguments = ["status", "--change", change, "--json"]
    shown = f"openspec {' '.join(arguments)}"
    try:
        done = run(arguments, root, command_of(root) if command is None else command)
    except WorkflowRefused as exc:
        raise OpenSpecRefused(str(exc)) from exc
    if done.returncode != 0:
        reason = done.stderr.strip() or done.stdout.strip()
        raise OpenSpecRefused(f"{shown} exited {done.returncode}: {reason}")
    try:
        status = json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise OpenSpecRefused(f"{shown} printed no JSON object: {exc}") from exc
    paths = status.get("artifactPaths") if isinstance(status, dict) else None
    entry = paths.get(artifact) if isinstance(paths, dict) else None
    files = entry.get("existingOutputPaths") if isinstance(entry, dict) else None
    if not isinstance(files, list) or not all(isinstance(path, str) and path for path in files):
        raise OpenSpecRefused(
            f"{shown} printed no `artifactPaths.{artifact}.existingOutputPaths` list of paths")
    return tuple(root / path for path in files)
