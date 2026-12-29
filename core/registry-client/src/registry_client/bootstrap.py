"""Reading the descriptor of a registry whose principals are not yet known."""

from __future__ import annotations

import urllib.parse
from functools import partial

import httpx
from market_core import RegistryDescriptor
from market_identity import Identity, TrustedIdentitySet
from market_signed_http import NetworkTransport, SigningTransport

from registry_client.generated.sync_helper import run_sync
from registry_client.signed import DEFAULT_TIMEOUT_SECONDS, connected


class _Answered(httpx.AsyncBaseTransport):
    """Keeps the one answer it passes on, and names the principals its descriptor does."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self._inner = inner
        self._answer: httpx.Response | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self._answer = await self._inner.handle_async_request(request)
        return self._answer

    async def aclose(self) -> None:
        await self._inner.aclose()

    def principals(self) -> TrustedIdentitySet:
        assert self._answer is not None
        if not self._answer.is_success:
            raise ValueError(
                f"the registry answered its descriptor's read with HTTP {self._answer.status_code}, "
                "which names no principal to verify it by"
            )
        descriptor = RegistryDescriptor.model_validate(self._answer.json())
        return TrustedIdentitySet(
            identities=tuple(
                Identity.model_validate(principal.model_dump(mode="json"))
                for principal in descriptor.authority.principals
            )
        )


async def bootstrap_descriptor(
    base_url: str,
    *,
    allow_insecure_http: bool = False,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RegistryDescriptor:
    """Read a registry's descriptor knowing no registry principal, and verify that
    whoever answered holds a key the descriptor names.

    The request is a public one under a fresh request ID, so its signed answer binds this
    request and no replay of an older one. The URL must be ``https``, whose certificate
    checking proves the host, unless ``allow_insecure_http`` opts into plain HTTP for a
    local or test registry; any other scheme is refused before anything is sent. A
    descriptor naming another base URL than ``base_url`` is refused. Each of these is a
    ``ValueError``. The proof establishes possession of the key, not a third party's
    endorsement of the operator or the URL.
    """

    scheme = urllib.parse.urlsplit(base_url).scheme
    if scheme != "https" and not (scheme == "http" and allow_insecure_http):
        raise ValueError(
            f"a registry is bootstrapped over https, not {scheme or 'no scheme'}; "
            "pass allow_insecure_http=True only for a local or test registry"
        )
    answered = _Answered(transport or NetworkTransport())
    signing = partial(SigningTransport, answered, trusted=answered.principals)
    async with connected(base_url, signing, timeout=timeout) as client:
        descriptor = await client.read_descriptor()
    if descriptor.base_url.rstrip("/") != base_url.rstrip("/"):
        raise ValueError(f"registry descriptor names base URL {descriptor.base_url}, not {base_url}")
    return descriptor


def bootstrap_descriptor_sync(
    base_url: str,
    *,
    allow_insecure_http: bool = False,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RegistryDescriptor:
    """:func:`bootstrap_descriptor` for a caller that is not asynchronous."""

    return run_sync(
        bootstrap_descriptor(
            base_url, allow_insecure_http=allow_insecure_http, timeout=timeout, transport=transport
        )
    )
