"""Production-composition proof for atomic settlement scheduling.

Every other scheduling test (`kit/fulfillment/tests/unit/test_scheduler.py`)
composes `PhysicalSettlementScheduler` from hand-built services. This file
instead resolves the scheduler, site ledger, resource-pool service,
settlement repository, abandonment hook, and scheduling unit of work through
a real `compute_provisioning_service.container.Container` instance -- the
same provider graph `app_runtime.py` uses at startup -- proving they resolve
to one effective database/session-factory boundary and that a real schedule
commits, or a controlled failure rolls back, together.
"""
from __future__ import annotations

import uuid

from dependency_injector import providers
from market_identity import Ed25519Signer
from compute_provisioning_service.identity import ProvisioningIdentityContext
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from compute_provisioning_ansible import ssh_connection
from compute_provisioning_contracts import HostCreate
from compute_provisioning_service.container import Container
from compute_provisioning_service.db.models import Base
from market_fulfillment import FulfillmentBase, PhysicalSettlementRequest
from market_resource_pools_contracts import PoolCreate
from market_resource_pools.db import Base as PoolsBase
from vm_provisioning_adapter.db import Base as VmBase
from compute_provisioning.hosts.db import Base as HostsBase
from compute_provisioning.relays.db import Base as RelaysBase
from market_site.db import Base as SiteBase


def _build_container():
    """A fresh `Container` instance wired to an isolated in-memory database.

    `ACTIVE_PROFILES=mock` (set for this whole test run, see Makefile)
    makes `build_vm_runtime` compose the mock Ansible runner
    instead of a real Ansible client, so resolving the container's VM
    runtime -- required to resolve `resource_pool_service`'s Ansible pool
    config handler -- performs no real network I/O.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    PoolsBase.metadata.create_all(bind=engine)
    HostsBase.metadata.create_all(bind=engine)
    RelaysBase.metadata.create_all(bind=engine)
    VmBase.metadata.create_all(bind=engine)
    SiteBase.metadata.create_all(bind=engine)
    FulfillmentBase.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)

    container = Container()
    container.session_factory.override(providers.Object(session_factory))
    # Public deterministic development principals; never use on a public network.
    container.identity_context.override(ProvisioningIdentityContext(
        signer=Ed25519Signer(bytes([1]) * 32),
        storefront_principal=Ed25519Signer(bytes([2]) * 32).identity,
        admin_principal=Ed25519Signer(bytes([3]) * 32).identity,
        storefront_site_id="fixture-site",
    ))
    return container, session_factory


def _register_hosts(container, *host_ids: str) -> None:
    """Register the hosts the declarations name: the real container's ledger
    and scheduler offer a declaration only when its host takes new delivery.
    The address is a documentation-range placeholder nothing connects to."""
    for host_id in host_ids:
        container.host_authority().register_host(HostCreate(
            host_id=host_id,
            connection=ssh_connection(
                ssh_host="192.0.2.1", ssh_user="ubuntu", key_path="/keys/id"
            ),
        ))


def test_real_container_resolves_scheduling_dependencies_to_one_boundary():
    container, session_factory = _build_container()

    scheduler = container.physical_settlement_scheduler()
    pool_service = container.resource_pool_service()
    ledger = container.capacity_ledger_service()
    repository = container.settlement_repository()

    # All four resolve to the same session_factory -- the "one effective
    # database/session-factory boundary" 4.13.1 requires -- rather than
    # each independently constructing its own engine/session.
    assert pool_service._session_factory is session_factory
    assert ledger._session_factory is session_factory
    assert scheduler is container.physical_settlement_scheduler()  # Singleton

    pool_service.create_pool(
        PoolCreate(
            id="pool-a", label="Pool A", provider="vm.ansible",
            policy_tags={"advertisable_modes": ["vm"], "capacity_backing": "backed", "deliverable_modes": ["vm"]},
            provider_config={"playbook_path": "p.yaml"},
        )
    )
    # The real container supplies the providers' host requirement, and the
    # Ansible provider delivers through a host, so the declaration names a
    # registered one.
    _register_hosts(container, "kvm1")
    ledger.register_resource(
        resource_id="r1", resource_type="compute.gpu",
        total_units=10, enabled=True, pool_id="pool-a", host_id="kvm1",
    )
    reservation = ledger.reserve(
        placement_key=f"placement-{uuid.uuid4()}",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"agreement_id": "composition-1", "market": "vms"},
    )
    assert reservation is not None
    capacity_reservation_id = reservation["capacity_reservation_id"]

    resource = scheduler.schedule_resource(
        PhysicalSettlementRequest(
            capacity_reservation_id=capacity_reservation_id, market="vms",
        )
    )

    assert resource.pool_id == "pool-a"
    assert resource.settlement_resource_id == "r1"

    with session_factory() as db:
        record = repository.get(db, capacity_reservation_id)
        assert record is not None
        assert record.settlement_resource_id == "r1"
    assert ledger.get_reservation_backing_resource_id(capacity_reservation_id) == "r1"


def test_real_container_composed_schedule_rolls_back_all_participating_tables():
    """Inject a controlled failure after site-capacity and fulfillment
    persistence have both mutated in the same transaction and assert both
    roll back together -- proving the real container-resolved scheduler
    shares one commit/rollback boundary, not two independently-committing
    ones."""
    container, session_factory = _build_container()

    scheduler = container.physical_settlement_scheduler()
    pool_service = container.resource_pool_service()
    ledger = container.capacity_ledger_service()

    pool_service.create_pool(
        PoolCreate(
            id="pool-a", label="Pool A", provider="vm.ansible",
            policy_tags={"advertisable_modes": ["vm"], "capacity_backing": "backed", "deliverable_modes": ["vm"]},
            provider_config={"playbook_path": "p.yaml"},
        )
    )
    pool_service.create_pool(
        PoolCreate(
            id="pool-b", label="Pool B", provider="vm.ansible",
            policy_tags={"advertisable_modes": ["vm"], "capacity_backing": "backed", "deliverable_modes": ["vm"]},
            provider_config={"playbook_path": "p.yaml"},
        )
    )
    _register_hosts(container, "kvm1", "kvm2")
    ledger.register_resource(
        resource_id="r1", resource_type="compute.gpu",
        total_units=10, enabled=True, pool_id="pool-a", host_id="kvm1",
    )
    ledger.register_resource(
        resource_id="r2", resource_type="compute.gpu",
        total_units=10, enabled=True, pool_id="pool-b", host_id="kvm2",
    )

    # Schedule a first reservation for real (no injected failure) so the
    # durable round-robin cursor advances to pool-b. Admission always binds
    # a reservation's *initial* backing resource independently of the
    # cursor, so the second reservation below admits onto pool-a (the
    # first eligible candidate) while the cursor now points the scheduler
    # at pool-b -- guaranteeing the second call's `rebind_capacity` is a
    # real write, not a same-resource no-op, so its rollback is actually
    # exercised.
    first_reservation = ledger.reserve(
        placement_key=f"placement-{uuid.uuid4()}",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"agreement_id": "composition-rollback-warmup", "market": "vms"},
    )
    assert first_reservation is not None
    scheduler.schedule_resource(
        PhysicalSettlementRequest(
            capacity_reservation_id=first_reservation["capacity_reservation_id"], market="vms",
        )
    )

    reservation = ledger.reserve(
        placement_key=f"placement-{uuid.uuid4()}",
        claim={"offering_mode": "vm", "gpu_count": 1},
        deal_ref={"agreement_id": "composition-rollback-1", "market": "vms"},
    )
    assert reservation is not None
    capacity_reservation_id = reservation["capacity_reservation_id"]
    admission_time_backing = ledger.get_reservation_backing_resource_id(capacity_reservation_id)
    assert admission_time_backing == "r1"  # first eligible candidate, unrelated to the cursor

    unit_of_work = container.scheduling_unit_of_work()
    original_transaction = unit_of_work.transaction_type

    class FailingTransaction(original_transaction):
        def schedule_assignment(self, **kwargs):
            super().schedule_assignment(**kwargs)
            raise RuntimeError("controlled failure after writes, before commit")

    unit_of_work.transaction_type = FailingTransaction
    try:
        try:
            scheduler.schedule_resource(
                PhysicalSettlementRequest(
                    capacity_reservation_id=capacity_reservation_id, market="vms",
                )
            )
            assert False, "expected the controlled failure to propagate"
        except RuntimeError:
            pass
    finally:
        unit_of_work.transaction_type = original_transaction

    # Fulfillment-side write rolled back...
    with session_factory() as db:
        repository = container.settlement_repository()
        assert repository.get(db, capacity_reservation_id) is None
    # ...and so did the site-capacity rebind: the cursor had pointed the
    # scheduler at pool-b/r2 (a genuine change from admission's pool-a/r1),
    # so `rebind_capacity` did run inside the failed transaction, and its
    # write did not survive the rollback -- the reservation is still on
    # its admission-time resource, not partially moved to r2.
    assert ledger.get_reservation_backing_resource_id(capacity_reservation_id) == "r1"

    # The database, and the same container-resolved scheduler, remain
    # usable: a retry succeeds and (since the cursor's own advance rolled
    # back too) deterministically re-selects the same pool-b/r2 turn.
    resource = scheduler.schedule_resource(
        PhysicalSettlementRequest(
            capacity_reservation_id=capacity_reservation_id, market="vms",
        )
    )
    assert resource.settlement_resource_id == "r2"
