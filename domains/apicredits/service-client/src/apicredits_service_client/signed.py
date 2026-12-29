"""The API-credit service's generated client, signing its requests and verifying their answers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import httpx
from market_identity import EnvelopeCapture, Signer, TrustedIdentitySet
from market_signed_http import (
    DEFAULT_TIMEOUT_SECONDS,
    CheckedRequests,
    ClosingClient,
    NetworkTransport,
    SigningTransport,
    packaged_specification,
)

from apicredits_service_client.generated import ApiClient, Configuration, DefaultApi
from apicredits_service_client.generated.sync_helper import run_sync


def specification() -> Mapping[str, Any]:
    """The API specification this client was generated from, read only."""

    return packaged_specification("apicredits_service_client.generated")


class _Requests(CheckedRequests, ApiClient):
    pass


class CreditsServiceClient(ClosingClient, DefaultApi):
    """The API-credit service's client: a method for each of its operations, and a
    ``_sync`` form of each for a caller that is not asynchronous."""

    _run_sync = staticmethod(run_sync)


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
    requests = _Requests(Configuration(host=address))
    requests.timeout = timeout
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
