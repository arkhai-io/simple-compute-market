"""The access probe the delivery path's verification is filled with.

It adapts the standalone SSH access probe to the delivery library's port: the
probe checks the key a server presents against the keys pinned for the deal and
asks, without a signature, whether the buyer's key would be accepted. It adds no
key, opens no session and holds no private key.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from compute_delivery import ProbeObservation
from ssh_access_probe import Endpoint, Observation, probe

#: How long one probe may take, connection and answer together.
PROBE_TIMEOUT_SECONDS = 10.0


class SshAccessProbe:
    """The delivery library's ``AccessProbe`` over the SSH access probe."""

    def __init__(
        self, *, timeout: float = PROBE_TIMEOUT_SECONDS,
        ssh_probe: Callable[..., Awaitable[Observation]] = probe,
    ) -> None:
        self._timeout = timeout
        self._probe = ssh_probe

    async def probe(
        self, *, address: str, port: int, user: str, pinned_server_keys: tuple[str, ...], public_key: str,
    ) -> ProbeObservation:
        observation = await self._probe(
            Endpoint(address=address, port=port, user=user), pinned_server_keys, public_key,
            timeout=self._timeout,
        )
        return ProbeObservation(
            server_key_fingerprint=observation.server_key.fingerprint,
            pinned=observation.pinned,
            answer=observation.answer.value,
        )
