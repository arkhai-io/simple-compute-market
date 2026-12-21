"""A stand-in for the checkout's pinned OpenSpec command, `scripts/openspec`, for the
suites of this repository's scripts that read a change's status, since those suites
run without OpenSpec's runner.

It is written at `scripts/openspec` under the test's root, where
`openspec_command` finds the command, and answers `status --change <change> --json`
as the pinned CLI does for the field those scripts read: its
`artifactPaths.proposal.existingOutputPaths` lists, as an absolute path, the change's
file that the test says its schema generates for the proposal, if that file exists
(`resolveArtifactOutputs` in OpenSpec 1.14.0's `core/artifact-graph/outputs.js`).
What it answers and the log of its calls are kept beside the root, outside it, so
the documents the test checks are only the test's own.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPT = '''
import json, sys
from pathlib import Path

state = Path({state!r})
answer = json.loads((state / "answer.json").read_text("utf-8"))
with (state / "calls").open("a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
if answer["refusing"]:
    sys.exit(answer["refusing"])
arguments = sys.argv[1:]
if arguments[:2] != ["status", "--change"] or arguments[3:] != ["--json"]:
    sys.exit(f"the stand-in answers no {{' '.join(arguments)!r}}")
change_root = Path.cwd() / "openspec" / "changes" / arguments[2]
generated = change_root / answer["generates"]
print(json.dumps({{"changeName": arguments[2], "changeRoot": str(change_root),
    "artifactPaths": {{"proposal": {{
        "outputPath": answer["generates"],
        "existingOutputPaths": [str(generated.resolve())] if generated.is_file() else []}}}}}}))
'''


def write_command(root: Path, body: str) -> Path:
    """`body`, a Python program reading its arguments from `sys.argv`, written as the
    checkout's `scripts/openspec` under `root`; the command's path."""
    scripts = root / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    command = scripts / "openspec"
    command.write_text(f"#!{sys.executable} -I\n{body}", "utf-8")
    command.chmod(0o755)
    return command


def put(root: Path, generates: str, *, refusing: str | None = None) -> Path:
    """The stand-in written under `root`, its schema generating `generates` for a
    change's proposal, or refusing every call with `refusing`; the log of its calls,
    one line of arguments each, which exists once it has answered one."""
    state = root.parent / f"{root.name}-openspec"
    state.mkdir(exist_ok=True)
    (state / "answer.json").write_text(
        json.dumps({"generates": generates, "refusing": refusing}), "utf-8")
    write_command(root, SCRIPT.format(state=str(state)))
    return state / "calls"
