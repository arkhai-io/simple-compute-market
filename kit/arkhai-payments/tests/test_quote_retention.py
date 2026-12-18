"""The fee-quote retention policy and the loop's answers given no sweep (unit)."""

from __future__ import annotations

import asyncio

from market_arkhai_payments.quote_retention import (
    FEE_QUOTE_RETENTION_LOOP,
    FeeQuoteRetention,
    retention_cycle,
    retention_preview,
)


def test_a_finite_window_counts_back_from_now() -> None:
    assert FeeQuoteRetention(3600, 60).cutoff(1_900_000_000) == 1_900_000_000 - 3600


def test_an_indefinite_window_has_no_cutoff() -> None:
    assert FeeQuoteRetention(None, 60).cutoff(1_900_000_000) is None


def test_a_storefront_without_a_sweep_answers_the_loop_is_disabled() -> None:
    disabled = {"loop": FEE_QUOTE_RETENTION_LOOP, "enabled": False}

    assert asyncio.run(retention_cycle(None)) == disabled
    assert asyncio.run(retention_preview(None)) == disabled
