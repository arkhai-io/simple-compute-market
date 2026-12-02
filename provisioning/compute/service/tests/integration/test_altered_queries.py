"""A read whose query an intermediary changed after signing is refused.

Application integration: each read is sent through its typed client over a
transport that rewrites one query value on the way, as a proxy could. The
signature covers the query exactly as sent, so the service refuses the request
as an invalid proof, signed over the request identity it states, and the client
reads that refusal rather than an answer to a read it never asked for.
"""

from __future__ import annotations

import httpx
import pytest
from httpx import ASGITransport
from market_site_client import SiteCapacityClient, SiteCapacityClientError

from compute_provisioning_client import ComputeProvisioningClient, ComputeProvisioningError
from compute_provisioning_service.main import app

from .conftest import ADMIN_SIGNER, SERVICE_AUTHORITIES

pytestmark = pytest.mark.asyncio


class RewritingQuery(httpx.AsyncBaseTransport):
    """Forwards each request with one query parameter's value replaced."""

    def __init__(self, name: str, value: str) -> None:
        self._inner = ASGITransport(app=app)
        self._name = name
        self._value = value

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.url = request.url.copy_set_param(self._name, self._value)
        return await self._inner.handle_async_request(request)


def _family(transport: httpx.AsyncBaseTransport) -> ComputeProvisioningClient:
    return ComputeProvisioningClient(
        "http://test",
        signer=ADMIN_SIGNER,
        caller_role="admin",
        expected_authorities=SERVICE_AUTHORITIES,
        transport=transport,
    )


def _site(transport: httpx.AsyncBaseTransport) -> SiteCapacityClient:
    return SiteCapacityClient(
        "http://test", ADMIN_SIGNER, SERVICE_AUTHORITIES, transport=transport, caller_role="admin"
    )


async def test_a_job_list_read_whose_query_was_changed_is_refused(client_and_queue) -> None:
    # The same read with its value left as signed is answered.
    assert (await _family(RewritingQuery("limit", "5")).list_jobs(limit=5)).total == 0

    with pytest.raises(ComputeProvisioningError) as refused:
        await _family(RewritingQuery("limit", "500")).list_jobs(limit=5)

    assert refused.value.status_code == 401


async def test_a_projection_read_whose_cursor_was_changed_is_refused(client_and_queue) -> None:
    # The same read with its cursor left as signed is answered.
    await _site(RewritingQuery("after", "0")).events_after(0)

    with pytest.raises(SiteCapacityClientError) as refused:
        await _site(RewritingQuery("after", "5")).events_after(0)

    assert refused.value.status_code == 401
