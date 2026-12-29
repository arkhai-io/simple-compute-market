"""The API-credit service's generated client, signing its requests and verifying their answers."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from functools import cache
from importlib import resources
from typing import Any

import httpx
from market_identity import EnvelopeCapture, Signer, TrustedIdentitySet
from market_signed_http import NetworkTransport, SigningTransport, require_path_segments

from apicredits_service_client.generated import ApiClient, Configuration, DefaultApi
from apicredits_service_client.generated.sync_helper import run_sync

DEFAULT_TIMEOUT_SECONDS = 30.0


@cache
def specification() -> Mapping[str, Any]:
    """The API specification this client was generated from, read only."""

    document: dict[str, Any] = json.loads(
        resources.files("apicredits_service_client.generated").joinpath("openapi.json").read_text("utf-8")
    )
    return document


class _Requests(ApiClient):
    """Builds each request, refusing one whose path would name something else than was
    given, and sends it under ``timeout`` where the call gives none of its own."""

    def __init__(self, configuration: Configuration, *, timeout: float) -> None:
        super().__init__(configuration)
        self._timeout = timeout

    def param_serialize(self, *args: Any, **request: Any) -> Any:
        require_path_segments(request.get("path_params") or {})
        return super().param_serialize(*args, **request)

    async def call_api(self, *args: Any, **request: Any) -> Any:
        if request.get("_request_timeout") is None:
            request["_request_timeout"] = self._timeout
        return await super().call_api(*args, **request)


class CreditsServiceClient(DefaultApi):
    """The API-credit service's client: a method for each of its operations, and a
    ``_sync`` form of each for a caller that is not asynchronous.

    ``async with``, or ``with`` for a caller of the ``_sync`` forms, closes its
    connections. A ``_sync`` form blocks its caller's event loop, if it has one.
    """

    async def close(self) -> None:
        await self.api_client.close()

    async def __aenter__(self) -> CreditsServiceClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    def __enter__(self) -> CreditsServiceClient:
        return self

    def __exit__(self, *_: object) -> None:
        run_sync(self.close())


def signed_client(
    base_url: str,
    *,
    signer: Signer,
    role: str,
    trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    capture: EnvelopeCapture | None = None,
) -> CreditsServiceClient:
    """A client of the API-credit service at ``base_url``, signing with ``signer`` in
    ``role``.

    ``trusted`` is the principals the service answers with, or a function giving them.
    ``transport`` sends in place of the network, ``timeout`` is in seconds, and
    ``capture`` is given each verified answer and its request.
    """

    address = base_url.rstrip("/")
    requests = _Requests(Configuration(host=address), timeout=timeout)
    requests.rest_client.pool_manager = httpx.AsyncClient(
        transport=SigningTransport(
            transport or NetworkTransport(),
            document=specification(),
            base_url=address,
            signer=signer,
            role=role,
            trusted=trusted,
            capture=capture,
        )
    )
    return CreditsServiceClient(requests)
