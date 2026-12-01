"""What the VM bundle declares about its provider, as composition reads it."""

from __future__ import annotations

from vm_provisioning_adapter.bundle import ANSIBLE_PROVIDER
from vm_provisioning_adapter.runtime import DEFAULT_DELIVERY_DEADLINE


def test_the_vm_provider_declares_a_default_delivery_deadline_of_1800_seconds():
    assert dict(DEFAULT_DELIVERY_DEADLINE) == {ANSIBLE_PROVIDER: 1800}
