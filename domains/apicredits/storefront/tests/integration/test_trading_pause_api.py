"""The API-credit trading pause, the event read and the skewed time-set, over HTTP.

Pause and resume are the storefront kit's route service, bound at the paths the
canonical storefront client calls; these tests sign with that client and verify
the storefront's signed responses. While paused, the negotiation runtime refuses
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
from core_storefront import stage_log
from core_storefront.stage_log import set_stage_event_db_path, stage_event
from fastapi import FastAPI
from market_authenticated_requests import Admitted
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_negotiation_runtime import StorefrontPausedError
from storefront_client import StorefrontClient
from storefront_client.auth import build_authenticated_request
from storefront_client.client import StorefrontClientError

import apicredits_storefront.container as container
from apicredits_storefront.admission import admission

from apicredits_storefront.controllers.system_controller import (
    router as system_router,
)
from apicredits_storefront.controllers.trading_pause_controller import (
    router as trading_pause_router,
)
from tests.admission import admitted, trust_administrators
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
    app = FastAPI()
    app.include_router(trading_pause_router)
    app.include_router(system_router)
    _add_time_stand_in(app)
    try:
        yield admitted(app), db, runtime
    finally:
        container.trading_pause.resume()


def _add_time_stand_in(app: FastAPI) -> list[int]:
    """A stand-in for the time route behind its declared admission, counting its
    calls, since the admission is what is under test."""
    calls: list[int] = []
    app.state.time_calls = calls

    async def set_time(admitted: Admitted = admission("admin_time")) -> dict[str, int]:
        calls.append(1)
        return {"set": len(calls)}

    app.add_api_route("/api/v1/admin/time", set_time, methods=["POST"])
    return calls


def _admin(app) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=ADMIN_SIGNER,
        caller_role="admin",
        expected_publishers=TrustedIdentitySet(identities=(SELLER_PRINCIPAL,)),
        transport=httpx.ASGITransport(app=app),
    )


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
        with pytest.raises(StorefrontClientError) as refused:
            # The typed client's event read always polls, so the stream request
            # goes through its generic signed request, which verifies the answer.
            await admin.authenticated_request(
                "GET", "/api/v1/system/events", role="admin",
                operation="admin_system_events", params={"since_id": 0, "stream": "true"},
            )

    assert refused.value.status_code == 400
    assert "returned 400" in str(refused.value)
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
        event = await admin.wait_for_stage_event("provision", "job_submitted")

    assert event.stage == "provision"


class _Rewriting(httpx.AsyncBaseTransport):
    """The in-process transport, applying ``rewrite`` to each request as sent, as
    an intermediary between the administrator and the storefront would."""

    def __init__(self, app, rewrite) -> None:
        self._inner = httpx.ASGITransport(app=app)
        self._rewrite = rewrite

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._inner.handle_async_request(self._rewrite(request))


def _rewriting_admin(app, rewrite) -> StorefrontClient:
    return StorefrontClient(
        "http://seller",
        signer=ADMIN_SIGNER,
        caller_role="admin",
        expected_publishers=PUBLISHERS,
        transport=_Rewriting(app, rewrite),
    )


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
        with pytest.raises(StorefrontClientError) as refused:
            await admin.get_events(since_id=40, limit=5)

    # The client verified the signed refusal before raising for its status.
    assert refused.value.status_code == 401
    assert "returned 401" in str(refused.value)
    assert container.resolved_sqlite_client.pages == 0


async def _skewed_admin_requests(
    app, *, at: int
) -> tuple[httpx.Response, httpx.Response, list[int]]:
    """A time setting and a pause, each signed by the administrator at ``at``.

    Raw requests, as a rejection-path test's are: the canonical client signs at
    the process's instant, the storefront's own, and cannot send a request
    signed at another, so these are built with its request builder and only
    their statuses are asserted.
    """
    setting = build_authenticated_request(
        signer=ADMIN_SIGNER,
        role="admin",
        method="POST",
        operation="admin_time",
        audience=PUBLISHERS,
        body={"now": at},
        created=at,
    )
    pause = build_authenticated_request(
        signer=ADMIN_SIGNER,
        role="admin",
        method="POST",
        operation="admin_pause",
        audience=PUBLISHERS,
        created=at,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://seller"
    ) as raw:
        set_response = await raw.post(
            "/api/v1/admin/time", content=setting.content, headers=setting.headers
        )
        pause_response = await raw.post("/api/v1/admin/pause", headers=pause.headers)
    return set_response, pause_response, app.state.time_calls


@pytest.mark.parametrize("skew", (900, -900))
async def test_under_injected_time_the_time_setting_operation_alone_is_admitted_skewed(
    storefront, injected_source, skew
):
    app, _db, _runtime = storefront
    setting, pause, calls = await _skewed_admin_requests(
        app, at=injected_source.now() + skew
    )

    assert setting.status_code == 200, setting.text
    assert setting.headers["Signature"]
    assert calls == [1]
    assert pause.status_code == 401
    assert container.trading_pause.paused is False


async def test_under_wall_time_the_time_setting_operation_keeps_its_freshness(storefront):
    app, _db, _runtime = storefront
    setting, _, calls = await _skewed_admin_requests(app, at=injected_time.now() + 900)

    assert setting.status_code == 401
    assert calls == []
