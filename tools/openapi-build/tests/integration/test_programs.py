"""What running a program gives back."""

from __future__ import annotations

from pathlib import Path

import pytest

from openapi_build import programs
from openapi_build.programs import ProgramFailed, ProgramMissing


def test_a_program_that_fails_gives_what_it_printed_and_an_absent_one_is_named(tmp_path: Path) -> None:
    with pytest.raises(ProgramFailed, match="sh failed with exit 3:\nout\nerr"):
        programs.run(["sh", "-c", "echo out; echo err >&2; exit 3"], tmp_path)
    with pytest.raises(ProgramMissing, match="no-such-program is not on PATH"):
        programs.run(["no-such-program"], tmp_path)
