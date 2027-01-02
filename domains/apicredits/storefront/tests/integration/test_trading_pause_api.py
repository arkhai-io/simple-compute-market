"""The API-credit trading pause, the event read and the skewed time-set, over HTTP.

These tests sign with the storefront's client and verify the storefront's signed
answers. While paused, the negotiation runtime refuses
a new negotiation. The negotiation runs through the real API-credit runtime over
a temporary SQLite database, with the capacity snapshot and key lookups faked as
in the other integration tests.
"""

from __future__ import annotations

import asyncio

import httpx
import injected_time
import pytest
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.negotiation_runtime import (
    build_api_credit_negotiation_runtime,
)
from apicredits_storefront_client import CreditsStorefrontClient, RefusalError
from core_storefront import stage_log
from core_storefront.stage_log import set_stage_event_db_path, stage_event
from market_identity import Ed25519Signer, MarketRequest, TrustedIdentitySet, sign_market_request
from market_negotiation_runtime import StorefrontPausedError
from market_signed_http.fixtures.answer_check import rejection_test

import apicredits_storefront.container as container
from tests.admission import BASE_URL, application, client_of, served, trust_administrators, verify_answer
from tests._settings_overrides import settings_overrides
from tests.integration.credit_negotiation import (
    BUYER_PRINCIPAL,
    LISTING_ID,
    SELLER_PRINCIPAL,
    SELLER_SIGNER,
    proposal,
    terms,
)

# A deterministic development key for this test only; never used on any network.
ADMIN_SIGNER = Ed25519Signer(bytes.fromhex("44" * 32))
PUBLISHERS = TrustedIdentitySet(identities=(SELLER_PRINCIPAL,))


class CountingLog:
    """The storefront's database, counting the stage-event pages read from it."""

    def __init__(self, db) -> None:
        self._db = db
        self.pages = 0

    def __getattr__(self, name):
        return getattr(self._db, name)

    async def list_stage_events_page(self, **kwargs):
        self.pages += 1
        return await self._db.list_stage_events_page(**kwargs)


@pytest.fixture
async def storefront(db, fake_capacity, key_records, monkeypatch):
    runtime = build_api_credit_negotiation_runtime(get_market_domain_contract())
    monkeypatch.setattr(container, "resolved_sqlite_client", CountingLog(db))
    monkeypatch.setattr(container, "resolved_negotiation_runtime", runtime)
    monkeypatch.setattr(container, "resolved_marketplace_signer", SELLER_SIGNER)
    trust_administrators(monkeypatch, ADMIN_SIGNER.identity)
    container.trading_pause.resume()
    try:
        yield application(injected_time=True), db, runtime
    finally:
        container.trading_pause.resume()


def _admin(app) -> CreditsStorefrontClient:
    return client_of(app, ADMIN_SIGNER, "admin", publisher=SELLER_PRINCIPAL)


async def _open(runtime, db) -> dict:
    return await runtime.start(
        repository=db,
        listing_id=LISTING_ID,
        buyer_principal=BUYER_PRINCIPAL,
        seller_principal=SELLER_PRINCIPAL,
        proposal=proposal(250),
        terms=terms(3),
        seller_agent_url="http://seller:8002",
        buyer_agent_url="http://buyer:9000",
        actor_principal=BUYER_PRINCIPAL,
    )


async def test_a_paused_storefront_refuses_openings_until_resumed(storefront):
    app, db, runtime = storefront
    with settings_overrides(**{"negotiation.policies": ["bisection"]}):
        async with _admin(app) as admin:
            paused = await admin.admin_pause()
            assert paused.paused is True
            with pytest.raises(StorefrontPausedError):
                await _open(runtime, db)

            resumed = await admin.admin_resume()
            assert resumed.paused is False
            opened = await _open(runtime, db)

    assert opened["action"] == "counter"


async def test_a_signed_stream_request_is_refused_signed_before_the_log_is_read(storefront):
    app, _db, _runtime = storefront
    async with _admin(app) as admin:
        with pytest.raises(RefusalError) as refused:
            await admin.get_events(since_id=0, stream="true")

    assert (refused.value.status, refused.value.unverified) == (400, None)
    assert container.resolved_sqlite_client.pages == 0


async def test_a_held_read_is_answered_by_the_event_it_waits_for(storefront, monkeypatch):
    app, db, _runtime = storefront
    monkeypatch.setattr(stage_log, "_db_path", db.db_path)
    log = container.resolved_sqlite_client
    page = log.list_stage_events_page

    async def written_after_the_first_read(**kwargs):
        monkeypatch.setattr(log, "list_stage_events_page", page)
        found = await page(**kwargs)
        stage_log.stage_event("provision", "job_submitted")
        return found

    monkeypatch.setattr(log, "list_stage_events_page", written_after_the_first_read)

    async with _admin(app) as admin, asyncio.timeout(10):
        read = await admin.get_events(stage="provision", wait_seconds=30)

    assert [event.event for event in read.events] == ["job_submitted"]


class _Rewriting(httpx.AsyncBaseTransport):
    """The in-process transport, applying ``rewrite`` to each request as sent, as
    an intermediary between the administrator and the storefront would."""

    def __init__(self, app, rewrite) -> None:
        self._inner = served(app)
        self._rewrite = rewrite

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._inner.handle_async_request(self._rewrite(request))


def _rewriting_admin(app, rewrite) -> CreditsStorefrontClient:
    return client_of(app, ADMIN_SIGNER, "admin", publisher=SELLER_PRINCIPAL, transport=_Rewriting(app, rewrite))


def _with_header(name: str, value: str):
    def rewrite(request: httpx.Request) -> httpx.Request:
        request.headers[name] = value
        return request

    return rewrite


def _altering_query(old: bytes, new: bytes):
    def rewrite(request: httpx.Request) -> httpx.Request:
        return httpx.Request(
            request.method,
            request.url.copy_with(query=request.url.query.replace(old, new)),
            headers=request.headers,
            content=request.content,
        )

    return rewrite


async def test_an_event_read_ignores_last_event_id_and_pages_from_its_signed_query(storefront):
    app, db, _runtime = storefront
    set_stage_event_db_path(db.db_path)
    try:
        for index in range(100):
            stage_event("test", "logged", sequence=index)
    finally:
        set_stage_event_db_path(None)

    async with _rewriting_admin(app, _with_header("Last-Event-ID", "90")) as admin:
        page = await admin.get_events(since_id=40, limit=5)

    assert [event.id for event in page.events] == [41, 42, 43, 44, 45]


async def test_an_event_read_whose_query_was_altered_after_signing_is_refused(storefront):
    app, _db, _runtime = storefront
    async with _rewriting_admin(app, _altering_query(b"since_id=40", b"since_id=0")) as admin:
        with pytest.raises(RefusalError) as refused:
            await admin.get_events(since_id=40, limit=5)

    assert (refused.value.status, refused.value.unverified) == (401, None)
    assert container.resolved_sqlite_client.pages == 0


async def _send_signed_at(app, at: int, *, path: str, operation: str, body: bytes = b"", refused: bool) -> None:
    """The administrator's request signed at ``at``.

    Raw, for a rejection path: the typed client signs at the process's instant, the
    storefront's own, and cannot send a request signed at another.
    """
    request = MarketRequest(
        method="POST", role="admin", operation=operation, resource=None, request_id=f"{operation}-{at}", origin=at
    )
    signed = sign_market_request(signer=ADMIN_SIGNER, request=request, body=body, created=at, audience=PUBLISHERS)
    async with httpx.AsyncClient(transport=served(app), base_url=BASE_URL) as raw:
        response = await raw.post(
            path,
            content=body or None,
            headers={**signed.headers, "Content-Type": "application/json"},
            extensions=rejection_test(401) if refused else None,
        )
    assert refused or response.status_code == 200, response.text
    verify_answer(response, request=request.binding, publisher=SELLER_PRINCIPAL)


@pytest.mark.parametrize("skew", (900, -900))
async def test_under_injected_time_the_time_setting_operation_alone_is_admitted_skewed(
    storefront, injected_source, skew
):
    app, _db, _runtime = storefront
    at, ahead = injected_source.now() + skew, injected_source.now() + 900
    body = b'{"now": %d}' % ahead

    await _send_signed_at(app, at, path="/api/v1/admin/pause", operation="admin_pause", refused=True)
    assert container.trading_pause.paused is False
    await _send_signed_at(app, at, path="/api/v1/admin/time", operation="admin_time", body=body, refused=False)
    assert injected_source.now() == ahead


async def test_under_wall_time_the_time_setting_operation_keeps_its_freshness(storefront):
    app, _db, _runtime = storefront
    ahead = injected_time.now() + 900

    await _send_signed_at(
        app, ahead, path="/api/v1/admin/time", operation="admin_time", body=b'{"now": %d}' % ahead, refused=True
    )
