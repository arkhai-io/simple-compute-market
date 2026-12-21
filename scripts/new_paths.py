"""The paths a change's proposal declares it creates, as both citation checks read them.

A proposal lists them under the heading `## New paths`, one bullet each, the bullet's
first code span the path; a trailing `/` marks a directory and is dropped. The list
ends at the next `## ` heading. `scripts/check_citations.py` and
`scripts/check_doc_citations.py` parse it through `listed_paths`, so the two checks
read one list alike from whichever proposal each reads. Standard library only: the
first runs under the change workflow's interpreter and the second under any
`python3`.
"""

from __future__ import annotations

import re

#: The heading of a proposal's list of the paths its change creates.
NEW_PATHS = "## New paths"

#: A bullet of that list, its first code span the path.
_LISTED = re.compile(r"^\s*[-*]\s+`([^`]+)`")


def listed_paths(text: str) -> set[str]:
    """Every path a proposal's text lists under `## New paths`, a trailing `/`
    dropped."""
    declared: set[str] = set()
    listing = False
    for line in text.splitlines():
        if line.startswith("## "):
            listing = line.strip() == NEW_PATHS
        elif listing and (match := _LISTED.match(line)):
            declared.add(match[1].rstrip("/"))
    return declared
