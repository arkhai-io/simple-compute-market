"""The migration command's arguments: restore redaction's preview is its alone."""

from __future__ import annotations

import pytest

from core_registry import migrate


@pytest.mark.parametrize(
    "arguments",
    [["--preview"], ["--check", "--redact-restored-introductions"]],
    ids=["preview-alone", "check-with-redaction"],
)
def test_a_combination_the_command_does_not_run_is_refused_before_reading_anything(arguments) -> None:
    with pytest.raises(SystemExit) as refused:
        migrate.main(arguments)
    assert refused.value.code == 2
