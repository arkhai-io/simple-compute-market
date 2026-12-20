"""The names a build's artifacts are stored under, from its source revision and
whether its tree was uncommitted."""

from __future__ import annotations

import re
from dataclasses import dataclass

REVISION = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Names:
    """A build's names. `source_revision` is the full commit, the nearest one for an
    uncommitted build; `<rev9>` is its first nine hex.

    An uncommitted build's names carry `dirty` so that none can be taken for a
    committed build's: an image tag `<name>-<rev9>-dirty`, a chart version
    `<x.y.z>-dirty.g<rev9>`, whose `g` keeps a `<rev9>` of digits from being read
    as a numeric pre-release identifier, which semver forbids a leading zero.
    """

    source_revision: str
    uncommitted: bool

    def __post_init__(self) -> None:
        if not REVISION.fullmatch(self.source_revision):
            raise ValueError(f"source revision {self.source_revision!r} is not a full "
                             "commit of 40 lowercase hex")

    @property
    def rev9(self) -> str:
        return self.source_revision[:9]

    @property
    def revision(self) -> str:
        """`<rev9>` or `<rev9>-dirty`: a generic store's version for the build's
        wheels and binary."""
        return self.rev9 + ("-dirty" if self.uncommitted else "")

    def image_tag(self, name: str) -> str:
        """The tag the build's image `name` is pushed under, and its purl names."""
        return f"{name}-{self.revision}"

    def chart_version(self, version: str) -> str:
        """The chart's version for this build, given the version its `Chart.yaml`
        states: unchanged for a committed build."""
        return f"{version}-dirty.g{self.rev9}" if self.uncommitted else version
