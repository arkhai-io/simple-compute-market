"""The lock stripe a principal's RFQ writes lock.

Unit: the mapping alone; that the stripes serialize a principal's racing writes
is proven by the library-integration races in ``tests/integration``.
"""

from __future__ import annotations

import importlib

from core_registry.rfqs import LOCK_STRIPES, lock_stripe

_PRINCIPALS = [f"ed25519:{index:064x}" for index in range(500)]


def test_a_principal_always_maps_to_the_same_stripe_in_range() -> None:
    for principal in _PRINCIPALS:
        stripe = lock_stripe(principal)
        assert 0 <= stripe < LOCK_STRIPES
        assert lock_stripe(principal) == stripe


def test_the_mapping_is_pinned_whatever_the_process() -> None:
    # Pinned values: two processes, or two releases, must lock the same stripe
    # for one principal, so the stripe never depends on Python's hash seed.
    assert lock_stripe("principal") == 798
    assert lock_stripe("ed25519:" + "0" * 64) == 1011


def test_the_revision_seeds_as_many_stripes_as_the_mapping_uses() -> None:
    revision = importlib.import_module("core_registry.alembic.versions.20261209_001_registry_rfqs")

    assert revision.LOCK_STRIPES == LOCK_STRIPES
