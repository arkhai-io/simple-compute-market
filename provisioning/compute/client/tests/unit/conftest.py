from __future__ import annotations

from collections.abc import Iterator

import injected_time
import pytest
from doubled_authority import START


@pytest.fixture(autouse=True)
def clock() -> Iterator[injected_time.InjectedTime]:
    """The process time source every request's signing instant, origin, and an
    answer's freshness check read, held at ``START`` until a test moves it."""

    previous = injected_time.installed()
    source = injected_time.install(injected_time.InjectedTime(START))
    yield source
    injected_time.install(previous)
