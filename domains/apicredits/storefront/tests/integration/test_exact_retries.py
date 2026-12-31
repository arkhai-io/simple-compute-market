"""Exact retries of the API-credit storefront's routes, through its client.

A recorded route's exact retry is answered with its recorded outcome and never
dispatched again; a re-run route's runs again, and each re-run mutation is
proven by the double-dispatch harness: the request, a later write to the same
resource, then the request's exact retry, which changes nothing and answers as
the route answers now. Settlement runs through the payment-settlement harness's
real routes and SQLite persistence; publishing through the composed application
and its lifespan; closing and the time-set through it under injected time.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, closing

import injected_time
import pytest
from apicredits_storefront_client import RefusalError, request_identity
from injected_time import InjectedTime
from market_identity import ExactRetry
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch, sqlite_snapshot

import apicredits_storefront.container as container
from apicredits_storefront.routes import SPECIFICATION
from apicredits_storefront.utils import config as storefront_config
from apicredits_storefront.utils.migrations import migrate_storefront_database
from tests.admission import client_of, served
from tests.integration.test_alkahest_release_conditions import (
    ADMIN_SIGNER,
    SELLER_SIGNER,
    _app,
    _replaced,
    _settlement,
    _supplied_escrows,
    storefront,  # noqa: F401 - a fixture this module's tests take
)
from tests.integration.test_payment_settlement import NEGOTIATION, harness  # noqa: F401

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


def _snapshot(path: str) -> Callable[[], object]:
    def read() -> object:
        with closing(sqlite3.connect(path)) as conn:
            return sqlite_snapshot(conn, exclude=_NOT_DOMAIN_STATE)

    return read


def _replay_rows(path: str) -> list[tuple]:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(
            "SELECT request_id, resolution, outcome_status, outcome_body FROM authenticated_request_replay"
        ).fetchall()


async def _status(call: Callable[[], Awaitable[object]]) -> object:
    """A call's answer, or the status code of the signed refusal it raised."""
    try:
        return await call()
    except RefusalError as exc:
        return exc.status


def _repeating(request_id: str) -> dict[str, dict[str, str]]:
    """The keyword arguments of a call that is one request, sent once or again."""
    return {"_headers": request_identity(request_id=request_id, origin=injected_time.now())}


@asynccontextmanager
async def _composed(*, source=None):
    """The composed storefront, started, and its seller and administrator clients."""
    if source is not None:
        injected_time.install(source)
    migrate_storefront_database(storefront_config.settings.get("db_path"))
    app = _app()
    transport = served(app)
    publisher = SELLER_SIGNER.identity
    with _replaced(settlement=_settlement()):
        async with app.router.lifespan_context(app):
            # Reach the chain once, so a listing may advertise Alkahest.
            await container.resolved_alkahest_chain_probe.step()
            async with (
                client_of(app, SELLER_SIGNER, "seller", publisher=publisher, transport=transport) as seller,
                client_of(app, ADMIN_SIGNER, "admin", publisher=publisher, transport=transport) as admin,
            ):
                yield seller, admin


@pytest.fixture
def installed_source():
    """Restore the process's source after a test installs one."""
    before = injected_time.installed()
    yield
    injected_time.install(before)


# -- recorded routes -----------------------------------------------------------


async def test_a_publish_from_quota_retry_is_answered_recorded_and_publishes_once(storefront):
    async with _composed() as (seller, _admin):
        once = _repeating("publish-1")
        first = await seller.publish_from_quota(_supplied_escrows(), **once)
        retried = await seller.publish_from_quota(_supplied_escrows(), **once)
        page = await seller.list_listings()

    assert retried == first
    assert [listing.listing_id for listing in page.listings] == [first.listing_id]


# -- the settlement answer carrying the buyer's API key ------------------------


async def test_a_settle_answer_carrying_credentials_is_retried_from_the_settlement(harness):
    """Its acknowledgement lost, the settle's exact retry re-runs and answers the
    credentials from the settlement; the replay store keeps no body of it."""
    h = await harness()
    h.serve()
    once = _repeating("settle-1")
    first = await h.buyer.settle_agreement(NEGOTIATION, **once)
    retried = await h.buyer.settle_agreement(NEGOTIATION, **once)

    assert first.status == "ready" and first.tenant_credentials
    assert retried == first
    assert h.issuer.issued == [NEGOTIATION]
    rows = [row for row in _replay_rows(h.db.db_path) if row[0] == "settle-1"]
    assert rows == [("settle-1", "rerun", None, None)]


# -- double dispatch -----------------------------------------------------------


def _settle_case(h) -> DoubleDispatchCase:
    once = _repeating("settle-1")
    settle = lambda: h.buyer.settle_agreement(NEGOTIATION, **once)  # noqa: E731
    return DoubleDispatchCase(
        operation="settle_escrow",
        request=settle,
        later_write=lambda: h.seller.refund_settlement(NEGOTIATION),
        exact_retry=settle,
        current_answer=lambda: h.buyer.settle_agreement(NEGOTIATION),
    )


def _refund_case(h) -> DoubleDispatchCase:
    once = _repeating("refund-1")
    refund = lambda: h.seller.refund_settlement(NEGOTIATION, **once)  # noqa: E731
    return DoubleDispatchCase(
        operation="refund_settlement",
        request=refund,
        later_write=lambda: h.buyer.settle_agreement(NEGOTIATION),
        exact_retry=refund,
        current_answer=lambda: h.seller.refund_settlement(NEGOTIATION),
    )


def _close_case(seller, listing_id: str, admin, source) -> DoubleDispatchCase:
    once = _repeating("close-1")
    close = lambda: seller.close_listing(listing_id, **once)  # noqa: E731

    async def pause_and_let_a_second_pass() -> None:
        # The store's times are whole seconds: a retry in the pause's own second
        # would hide a close that stamps the row again.
        await admin.pause_listing(listing_id)
        source.set(T + 1)

    return DoubleDispatchCase(
        operation="close_listing",
        request=close,
        later_write=pause_and_let_a_second_pass,
        exact_retry=close,
        current_answer=lambda: seller.close_listing(listing_id),
    )


def _time_case(admin) -> DoubleDispatchCase:
    once = _repeating("time-1")
    first = lambda: _status(lambda: admin.set_time({"now": T + 900}, **once))  # noqa: E731
    return DoubleDispatchCase(
        operation="admin_time",
        request=first,
        later_write=lambda: admin.set_time({"now": T + 1800}),
        exact_retry=first,
        current_answer=lambda: _status(lambda: admin.set_time({"now": T + 900})),
    )


@pytest.mark.parametrize("case", [_settle_case, _refund_case], ids=["settle_escrow", "refund_settlement"])
async def test_a_settlement_routes_exact_retry_after_a_later_write_changes_nothing(harness, case):
    h = await harness()
    h.serve()
    await run_double_dispatch(case(h), snapshot=_snapshot(h.db.db_path))


async def test_a_close_retried_after_a_later_write_changes_nothing(storefront, installed_source):
    source = InjectedTime(start=T)
    async with _composed(source=source) as (seller, admin):
        created = await seller.publish_from_quota(_supplied_escrows())
        await run_double_dispatch(
            _close_case(seller, created.listing_id, admin, source),
            snapshot=_snapshot(storefront_config.settings.get("db_path")),
        )


async def test_a_time_set_retried_after_a_later_set_changes_nothing(storefront, installed_source):
    async with _composed(source=InjectedTime(start=T)) as (_seller, admin):
        await run_double_dispatch(
            _time_case(admin), snapshot=_snapshot(storefront_config.settings.get("db_path"))
        )
        assert (await admin.get_system_status()).time.to_dict() == {"source": "injected", "now": T + 1800}


def test_every_rerun_mutation_has_a_double_dispatch_case():
    cases = [
        _settle_case(None), _refund_case(None), _close_case(None, "listing", None, None), _time_case(None),
    ]
    rerun_mutations = {
        operation.signed_operation
        for operation in SPECIFICATION.operations
        if operation.exact_retry is ExactRetry.RERUN and operation.signed_operation not in _NOT_MUTATIONS
    }
    assert_complete(rerun_mutations, cases)
