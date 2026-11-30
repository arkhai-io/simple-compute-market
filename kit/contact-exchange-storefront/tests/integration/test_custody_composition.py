"""Contact exchange composed with its introductions held in custody.

Library integration: the composition's start, read and end, its operator
deletion and its re-delivery, over a real SQLite database built as a storefront
chain builds it, with custody's keyset and the seller-dispatch claims beside it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from market_contact_exchange import (
    ContactSettlementConfig,
    IntroductionEnd,
)
from market_contact_exchange_storefront import (
    ContactExchangeComposition,
    CustodyIntroductionStore,
    IntroductionAgreement,
    IntroductionPayloadsDeletedError,
    IntroductionRouteError,
    SQLiteSellerDispatchClaims,
)
from market_introduction_custody import RetentionPolicy, retention_disclosure
from sqlalchemy import Engine

from .accepted_deal import (
    BUYER,
    NEGOTIATION,
    SELLER,
    Runtime,
    accepted_plan,
    authorize,
    contact_config,
    start_request,
)

_DELETED_AT = "2026-11-16T12:30:00Z"
_END = IntroductionEnd(negotiation_id=NEGOTIATION)


def _composition(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    *,
    config: ContactSettlementConfig | None = None,
    delivered: list[tuple[Mapping[str, Any], IntroductionAgreement]] | None = None,
) -> tuple[ContactExchangeComposition, Runtime, str]:
    plan, ref = accepted_plan()
    runtime = Runtime()

    async def load_thread(*, negotiation_id: str) -> Mapping[str, Any] | None:
        if negotiation_id != NEGOTIATION:
            return None
        return {"terminal_state": "success", "settlement_plan": plan}

    async def load_obligation(obligation_ref: str) -> Mapping[str, Any] | None:
        # The obligation exists once a start's completion registered its plan.
        if obligation_ref != ref or "register" not in runtime.calls:
            return None
        return {
            "obligation_ref": ref,
            "agreement_ref": NEGOTIATION,
            "obligation_index": 0,
            "obligation_hash": "0" * 64,
            "obligation": plan["obligations"][0],
        }

    async def load_origin(negotiation_id: str) -> str | None:
        return "dc-west"

    section = config or contact_config()
    composition = ContactExchangeComposition(
        config=lambda: section,
        custody=custody_store,
        claims=claims,
        load_thread=load_thread,
        load_obligation=load_obligation,
        load_origin=load_origin,
        settlement_runtime=runtime,
        known_origins=("dc-west", "dc-east"),
        deliver=(
            (lambda projection, agreement: delivered.append((projection, agreement)))
            if delivered is not None
            else None
        ),
    )
    return composition, runtime, ref


async def test_a_start_reveals_from_custody_and_each_party_reads_the_other(
    custody_store: CustodyIntroductionStore, claims: SQLiteSellerDispatchClaims
) -> None:
    delivered: list[tuple[Mapping[str, Any], IntroductionAgreement]] = []
    composition, runtime, ref = _composition(custody_store, claims, delivered=delivered)
    service = composition.reveal_service(authorize)
    assert service is not None

    projection = await service.start(BUYER, start_request(ref))
    stored = await custody_store.read(ref, agreement_ref=NEGOTIATION)

    assert stored is not None
    assert stored.buyer_contact == {"email": "buyer@example.com"}
    assert stored.seller_contact == {"email": "ops@west.example"}
    assert projection["counterparty_contact"] == {"email": "ops@west.example"}
    assert projection["retention"] == composition.disclosures()["introduction_retention"]
    assert runtime.calls == ["register", "materialize", "bind", "check", "collect"]
    seller_view = await service.read(SELLER, ref)
    assert seller_view["counterparty_contact"] == {"email": "buyer@example.com"}
    ((dispatched, _),) = delivered
    assert dispatched == seller_view


async def test_the_buyer_ends_an_introduction_for_both_parties_and_a_repeat_converges(
    custody_store: CustodyIntroductionStore, claims: SQLiteSellerDispatchClaims
) -> None:
    composition, _, ref = _composition(custody_store, claims)
    service = composition.reveal_service(authorize)
    assert service is not None
    await service.start(BUYER, start_request(ref))

    ended = await service.end(BUYER, ref, _END)
    deleted = {"code": "introduction_payloads_deleted", "payloads_deleted_at": _DELETED_AT}
    assert ended == deleted
    assert await service.end(SELLER, ref, _END) == deleted
    for party in (BUYER, SELLER):
        with pytest.raises(IntroductionRouteError) as caught:
            await service.read(party, ref)
        assert caught.value.status_code == 410
        assert caught.value.detail == deleted
    with pytest.raises(IntroductionRouteError) as again:
        await service.start(BUYER, start_request(ref))
    assert again.value.status_code == 410


async def test_ending_an_introduction_never_started_is_refused_and_a_later_start_reveals(
    custody_store: CustodyIntroductionStore,
    claims: SQLiteSellerDispatchClaims,
    engine: Engine,
) -> None:
    composition, runtime, ref = _composition(custody_store, claims)
    service = composition.reveal_service(authorize)
    assert service is not None

    # An accepted deal no start reached: it has no settlement obligation yet.
    with pytest.raises(IntroductionRouteError) as caught:
        await service.end(SELLER, ref, _END)

    assert caught.value.status_code == 409
    assert caught.value.detail["code"] == "introduction_not_revealed"
    assert runtime.calls == []
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT COUNT(*) FROM custody_introductions").scalar() == 0
    revealed = await service.start(BUYER, start_request(ref))
    assert revealed["revealed"] is True


async def test_a_repeat_of_a_failed_start_completes_it_with_one_dispatch(
    custody_store: CustodyIntroductionStore, claims: SQLiteSellerDispatchClaims
) -> None:
    delivered: list[tuple[Mapping[str, Any], IntroductionAgreement]] = []
    composition, runtime, ref = _composition(custody_store, claims, delivered=delivered)
    collect = runtime.collect
    failures: list[bool] = []

    async def collect_failing_once(**kwargs: Any) -> None:
        if not failures:
            failures.append(True)
            raise RuntimeError("settlement store unavailable")
        await collect(**kwargs)

    runtime.collect = collect_failing_once  # type: ignore[method-assign]
    service = composition.reveal_service(authorize)
    assert service is not None
    with pytest.raises(IntroductionRouteError) as failed:
        await service.start(BUYER, start_request(ref))
    assert failed.value.status_code == 503

    # An exact retry reaches the service as a repeated start: the storefront
    # records no outcome to answer it with.
    revealed = await service.start(BUYER, start_request(ref))
    await service.start(BUYER, start_request(ref))

    assert revealed["counterparty_contact"] == {"email": "ops@west.example"}
    assert len(delivered) == 1
    assert await claims.claim(ref) is False


async def test_the_operator_s_deletion_converges_and_stops_redelivery(
    custody_store: CustodyIntroductionStore, claims: SQLiteSellerDispatchClaims
) -> None:
    composition, _, ref = _composition(custody_store, claims)
    service = composition.reveal_service(authorize)
    assert service is not None
    await service.start(BUYER, start_request(ref))
    record, agreement = await composition.load_revealed(ref)
    assert record.buyer_contact == {"email": "buyer@example.com"}
    assert agreement.origin == "dc-west"
    view, _ = await composition.seller_view(ref)
    assert view["counterparty_contact"] == {"email": "buyer@example.com"}

    first = await composition.delete_introduction(ref)
    again = await composition.delete_introduction(ref)
    never = await composition.delete_introduction("cd" * 32)

    assert first == {"obligation_ref": ref, "redacted": True, "payloads_deleted_at": _DELETED_AT}
    assert again == {**first, "redacted": False}
    assert never == {"obligation_ref": "cd" * 32, "redacted": False, "payloads_deleted_at": None}
    with pytest.raises(IntroductionPayloadsDeletedError):
        await composition.load_revealed(ref)


async def test_redelivery_of_an_introduction_never_revealed_is_refused(
    custody_store: CustodyIntroductionStore, claims: SQLiteSellerDispatchClaims
) -> None:
    composition, _, ref = _composition(custody_store, claims)
    with pytest.raises(ValueError, match="has not been revealed"):
        await composition.load_revealed(ref)


def test_retention_is_custody_s_sweep_and_disclosure(
    custody_store: CustodyIntroductionStore, claims: SQLiteSellerDispatchClaims
) -> None:
    composition, _, _ = _composition(
        custody_store, claims, config=contact_config(retention_seconds=3600)
    )
    sweep = composition.retention_sweep()
    assert sweep is not None
    assert sweep.policy == RetentionPolicy(window_seconds=3600)
    assert composition.disclosures() == {
        "introduction_retention": retention_disclosure(RetentionPolicy(window_seconds=3600))
    }
    rekey = composition.rekey()
    assert rekey is not None


def test_a_disabled_mechanism_offers_nothing(
    custody_store: CustodyIntroductionStore, claims: SQLiteSellerDispatchClaims
) -> None:
    composition = ContactExchangeComposition(
        config=lambda: None,
        custody=custody_store,
        claims=claims,
        load_thread=None,  # type: ignore[arg-type]
        load_obligation=None,  # type: ignore[arg-type]
        load_origin=None,  # type: ignore[arg-type]
        settlement_runtime=Runtime(),
        known_origins=(),
    )
    assert composition.reveal_service(authorize) is None
    assert composition.retention_sweep() is None
    assert composition.rekey() is None
    assert composition.disclosures() == {}


def test_a_configured_mechanism_needs_custody(
    claims: SQLiteSellerDispatchClaims,
) -> None:
    with pytest.raises(TypeError, match="need custody"):
        ContactExchangeComposition(
            config=contact_config,
            custody=None,
            claims=claims,
            load_thread=None,  # type: ignore[arg-type]
            load_obligation=None,  # type: ignore[arg-type]
            load_origin=None,  # type: ignore[arg-type]
            settlement_runtime=Runtime(),
            known_origins=("dc-west", "dc-east"),
        )


async def test_a_storefront_composing_no_mechanism_holds_no_introductions(
    claims: SQLiteSellerDispatchClaims,
) -> None:
    composition = ContactExchangeComposition(
        config=lambda: None,
        custody=None,
        claims=claims,
        load_thread=None,  # type: ignore[arg-type]
        load_obligation=None,  # type: ignore[arg-type]
        load_origin=None,  # type: ignore[arg-type]
        settlement_runtime=Runtime(),
        known_origins=(),
    )
    assert composition.custody is None
    assert composition.reveal_service(authorize) is None
    assert composition.retention_sweep() is None
    assert composition.rekey() is None
    assert await composition.delete_introduction("ab" * 32) is None
    with pytest.raises(ValueError, match="holds no introductions"):
        await composition.load_revealed("ab" * 32)
