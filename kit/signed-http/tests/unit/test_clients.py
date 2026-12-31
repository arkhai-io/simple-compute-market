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
from tests.unit.support import operation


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


#: One operation declares ``wait`` with no default, one shares its path's, with a default,
#: and one has a path value of that name, which holds nothing.
HELD = {
    "components": {
        "parameters": {"Wait": {"name": "wait", "in": "query", "schema": {"type": "number", "default": 60}}}
    },
    "paths": {
        "/events": {
            "get": operation("read_events", "unsigned")
            | {"parameters": [{"name": "wait", "in": "query", "schema": {"type": "number"}}]}
        },
        "/jobs": {
            "parameters": [{"$ref": "#/components/parameters/Wait"}],
            "get": operation("await_jobs", "unsigned"),
        },
        "/waits/{wait}": {
            "get": operation("read_wait", "unsigned")
            | {"parameters": [{"name": "wait", "in": "path", "required": True, "schema": {"type": "string"}}]}
        },
    },
}


@pytest.mark.parametrize(
    ("path", "waited"),
    [
        ("/events?wait=4", 6.5),
        ("/events", 2.5),
        ("/jobs?wait=4", 6.5),
        ("/jobs", 62.5),
        ("/waits/4", 2.5),
    ],
)
def test_a_held_calls_answer_is_waited_for_its_clients_time_past_the_hold(path: str, waited: float) -> None:
    """Only the answer is: reaching the service takes the client's time alone, and a time the
    call gives itself is kept."""

    shelf = Shelf()
    address = "http://shelf.test/gateway"
    with shelf.client(timeout=2.5) as client:
        client.api_client.held_by("wait", document=HELD, base_url=address)
        run_sync(client.api_client.call_api("GET", address + path))
        run_sync(client.api_client.call_api("GET", address + path, _request_timeout=1.0))

    assert _waited(shelf) == [waited, 1.0]
    assert [request.extensions["timeout"]["connect"] for request in shelf.sent] == [2.5, 1.0]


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
