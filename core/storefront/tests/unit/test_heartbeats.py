"""Heartbeat mechanics: skew window, monotonic ordering, an accepted heartbeat
answered as recorded."""

from __future__ import annotations

import pytest
from market_identity import Identity


from core_storefront.heartbeats import (
    HeartbeatError,
    heartbeat_gap_seconds,
    record_heartbeat,
)

BUYER = Identity(scheme="eip191", identifier="0x" + "11" * 20)
SELLER = Identity(scheme="eip191", identifier="0x" + "22" * 20)


async def _record(store, *, deal_ref, sent_at_unix, now, max_skew_seconds=300):
    return await record_heartbeat(
        store,
        deal_ref=deal_ref,
        buyer_principal=BUYER,
        seller_principal=SELLER,
        sent_at_unix=sent_at_unix,
        now=now,
        max_skew_seconds=max_skew_seconds,
    )


class FakeStore:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    async def latest_heartbeat(self, deal_ref):
        mine = [r for r in self.rows if r["deal_ref"] == deal_ref]
        return max(mine, key=lambda r: r["sent_at_unix"]) if mine else None

    async def stored_heartbeat(self, deal_ref, sent_at_unix):
        return next(
            (
                dict(r)
                for r in self.rows
                if r["deal_ref"] == deal_ref and r["sent_at_unix"] == sent_at_unix
            ),
            None,
        )

    async def insert_heartbeat(self, record):
        self.rows.append(dict(record))


async def test_first_heartbeat_records():
    store = FakeStore()
    rec = await _record(
        store, deal_ref="d1", sent_at_unix=1_000.0, now=1_001.0
    )
    assert rec["payload"] == {}
    assert store.rows[0]["sent_at_unix"] == 1_000.0
    assert store.rows[0]["received_at_unix"] == 1_001.0


async def test_monotonicity_rejects_an_older_heartbeat():
    store = FakeStore()
    await _record(store, deal_ref="d1", sent_at_unix=1_000.0, now=1_000.0)
    with pytest.raises(HeartbeatError) as exc:
        await _record(store, deal_ref="d1", sent_at_unix=999.0, now=1_001.0)
    assert exc.value.status_code == 409
    # A different deal is unaffected.
    await _record(store, deal_ref="d2", sent_at_unix=999.0, now=1_001.0)


async def test_an_accepted_heartbeat_sent_again_is_answered_as_recorded():
    store = FakeStore()
    first = await _record(store, deal_ref="d1", sent_at_unix=1_000.0, now=1_000.0)
    await _record(store, deal_ref="d1", sent_at_unix=1_050.0, now=1_050.0)

    # Retried after a newer heartbeat and once its send time left the skew
    # window: answered with the record it left, nothing stored again.
    again = await _record(store, deal_ref="d1", sent_at_unix=1_000.0, now=2_000.0)

    assert again == first
    assert len(store.rows) == 2


async def test_a_heartbeat_at_a_stored_send_time_under_other_principals_is_judged_anew():
    store = FakeStore()
    await _record(store, deal_ref="d1", sent_at_unix=1_000.0, now=1_000.0)
    with pytest.raises(HeartbeatError) as exc:
        await record_heartbeat(
            store,
            deal_ref="d1",
            buyer_principal=SELLER,
            seller_principal=SELLER,
            sent_at_unix=1_000.0,
            now=1_000.0,
        )
    assert exc.value.status_code == 403


async def test_skew_window_bounds_both_directions():
    store = FakeStore()
    with pytest.raises(HeartbeatError) as exc:
        await _record(
            store,
            deal_ref="d1",
            sent_at_unix=400.0,
            now=1_000.0,
            max_skew_seconds=300,
        )
    assert exc.value.status_code == 400
    with pytest.raises(HeartbeatError):
        await _record(
            store,
            deal_ref="d1",
            sent_at_unix=1_400.0,
            now=1_000.0,
            max_skew_seconds=300,
        )


async def test_gap_seconds():
    assert heartbeat_gap_seconds(None) is None
    assert heartbeat_gap_seconds({"sent_at_unix": 900.0}, now=1_000.0) == 100.0
