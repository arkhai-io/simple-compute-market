#!/usr/bin/env python3
"""Reject recognizable private content before publishing repository changes.

Only added text, filenames and commit messages are inspected. Diagnostics omit
matched values. Unknown operational identifiers require a private local denylist;
this check supplements review rather than proving the absence of secrets.

A binary file's content cannot be read here, so an added or changed one is refused
unless `scripts/reviewed-binaries.toml` lists its path and the SHA-256 of its
content. The list is the one the checked index or commit itself holds, never the
worktree's: a commit adding a binary lists it, and still passes once a later commit
replaces the file and its entry. Deleting a binary file publishes nothing and passes.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = re.compile(r"(?:/(?:home|Users)/|[A-Za-z]:[\\/]+Users[\\/]+)([^/\\\s\"'<>{}$]+)")
# These are explicit fixture names or accounts used by repository-owned images.
PUBLIC_USERS = frozenset({'example-user', 'appuser', 'ubuntu', 'you'})
REVIEWED = 'scripts/reviewed-binaries.toml'
INDEX = re.compile(r'index [0-9a-f]+\.\.([0-9a-f]+)')
SHA256 = re.compile(r'[0-9a-f]{64}')
PRIVATE_PLAN = re.compile(r"[/.](?:hermes|codex)/(?:plans|sessions)/")


def git(root: Path, *args: str) -> str:
    result = subprocess.run(['git', *args], cwd=root, capture_output=True)
    if result.returncode:
        raise ValueError('Git inspection failed; fetch the required base before retrying')
    return result.stdout.decode('utf-8', errors='replace')


def denylist(root: Path) -> tuple[str, ...]:
    result = subprocess.run(['git', 'config', '--path', '--get',
                             'scm.publicContentDenyFile'], cwd=root, capture_output=True)
    if result.returncode == 1:
        return ()
    if result.returncode:
        raise ValueError('Cannot read local public-content configuration')
    path = Path(result.stdout.decode().strip())
    if not path.is_absolute():
        path = root / path
    try:
        values = path.read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeError) as exc:
        raise ValueError('Configured private denylist is unreadable') from exc
    return tuple(line.strip().casefold() for line in values
                 if line.strip() and not line.lstrip().startswith('#'))


def reviewed_binaries(root: Path, tree: str) -> dict[str, str]:
    """Each reviewed binary's SHA-256 by its path, as `tree` lists them: a commit,
    or '' for the index. No list admits no binary."""
    listing = ['ls-tree', '--name-only', tree] if tree else ['ls-files', '--cached']
    if not git(root, *listing, '--', REVIEWED):
        return {}
    try:
        entries = tomllib.loads(git(root, 'cat-file', 'blob', f'{tree}:{REVIEWED}'))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f'{REVIEWED} is not TOML') from exc
    listed: dict[str, str] = {}
    binaries = entries.get('binary', [])
    if entries.keys() - {'binary'} or not isinstance(binaries, list):
        raise ValueError(f'{REVIEWED} holds something other than [[binary]] tables')
    for entry in binaries:
        if (not isinstance(entry, dict) or entry.keys() != {'path', 'sha256', 'reason'}
                or not all(isinstance(value, str) and value.strip() for value in entry.values())
                or not SHA256.fullmatch(entry['sha256']) or entry['path'] in listed):
            raise ValueError(f'{REVIEWED} has a [[binary]] table that is not one path, '
                             'its lowercase sha256 and its reason')
        listed[entry['path']] = entry['sha256']
    return listed


def is_reviewed(root: Path, line: str, blob: str, reviewed: Mapping[str, str]) -> bool:
    """Whether a patch's `Binary files` line, its new content `blob`, is of a listed
    path holding exactly the listed bytes."""
    path = next((path for path in reviewed
                 if line in (f'Binary files /dev/null and b/{path} differ',
                             f'Binary files a/{path} and b/{path} differ')), None)
    if path is None or not blob:
        return False
    content = subprocess.run(['git', 'cat-file', 'blob', blob], cwd=root, capture_output=True)
    return (content.returncode == 0
            and hashlib.sha256(content.stdout).hexdigest() == reviewed[path])


def reasons(text: str, denied: tuple[str, ...]) -> list[str]:
    found = []
    if any(m.group(1) not in PUBLIC_USERS for m in HOME.finditer(text)):
        found.append('personal home path')
    if PRIVATE_PLAN.search(text):
        found.append('private assistant planning/session path')
    if any(value in text.casefold() for value in denied):
        found.append('locally denied identifier')
    return found


def inspect_diff(root: Path, diff: str, denied: tuple[str, ...],
                 reviewed: Mapping[str, str]) -> list[str]:
    """Read a zero-context, full-index Git patch without printing the patch or its
    values."""
    findings = []
    blob = ''
    path = '<file>'
    number = 0
    # Git ends a patch's line at a newline alone. `splitlines` would also end one at a
    # carriage return or a Unicode separator inside an added line, whose rest, with no
    # `+` of its own, would go unread.
    for line in diff.split('\n'):
        if line.startswith('diff --git '):
            # Filenames may themselves contain private values. Never echo a
            # suspicious header, including Git's quoted/escaped filenames.
            decoded = re.sub(rb'\\([0-7]{3})',
                             lambda m: bytes((int(m[1], 8),)),
                             line.encode('utf-8')).decode('utf-8', errors='replace')
            if reasons(decoded, denied):
                findings.append('<filename>: private path or identifier')
            path = '<file>'
            blob = ''
        elif match := INDEX.match(line):
            blob = match[1]
        elif line.startswith('+++ b/'):
            candidate = line[6:]
            matched = reasons(candidate, denied)
            findings.extend('<filename>: ' + reason for reason in matched)
            path = '<filename>' if matched else candidate
        elif line.startswith('@@ '):
            match = re.search(r'\+(\d+)', line)
            number = int(match[1]) if match else 0
        elif line.startswith('+'):
            for reason in reasons(line[1:], denied):
                findings.append(f'{path}:{number}: {reason}')
            number += 1
        elif line.startswith('Binary files ') or line == 'GIT binary patch':
            deleted = bool(blob) and not blob.strip('0')
            if not deleted and not is_reviewed(root, line, blob, reviewed):
                findings.append('<binary file>: content requires explicit review; '
                                f'automatic scan unavailable, and {REVIEWED} does not list it')
    return findings


def scan(root: Path, *, staged: bool = False, base: str | None = None,
         remote: str | None = None, tip: str = "HEAD") -> list[str]:
    denied = denylist(root)
    if staged:
        return inspect_diff(root, git(root, 'diff', '--cached', '--no-ext-diff', '--full-index',
                                      '--no-textconv', '--no-renames', '--unified=0'),
                            denied, reviewed_binaries(root, ''))
    tip = git(root, 'rev-parse', '--verify', tip + '^{commit}').strip()
    if base:
        base = git(root, 'rev-parse', '--verify', base + '^{commit}').strip()
        commits = git(root, 'rev-list', '--reverse', tip, '^' + base).splitlines()
    else:
        if not remote or remote.startswith('-'):
            raise ValueError('A target remote is required')
        refs = git(root, 'for-each-ref', '--format=%(objectname)',
                   'refs/remotes/' + remote + '/').splitlines()
        if not refs:
            raise ValueError('No target-remote refs available; fetch before publishing')
        commits = git(root, 'rev-list', '--reverse', tip, *('^' + r for r in refs)).splitlines()
    findings = []
    for commit in commits:
        message = git(root, 'show', '-s', '--format=%B', commit)
        findings.extend(f'{commit[:12]}:<commit message>: {r}' for r in reasons(message, denied))
        # Compare every parent, including merges, and inspect each intermediate
        # commit: removing a leak later does not remove it from public history.
        patch = git(root, 'diff-tree', '--root', '-m', '-p', '--no-ext-diff',
                    '--full-index', '--no-textconv', '--no-renames', '--unified=0', commit)
        findings.extend(f'{commit[:12]}:{f}' for f in inspect_diff(
            root, patch, denied, reviewed_binaries(root, commit)))
    return findings


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--staged', action='store_true')
    modes.add_argument('--base')
    modes.add_argument('--outgoing', metavar='REMOTE')
    modes.add_argument('--pre-push', metavar='REMOTE')
    args = parser.parse_args(argv)
    try:
        if args.pre_push:
            findings = []
            for line in sys.stdin:
                fields = line.split()
                if len(fields) != 4:
                    raise ValueError('Malformed pre-push update')
                local_ref, local_oid, remote_ref, remote_oid = fields
                denied = denylist(root)
                findings.extend('<ref name>: ' + r
                                for r in reasons(local_ref + ' ' + remote_ref, denied))
                if local_oid == '0' * 40:
                    continue
                if git(root, 'cat-file', '-t', local_oid).strip() == 'tag':
                    tag = git(root, 'cat-file', 'tag', local_oid)
                    findings.extend('<tag annotation>: ' + r for r in reasons(tag, denied))
                findings.extend(scan(root, tip=local_oid,
                    base=remote_oid if remote_oid != '0' * 40 else None,
                    remote=args.pre_push))
        else:
            findings = scan(root, staged=args.staged, base=args.base, remote=args.outgoing)
    except ValueError as exc:
        print('REFUSED: ' + str(exc), file=sys.stderr)
        return 1
    if findings:
        print('\n'.join('REFUSED: ' + f for f in findings), file=sys.stderr)
        return 1
    print('OK: no recognizable private content in inspected additions/messages.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
