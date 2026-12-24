"""The storefront's access probe adapter over the SSH access probe: library integration.

The delivery path's tests double the port, so this holds that a failure of the
real probe to reach a server comes through the adapter.
"""

from __future__ import annotations

import socket

import asyncssh
import pytest
from ssh_access_probe import ProbeError

from arkhai_bare_metal_storefront.access_probe import SshAccessProbe


def _public_line() -> str:
    return asyncssh.generate_private_key("ssh-ed25519").export_public_key().decode().strip()


@pytest.mark.asyncio
async def test_a_server_that_cannot_be_reached_is_the_probes_error() -> None:
    # A bound socket that never listens refuses connections and keeps its port.
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        with pytest.raises(ProbeError):
            await SshAccessProbe(timeout=3.0).probe(
                address="127.0.0.1", port=closed.getsockname()[1], user="tenant",
                pinned_server_keys=(_public_line(),), public_key=_public_line(),
            )
