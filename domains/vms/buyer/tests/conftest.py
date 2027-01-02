"""Shared test fixtures.

The buyer's runtime default chain is ``[rl]``, which needs torch + the
compute domain on PYTHONPATH. The unit-test env deliberately ships
neither (these tests cover transport + orchestration, not the strategy).
Alias ``rl`` to ``bisection_middleware`` so the chain loader resolves
without dragging torch into pytest.
"""

from __future__ import annotations

import pytest

from market_policy.negotiation_middleware import register_negotiation_middleware
from arkhai_vms_negotiation.policies import bisection_middleware
from identity_helpers import reaching

register_negotiation_middleware("rl")(bisection_middleware)


@pytest.fixture(autouse=True)
def evidence_root(tmp_path, monkeypatch):
    monkeypatch.setenv("ARKHAI_BUYER_PROFILE_STORE", str(tmp_path / "profiles.json"))


@pytest.fixture
def seller():
    """The storefront every client the buyer builds reaches. A test sets its ``answer``."""

    def unanswered(request):
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    with reaching(unanswered) as reached:
        yield reached
