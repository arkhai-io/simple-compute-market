"""The registry's generated client, signing its requests and verifying their answers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import Any

import httpx
from market_core import RegistryDescriptor
from market_identity import EnvelopeCapture, Signer, TrustedIdentitySet
from market_signed_http import (
    DEFAULT_TIMEOUT_SECONDS,
    CheckedRequests,
    ClosingClient,
    NetworkTransport,
    SigningTransport,
    packaged_specification,
)

from registry_client.certificates import CertificateSource, ExplainedAdmission, carried_from
from registry_client.generated import ApiClient, Configuration, DefaultApi
from registry_client.generated.sync_helper import run_sync

_PUBLISHER = ("publisher_scheme", "publisher_identifier")


def specification() -> Mapping[str, Any]:
    """The API specification this client was generated from, read only."""

    return packaged_specification("registry_client.generated")


class _Keys(Configuration):
    """The registry's address and the keys sent beside a signature: ``api_key`` where an
    operation takes a read or a write key, and ``admin_key`` where it takes the
    administrator's. The generated class holds one key for all three."""

    def __init__(self, base_url: str, *, api_key: str | None, admin_key: str | None) -> None:
        super().__init__(host=base_url, access_token=api_key)
        self._admin_key = admin_key

    def auth_settings(self) -> Any:
        settings = super().auth_settings()
        settings.pop("admin_key", None)
        if self._admin_key is not None:
            settings["admin_key"] = {
                "type": "bearer", "in": "header", "key": "Authorization", "value": f"Bearer {self._admin_key}",
            }
        return settings


class _Requests(CheckedRequests, ApiClient):
    """Refuses, too, a publisher named by half of its principal."""

    def param_serialize(self, *args: Any, **request: Any) -> Any:
        named = {name for name, _ in request.get("query_params") or ()}
        if len(named.intersection(_PUBLISHER)) == 1:
            raise ValueError(f"a publisher is named by both {' and '.join(_PUBLISHER)}")
        return super().param_serialize(*args, **request)


class RegistryClient(ClosingClient, DefaultApi):
    """The registry's client: a method for each of its operations, and a ``_sync`` form of
    each for a caller that is not asynchronous."""

    _run_sync = staticmethod(run_sync)

    async def read_descriptor(self) -> RegistryDescriptor:
        """The registry's descriptor, held to every rule of the market's own class."""

        answer = await self.get_registry_descriptor_without_preload_content()
        return RegistryDescriptor.model_validate(answer.json())

    def read_descriptor_sync(self) -> RegistryDescriptor:
        """:meth:`read_descriptor` for a caller that is not asynchronous."""

        return run_sync(self.read_descriptor())


def signed_client(
    base_url: str,
    *,
    signer: Signer,
    role: str,
    trusted: TrustedIdentitySet | Callable[[], TrustedIdentitySet],
    api_key: str | None = None,
    admin_key: str | None = None,
    certificates: CertificateSource | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    capture: EnvelopeCapture | None = None,
) -> RegistryClient:
    """A client of the registry at ``base_url``, signing with ``signer`` in ``role``.

    ``trusted`` is the principals the registry answers with, or a function giving them.
    ``api_key`` is sent where an operation takes a read or a write key, ``admin_key``
    where it takes the administrator's, and the certificate ``certificates`` gives with
    each signed request. ``transport`` sends in place of the network, ``timeout`` is in
    seconds, and ``capture`` is given each verified answer and its request.
    """

    return connected(
        base_url,
        partial(
            SigningTransport,
            transport or NetworkTransport(),
            signer=signer,
            role=role,
            trusted=trusted,
            account=None if certificates is None else partial(carried_from, certificates),
            capture=capture,
        ),
        api_key=api_key,
        admin_key=admin_key,
        timeout=timeout,
    )


def connected(
    base_url: str,
    signing: Callable[..., SigningTransport],
    *,
    timeout: float,
    api_key: str | None = None,
    admin_key: str | None = None,
) -> RegistryClient:
    """A client sending through the transport ``signing`` makes of this package's
    specification and the registry's address."""

    address = base_url.rstrip("/")
    requests = _Requests(_Keys(address, api_key=api_key, admin_key=admin_key))
    requests.timeout = timeout
    requests.rest_client.pool_manager = httpx.AsyncClient(
        transport=ExplainedAdmission(signing(document=specification(), base_url=address))
    )
    return RegistryClient(requests)
