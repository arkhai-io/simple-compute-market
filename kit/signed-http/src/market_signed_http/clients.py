"""What every client generated from an API specification adds to its generated classes.

The generator writes each package classes of its own, so these are mixed in before them::

    class _Requests(CheckedRequests, ApiClient): ...

    class ShelfClient(ClosingClient, DefaultApi):
        _run_sync = staticmethod(run_sync)
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from functools import cache
from importlib import resources
from typing import TYPE_CHECKING, Any, TypeVar

import httpx

from market_signed_http.operations import Operations, require_path_segments

DEFAULT_TIMEOUT_SECONDS = 30.0

_Client = TypeVar("_Client", bound="ClosingClient")

if TYPE_CHECKING:
    # What each mixin is mixed into, whose methods it calls.
    from typing import Protocol

    class _Generated(Protocol):
        def param_serialize(self, *args: Any, **request: Any) -> Any: ...

        async def call_api(self, method: str, url: str, *args: Any, **request: Any) -> Any: ...

else:
    _Generated = object


@cache
def packaged_specification(package: str) -> Mapping[str, Any]:
    """The API specification that ``package``, a folder of generated code, was generated
    from, read only."""

    document: dict[str, Any] = json.loads(resources.files(package).joinpath("openapi.json").read_text("utf-8"))
    return document


class CheckedRequests(_Generated):
    """Mixed in before a generated ``ApiClient``: refuses a request whose path would name
    something else than was given, and sends each under ``timeout``, in seconds, where the
    call gives none of its own.

    An answer is waited for until ``timeout`` past the end of any wait the request asks the
    service for, so a service that answers as the wait ends is still heard: see
    :meth:`held_by`."""

    timeout: float = DEFAULT_TIMEOUT_SECONDS
    _operations: Operations | None = None
    _holding: tuple[str, ...] = ()

    def held_by(self, *parameters: str, document: Mapping[str, Any], base_url: str) -> None:
        """Name the query parameters by which a request asks the service to hold its answer,
        each in seconds. A request that leaves its own out is held for the default that
        ``document``, the specification of the service at ``base_url``, gives it."""

        self._operations = Operations(document, base_url)
        self._holding = parameters

    def param_serialize(self, *args: Any, **request: Any) -> Any:
        require_path_segments(request.get("path_params") or {})
        return super().param_serialize(*args, **request)

    async def call_api(self, method: str, url: str, *args: Any, **request: Any) -> Any:
        if request.get("_request_timeout") is None:
            # The hold lengthens the wait for the answer alone, so a service that cannot be
            # reached fails as soon as it does on any other call.
            request["_request_timeout"] = httpx.Timeout(self.timeout, read=self.timeout + self._hold(method, url))
        return await super().call_api(method, url, *args, **request)

    def _hold(self, method: str, url: str) -> float:
        if self._operations is None:
            return 0.0
        request = httpx.Request(method, url)
        operation, _ = self._operations.of(request)
        return sum(
            float(request.url.params.get(name, operation.query_defaults[name] or 0))
            for name in self._holding
            if name in operation.query_defaults
        )


class ClosingClient:
    """Mixed in before a generated API class: ``async with``, or ``with`` for a caller of
    the ``_sync`` forms, closes its connections.

    ``_run_sync`` is the generated package's own, which runs every ``_sync`` form of its
    client on one event loop. A ``_sync`` form blocks its caller's event loop, if it has one.
    """

    api_client: Any
    _run_sync: Callable[[Any], Any]

    async def close(self) -> None:
        await self.api_client.close()

    async def __aenter__(self: _Client) -> _Client:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    def __enter__(self: _Client) -> _Client:
        return self

    def __exit__(self, *_: object) -> None:
        self._run_sync(self.close())
