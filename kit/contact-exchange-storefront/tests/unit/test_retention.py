"""The retention window from the ``[Settlement.contact]`` keys, and its disclosure."""

from __future__ import annotations

import pytest
from market_contact_exchange import ContactSettlementConfig
from market_contact_exchange_storefront import (
    retention_disclosure,
    retention_policy,
)
from market_introduction_custody import RetentionPolicy
from market_introduction_custody import retention_disclosure as custody_retention_disclosure
from pydantic import ValidationError


def test_the_retention_keys_are_custody_s_policy() -> None:
    assert retention_policy(ContactSettlementConfig(retention_seconds=90)) == RetentionPolicy(
        window_seconds=90
    )
    assert retention_policy(
        ContactSettlementConfig(retention_seconds="indefinite")
    ) == RetentionPolicy(window_seconds=None)


def test_the_default_window_is_thirty_days() -> None:
    assert retention_policy(ContactSettlementConfig()) == RetentionPolicy(
        window_seconds=30 * 86400
    )


@pytest.mark.parametrize("window", [2592000, "indefinite"])
def test_the_disclosure_is_custody_s_value(window: int | str) -> None:
    config = ContactSettlementConfig(retention_seconds=window)
    assert retention_disclosure(config) == custody_retention_disclosure(
        RetentionPolicy.from_window(window)
    )


def test_the_disclosure_states_current_policy_scoped_to_the_record() -> None:
    assert retention_disclosure(ContactSettlementConfig(retention_seconds=2592000)) == {
        "window_seconds": 2592000,
        "basis": "current_policy",
        "scope": "introduction_record",
    }
    assert (
        retention_disclosure(ContactSettlementConfig(retention_seconds="indefinite"))[
            "window_seconds"
        ]
        is None
    )


@pytest.mark.parametrize("window", [0, -5])
def test_a_window_that_is_not_positive_is_refused(window: int) -> None:
    with pytest.raises(ValidationError):
        ContactSettlementConfig(retention_seconds=window)
