"""Waiting for a stage event is a sequence of reads the storefront holds."""

from __future__ import annotations

import asyncio
import inspect
from unittest.mock import AsyncMock, MagicMock

import pytest

from storefront_client import StorefrontClient, SyncStorefrontClient
from storefront_client.client import STAGE_EVENT_WAIT_CAP_SECONDS
from storefront_client.models import StageEventListResponse


def _page(*events: tuple[int, str]) -> StageEventListResponse:
    return StageEventListResponse.from_dict({
        "events": [
            {"id": id_, "ts": "2025-01-01T00:00:00Z", "stage": "provision", "event": event, "data": {}}
            for id_, event in events
        ],
        "count": len(events),
        "truncated": False,
    })


@pytest.fixture(params=[(StorefrontClient, AsyncMock), (SyncStorefrontClient, MagicMock)], ids=["async", "sync"])
def client(request):
    """A client of each kind, its event read replaced."""
    kind, mock = request.param
    client = kind.__new__(kind)
    client.get_events = mock()
    return client


def _wait(client, **options):
    waited = client.wait_for_stage_event("provision", "fulfilled", **options)
    return asyncio.run(waited) if inspect.iscoroutine(waited) else waited


def test_a_long_wait_asks_for_reads_the_storefront_admits(client):
    client.get_events.side_effect = [_page(), _page((7, "fulfilled"))]

    found = _wait(client, timeout=3600)

    assert found.id == 7
    assert [call.kwargs["wait_seconds"] for call in client.get_events.call_args_list] == [
        STAGE_EVENT_WAIT_CAP_SECONDS
    ] * 2


def test_another_event_of_the_stage_moves_the_next_read_past_it(client):
    client.get_events.side_effect = [_page((4, "reserved")), _page((5, "fulfilled"))]

    found = _wait(client, since_id=3, timeout=20)

    assert found.id == 5
    assert [call.kwargs["since_id"] for call in client.get_events.call_args_list] == [3, 4]


def test_a_wait_with_no_time_left_reads_nothing_and_times_out(client):
    with pytest.raises(TimeoutError, match="fulfilled"):
        _wait(client, timeout=0)

    assert client.get_events.call_count == 0
