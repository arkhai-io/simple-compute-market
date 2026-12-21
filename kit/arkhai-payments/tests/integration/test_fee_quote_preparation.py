"""The seller's acceptance preparation over the quote double and a migrated store.

Library integration: the payments kit's seller stage runs against an
in-process double of the payments service's quote routes and a SQLite file
migrated through the kit's own segment, with no application. Every rate is a
generic synthetic rate.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import injected_time
import pytest
from market_arkhai_payments.agreement import PaymentSettlementData
from market_arkhai_payments.errors import PaymentsFeeQuoteUnavailable, PaymentsIntegrationFault
from market_arkhai_payments.fee_quotes import terms_hash
from market_arkhai_payments.fixtures.fee_quotes import FeeQuoteDouble
from market_arkhai_payments.migrations import FEE_QUOTE_TABLE, MIGRATIONS
from market_arkhai_payments.quote_store import SQLiteFeeQuoteStore
from market_arkhai_payments.seller import FEE_QUOTE_ATTEMPTS, PaymentSellerStage, PreparedPayment
from market_schema_migrations import Chain, Floor, SqliteMigrationConnection, migrate

from payment_terms import PAYEE, SERVICE, agreement, config

RATE_BPS = 175
NOW = 1_791_374_400  # 2026-10-07T12:00:00Z, the accepted Agreement's instant

_KIT_CHAIN: Chain[sqlite3.Connection] = Chain(
    service="the payments kit's segment",
    command="(test)",
    baselines=MIGRATIONS,
    floor=Floor("0.0.0"),
)


@pytest.fixture(autouse=True)
def _held_time() -> Iterator[None]:
    before = injected_time.installed()
    injected_time.install(injected_time.InjectedTime(NOW))
    try:
        yield
    finally:
        injected_time.install(before)


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "storefront.db"
    conn = sqlite3.connect(path)
    try:
        migrate(_KIT_CHAIN, SqliteMigrationConnection(conn))
    finally:
        conn.close()
    return path


@pytest.fixture
def store(db_path: Path) -> SQLiteFeeQuoteStore:
    return SQLiteFeeQuoteStore(db_path)


@pytest.fixture
def double() -> FeeQuoteDouble:
    return FeeQuoteDouble(clock=lambda: NOW, signer=SERVICE, fee_bps=RATE_BPS)


def _rows(db_path: Path) -> list[tuple]:
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(f"SELECT negotiation_id, terms_hash FROM {FEE_QUOTE_TABLE}").fetchall()
    finally:
        conn.close()


def _prepare(store: SQLiteFeeQuoteStore, double: FeeQuoteDouble, **stage: Any) -> PreparedPayment:
    seller = PaymentSellerStage(config(**stage))
    return asyncio.run(
        seller.prepare_acceptance(agreement(), negotiation_id="neg-1", quotes=double, store=store)
    )


def test_a_quote_governs_the_mandate_s_fee_and_its_row_is_recorded(
    store: SQLiteFeeQuoteStore, double: FeeQuoteDouble
) -> None:
    # The stage's configured fee is ignored: the quote alone sets the fee.
    prepared = _prepare(store, double, fee_bps=250)

    mandate = prepared.settlement_data.mandate
    assert mandate.fee.bps == RATE_BPS
    assert prepared.quote.fee_bps == RATE_BPS
    assert prepared.settlement_data == PaymentSettlementData.with_fee(agreement(), fee_bps=RATE_BPS)
    assert double.create_calls[0].payee == PAYEE
    assert double.create_calls[0].request["acceptance"] == {
        "at": NOW,
        "termSeconds": 7 * 86_400,
    }
    recorded = asyncio.run(store.read("neg-1", terms_hash(mandate)))
    assert recorded is not None
    assert recorded.transaction_id == prepared.settlement_data.transaction_id
    assert recorded.deadline == mandate.expires
    assert json.loads(recorded.signed_quote) == json.loads(prepared.quote.signed_json)


def test_a_lost_response_is_repeated_as_the_identical_request(
    store: SQLiteFeeQuoteStore, db_path: Path, double: FeeQuoteDouble
) -> None:
    double.answer_next("lost")

    prepared = _prepare(store, double)

    first, second = double.create_calls
    assert first.request == second.request
    assert len(double.issued) == 1
    issued = next(iter(double.issued.values()))
    assert json.loads(prepared.quote.signed_json) == issued
    assert len(_rows(db_path)) == 1


def test_an_outcome_unknown_past_the_bound_is_refused(
    store: SQLiteFeeQuoteStore, db_path: Path, double: FeeQuoteDouble
) -> None:
    double.answer_next(*["unreachable"] * FEE_QUOTE_ATTEMPTS)

    with pytest.raises(PaymentsFeeQuoteUnavailable) as refused:
        _prepare(store, double)

    assert len(double.create_calls) == FEE_QUOTE_ATTEMPTS
    assert refused.value.fault is None
    assert _rows(db_path) == []


@pytest.mark.parametrize("answer", ["refuse", "unavailable"])
def test_a_refusal_is_unavailable_and_records_nothing(
    store: SQLiteFeeQuoteStore, db_path: Path, double: FeeQuoteDouble, answer: str
) -> None:
    double.answer_next(answer)

    with pytest.raises(PaymentsFeeQuoteUnavailable) as refused:
        _prepare(store, double)

    assert refused.value.code == "payments_fee_quote_unavailable"
    assert refused.value.fault is None
    assert len(double.create_calls) == 1
    assert _rows(db_path) == []


@pytest.mark.parametrize(
    "answer", ["empty", "malformed", "expired", "unknown_status", "wrong_kind"]
)
def test_an_answer_that_is_no_quote_is_an_integration_fault(
    store: SQLiteFeeQuoteStore, db_path: Path, double: FeeQuoteDouble, answer: str
) -> None:
    double.answer_next(answer)

    with pytest.raises(PaymentsFeeQuoteUnavailable) as refused:
        _prepare(store, double)

    assert isinstance(refused.value.fault, PaymentsIntegrationFault)
    assert _rows(db_path) == []


def test_a_quote_failing_verification_is_an_integration_fault(
    store: SQLiteFeeQuoteStore, db_path: Path, double: FeeQuoteDouble
) -> None:
    double.alter = lambda quote: {**quote, "fee": {"bps": RATE_BPS + 50}}

    with pytest.raises(PaymentsFeeQuoteUnavailable) as refused:
        _prepare(store, double)

    assert isinstance(refused.value.fault, PaymentsIntegrationFault)
    # The fee was changed after signing, so the signature check refuses it.
    assert refused.value.reason == "the fee quote's issuer or signature does not verify"
    assert _rows(db_path) == []


def test_a_quote_in_another_mode_is_an_integration_fault(
    store: SQLiteFeeQuoteStore, db_path: Path, double: FeeQuoteDouble
) -> None:
    double.livemode = True

    with pytest.raises(PaymentsFeeQuoteUnavailable) as refused:
        _prepare(store, double)

    assert isinstance(refused.value.fault, PaymentsIntegrationFault)
    assert _rows(db_path) == []


def test_the_create_call_runs_off_the_event_loop(
    store: SQLiteFeeQuoteStore, double: FeeQuoteDouble
) -> None:
    seller = PaymentSellerStage(config())

    async def scenario() -> int:
        await seller.prepare_acceptance(agreement(), negotiation_id="neg-1", quotes=double, store=store)
        return threading.get_ident()

    loop_thread = asyncio.run(scenario())

    assert double.create_calls[0].thread_id != loop_thread


def test_another_quote_for_terms_already_quoted_is_an_integration_fault_and_the_first_stands(
    store: SQLiteFeeQuoteStore, db_path: Path, double: FeeQuoteDouble
) -> None:
    first = _prepare(store, double)
    double.issued.clear()
    double.fee_bps = RATE_BPS + 50

    with pytest.raises(PaymentsFeeQuoteUnavailable) as refused:
        _prepare(store, double)

    assert isinstance(refused.value.fault, PaymentsIntegrationFault)
    recorded = asyncio.run(store.read("neg-1", first.quote.terms_hash))
    assert recorded is not None
    assert json.loads(recorded.signed_quote) == json.loads(first.quote.signed_json)
    assert len(_rows(db_path)) == 1
