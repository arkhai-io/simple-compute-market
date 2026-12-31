"""Exact retries of the API-credit storefront's routes, through the canonical client.

A recorded route's exact retry is answered with its recorded outcome and never
dispatched again; a re-run route's runs again, and each re-run mutation is
proven by the double-dispatch harness: the request, a later write to the same
resource, then the request's exact retry, which changes nothing and answers as
the route answers now. Settlement runs through the payment-settlement harness's
real routes and SQLite persistence; publishing and closing through the composed
application and its lifespan; the time-set through the composed application
under injected time.

The seller's close is recorded: its proof runs under injected time that moves
between the calls, with registries enabled behind a double supplied through the
composition seams, and covers the answers its failures leave recorded.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, closing, contextmanager

import httpx
import injected_time
import pytest
from core_storefront.sqlite_client import ListingWriteNotCommitted
from injected_time import InjectedTime
from market_authenticated_requests.core import ROUTE_FAILURE_DETAIL
from market_identity import ExactRetry, TrustedIdentitySet
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch, sqlite_snapshot
from storefront_client import StorefrontClient, StorefrontClientError

import apicredits_storefront.container as container
import apicredits_storefront.server as server
from apicredits_storefront.admission import ROUTES
from apicredits_storefront.listing_publication import ApiCreditListingClient
from apicredits_storefront.utils import config as storefront_config
from apicredits_storefront.utils.migrations import migrate_storefront_database
from tests.integration.test_alkahest_release_conditions import (
    ADMIN_SIGNER,
    SELLER_SIGNER,
    _app,
    _deployed_chain,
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

#: Reserved names that resolve nowhere: the registries are the test's double.
_A = "https://registry-a.invalid"
_B = "https://registry-b.invalid"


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
    except StorefrontClientError as exc:
        return exc.status_code


@asynccontextmanager
async def _composed(*, source=None, seams=None):
    """The composed storefront, started, and its seller and administrator clients."""
    if source is not None:
        injected_time.install(source)
    migrate_storefront_database(storefront_config.settings.get("db_path"))
    app = _app(seams)
    transport = httpx.ASGITransport(app=app)
    publishers = TrustedIdentitySet(identities=(SELLER_SIGNER.identity,))
    with _replaced(settlement=_settlement()):
        async with app.router.lifespan_context(app):
            # Reach the chain once, so a listing may advertise Alkahest.
            await container.resolved_alkahest_chain_probe.step()
            async with StorefrontClient(
                "http://seller", signer=SELLER_SIGNER, caller_role="seller",
                expected_publishers=publishers, transport=transport,
            ) as seller, StorefrontClient(
                "http://seller", signer=ADMIN_SIGNER, caller_role="admin",
                expected_publishers=publishers, transport=transport,
            ) as admin:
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
        listings = ApiCreditListingClient(seller)
        first = await listings.publish_from_quota(_supplied_escrows(), request_id="publish-1")
        retried = await listings.publish_from_quota(_supplied_escrows(), request_id="publish-1")
        page = await listings.list_listings()

    assert retried == first
    assert [listing.listing_id for listing in page.listings] == [first.listing_id]


# -- the settlement answer carrying the buyer's API key ------------------------


async def test_a_settle_answer_carrying_credentials_is_retried_from_the_settlement(harness):
    """Its acknowledgement lost, the settle's exact retry re-runs and answers the
    credentials from the settlement; the replay store keeps no body of it."""
    h = await harness()
    h.serve()
    first = await h.buyer.settle_agreement(NEGOTIATION, request_id="settle-1")
    retried = await h.buyer.settle_agreement(NEGOTIATION, request_id="settle-1")

    assert first.status == "ready" and first.extra["tenant_credentials"]
    assert retried == first
    assert h.issuer.issued == [NEGOTIATION]
    rows = [row for row in _replay_rows(h.db.db_path) if row[0] == "settle-1"]
    assert rows == [("settle-1", "rerun", None, None)]


# -- double dispatch -----------------------------------------------------------


def _settle_case(h) -> DoubleDispatchCase:
    settle = lambda: h.buyer.settle_agreement(NEGOTIATION, request_id="settle-1")  # noqa: E731
    return DoubleDispatchCase(
        operation="settle_escrow",
        request=settle,
        later_write=lambda: h.seller.refund_settlement(NEGOTIATION),
        exact_retry=settle,
        current_answer=lambda: h.buyer.settle_agreement(NEGOTIATION),
    )


def _refund_case(h) -> DoubleDispatchCase:
    refund = lambda: h.seller.refund_settlement(NEGOTIATION, request_id="refund-1")  # noqa: E731
    return DoubleDispatchCase(
        operation="refund_settlement",
        request=refund,
        later_write=lambda: h.buyer.settle_agreement(NEGOTIATION),
        exact_retry=refund,
        current_answer=lambda: h.seller.refund_settlement(NEGOTIATION),
    )


def _time_case(admin) -> DoubleDispatchCase:
    first = lambda: _status(lambda: admin.set_time(T + 900, request_id="time-1"))  # noqa: E731
    return DoubleDispatchCase(
        operation="admin_time",
        request=first,
        later_write=lambda: admin.set_time(T + 1800),
        exact_retry=first,
        current_answer=lambda: _status(lambda: admin.set_time(T + 900)),
    )


@pytest.mark.parametrize("case", [_settle_case, _refund_case], ids=["settle_escrow", "refund_settlement"])
async def test_a_settlement_routes_exact_retry_after_a_later_write_changes_nothing(harness, case):
    h = await harness()
    h.serve()
    await run_double_dispatch(case(h), snapshot=_snapshot(h.db.db_path))


async def test_a_time_set_retried_after_a_later_set_changes_nothing(storefront, installed_source):
    async with _composed(source=InjectedTime(start=T)) as (_seller, admin):
        await run_double_dispatch(
            _time_case(admin), snapshot=_snapshot(storefront_config.settings.get("db_path"))
        )
        assert (await admin.get_system_status()).time == {"source": "injected", "now": T + 1800}


def test_every_rerun_mutation_has_a_double_dispatch_case():
    cases = [
        _settle_case(None), _refund_case(None), _time_case(None),
    ]
    rerun_mutations = {
        operation
        for operation, declaration in ROUTES.items()
        if declaration.exact_retry is ExactRetry.RERUN and operation not in _NOT_MUTATIONS
    }
    assert_complete(rerun_mutations, cases)


# -- the seller's close --------------------------------------------------------


class _Registries:
    """The configured registries' client. A URL in ``down`` fails whatever it is
    sent, and ``calls`` records each send to each registry."""

    urls = (_A, _B)

    def __init__(self) -> None:
        self.down: set[str] = set()
        self.calls: list[tuple[str, str]] = []

    async def __aenter__(self) -> "_Registries":
        return self

    async def __aexit__(self, *_exc) -> bool:
        return False

    def _results(self, operation: str, payloads) -> list[dict]:
        results = []
        for url in payloads:
            self.calls.append((operation, url))
            taken = url not in self.down
            results.append(
                {
                    "registry_url": url,
                    "success": taken,
                    "response": {"ok": True} if taken else None,
                    "error": None if taken else "unreachable",
                }
            )
        return results

    async def publish_listing_per_registry(self, *, payloads):
        return self._results("publish", payloads)

    async def update_listing_per_registry(self, *, listing_id, payloads):
        (status,) = {request.to_dict()["status"] for request in payloads.values()}
        return self._results(status, payloads)


@contextmanager
def _registries_enabled():
    """Publication to two pinned registries. Startup builds its own client of
    them and, with registry dispute authorities unused, reads neither."""
    with _replaced(
        enable_registry_discovery=True,
        use_registry_dispute_authorities=False,
        registry={
            "urls": [_A, _B],
            "authorities": {
                url: {
                    "authority": "registry",
                    "identities": [ADMIN_SIGNER.identity.model_dump(mode="json")],
                }
                for url in (_A, _B)
            },
            "discovery_timeout": 1.0,
            "auth": {},
        },
    ):
        yield


def _seams(registries: _Registries, **supplied) -> server.ApiCreditCompositionSeams:
    return server.ApiCreditCompositionSeams(
        alkahest_json_rpc=_deployed_chain,
        registry_client_factory=lambda: registries,
        **supplied,
    )


def _db() -> str:
    return storefront_config.settings.get("db_path")


def _execute(sql: str, *args: object) -> list[tuple]:
    with closing(sqlite3.connect(_db())) as conn:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
    return rows


async def _refusal(call: Callable[[], Awaitable[object]]) -> StorefrontClientError:
    with pytest.raises(StorefrontClientError) as refused:
        await call()
    return refused.value


@pytest.mark.parametrize(
    ("later", "down", "answered", "repaired"),
    [
        ("pause_listing", set(), "closed", []),
        ("pause_listing", {_B}, "closed", [_B]),
        ("pause_listing", {_A, _B}, "error", [_A, _B]),
        # A resume republishes the closed listing, so no registry's record
        # still says it took the close.
        ("resume_listing", set(), "closed", [_A, _B]),
        ("resume_listing", {_B}, "closed", [_A, _B]),
        ("resume_listing", {_A, _B}, "error", [_A, _B]),
    ],
)
async def test_a_close_retried_after_a_later_write_is_answered_recorded(
    storefront, installed_source, later, down, answered, repaired
):
    source = InjectedTime(start=T)
    registries = _Registries()
    with _registries_enabled():
        async with _composed(source=source, seams=_seams(registries)) as (seller, admin):
            created = await ApiCreditListingClient(seller).publish_from_quota(_supplied_escrows())
            close = lambda: seller.close_listing(created.listing_id, request_id="close-1")  # noqa: E731
            registries.down = down
            first = await close()
            source.set(T + 60)
            await getattr(admin, later)(created.listing_id)
            source.set(T + 120)
            state = _snapshot(_db())()
            calls = list(registries.calls)

            retried = await close()

            assert retried == first
            assert _snapshot(_db())() == state
            assert registries.calls == calls

            registries.down = set()
            again = await seller.close_listing(created.listing_id, request_id="close-2")

    assert (first.status, again.status) == (answered, "closed")
    assert registries.calls[len(calls):] == [("closed", url) for url in repaired]


async def test_a_close_admitted_as_rerun_is_never_dispatched_again(storefront, installed_source):
    """The replay row is rewritten to what a re-run route leaves behind an
    attempt that recorded nothing."""
    source = InjectedTime(start=T)
    registries = _Registries()
    with _registries_enabled():
        async with _composed(source=source, seams=_seams(registries)) as (seller, _admin):
            created = await ApiCreditListingClient(seller).publish_from_quota(_supplied_escrows())
            close = lambda: seller.close_listing(created.listing_id, request_id="close-1")  # noqa: E731
            registries.down = {_B}
            await close()
            _execute(
                "UPDATE authenticated_request_replay SET resolution = 'rerun', "
                "outcome_status = NULL, outcome_headers = NULL, outcome_body = NULL, "
                "lease_until = ?, lease_owner = 'rerun-attempt', expires_at = ? "
                "WHERE request_id = 'close-1'",
                T + 30,
                T + 600,
            )
            state = _snapshot(_db())()
            calls = list(registries.calls)
            registries.down = set()

            held = await _refusal(close)
            source.set(T + 60)
            ended = [await _refusal(close), await _refusal(close)]

    assert held.code == "request_in_progress"
    assert [refused.code for refused in ended] == ["exact_retry_outcome_unknown"] * 2
    assert _snapshot(_db())() == state
    assert registries.calls == calls


async def test_a_close_whose_response_was_not_recorded_is_outcome_unknown(
    storefront, installed_source
):
    source = InjectedTime(start=T)
    registries = _Registries()
    with _registries_enabled():
        async with _composed(source=source, seams=_seams(registries)) as (seller, _admin):
            created = await ApiCreditListingClient(seller).publish_from_quota(_supplied_escrows())
            close = lambda: seller.close_listing(created.listing_id, request_id="close-1")  # noqa: E731
            _execute(
                "CREATE TRIGGER refuse_outcome BEFORE UPDATE OF outcome_status "
                "ON authenticated_request_replay "
                "BEGIN SELECT RAISE(ABORT, 'outcome refused'); END"
            )
            first = await close()
            source.set(T + 60)
            state = _snapshot(_db())()
            calls = list(registries.calls)

            refused = await _refusal(close)

    assert first.status == "closed"
    assert refused.code == "exact_retry_outcome_unknown"
    assert _snapshot(_db())() == state
    assert registries.calls == calls


def _incomplete(refused: StorefrontClientError) -> bool:
    return (
        refused.status_code == 503
        and refused.body["detail"]["error"] == "listing_close_incomplete"
        and "new request ID" in refused.body["detail"]["hint"]
    )


async def test_a_close_that_cannot_read_its_binding_answers_incomplete(storefront):
    registries = _Registries()
    with _registries_enabled():
        async with _composed(seams=_seams(registries)) as (seller, _admin):
            created = await ApiCreditListingClient(seller).publish_from_quota(_supplied_escrows())
            close = lambda: seller.close_listing(created.listing_id, request_id="close-1")  # noqa: E731
            _execute("ALTER TABLE storefront_listing_bindings RENAME TO moved_bindings")
            calls = list(registries.calls)

            first = await _refusal(close)
            retried = await _refusal(close)

    assert _incomplete(first)
    assert (retried.status_code, retried.body) == (first.status_code, first.body)
    assert registries.calls == calls
    assert _execute(
        "SELECT status FROM listings WHERE listing_id = ?", created.listing_id
    ) == [("open",)]


async def test_a_close_whose_registry_client_cannot_open_is_answered_recorded(storefront):
    """The publication lifecycle handles the failure after the local close, so
    the route raises nothing and the answer carries none of the error."""
    registries = _Registries()
    detail = "synthetic registry client failure"
    opened: list[None] = []
    failing = False

    def factory() -> _Registries:
        opened.append(None)
        if failing:
            raise RuntimeError(detail)
        return registries

    seams = server.ApiCreditCompositionSeams(
        alkahest_json_rpc=_deployed_chain, registry_client_factory=factory
    )
    with _registries_enabled():
        async with _composed(seams=seams) as (seller, _admin):
            created = await ApiCreditListingClient(seller).publish_from_quota(_supplied_escrows())
            close = lambda: seller.close_listing(created.listing_id, request_id="close-1")  # noqa: E731
            failing = True
            before = len(opened)

            first = await close()
            after_first = len(opened)
            retried = await close()

    assert first.status == "error"
    assert retried == first
    assert detail not in repr(first)
    assert after_first == before + 1
    assert len(opened) == after_first
    ((_, _, status, body),) = [row for row in _replay_rows(_db()) if row[0] == "close-1"]
    assert status == 200 and detail not in str(body)
    assert _execute(
        "SELECT status FROM listings WHERE listing_id = ?", created.listing_id
    ) == [("closed",)]


@pytest.mark.parametrize(
    ("error", "status", "body"),
    [
        (ListingWriteNotCommitted("database is locked"), 503, None),
        (sqlite3.OperationalError("disk I/O error"), 500, {"detail": ROUTE_FAILURE_DETAIL}),
        (RuntimeError("unexpected"), 500, {"detail": ROUTE_FAILURE_DETAIL}),
        (ValueError("refused listing"), 400, {"detail": "refused listing"}),
    ],
    ids=["not-committed", "commit-failure", "other-error", "refusal"],
)
async def test_a_failed_close_is_answered_and_its_retry_replays_it(storefront, error, status, body):
    closes: list[dict] = []

    async def failing_close(parameters):
        closes.append(parameters)
        raise error

    async with _composed(seams=_seams(_Registries(), listing_close=failing_close)) as (seller, _admin):
        close = lambda: seller.close_listing("listing-1", request_id="close-1")  # noqa: E731
        first = await _refusal(close)
        retried = await _refusal(close)

    assert first.status_code == status
    # A verified signature is what gives a refusal its body.
    if body is None:
        assert _incomplete(first)
    else:
        assert first.body == body
    assert (retried.status_code, retried.body) == (first.status_code, first.body)
    assert closes == [{"listing_id": "listing-1"}]
