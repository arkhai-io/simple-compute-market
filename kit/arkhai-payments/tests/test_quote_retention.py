"""The fee-quote retention policy and the loop's answers given no sweep (unit)."""

from __future__ import annotations

import asyncio

from market_arkhai_payments.quote_retention import (
    FEE_QUOTE_RETENTION_LOOP,
    FeeQuoteRetention,
    fee_quote_retention_sweep,
    preview_fee_quote_retention,
    run_fee_quote_retention,
)
from market_arkhai_payments.settlement_config import ArkhaiPaymentsConfig


def test_a_finite_window_counts_back_from_now() -> None:
    assert FeeQuoteRetention(3600, 60).cutoff(1_900_000_000) == 1_900_000_000 - 3600


def test_an_indefinite_window_has_no_cutoff() -> None:
    assert FeeQuoteRetention(None, 60).cutoff(1_900_000_000) is None


def test_a_storefront_without_a_sweep_answers_the_loop_is_disabled() -> None:
    disabled = {"loop": FEE_QUOTE_RETENTION_LOOP, "enabled": False}

    assert asyncio.run(run_fee_quote_retention(None)) == disabled
    assert asyncio.run(preview_fee_quote_retention(None)) == disabled


def test_a_payments_section_gets_a_sweep_under_its_retention_enabled_or_not() -> None:
    for enabled in (True, False):
        section = ArkhaiPaymentsConfig(
            enabled=enabled,
            fee_quote_retention_seconds=86_400,
            fee_quote_retention_sweep_interval_seconds=600,
        )

        sweep = fee_quote_retention_sweep(section, "storefront.db")

        assert sweep is not None
        assert sweep.retention == FeeQuoteRetention(86_400, 600)


def test_no_payments_section_gets_no_sweep() -> None:
    assert fee_quote_retention_sweep(None, "storefront.db") is None
