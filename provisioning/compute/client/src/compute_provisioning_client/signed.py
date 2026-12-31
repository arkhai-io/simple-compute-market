"""Adds signing and verified answers to the client in ``generated/``."""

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

from compute_provisioning_client.generated import ApiClient, Configuration, DefaultApi
from compute_provisioning_client.generated.sync_helper import run_sync


def specification() -> Mapping[str, Any]:
    """The API specification ``generated/`` was built from, read only."""

    return packaged_specification("compute_provisioning_client.generated")


class _Requests(CheckedRequests, ApiClient):
    def deserialize(self, response_text: str, response_type: str | object, content_type: str | None) -> Any:
        # An export is answered as YAML, a text the generated class refuses as a content
        # type it does not know.
        if content_type is not None and content_type.partition(";")[0].strip().lower() == "application/yaml":
            return response_text
        return super().deserialize(response_text, response_type, content_type)


class ComputeProvisioningClient(ClosingClient, DefaultApi):
    """The provisioning service's client: a method for each of its operations, and a
    ``_sync`` form of each for a caller that is not asynchronous.

    A body given as a mapping is sent without the members its class does not name. A pool's
    ``policy_tags`` may carry members of a market's own, which ``PolicyTags.from_dict``
    keeps."""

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
) -> ComputeProvisioningClient:
    """A client of the provisioning service at ``base_url``, signing with ``signer`` in
    ``role``.

    ``trusted`` is the principals the service answers with, or a function giving them.
    ``transport`` sends in place of the network. ``timeout`` is in seconds, beyond any wait
    a request asks the service for. ``capture`` is given each verified answer and its
    request.
    """

    address = base_url.rstrip("/")
    requests = _Requests(Configuration(host=address))
    requests.timeout = timeout
    requests.held_by("timeout", document=specification(), base_url=address)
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
    return ComputeProvisioningClient(requests)
