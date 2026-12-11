from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import injected_time
import pytest

from .composition import Service, forget_modules


@pytest.fixture
def service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Service]:
    """The service composed under injected time, signed authentication enabled;
    the process's source and modules are restored afterwards."""

    before = injected_time.installed()
    monkeypatch.setenv("APICREDITS_TIME__SOURCE", "injected")
    composed = Service(tmp_path, monkeypatch)
    composed.start()
    yield composed
    forget_modules()
    injected_time.install(before)
