"""The introduction routes' exact retry and early end on the bare-metal storefront.

Every exact retry of an introduction start, read or end runs the route again
under current authorization, and none of their answers is recorded, so no
contact is kept for replay;
either party may end a revealed introduction for both. Every request goes
through the contact-exchange kit's clients: the buyer's through its buyer
client over the sync storefront client the buyer's commands sign with, an exact
retry repeating its request identity on one instance; the seller's through its
seller client; the operator's deletion through its admin client.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import httpx
import pytest
from market_contact_exchange import (
    INTRODUCTION_PAYLOADS_DELETED,
    IntroductionAdminClient,
    IntroductionPayloadsDeleted,
    IntroductionReveal,
    IntroductionSellerClient,
    SyncIntroductionBuyerClient,
)
from market_contact_exchange_storefront import INTRODUCTION_NOT_REVEALED
from market_identity import TrustedIdentitySet
from storefront_client import StorefrontClient, StorefrontClientError, SyncStorefrontClient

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


def _start(
    buyer: SyncIntroductionBuyerClient, negotiation_id: str, obligation_ref: str, **retry: str
) -> IntroductionReveal:
    return buyer.start_introduction(
        obligation_ref, negotiation_id=negotiation_id, contact_payload=_BUYER_CONTACT, **retry
    )


class _FollowingTransport(httpx.BaseTransport):
    """Sends each request to the storefront serving now, so one client -- with
    the request identities and origins it remembers -- outlives a storefront's
    restart, as a buyer's process does. A storefront request's signature covers
    no host, so the request is the one the client signed."""

    def __init__(self) -> None:
        self.base_url = ""
        self._http = httpx.HTTPTransport()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        target = httpx.URL(self.base_url)
        request.url = request.url.copy_with(
            scheme=target.scheme, host=target.host, port=target.port
        )
        return self._http.handle_request(request)

    def close(self) -> None:
        self._http.close()


def _seller(base_url: str) -> StorefrontClient:
    return StorefrontClient(
        base_url,
        signer=SELLER_SIGNER,
        caller_role="seller",
        expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
    )


def _reservations(db_path: str) -> dict[str, tuple[str, bytes | None]]:
    """Every reservation the storefront's admission core holds, by request
    identity: how its exact retry is resolved and the response body it recorded."""
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT request_id, resolution, outcome_body FROM authenticated_request_replay"
        ).fetchall()
    return {request_id: (resolution, body) for request_id, resolution, body in rows}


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
        buyer = _introductions(base_url)
        first = buyer.read_introduction(obligation_ref, request_id="read-1")
        async with _admin(base_url) as admin:
            deleted = await IntroductionAdminClient(admin).delete_introduction_payloads(
                obligation_ref
            )
        with pytest.raises(IntroductionPayloadsDeleted) as retried:
            buyer.read_introduction(obligation_ref, request_id="read-1")

    assert first.counterparty_contact == _SELLER_CONTACT
    assert retried.value.payloads_deleted_at == deleted.payloads_deleted_at
    assert retried.value.__cause__.status_code == 410
    assert retried.value.__cause__.body["detail"] == {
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
        buyer = _introductions(base_url)
        with pytest.raises(StorefrontClientError) as interrupted:
            _start(buyer, negotiation_id, obligation_ref, request_id="start-1")
        assert interrupted.value.status_code == 503
        assert dispatches == []

        retried = _start(buyer, negotiation_id, obligation_ref, request_id="start-1")
        assert retried.counterparty_contact == _SELLER_CONTACT
        assert dispatches == [obligation_ref]

        assert _start(buyer, negotiation_id, obligation_ref, request_id="start-1") == retried
        assert _start(buyer, negotiation_id, obligation_ref) == retried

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

    following = _FollowingTransport()
    buyer = SyncIntroductionBuyerClient(
        SyncStorefrontClient(
            "http://storefront",
            signer=BUYER_SIGNER,
            caller_role="buyer",
            expected_publishers=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
            transport=following,
        )
    )
    runtime = _runtime(path, deliver=deliver)
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        following.base_url = base_url
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        started = _start(buyer, negotiation_id, obligation_ref, request_id="start-1")

    restarted = _runtime(
        path, contact={"contact_payload": {"telegram": "@rotated"}}, deliver=deliver
    )
    with serving(_app(restarted)) as base_url:
        # The restarted storefront listens elsewhere; the buyer's client follows
        # it and repeats the request under its identity and first origin.
        following.base_url = base_url
        retried = _start(buyer, negotiation_id, obligation_ref, request_id="start-1")
        repeated = _start(buyer, negotiation_id, obligation_ref)

    assert started.counterparty_contact == _SELLER_CONTACT
    assert retried == started
    assert repeated.counterparty_contact == _SELLER_CONTACT
    assert dispatches == [obligation_ref]


async def test_a_reveal_is_reserved_with_no_answer_recorded(tmp_path) -> None:
    """The start's, the buyer's read's and the seller's read's reservations
    re-run on an exact retry and record no answer, so the replay table holds no
    contact of either party."""
    db_path = str(tmp_path / "storefront.db")
    runtime = _runtime(db_path)
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref = await _accept_typed(base_url, option)
        buyer = _introductions(base_url)
        started = _start(buyer, negotiation_id, obligation_ref, request_id="start-1")
        read = buyer.read_introduction(obligation_ref, request_id="read-1")
        async with _seller(base_url) as seller:
            seller_read = await IntroductionSellerClient(seller).read_introduction(
                obligation_ref, request_id="seller-read-1"
            )

    assert started.counterparty_contact == read.counterparty_contact == _SELLER_CONTACT
    assert seller_read.counterparty_contact == _BUYER_CONTACT
    reservations = _reservations(db_path)
    for request_id in ("start-1", "read-1", "seller-read-1"):
        assert reservations[request_id] == ("rerun", None)
    every_row = repr(sorted(reservations.items()))
    for contact in (_BUYER_CONTACT, _SELLER_CONTACT):
        for value in contact.values():
            assert value not in every_row


async def test_the_buyers_end_redacts_for_both_parties_and_repeats_converge(
    tmp_path,
) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref, _ = await _accept_and_start(base_url, option)
        buyer = _introductions(base_url)
        ended = buyer.end_introduction(obligation_ref, negotiation_id=negotiation_id)
        with pytest.raises(IntroductionPayloadsDeleted) as buyer_read:
            buyer.read_introduction(obligation_ref)
        async with _seller(base_url) as seller_client:
            seller = IntroductionSellerClient(seller_client)
            with pytest.raises(IntroductionPayloadsDeleted) as seller_read:
                await seller.read_introduction(obligation_ref)
            again = buyer.end_introduction(obligation_ref, negotiation_id=negotiation_id)
            by_seller = await seller.end_introduction(
                obligation_ref, negotiation_id=negotiation_id
            )

    assert ended.code == INTRODUCTION_PAYLOADS_DELETED
    assert again == ended
    assert by_seller == ended
    assert buyer_read.value.payloads_deleted_at == ended.payloads_deleted_at
    assert seller_read.value.payloads_deleted_at == ended.payloads_deleted_at
    assert seller_read.value.__cause__.status_code == 410
    record = await runtime.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record.payloads_deleted_at == ended.payloads_deleted_at
    assert (record.buyer_contact, record.seller_contact) == ({}, {})


async def test_a_principal_who_is_neither_party_cannot_end_an_introduction(
    tmp_path,
) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref, _ = await _accept_and_start(base_url, option)
        with pytest.raises(StorefrontClientError) as refused:
            _introductions(base_url, OUTSIDER_SIGNER).end_introduction(
                obligation_ref, negotiation_id=negotiation_id
            )
        read = _introductions(base_url).read_introduction(obligation_ref)

    assert refused.value.status_code == 403
    assert read.counterparty_contact == _SELLER_CONTACT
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
        with pytest.raises(StorefrontClientError) as by_buyer:
            buyer.end_introduction(obligation_ref, negotiation_id=negotiation_id)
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
        revealed = _start(buyer, negotiation_id, obligation_ref)

    assert by_buyer.value.status_code == 409
    assert by_buyer.value.body["detail"]["code"] == INTRODUCTION_NOT_REVEALED
    assert by_seller.value.status_code == 409
    assert INTRODUCTION_NOT_REVEALED in str(by_seller.value)
    assert revealed.counterparty_contact == _SELLER_CONTACT
