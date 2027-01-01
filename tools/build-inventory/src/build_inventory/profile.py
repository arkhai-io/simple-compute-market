"""A repository's own facts, which layout 2 leaves to each repository.

Everything else a document holds is the layout's: the format, the property names,
the kinds and their keys, the tag grammar and the hash grammar.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    """What one repository's documents name, held exactly by the reader and written
    by the writer.

    `subject` is the subject's bom-ref and name; `vcs` its one vcs link, the only
    URL a document may hold; `oci_namespace` every image purl's namespace;
    `npm_group` every npm package's group; `platforms` the platforms a binary may
    be built for.
    """

    subject: str
    vcs: str
    oci_namespace: str
    npm_group: str
    platforms: tuple[str, ...]
