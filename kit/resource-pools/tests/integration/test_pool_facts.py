"""The pool facts the site authority's port reads, from stored pools.

Library integration: ``ResourcePoolFacts`` over a real SQLite database holding
the table its baseline migration builds, read in the caller's session.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from market_resource_pools import ResourcePool, ResourcePoolFacts, StoredPoolFacts
from market_resource_pools.migrations import BASELINE

REQUIREMENT = {"bare_metal.ansible": True, "api.quota": False}
DEFAULTS = {"vm.ansible": 1800, "bare_metal.ansible": 7200}


@pytest.fixture
def db(tmp_path) -> Iterator[Session]:
    engine = create_engine(f"sqlite:///{tmp_path / 'pools.db'}")
    with engine.begin() as connection:
        BASELINE.apply(connection)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _pool(db: Session, pool_id="metal", *, provider="bare_metal.ansible",
          enabled=True, policy_tags=None) -> None:
    db.add(
        ResourcePool(
            id=pool_id,
            label=pool_id,
            provider=provider,
            enabled=enabled,
            policy_tags={"deliverable_modes": ["vm", "bare_metal"]}
            if policy_tags is None
            else policy_tags,
        )
    )
    db.commit()


def test_a_pool_whose_provider_needs_a_host(db):
    _pool(db)

    facts = ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal")

    assert facts == StoredPoolFacts(
        exists=True,
        enabled=True,
        deliverable_modes=frozenset({"vm", "bare_metal"}),
        needs_host=True,
        delivery_deadline_seconds=None,
    )


def test_a_disabled_pool_keeps_its_declared_modes(db):
    _pool(db, enabled=False)

    facts = ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal")

    assert (facts.exists, facts.enabled) == (True, False)
    assert facts.deliverable_modes == frozenset({"vm", "bare_metal"})


def test_a_provider_the_requirement_says_needs_no_host(db):
    _pool(db, provider="api.quota")

    assert ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal").needs_host is False


def test_with_no_requirement_no_pool_needs_a_host(db):
    _pool(db)

    assert ResourcePoolFacts().pool_facts(db, "metal").needs_host is False


def test_a_provider_the_requirement_does_not_name_needs_a_host(db):
    _pool(db, provider="unregistered")

    assert ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal").needs_host is True


def test_a_pool_declaring_no_deliverable_mode_reports_an_empty_set(db):
    _pool(db, policy_tags={})

    facts = ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal")

    assert facts.deliverable_modes == frozenset()


@pytest.mark.parametrize(
    ("requirement", "needs_host"), [(REQUIREMENT, True), ({}, True), (None, False)]
)
def test_a_missing_pool(db, requirement, needs_host):
    facts = ResourcePoolFacts(requirement).pool_facts(db, "absent")

    assert facts == StoredPoolFacts(
        exists=False,
        enabled=False,
        deliverable_modes=None,
        needs_host=needs_host,
        delivery_deadline_seconds=None,
    )


def test_an_unreadable_deliverable_declaration_reads_as_unreadable(db):
    # Every pool write refuses this declaration, so the row is written past
    # the service, as a stored row from outside its validation would be.
    _pool(db, policy_tags={"deliverable_modes": "vm"})

    facts = ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal")

    assert facts.exists is True
    assert facts.deliverable_modes is None


def test_the_read_sees_the_callers_own_uncommitted_write(db):
    _pool(db)
    pool = db.get(ResourcePool, "metal")
    pool.enabled = False
    pool.policy_tags = {"deliverable_modes": ["vm"]}
    db.flush()

    facts = ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal")

    assert facts.enabled is False
    assert facts.deliverable_modes == frozenset({"vm"})
    db.rollback()
    assert ResourcePoolFacts(REQUIREMENT).pool_facts(db, "metal").enabled is True


def _deadline_pool(db: Session, pool_id: str, provider: str, stated=None) -> None:
    tags = {} if stated is None else {"delivery_deadline_seconds": stated}
    _pool(db, pool_id, provider=provider, policy_tags=tags)


def _deadline(pool_id: str, db: Session, defaults=DEFAULTS) -> int | None:
    return ResourcePoolFacts(REQUIREMENT, defaults).pool_facts(
        db, pool_id
    ).delivery_deadline_seconds


def test_a_pool_states_a_number(db):
    _deadline_pool(db, "metal", "bare_metal.ansible", 900)

    assert _deadline("metal", db) == 900


def test_a_pool_states_nothing(db):
    _deadline_pool(db, "metal", "bare_metal.ansible")

    assert _deadline("metal", db) == 7200


def test_a_pool_states_none(db):
    _deadline_pool(db, "metal", "bare_metal.ansible", "none")

    assert _deadline("metal", db) is None


def test_two_pools_of_one_site_differ(db):
    _deadline_pool(db, "vm", "vm.ansible")
    _deadline_pool(db, "metal", "bare_metal.ansible", "none")

    assert (_deadline("vm", db), _deadline("metal", db)) == (1800, None)


def test_a_pool_of_a_provider_with_no_default_states_a_number(db):
    _deadline_pool(db, "credits", "api.quota", 1800)

    assert _deadline("credits", db) == 1800


def test_a_pool_stating_no_delivery_deadline_under_a_provider_default(db):
    _deadline_pool(db, "vm", "vm.ansible")

    assert _deadline("vm", db, {"vm.ansible": 600}) == 600


@pytest.mark.parametrize("defaults", [None, {}])
def test_a_composition_supplying_no_provider_default(db, defaults):
    _deadline_pool(db, "vm", "vm.ansible")

    assert _deadline("vm", db, defaults) is None

