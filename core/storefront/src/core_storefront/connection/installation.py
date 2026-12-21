"""Installing a connection's values: the overlay read and judged, the write recorded
ahead, then made once.

``prepare_installation`` reads the overlay, judges the candidate and states the
write it will make — the digest of the bytes, whether it creates the file, and
the backup — which the caller records in the state record before
``install_prepared`` makes it, so an operation interrupted after the write finds
it by its digest when it resumes. The write is made only while the overlay is
still the bytes judged, so a value the seller wrote meanwhile is never
overwritten unjudged: the atomic replacement refuses a changed original.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core_storefront.connection.judgement import ConfigurationResolver, judge_candidate
from core_storefront.connection.overlay import (
    OverlaySnapshot,
    OverlayWrite,
    intended_write,
    read_overlay,
    write_overlay,
)
from core_storefront.connection.settings import ConnectionValues


@dataclass(frozen=True, slots=True)
class PreparedInstallation:
    """A judged candidate and the write it makes, not yet made. The candidate
    holds the issued credentials, so it is never in the ``repr``."""

    snapshot: OverlaySnapshot = field(repr=False)
    candidate: bytes = field(repr=False)
    connection: str
    intended: OverlayWrite


def prepare_installation(
    overlay: Path,
    values: ConnectionValues,
    *,
    public: Mapping[str, Any],
    resolve: ConfigurationResolver,
    replace_manual: bool = False,
) -> PreparedInstallation:
    """Judge ``values`` merged into ``overlay`` as ``judge_candidate`` judges them,
    and state the write they make. Writes nothing."""

    snapshot = read_overlay(overlay)
    candidate = judge_candidate(
        snapshot.content,
        values,
        overlay_path=overlay,
        public=public,
        resolve=resolve,
        replace_manual=replace_manual,
    )
    return PreparedInstallation(
        snapshot=snapshot,
        candidate=candidate,
        connection=values.connection,
        intended=intended_write(snapshot, candidate, values.connection),
    )


def install_prepared(prepared: PreparedInstallation) -> OverlayWrite:
    """Make the prepared write, once its state record keeps it.

    Refused, with nothing written, while another operation's backup remains, or
    when the overlay has changed since it was judged.
    """
    return write_overlay(prepared.snapshot, prepared.candidate, prepared.connection)


__all__ = ["PreparedInstallation", "install_prepared", "prepare_installation"]
