"""The retention policy, its disclosure, and the workers' batch bounds.

Unit: values and constructors alone. An engine is made for the workers'
constructors and never connected.
"""

from __future__ import annotations

import pytest
from keysets import TestKeysets
from market_introduction_custody import (
    IntroductionCustody,
    IntroductionRekey,
    IntroductionRetentionSweep,
    RetentionPolicy,
    retention_disclosure,
)
from sqlalchemy import create_engine

WINDOW = 3600


@pytest.mark.parametrize("window", [0, -1, True, 1.5])
def test_a_window_that_is_not_a_positive_number_of_seconds_is_refused(window: object) -> None:
    with pytest.raises(ValueError, match="positive number of seconds"):
        RetentionPolicy(window_seconds=window)  # type: ignore[arg-type]


def test_a_configured_window_is_seconds_or_indefinite() -> None:
    assert RetentionPolicy.from_window(60) == RetentionPolicy(window_seconds=60)
    assert RetentionPolicy.from_window("indefinite") == RetentionPolicy(window_seconds=None)
    with pytest.raises(ValueError, match="or 'indefinite'"):
        RetentionPolicy.from_window("forever")


def test_the_disclosure_states_the_window_as_current_policy_over_the_custody_record() -> None:
    assert retention_disclosure(RetentionPolicy(window_seconds=WINDOW)) == {
        "window_seconds": WINDOW,
        "basis": "current_policy",
        "scope": "introduction_record",
    }


def test_an_indefinite_window_is_disclosed_explicitly() -> None:
    sweep = IntroductionRetentionSweep(create_engine("sqlite://"), RetentionPolicy(window_seconds=None))
    assert sweep.disclosure() == {"window_seconds": None, "basis": "current_policy", "scope": "introduction_record"}


@pytest.mark.parametrize("limit", [0, -1])
def test_a_sweep_without_a_positive_batch_is_refused(limit: int) -> None:
    # A drain stops at a cycle redacting less than a batch, which a batch of
    # zero never does.
    with pytest.raises(ValueError, match="positive batch limit"):
        IntroductionRetentionSweep(create_engine("sqlite://"), RetentionPolicy(window_seconds=WINDOW), batch_limit=limit)


@pytest.mark.parametrize("limit", [0, -1])
def test_a_rekey_worker_without_a_positive_batch_is_refused(limit: int) -> None:
    custody = IntroductionCustody(TestKeysets().keyset())
    with pytest.raises(ValueError, match="positive batch limit"):
        IntroductionRekey(create_engine("sqlite://"), custody, batch_limit=limit)
