"""What a client mixes into its generated classes, over the client generated from the
shelf service's specification."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from market_signed_http import CheckedRequests, ClosingClient, PathValueRefused, packaged_specification
from tests.shelf_client.generated import ApiClient, Configuration, DefaultApi
from tests.shelf_client.generated.sync_helper import run_sync


class _Requests(CheckedRequests, ApiClient):
    pass


class ShelfClient(ClosingClient, DefaultApi):
    _run_sync = staticmethod(run_sync)


class Shelf(httpx.AsyncBaseTransport):
    """Answers every request with one item, and says whether it was closed."""

    def __init__(self) -> None:
        self.sent: list[httpx.Request] = []
        self.closed = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        return httpx.Response(200, content=json.dumps({"item": "item-1", "value": 1}).encode())

    async def aclose(self) -> None:
        self.closed = True

    def client(self, *, timeout: float | None = None) -> ShelfClient:
        requests = _Requests(Configuration(host="http://shelf.test"))
        if timeout is not None:
            requests.timeout = timeout
        requests.rest_client.pool_manager = httpx.AsyncClient(transport=self)
        return ShelfClient(requests)


def _waited(shelf: Shelf) -> list[float]:
    return [request.extensions["timeout"]["read"] for request in shelf.sent]


def test_a_call_waits_as_long_as_its_client_is_told_or_as_it_says_itself() -> None:
    shelf = Shelf()
    with shelf.client() as client:
        client.read_item_sync("item-1")
    with shelf.client(timeout=2.5) as client:
        client.read_item_sync("item-1")
        client.read_item_sync("item-1", _request_timeout=1.0)

    assert _waited(shelf) == [30.0, 2.5, 1.0]


def test_a_path_value_that_is_not_one_segment_is_refused_and_nothing_is_sent() -> None:
    shelf = Shelf()
    with shelf.client() as client, pytest.raises(PathValueRefused, match="item"):
        client.read_item_sync("a/b")

    assert shelf.sent == []


def test_leaving_either_context_closes_the_clients_connections() -> None:
    asynchronous, synchronous = Shelf(), Shelf()

    async def used() -> None:
        async with asynchronous.client():
            assert not asynchronous.closed

    asyncio.run(used())
    with synchronous.client():
        assert not synchronous.closed

    assert asynchronous.closed and synchronous.closed


def test_a_packages_specification_is_the_one_it_was_generated_from() -> None:
    document = packaged_specification("tests.shelf_client.generated")

    assert document["info"]["title"]
    assert document is packaged_specification("tests.shelf_client.generated")
