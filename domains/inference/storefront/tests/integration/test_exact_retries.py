"""Exact retries of the inference storefront's routes, through the canonical client.

A recorded route's exact retry is answered with its recorded outcome and never
dispatched again; a re-run route's runs again, and each re-run mutation is
proven by the double-dispatch harness: the request, a later write to the same
resource, then the request's exact retry, which changes nothing and answers as
the route answers now. Every route runs through the composed application and
its lifespan, over the deal parties' scripted chain and authority; the
time-set under injected time.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from typing import Any

import injected_time
import pytest
from arkhai_api_selling.admission import ROUTES
from injected_time import InjectedTime
from market_identity import ExactRetry
from request_replay.harness import (
    DoubleDispatchCase,
    assert_complete,
    run_double_dispatch,
    sqlite_snapshot,
)
from storefront_client import StorefrontClient, StorefrontClientError
from storefront_client.settlement_routes import SETTLE

from inference_storefront.utils import config as storefront_config
from tests.integration.deal_parties import (
    BUYER_SIGNER,
    BUYER_WALLET,
    Parties,
    ScriptedChain,
    open_negotiation,
    publish_request,
    running,
)
from tests.integration.issuance_authority import ESCROW_UID, ScriptedAuthority

#: The replay table, which a retry legitimately touches, and the stage-event
#: log, which records each run of a route and is no domain state.
_NOT_DOMAIN_STATE = {"authenticated_request_replay", "stage_events"}

#: The re-run operations that are reads or a preview, which owe no case.
_NOT_MUTATIONS = {
    "admin_system_status", "admin_system_events", "admin_list_negotiations",
    "admin_get_negotiation", "settle_status", "admin_settle_wait",
    "admin_dry_run_lifecycle_cycle",
}

T = 1794822300


def _db_path() -> str:
    return str(storefront_config.settings.get("db_path"))


def _snapshot() -> Callable[[], object]:
    path = _db_path()

    def read() -> object:
        with closing(sqlite3.connect(path)) as conn:
            return sqlite_snapshot(conn, exclude=_NOT_DOMAIN_STATE)

    return read


def _replay_rows() -> list[tuple]:
    with closing(sqlite3.connect(_db_path())) as conn:
        return conn.execute(
            "SELECT request_id, resolution, outcome_status, outcome_body FROM authenticated_request_replay"
        ).fetchall()


async def _status(call: Callable[[], Awaitable[object]]) -> object:
    """A call's answer, or the status code of the signed refusal it raised."""
    try:
        return await call()
    except StorefrontClientError as exc:
        return exc.status_code


async def _accepted(parties: Parties) -> str:
    """Publish the quota, open a negotiation the storefront accepts, and answer its ID."""
    listing = await parties.public.get_listing(
        (await parties.listings.publish_from_quota(publish_request(3))).listing_id
    )
    opened = await open_negotiation(parties, listing)
    assert opened["action"] == "accept"
    return opened["negotiation_id"]


def _settle(buyer: StorefrontClient, negotiation_id: str, request_id: str | None = None):
    return buyer.authenticated_request(
        "POST",
        SETTLE.path(ESCROW_UID),
        role=SETTLE.role,
        operation=SETTLE.operation,
        resource=ESCROW_UID,
        body={
            "negotiation_id": negotiation_id,
            "buyer_principal": BUYER_SIGNER.identity.model_dump(mode="json"),
            "buyer_evm_address": BUYER_WALLET,
            "chain_name": "anvil",
        },
        request_id=request_id,
    )


async def _settled(parties: Parties) -> None:
    waited = await parties.admin.wait_for_settlement(ESCROW_UID, timeout=10)
    assert (waited.ready, waited.status) == (True, "ready")


@pytest.fixture
def installed_source():
    """Restore the process's source after a test installs one."""
    before = injected_time.installed()
    yield
    injected_time.install(before)


@pytest.fixture
def deal(storefront, registries, monkeypatch):
    """Start the storefront over a scripted chain and authority."""
    chain = ScriptedChain()
    authority = ScriptedAuthority()
    return chain, authority, lambda: running(monkeypatch, chain, authority)


# -- recorded routes -----------------------------------------------------------


async def test_a_publish_from_quota_retry_is_answered_recorded_and_publishes_once(deal):
    _chain, _authority, started = deal
    async with started() as parties:
        first = await parties.listings.publish_from_quota(publish_request(3), request_id="publish-1")
        retried = await parties.listings.publish_from_quota(publish_request(3), request_id="publish-1")
        page = await parties.listings.list_listings()

    assert retried == first
    assert [listing.listing_id for listing in page.listings] == [first.listing_id]


# -- the settlement answer carrying the buyer's API key ------------------------


async def test_a_settle_answer_carrying_credentials_is_retried_from_the_settlement(deal):
    """The settle's exact retry re-runs and answers the credentials from the
    settlement; the replay store keeps no body of it."""
    chain, authority, started = deal
    async with started() as parties:
        negotiation_id = await _accepted(parties)
        await _settle(parties.buyer, negotiation_id, "settle-1")
        await _settled(parties)
        retried = await _settle(parties.buyer, negotiation_id, "settle-1")
        current = await _settle(parties.buyer, negotiation_id)

    assert retried["status"] == "ready" and retried["tenant_credentials"]
    assert retried == current
    assert len(authority.requests) == 1
    assert chain.attestations == [ESCROW_UID]
    rows = [row for row in _replay_rows() if row[0] == "settle-1"]
    assert rows == [("settle-1", "rerun", None, None)]


# -- double dispatch -----------------------------------------------------------


def _settle_case(parties: Any, negotiation_id: str) -> DoubleDispatchCase:
    settle = lambda: _settle(parties.buyer, negotiation_id, "settle-1")  # noqa: E731

    async def settlement_completes() -> None:
        # The later write is the settlement's own, its issuance and
        # attestation; the clock then moves on, so a restamped row shows.
        await _settled(parties)
        source = injected_time.installed()
        source.set(source.now() + 60)

    return DoubleDispatchCase(
        operation="settle_escrow",
        request=settle,
        later_write=settlement_completes,
        exact_retry=settle,
        current_answer=lambda: _settle(parties.buyer, negotiation_id),
    )


def _refund_case(parties: Any, negotiation_id: str) -> DoubleDispatchCase:
    # Alkahest refunds through its own path, so the route refuses each run.
    refund = lambda: _status(  # noqa: E731
        lambda: parties.seller.refund_settlement(negotiation_id, request_id="refund-1")
    )

    async def settle_to_completion() -> None:
        await _settle(parties.buyer, negotiation_id)
        await _settled(parties)

    return DoubleDispatchCase(
        operation="refund_settlement",
        request=refund,
        later_write=settle_to_completion,
        exact_retry=refund,
        current_answer=lambda: _status(lambda: parties.seller.refund_settlement(negotiation_id)),
    )


def _close_case(seller: Any, listing_id: str, admin: Any) -> DoubleDispatchCase:
    close = lambda: seller.close_listing(listing_id, request_id="close-1")  # noqa: E731
    return DoubleDispatchCase(
        operation="close_listing",
        request=close,
        later_write=lambda: admin.pause_listing(listing_id),
        exact_retry=close,
        current_answer=lambda: seller.close_listing(listing_id),
    )


def _time_case(admin: Any) -> DoubleDispatchCase:
    first = lambda: _status(lambda: admin.set_time(T + 900, request_id="time-1"))  # noqa: E731
    return DoubleDispatchCase(
        operation="admin_time",
        request=first,
        later_write=lambda: admin.set_time(T + 1800),
        exact_retry=first,
        current_answer=lambda: _status(lambda: admin.set_time(T + 900)),
    )


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(_settle_case, id="settle_escrow"),
        pytest.param(_refund_case, id="refund_settlement"),
    ],
)
async def test_a_settlement_routes_exact_retry_after_a_later_write_changes_nothing(
    deal, installed_source, case
):
    chain, authority, started = deal
    injected_time.install(InjectedTime(start=T))
    async with started() as parties:
        negotiation_id = await _accepted(parties)
        await run_double_dispatch(case(parties, negotiation_id), snapshot=_snapshot())

    assert len(authority.requests) == 1
    assert chain.attestations == [ESCROW_UID]


async def test_a_close_retried_after_a_later_write_changes_nothing(deal):
    _chain, _authority, started = deal
    async with started() as parties:
        created = await parties.listings.publish_from_quota(publish_request(3))
        await run_double_dispatch(
            _close_case(parties.seller, created.listing_id, parties.admin), snapshot=_snapshot()
        )


async def test_a_time_set_retried_after_a_later_set_changes_nothing(deal, installed_source):
    _chain, _authority, started = deal
    injected_time.install(InjectedTime(start=T))
    async with started() as parties:
        await run_double_dispatch(_time_case(parties.admin), snapshot=_snapshot())
        assert (await parties.admin.get_system_status()).time == {"source": "injected", "now": T + 1800}


def test_every_rerun_mutation_has_a_double_dispatch_case():
    cases = [
        _settle_case(None, "negotiation"), _refund_case(None, "negotiation"),
        _close_case(None, "listing", None), _time_case(None),
    ]
    rerun_mutations = {
        operation
        for operation, declaration in ROUTES.items()
        if declaration.exact_retry is ExactRetry.RERUN and operation not in _NOT_MUTATIONS
    }
    assert_complete(rerun_mutations, cases)
