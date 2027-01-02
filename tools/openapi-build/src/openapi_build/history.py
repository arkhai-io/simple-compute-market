"""What Git holds of a file: where the checkout left a branch, and at each release's tag."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from openapi_build.errors import Refused
from openapi_build.settings import VERSION_PLACE


def _git(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *arguments], cwd=root, capture_output=True, text=True, encoding="utf-8")


def merge_base(root: Path, branch: str) -> str:
    """The newest commit the checkout shares with `branch`. The branch is looked for locally
    and on every remote, since any copy of it may lag the one the checkout last took."""

    remotes = _git(root, "remote").stdout.split()
    newest: str | None = None
    for ref in (f"refs/heads/{branch}", *(f"refs/remotes/{remote}/{branch}" for remote in remotes)):
        found = _git(root, "merge-base", "HEAD", ref)
        if found.returncode != 0:
            continue
        commit = found.stdout.strip()
        if newest is None or _git(root, "merge-base", "--is-ancestor", newest, commit).returncode == 0:
            newest = commit
    if newest is None:
        looked = ", ".join(["this checkout", *remotes])
        raise Refused(f"the branch {branch} shares no commit with this checkout; it was looked for in {looked}. "
                      "Fetch it, or name the branch the change lands on with --base")
    return newest


def release_tags(root: Path, pattern: str) -> list[str]:
    """The tags that are `pattern` with a release's version in it, newest first."""

    before, after = map(re.escape, pattern.split(VERSION_PLACE))
    release = re.compile(rf"{before}(\d+)\.(\d+)\.(\d+){after}")
    versions = {tag: tuple(map(int, match.groups())) for tag in _git(root, "tag", "--list").stdout.splitlines()
                if (match := release.fullmatch(tag))}
    return sorted(versions, key=lambda tag: versions[tag], reverse=True)


def file_at(root: Path, commit: str, path: str) -> str | None:
    """A file's text at `commit`, its path relative to `root`, or none where it is not there."""

    # `./` makes the path relative to the folder Git runs in, which need not be the
    # repository's own.
    shown = _git(root, "show", f"{commit}:./{path}")
    return shown.stdout if shown.returncode == 0 else None
