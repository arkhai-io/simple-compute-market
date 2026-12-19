"""The fee-quote retention sweep on the API-credit storefront, through its lifecycle controls.

Application integration: the real app and lifespan compose the storefront from
a configuration whose payments section is not enabled, whose sweep runs all
the same, with the seams ``test_alkahest_release_conditions`` supplies for what
lies beyond the storefront. That fixture replaces the startup tasks, which
start the timer loops, so the sweep is previewed and stepped through the typed
client's lifecycle routes, and its timer is proven by the startup test in
``tests/unit/test_server_composition.py``. Each quote is recorded through the
payments kit's store, as the seller's acceptance records one; its deadline is
set a day clear of the window's edge, so the process's clock moving during the
test changes nothing.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import injected_time
import pytest
from market_arkhai_payments import SQLiteFeeQuoteStore
from storefront_client import StorefrontClientError

import apicredits_storefront.container as container
from apicredits_storefront.lifecycle_steps import FEE_QUOTE_RETENTION
from tests.integration.test_alkahest_release_conditions import (  # noqa: F401  (fixture)
    _settlement,
    _started,
    storefront,
)

DAY = 86_400
WINDOW = 30 * DAY

pytestmark = pytest.mark.asyncio


def _with_payments(**payments: Any) -> dict:
    return {**_settlement(), "arkhai_payments": {"enabled": False, **payments}}


async def _record(db_path, negotiation_id: str, deadline: int) -> None:
    await SQLiteFeeQuoteStore(db_path).record(
        negotiation_id=negotiation_id,
        terms_hash=f"{negotiation_id}-terms",
        transaction_id=f"{negotiation_id}-transaction",
        signed_quote='{"quote": {}, "proof": {}}',
        deadline=deadline,
    )


def _recorded(db_path) -> list[str]:
    conn = sqlite3.connect(db_path)
    try:
        return sorted(
            row[0] for row in conn.execute("SELECT negotiation_id FROM arkhai_payments_fee_quotes")
        )
    finally:
        conn.close()


async def test_a_quote_past_a_finite_retention_is_pruned_by_the_sweep(storefront) -> None:
    async with _started(_with_payments(fee_quote_retention_seconds=WINDOW)) as (_, _public, admin):
        now = injected_time.now()
        await _record(storefront, "neg-past", now - WINDOW - DAY)
        await _record(storefront, "neg-recent", now - DAY)

        preview = await admin.admin_dry_run_lifecycle_cycle("fee-quote-retention")
        assert (preview["eligible_count"], preview["window_seconds"]) == (1, WINDOW)
        assert _recorded(storefront) == ["neg-past", "neg-recent"]

        stepped = await admin.admin_run_lifecycle_cycle("fee-quote-retention")

    assert (stepped["loop"], stepped["deleted"]) == ("fee_quote_retention", 1)
    assert _recorded(storefront) == ["neg-recent"]


async def test_every_quote_is_kept_under_the_default_retention(storefront) -> None:
    async with _started(_with_payments()) as (_, _public, admin):
        await _record(storefront, "neg-ancient", injected_time.now() - 3650 * DAY)

        stepped = await admin.admin_run_lifecycle_cycle("fee-quote-retention")

    assert (stepped["deleted"], stepped["window_seconds"]) == (0, None)
    assert _recorded(storefront) == ["neg-ancient"]


async def test_no_sweep_is_composed_without_a_payments_section(storefront) -> None:
    async with _started(_settlement()) as (_, _public, admin):
        routes = container.resolved_loop_controller.step_routes()
        with pytest.raises(StorefrontClientError) as refused:
            await admin.admin_run_lifecycle_cycle("fee-quote-retention")

    assert FEE_QUOTE_RETENTION not in routes.values()
    assert refused.value.status_code == 404
