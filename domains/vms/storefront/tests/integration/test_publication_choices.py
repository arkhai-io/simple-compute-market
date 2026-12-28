"""What VM's publication approval hook reads of a seller's settlement choices,
over a migrated storefront database holding its pool overrides.
"""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace
from typing import Any

import pytest
from arkhai_vms_listings.reconciler import (
    PoolHintResolutionSettings,
    available_compute_slices,
)
from market_capacity_publication import SettlementChoices
from market_storefront.services.publication_approval import VmPublicationApproval
from market_storefront.services.shape_feasibility import vm_shape_feasibility
from market_storefront.utils.migrations import migrate_storefront_database

from tests.publication_app import SITE, pool
from tests.unit.test_publication_approval_hook import _RESOURCE, _Db, _clause, _listing

pytestmark = pytest.mark.asyncio

_CLAUSES = [_clause("a")]
_R, _S, _U = (
    SettlementChoices.REMOVED,
    SettlementChoices.STATED,
    SettlementChoices.UNREADABLE,
)


@pytest.mark.parametrize(
    "pricing, expected",
    [
        ({"settlements": []}, _R),
        ({}, _R),
        ({"gpu": {"H100": {"settlements": []}}}, _R),
        ({"settlements": _CLAUSES}, _S),
        ({"gpu": {"H100": {"settlements": _CLAUSES}}}, _S),
        ("all", _U),
        ({"gpu": "H100"}, _U),
        ({"gpu": {"H100": "all"}}, _U),
        ({"settlements": "all"}, _U),
        ({"gpu": {"H100": {"settlements": "all"}}}, _U),
        ({"gpu": {"H100": {"accepted_escrows": "all"}}}, _U),
    ],
)
async def test_a_candidate_and_its_stored_listing_answer_alike(tmp_path, pricing, expected):
    path = tmp_path / "choices.db"
    migrate_storefront_database(path)
    projection = {SITE: [pool("broker-a", backing="unbacked", pricing=pricing)]}
    settings = PoolHintResolutionSettings()
    candidates = available_compute_slices(
        str(path),
        member_availability=None,
        site_pool_projection=projection,
        site_capacity_buckets=None,
        hint_resolution=settings,
        holds=set(),
        shape_feasible=vm_shape_feasibility(),
        configured_sites=(SITE,),
        reports={},
    )

    class _Bound(_Db):
        db_path = str(path)

        async def load_listing_binding(self, *, listing_id: str) -> Any:
            return SimpleNamespace(site_id=SITE, pool_id="broker-a")

    # Held state alone: the hook is given no site, registry or availability.
    hook = VmPublicationApproval(
        composition=lambda: None,
        sqlite_client=_Bound(),
        republish=None,
        held_projection=lambda: projection,
        hint_resolution=lambda: settings,
        shape_feasible=vm_shape_feasibility(),
    )
    stored = await hook.listing_choices(_listing([]) | {
        "listing_resource": {**_RESOURCE, "pool_id": "broker-a"}
    })

    assert stored is expected
    assert candidates
    for candidate in candidates:
        assert await hook.candidate_choices(candidate, ValueError()) is expected


async def test_a_held_pool_proves_nothing(tmp_path):
    path = tmp_path / "held.db"
    migrate_storefront_database(path)
    projection = {
        SITE: [pool("broker-a", backing="unbacked", listing_shapes="unreadable")]
    }

    class _Bound(_Db):
        db_path = str(path)

        async def load_listing_binding(self, *, listing_id: str) -> Any:
            return SimpleNamespace(site_id=SITE, pool_id="broker-a")

    hook = VmPublicationApproval(
        composition=lambda: None,
        sqlite_client=_Bound(),
        republish=None,
        held_projection=lambda: projection,
        hint_resolution=PoolHintResolutionSettings,
        shape_feasible=vm_shape_feasibility(),
    )

    assert await hook.listing_choices(_listing([])) is SettlementChoices.UNREADABLE


async def test_an_unreadable_override_of_a_disabled_pool_proves_nothing(tmp_path):
    path = tmp_path / "disabled.db"
    migrate_storefront_database(path)
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO pool_overrides (site_id, pool_id, offering_mode, listing_shapes) "
            "VALUES (?, 'broker-a', 'vm', 'not json')",
            (SITE,),
        )
    projection = {SITE: [pool("broker-a", backing="unbacked", pricing={}, enabled=False)]}

    class _Bound(_Db):
        db_path = str(path)

        async def load_listing_binding(self, *, listing_id: str) -> Any:
            return SimpleNamespace(site_id=SITE, pool_id="broker-a")

    hook = VmPublicationApproval(
        composition=lambda: None,
        sqlite_client=_Bound(),
        republish=None,
        held_projection=lambda: projection,
        hint_resolution=PoolHintResolutionSettings,
        shape_feasible=vm_shape_feasibility(),
    )

    assert await hook.listing_choices(_listing([])) is SettlementChoices.UNREADABLE
