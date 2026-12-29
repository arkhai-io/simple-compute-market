"""What a command gives back, which the command line prints in one form."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Report:
    """A command's refusals, its notes, and what it did where it refused nothing."""

    done: str
    refusals: Sequence[str] = ()
    notes: Sequence[str] = ()


def specifications(count: int) -> str:
    return f"{count} specification{'' if count == 1 else 's'}"
