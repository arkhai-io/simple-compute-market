from __future__ import annotations

from collections.abc import Iterator

import injected_time
import pytest
from market_identity.fixtures.messages import CREATED, SCHEMES


@pytest.fixture(autouse=True)
def clock() -> Iterator[injected_time.InjectedTime]:
    """The process's time, held at the instant every fixture message is signed at."""

    previous = injected_time.installed()
    source = injected_time.InjectedTime(CREATED)
    injected_time.install(source)
    yield source
    injected_time.install(previous)


@pytest.fixture(params=SCHEMES)
def scheme(request: pytest.FixtureRequest) -> str:
    return str(request.param)
