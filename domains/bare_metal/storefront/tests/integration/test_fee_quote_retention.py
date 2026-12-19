"""The fee-quote retention sweep on the bare-metal storefront, through its lifecycle controls.

Application integration: the storefront app over the runtime the recurring
world composes from a payments section, its database migrated through its
chain, and the sweep previewed and stepped through the typed client's lifecycle
routes. Each quote is recorded through the payments kit's store, as the
seller's acceptance records one; its deadline is set a day clear of the
window's edge, so the process's clock moving during the test changes nothing.
"""

from __future__ import annotations

import sqlite3

import injected_time
import pytest
from market_arkhai_payments import SQLiteFeeQuoteStore

from recurring_world import recurring_world

pytestmark = pytest.mark.asyncio

DAY = 86_400
WINDOW = 30 * DAY


async def _record(db_path: str, negotiation_id: str, deadline: int) -> None:
    await SQLiteFeeQuoteStore(db_path).record(
        negotiation_id=negotiation_id,
        terms_hash=f"{negotiation_id}-terms",
        transaction_id=f"{negotiation_id}-transaction",
        signed_quote='{"quote": {}, "proof": {}}',
        deadline=deadline,
    )


def _recorded(db_path: str) -> list[str]:
    conn = sqlite3.connect(db_path)
    try:
        return sorted(
            row[0] for row in conn.execute("SELECT negotiation_id FROM arkhai_payments_fee_quotes")
        )
    finally:
        conn.close()


async def test_a_quote_past_a_finite_retention_is_pruned_by_the_sweep(tmp_path) -> None:
    async with recurring_world(
        tmp_path, payments_settings={"fee_quote_retention_seconds": WINDOW}
    ) as world:
        db_path = world.db.db_path
        now = injected_time.now()
        await _record(db_path, "neg-past", now - WINDOW - DAY)
        await _record(db_path, "neg-recent", now - DAY)

        preview = await world.admin.admin_dry_run_lifecycle_cycle("fee-quote-retention")
        assert (preview["eligible_count"], preview["window_seconds"]) == (1, WINDOW)
        assert _recorded(db_path) == ["neg-past", "neg-recent"]

        stepped = await world.admin.admin_run_lifecycle_cycle("fee-quote-retention")

        assert (stepped["loop"], stepped["deleted"]) == ("fee_quote_retention", 1)
        assert _recorded(db_path) == ["neg-recent"]


async def test_every_quote_is_kept_under_the_default_retention(tmp_path) -> None:
    async with recurring_world(tmp_path) as world:
        db_path = world.db.db_path
        await _record(db_path, "neg-ancient", injected_time.now() - 3650 * DAY)

        stepped = await world.admin.admin_run_lifecycle_cycle("fee-quote-retention")

        assert (stepped["deleted"], stepped["window_seconds"]) == (0, None)
        assert _recorded(db_path) == ["neg-ancient"]
