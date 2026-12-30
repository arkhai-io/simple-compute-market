"""The transports the bare-metal buyer's own code sends through, in this storefront's tests."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from typing import Any
from unittest.mock import patch

import httpx
from arkhai_bare_metal_buyer import storefront_calls


@contextmanager
def buying_through(transport: httpx.AsyncBaseTransport) -> Iterator[None]:
    """Every storefront client the buyer builds sends through ``transport``."""

    built = partial(storefront_calls.storefront_client, transport=transport)
    with patch.object(storefront_calls, "storefront_client", built):
        yield


class Recorded(httpx.AsyncBaseTransport):
    """Keeps each request sent through ``inner``, and loses the first ``lost`` answers."""

    def __init__(self, inner: httpx.AsyncBaseTransport, *, lost: int = 0) -> None:
        self._inner = inner
        self._lost = lost
        self.sent: list[tuple[str, Any]] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        self.sent.append((request.url.path, json.loads(content) if content else None))
        answer = await self._inner.handle_async_request(request)
        if len(self.sent) <= self._lost:
            raise httpx.ReadError("the answer was lost", request=request)
        return answer
