"""The stage-event read: one page of the log, chosen by the signed query alone.

Application integration through the canonical storefront client, its transport
adding a header or altering the query after signing where a test needs it; a
stream request, which the client never sends, is a raw signed request.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from core_storefront.stage_log import stage_event
from market_identity import TrustedIdentitySet

from served_storefront import served
from signed_requests import signed_request, verifies
from test_http_system import ADMIN_SIGNER, SELLER_SIGNER, _app, _runtime
from bare_metal_storefront_client import BareMetalStorefrontClient, RefusalError, signed_client


class _Rewriting(httpx.AsyncBaseTransport):
    """The checked transport to the application, applying ``rewrite`` to each request as sent."""

    def __init__(self, app: Any, rewrite: Any) -> None:
        self._inner = served(app)
        self._rewrite = rewrite

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._inner.handle_async_request(self._rewrite(request))


def _admin(transport: httpx.AsyncBaseTransport) -> BareMetalStorefrontClient:
    return signed_client(
        "http://seller",
        signer=ADMIN_SIGNER,
        role="admin",
        trusted=TrustedIdentitySet(identities=(SELLER_SIGNER.identity,)),
        transport=transport,
    )


def _with_header(name: str, value: str) -> Any:
    def rewrite(request: httpx.Request) -> httpx.Request:
        request.headers[name] = value
        return request

    return rewrite


def _altering_query(old: bytes, new: bytes) -> Any:
    def rewrite(request: httpx.Request) -> httpx.Request:
        return httpx.Request(
            request.method,
            request.url.copy_with(query=request.url.query.replace(old, new)),
            headers=request.headers,
            content=request.content,
        )

    return rewrite


def _log_events(count: int) -> None:
    for index in range(count):
        stage_event("fulfillment", "probe", sequence=index)


@pytest.fixture
def storefront(tmp_path) -> Any:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    return runtime, _app(runtime)


async def test_a_stream_request_is_refused_signed_and_reads_no_log(storefront) -> None:
    runtime, app = storefront
    reads: list[int] = []
    page = runtime.db.list_stage_events_page

    async def counted(**kwargs: Any) -> Any:
        reads.append(1)
        return await page(**kwargs)

    runtime.db.list_stage_events_page = counted
    async with app.router.lifespan_context(app):
        _log_events(3)
        # Rejection path: the canonical client always asks for a page.
        headers, _, query, binding = signed_request(
            ADMIN_SIGNER, role="admin", method="GET", operation="admin_system_events",
            query=[("since_id", "0"), ("limit", "100"), ("stream", "true")], audience=SELLER_SIGNER,
        )
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://seller") as raw:
            refused = await raw.get("/api/v1/system/events" + query, headers=headers)

    assert refused.status_code == 400
    assert verifies(refused, binding, SELLER_SIGNER)
    assert reads == []


async def test_a_held_read_is_answered_by_the_event_it_waits_for(storefront) -> None:
    runtime, app = storefront
    page = runtime.db.list_stage_events_page

    async def written_after_the_first_read(**kwargs: Any) -> Any:
        runtime.db.list_stage_events_page = page
        found = await page(**kwargs)
        stage_event("provision", "job_submitted")
        return found

    async with app.router.lifespan_context(app):
        runtime.db.list_stage_events_page = written_after_the_first_read
        async with _admin(httpx.ASGITransport(app=app)) as admin, asyncio.timeout(10):
            read = await admin.get_events(stage="provision", wait_seconds=30)

    assert [event.event for event in read.events] == ["job_submitted"]


async def test_a_last_event_id_header_does_not_move_the_page(storefront) -> None:
    runtime, app = storefront
    async with app.router.lifespan_context(app):
        _log_events(100)
        async with _admin(_Rewriting(app, _with_header("Last-Event-ID", "90"))) as admin:
            page = await admin.get_events(since_id=40, limit=5)

    assert [event.id for event in page.events] == [41, 42, 43, 44, 45]


async def test_a_query_altered_after_signing_is_refused(storefront) -> None:
    runtime, app = storefront
    async with app.router.lifespan_context(app):
        _log_events(10)
        async with _admin(_Rewriting(app, _altering_query(b"since_id=5", b"since_id=0"))) as admin:
            with pytest.raises(RefusalError) as refused:
                await admin.get_events(since_id=5, limit=5)

    assert refused.value.status == 401
