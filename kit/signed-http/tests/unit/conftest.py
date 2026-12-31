from __future__ import annotations

import pytest


@pytest.fixture(params=["asynchronous", "synchronous"])
def form(request: pytest.FixtureRequest) -> str:
    return str(request.param)
