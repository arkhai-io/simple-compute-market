"""What the bare-metal bundle declares about its provider, as composition reads it."""

from __future__ import annotations

from bare_metal_provisioning_adapter.bundle import BARE_METAL_PROVIDER
from bare_metal_provisioning_adapter.runtime import DEFAULT_DELIVERY_DEADLINE


def test_the_bare_metal_provider_declares_a_default_delivery_deadline_of_7200_seconds():
    assert dict(DEFAULT_DELIVERY_DEADLINE) == {BARE_METAL_PROVIDER: 7200}
