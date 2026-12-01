"""Retention of introductions held in custody, under the ``[Settlement.contact]`` keys.

Library integration: custody's sweep, as the composition builds it from the
configured window, and the operator's deletion, over a real SQLite database
built as a storefront chain builds it, with the process time source injected.
The window is applied as current policy, the preview writes nothing, the
operator's deletion and the sweep leave the same tombstone, and a read
interleaved with a redaction sees the whole introduction or its tombstone.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from injected_time import InjectedTime
from market_contact_exchange import ContactSettlementConfig
from market_contact_exchange_storefront import (
    ContactExchangeComposition,
    CustodyIntroductionStore,
    IntroductionRecord,
    SQLiteSellerDispatchClaims,
)
from market_introduction_custody import IntroductionRetentionSweep, redact
from sqlalchemy import Engine

from .accepted_deal import Runtime, contact_config

_DAY = 86400


def _record(ref: str) -> IntroductionRecord:
    return IntroductionRecord(
        obligation_ref=ref,
        agreement_ref=f"neg-{ref[:4]}",
        buyer_contact={"email": "buyer@example.com"},
        seller_contact={"telegram": "@capacity_broker"},
        introduction_package={"channel": "telegram", "terms": "Net-30 prose."},
    )


def _composition(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    config: ContactSettlementConfig,
) -> ContactExchangeComposition:
    async def unused(*_: Any, **__: Any) -> Mapping[str, Any] | None:
        return None

    return ContactExchangeComposition(
        config=lambda: config,
        custody=custody_store,
        claims=claims,
        load_thread=unused,
        load_obligation=unused,
        load_origin=unused,  # type: ignore[arg-type]
        settlement_runtime=Runtime(),
        known_origins=("dc-west", "dc-east"),
    )


def _sweep(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    retention_seconds: int | str,
) -> IntroductionRetentionSweep:
    sweep = _composition(
        custody_store, claims, contact_config(retention_seconds=retention_seconds)
    ).retention_sweep()
    assert sweep is not None
    return sweep


async def _deleted_at(custody_store: CustodyIntroductionStore, ref: str) -> str | None:
    record = await custody_store.read(ref, agreement_ref="neg")
    assert record is not None
    return record.payloads_deleted_at


async def test_a_shortened_window_applies_to_introductions_revealed_before_it(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    clock: InjectedTime,
) -> None:
    await custody_store.reveal(_record("cc" * 32))
    clock.set(clock.now() + 2 * _DAY)
    # Revealed under a 30-day window, which nothing recorded on the introduction.
    assert await _sweep(custody_store, claims, 30 * _DAY).run_cycle() == {"redacted": 0}
    # The storefront restarts with a one-day window: the next sweep deletes it.
    assert await _sweep(custody_store, claims, _DAY).run_cycle() == {"redacted": 1}
    assert await _deleted_at(custody_store, "cc" * 32) == "2026-11-18T12:30:00Z"


async def test_an_indefinite_window_deletes_nothing(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    clock: InjectedTime,
) -> None:
    await custody_store.reveal(_record("c1" * 32))
    clock.set(clock.now() + 365 * _DAY)
    sweep = _sweep(custody_store, claims, "indefinite")
    assert await sweep.preview() == {"dry_run": True, "eligible": [], "eligible_count": 0}
    assert await sweep.run_cycle() == {"redacted": 0}
    assert await _deleted_at(custody_store, "c1" * 32) is None


async def test_the_preview_writes_nothing_and_the_next_cycle_deletes_it_and_what_fell_due(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    clock: InjectedTime,
) -> None:
    refs = ["d1" * 32, "d2" * 32, "d3" * 32]
    for ref in refs:
        await custody_store.reveal(_record(ref))
        clock.set(clock.now() + 3600)
    sweep = _sweep(custody_store, claims, _DAY)
    # A day after the first reveal: only the first is eligible.
    clock.set(clock.now() + _DAY - 3 * 3600)
    assert await sweep.preview() == {"dry_run": True, "eligible": [refs[0]], "eligible_count": 1}
    assert await _deleted_at(custody_store, refs[0]) is None
    # The second falls due before the step, which deletes both.
    clock.set(clock.now() + 3600)
    assert await sweep.run_cycle() == {"redacted": 2}
    assert [await _deleted_at(custody_store, ref) is not None for ref in refs] == [
        True,
        True,
        False,
    ]


async def test_the_operator_and_the_sweep_leave_the_same_tombstone(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    clock: InjectedTime,
) -> None:
    composition = _composition(custody_store, claims, contact_config(retention_seconds=_DAY))
    for ref in ("e1" * 32, "e2" * 32):
        await custody_store.reveal(_record(ref))
    clock.set(clock.now() + _DAY)
    deletion = await composition.delete_introduction("e1" * 32)
    assert deletion is not None and deletion["redacted"] is True
    sweep = composition.retention_sweep()
    assert sweep is not None
    assert await sweep.run_cycle() == {"redacted": 1}
    first = await custody_store.read("e1" * 32, agreement_ref="neg")
    second = await custody_store.read("e2" * 32, agreement_ref="neg")
    assert first is not None and second is not None
    assert first.model_dump(exclude={"obligation_ref"}) == second.model_dump(
        exclude={"obligation_ref"}
    )
    assert first.payloads_deleted_at == deletion["payloads_deleted_at"]


async def test_a_read_interleaved_with_a_redaction_sees_the_whole_or_the_tombstone(
    custody_store: CustodyIntroductionStore, engine: Engine
) -> None:
    ref = "bb" * 32
    revealed = await custody_store.reveal(_record(ref))
    writer = engine.connect()
    try:
        transaction = writer.begin()
        # The redaction is applied but not committed: an independent read sees
        # the complete introduction.
        assert redact(writer, ref) is True
        assert await custody_store.read(ref, agreement_ref=revealed.agreement_ref) == revealed
        transaction.commit()
    finally:
        writer.close()
    after = await custody_store.read(ref, agreement_ref=revealed.agreement_ref)
    assert after is not None
    assert after.payloads_deleted_at == "2026-11-16T12:30:00Z"
    assert after.buyer_contact == {} and after.seller_contact == {}
