"""The storefront's access probe adapter: what it passes on and reads back.

The delivery path's tests double the port, so this holds the adapter's mapping
of the SSH access probe.
"""

from __future__ import annotations

import pytest
from ssh_access_probe import Endpoint, KeyAnswer, Observation, ServerKey

from arkhai_bare_metal_storefront.access_probe import SshAccessProbe


@pytest.mark.asyncio
async def test_the_adapter_passes_the_question_on_and_reads_the_observation_back() -> None:
    asked = []

    async def probe(endpoint, pinned_server_keys, public_key, *, timeout):
        asked.append((endpoint, pinned_server_keys, public_key, timeout))
        return Observation(ServerKey("ssh-ed25519", "SHA256:seen"), pinned=True, answer=KeyAnswer.REFUSED)

    seen = await SshAccessProbe(timeout=3.0, ssh_probe=probe).probe(
        address="192.0.2.1", port=2222, user="tenant", pinned_server_keys=("pin",), public_key="buyer",
    )

    assert (seen.server_key_fingerprint, seen.pinned, seen.answer) == ("SHA256:seen", True, "refused")
    assert asked == [(Endpoint(address="192.0.2.1", port=2222, user="tenant"), ("pin",), "buyer", 3.0)]
