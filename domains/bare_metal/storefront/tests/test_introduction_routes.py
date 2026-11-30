"""The introduction routes' exact retry and early end on the bare-metal storefront.

Every exact retry of an introduction start, read or end runs the route again
under current authorization, and the outcome recorded for it holds no contact;
either party may end a revealed introduction for both. The buyer's requests go
through the production buyer's ``IntroductionTransport``, or, where a test
resends one request identity, the buyer's signing helper, which the transport
signs through; the seller's through the contact-exchange kit's seller client;
the operator's deletion through the kit's admin client.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import pytest
from core_buyer import signed_storefront_json
from core_buyer.introductions import IntroductionPayloadsDeleted
from core_buyer.negotiation_client import AuthenticatedHTTPError
import market_contact_exchange
from market_contact_exchange import (
    INTRODUCTION_PAYLOADS_DELETED,
    INTRODUCTION_READ_OPERATION,
    IntroductionAdminClient,
    IntroductionSellerClient,
)
from market_contact_exchange_storefront import INTRODUCTION_NOT_REVEALED
from market_identity import TrustedIdentitySet
from storefront_client import StorefrontClient, StorefrontClientError

from loopback import serving
from test_http_introductions import (
    _BUYER_CONTACT,
    _SELLER_CONTACT,
    BUYER_SIGNER,
    OUTSIDER_SIGNER,
    SELLER_SIGNER,
    _accept_and_start,
    _accept_typed,
    _admin,
    _app,
    _insert_contact_listing,
    _introductions,
    _runtime,
)

#: Bound on one loopback request.
_TIMEOUT_SECONDS = 10.0


def _buyer_request(
    base_url: str,
    *,
    method: str,
    path: str,
    body: dict[str, Any] | None,
    operation: str,
    resource: str,
    request_id: str,
) -> dict[str, Any]:
    """One buyer request under a request identity the test chooses, so sending
    it again is the exact retry the storefront recognises."""
    return signed_storefront_json(
        base_url + path,
        body,
        signer=BUYER_SIGNER,
        principal=BUYER_SIGNER.identity,
        method=method,
        operation=operation,
        resource=resource,
        timeout=_TIMEOUT_SECONDS,
        request_id=request_id,
        resolve_response_principals=lambda: TrustedIdentitySet(
            identities=(SELLER_SIGNER.identity,)
        ),
    )


def _start_exactly(
    base_url: str, negotiation_id: str, obligation_ref: str, request_id: str
) -> dict[str, Any]:
    return _buyer_request(
        base_url,
        method="POST",
        path="/api/v1/introductions",
        body={
            "negotiation_id": negotiation_id,
            "obligation_ref": obligation_ref,
            "contact_payload": dict(_BUYER_CONTACT),
        },
        operation="introduction_start",
        resource=obligation_ref,
        request_id=request_id,
    )


def _read_exactly(base_url: str, obligation_ref: str, request_id: str) -> dict[str, Any]:
    return _buyer_request(
        base_url,
        method="GET",
        path=f"/api/v1/introductions/{obligation_ref}",
        body=None,
        operation=INTRODUCTION_READ_OPERATION,
        resource=obligation_ref,
        request_id=request_id,
    )


def _seller(base_url: str) -> StorefrontClient:
    return StorefrontClient(
        base_url,
        signer=SELLER_SIGNER,
        caller_role="seller",
        expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
    )


def _recorded_outcomes(db_path: str) -> dict[str, tuple[int, Any]]:
    """Every outcome the storefront recorded for exact retry, by request identity."""
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT request_id, response_status, response_body "
            "FROM auth_replay_reservations WHERE response_status IS NOT NULL"
        ).fetchall()
    return {request_id: (status, json.loads(body)) for request_id, status, body in rows}


def _custody_rows(db_path: str, obligation_ref: str) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM custody_introductions WHERE introduction_id=?",
            (obligation_ref,),
        ).fetchone()[0]


async def test_an_exact_retry_of_a_read_after_redaction_answers_the_deleted_outcome(
    tmp_path,
) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        _, obligation_ref, _ = await _accept_and_start(base_url, option)
        first = _read_exactly(base_url, obligation_ref, "read-1")
        async with _admin(base_url) as admin:
            deleted = await IntroductionAdminClient(admin).delete_introduction_payloads(
                obligation_ref
            )
        with pytest.raises(AuthenticatedHTTPError) as retried:
            _read_exactly(base_url, obligation_ref, "read-1")

    assert first["counterparty_contact"] == _SELLER_CONTACT
    assert retried.value.status_code == 410
    assert retried.value.body["detail"] == {
        "code": INTRODUCTION_PAYLOADS_DELETED,
        "payloads_deleted_at": deleted.payloads_deleted_at,
    }


async def test_an_exact_retry_of_an_interrupted_start_completes_the_reveal_once(
    tmp_path, monkeypatch
) -> None:
    """The start whose completion failed at the settlement runtime, answering
    503, is resent with its own request identity: the retry runs the start
    again, completes the reveal and dispatches to the seller once; a further
    exact retry and a new start dispatch nothing."""
    dispatches: list[str] = []
    runtime = _runtime(
        str(tmp_path / "storefront.db"),
        deliver=lambda projection, agreement: dispatches.append(projection["obligation_ref"]),
    )
    settlement = runtime.settlement_runtime
    collect = settlement.collect
    failures: list[str] = []

    async def collect_failing_once(**kwargs: Any) -> Any:
        if not failures:
            failures.append(kwargs["obligation_ref"])
            raise RuntimeError("settlement store unavailable")
        return await collect(**kwargs)

    # The settlement runtime the composition completes through, whose first
    # collection fails; every other operation is the real runtime's.
    monkeypatch.setattr(settlement, "collect", collect_failing_once)
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        with pytest.raises(AuthenticatedHTTPError) as interrupted:
            _start_exactly(base_url, negotiation_id, obligation_ref, "start-1")
        assert interrupted.value.status_code == 503
        assert dispatches == []

        retried = _start_exactly(base_url, negotiation_id, obligation_ref, "start-1")
        assert retried["counterparty_contact"] == _SELLER_CONTACT
        assert dispatches == [obligation_ref]

        assert _start_exactly(base_url, negotiation_id, obligation_ref, "start-1") == retried
        assert (
            _introductions(base_url).start(
                negotiation_id=negotiation_id,
                obligation_ref=obligation_ref,
                contact_payload=dict(_BUYER_CONTACT),
            )
            == retried
        )

    assert failures == [obligation_ref]
    assert dispatches == [obligation_ref]
    status = await settlement.get_status(negotiation_id)
    assert status.status == "complete"


async def test_a_completed_start_repeated_after_the_seller_contact_changes_answers_its_reveal(
    tmp_path,
) -> None:
    """A storefront restarted with its contact changed answers an exact retry
    and a new start of a completed reveal with the contact revealed, not the
    one configured now, and dispatches nothing again."""
    path = str(tmp_path / "storefront.db")
    dispatches: list[str] = []

    def deliver(projection: dict[str, Any], agreement: Any) -> None:
        dispatches.append(projection["obligation_ref"])

    runtime = _runtime(path, deliver=deliver)
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        started = _start_exactly(base_url, negotiation_id, obligation_ref, "start-1")

    restarted = _runtime(
        path, contact={"contact_payload": {"telegram": "@rotated"}}, deliver=deliver
    )
    with serving(_app(restarted)) as base_url:
        retried = _start_exactly(base_url, negotiation_id, obligation_ref, "start-1")
        repeated = _introductions(base_url).start(
            negotiation_id=negotiation_id,
            obligation_ref=obligation_ref,
            contact_payload=dict(_BUYER_CONTACT),
        )

    assert started["counterparty_contact"] == _SELLER_CONTACT
    assert retried == started
    assert repeated["counterparty_contact"] == _SELLER_CONTACT
    assert dispatches == [obligation_ref]


async def test_a_recorded_reveal_holds_no_contact(tmp_path) -> None:
    """The start's, the buyer's read's and the seller's read's recorded
    outcomes keep the reveal's other members and no contact of either party."""
    db_path = str(tmp_path / "storefront.db")
    runtime = _runtime(db_path)
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        started = _start_exactly(base_url, negotiation_id, obligation_ref, "start-1")
        read = _read_exactly(base_url, obligation_ref, "read-1")
        async with _seller(base_url) as seller:
            seller_read = await IntroductionSellerClient(seller).read_introduction(
                obligation_ref, request_id="seller-read-1"
            )

    assert started["counterparty_contact"] == read["counterparty_contact"] == _SELLER_CONTACT
    assert seller_read.counterparty_contact == _BUYER_CONTACT
    recorded = _recorded_outcomes(db_path)
    for request_id, answered in (
        ("start-1", started),
        ("read-1", read),
        ("seller-read-1", seller_read.model_dump(exclude_none=True)),
    ):
        status, body = recorded[request_id]
        assert status == 200
        assert body == {
            key: value for key, value in answered.items() if key != "counterparty_contact"
        }
    every_body = json.dumps([body for _, body in recorded.values()])
    for contact in (_BUYER_CONTACT, _SELLER_CONTACT):
        for value in contact.values():
            assert value not in every_body


async def test_the_buyers_end_redacts_for_both_parties_and_repeats_converge(
    tmp_path,
) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref, _ = await _accept_and_start(base_url, option)
        buyer = _introductions(base_url)
        ended = buyer.end(negotiation_id=negotiation_id, obligation_ref=obligation_ref)
        with pytest.raises(IntroductionPayloadsDeleted) as buyer_read:
            buyer.read(obligation_ref=obligation_ref)
        async with _seller(base_url) as seller_client:
            seller = IntroductionSellerClient(seller_client)
            with pytest.raises(market_contact_exchange.IntroductionPayloadsDeleted) as seller_read:
                await seller.read_introduction(obligation_ref)
            again = buyer.end(negotiation_id=negotiation_id, obligation_ref=obligation_ref)
            by_seller = await seller.end_introduction(
                obligation_ref, negotiation_id=negotiation_id
            )

    assert ended["code"] == INTRODUCTION_PAYLOADS_DELETED
    assert again == ended
    assert by_seller.model_dump() == ended
    assert buyer_read.value.payloads_deleted_at == ended["payloads_deleted_at"]
    assert seller_read.value.payloads_deleted_at == ended["payloads_deleted_at"]
    assert seller_read.value.__cause__.status_code == 410
    record = await runtime.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at == ended["payloads_deleted_at"]
    assert (record.buyer_contact, record.seller_contact) == ({}, {})


async def test_a_principal_who_is_neither_party_cannot_end_an_introduction(
    tmp_path,
) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref, _ = await _accept_and_start(base_url, option)
        with pytest.raises(AuthenticatedHTTPError) as refused:
            _introductions(base_url, OUTSIDER_SIGNER).end(
                negotiation_id=negotiation_id, obligation_ref=obligation_ref
            )
        read = _introductions(base_url).read(obligation_ref=obligation_ref)

    assert refused.value.status_code == 403
    assert read["counterparty_contact"] == _SELLER_CONTACT
    record = await runtime.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at is None
    assert record.buyer_contact == _BUYER_CONTACT


async def test_ending_an_introduction_never_revealed_persists_nothing(tmp_path) -> None:
    db_path = str(tmp_path / "storefront.db")
    runtime = _runtime(db_path)
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        buyer = _introductions(base_url)
        with pytest.raises(AuthenticatedHTTPError) as by_buyer:
            buyer.end(negotiation_id=negotiation_id, obligation_ref=obligation_ref)
        async with _seller(base_url) as seller:
            with pytest.raises(StorefrontClientError) as by_seller:
                await IntroductionSellerClient(seller).end_introduction(
                    obligation_ref, negotiation_id=negotiation_id
                )
        assert _custody_rows(db_path, obligation_ref) == 0
        assert (
            await runtime.settlement_repository.load_settlement_obligation(obligation_ref)
            is None
        )
        revealed = buyer.start(
            negotiation_id=negotiation_id,
            obligation_ref=obligation_ref,
            contact_payload=dict(_BUYER_CONTACT),
        )

    assert by_buyer.value.status_code == 409
    assert by_buyer.value.body["detail"]["code"] == INTRODUCTION_NOT_REVEALED
    assert by_seller.value.status_code == 409
    assert INTRODUCTION_NOT_REVEALED in str(by_seller.value)
    assert revealed["counterparty_contact"] == _SELLER_CONTACT
