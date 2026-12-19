from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from datetime import timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

import injected_time
from dependency_injector import containers, providers
from eventing import EventService
from compute_provisioning.lease_lifecycle import LeaseLifecycleService
from compute_provisioning.executor_leases import ExecutorLeaseService
from compute_provisioning import JobExecutorTable
from compute_provisioning.hosts import ConnectionCodecs
from compute_provisioning.hosts.route_service import HostKeyProbe
from compute_provisioning.hosts.service import HostAuthority
from compute_provisioning.jobs.engine import JobEngine
from compute_provisioning.jobs.submission import JobSubmissionService
from compute_provisioning_ansible import (
    ANSIBLE_COMPONENT,
    SSH_CONNECTION_KIND,
    MockAnsibleRunner,
    SshConnectionCodec,
    ansible_readiness_component,
    probe_connectivity,
)
from compute_provisioning_ansible.probes import describe_host_pins, scan_host_key
from compute_provisioning_ansible.runner import AnsibleRunner
from compute_provisioning.endpoint_identity import EndpointIdentityRouteService
from compute_provisioning.leases import LeaseRouteService
from compute_provisioning.relays import (
    DEFAULT_GRANT_EXPIRY_GRACE,
    DEFAULT_PORT_REUSE_MARGIN,
    RelayDeliverableHosts,
    RelayExecutionResolver,
    RelayPortAllocator,
    RelayReconciliationSchedule,
    RelayService,
    relay_contribution,
    relay_host_connection_change_hooks,
    relay_host_pool_change_hooks,
)
from compute_provisioning.release import (
    FulfillmentReleaseExecutor,
    FulfillmentReleaseGuard,
    FulfillmentReleaseStatusPort,
    FulfillmentServiceTeardownPort,
)
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_resource_pools import ResourcePoolFacts, ResourcePoolService
from market_site.authority import LedgerSiteAuthority
from market_site.ledger import CapacityLedgerService

from bare_metal_provisioning_adapter.runtime import (
    DEFAULT_DELIVERY_DEADLINE as BARE_METAL_DEFAULT_DELIVERY_DEADLINE,
    HOST_REQUIREMENT as BARE_METAL_HOST_REQUIREMENT,
    OPERATOR_REPAIRABLE_FAILURES as BARE_METAL_REPAIRABLE_FAILURES,
    build_bare_metal_runtime,
)
from vm_provisioning_adapter.runtime import (
    DEFAULT_DELIVERY_DEADLINE as VM_DEFAULT_DELIVERY_DEADLINE,
    HOST_REQUIREMENT as VM_HOST_REQUIREMENT,
    build_vm_runtime,
)

from compute_provisioning_service.config import settings
from compute_provisioning_service.db.database import create_db_engine, create_session_factory
from compute_provisioning_service.identity import resolve_identity_context
from compute_provisioning.jobs.queue import AsyncJobQueue
from compute_provisioning import ReleaseEffects, TeardownRerunPolicy, compose_adapter_bundles
from compute_provisioning_service.services.deal_event_sink import (
    CAPACITY_RELEASED_CONSUMER,
    StorefrontPeer,
    capacity_released_consumer,
    storefront_peer_url,
)
from compute_provisioning_service.services.capacity_reservation_watchdog import CapacityReservationWatchdog
from compute_provisioning_service.services.fulfillment_convergence import FulfillmentConvergenceWatchdog
from compute_provisioning_service.services.job_retry import retry_policy_from
from compute_provisioning_service.services.system_status import (
    StatusComponentProvider,
    SystemStatusService,
)
from compute_provisioning_service.services.lease_watchdog import LeaseWatchdog
from compute_provisioning_service.services.operator_events import (
    EventDeliveryWorker,
    event_catalogue,
    event_pruner,
    event_recorder,
    event_runner,
    event_sink_consumer,
    events_settings,
)
from compute_provisioning_service.services.lease_end_reports import (
    LEASE_END_REPORT_CONSUMER,
    LeaseEndReports,
    lease_end_report_consumer,
)
from compute_provisioning_service.services.principal_authority import (
    SqlAlchemyProvisioningPrincipalAuthority,
)
from market_fulfillment import (
    PhysicalSettlementScheduler,
    SettlementRepository,
    SqlAlchemySchedulingUnitOfWork,
    FulfillmentOrchestrator,
    SqlAlchemyFulfillmentUnitOfWork,
)



logger = logging.getLogger(__name__)


def _resolved_job_queue():
    if resolved_job_queue is None:
        raise RuntimeError("Job queue is not initialised")
    return resolved_job_queue


class DeferredFulfillmentTeardownPort:
    """Cycle-safe narrow port bound once the fulfillment service is composed.

    Every call goes through ``FulfillmentServiceTeardownPort``, so the bound
    service is compensated or torn down by the one compute-owned rule.
    """

    def __init__(self) -> None:
        self._service = None
        self._port = FulfillmentServiceTeardownPort(self._require_service)

    def bind(self, service) -> None:
        if self._service is not None and self._service is not service:
            raise RuntimeError("fulfillment teardown port is already bound")
        self._service = service

    def _require_service(self):
        if self._service is None:
            raise RuntimeError("fulfillment teardown port is not bound")
        return self._service

    async def begin_teardown(self, fulfillment_id: str) -> str:
        return await self._port.begin_teardown(fulfillment_id)

    def get_status(self, fulfillment_id: str):
        return self._port.get_status(fulfillment_id)


def _make_engine():
    return create_db_engine(settings.database_url, settings.is_sqlite)


def _make_session_factory(engine):
    return create_session_factory(engine)


def _runtime_value(runtime, name):
    return getattr(runtime, name)



def _adapter_bundle(runtime):
    return runtime.adapter_bundle()


def _make_status_components(job_executors, host_authority, connection_codecs):
    """The readiness components status reports, each built by its implementation.

    The Ansible implementation reports on every executor it built, whichever
    domain contributed it, and on each enabled host's connection as execution
    would read it: through the host authority's internal read, which carries
    each protected envelope, and the ``ssh`` codec execution decrypts with.
    """
    ssh_codec = connection_codecs.codec(SSH_CONNECTION_KIND)

    def ansible():
        return ansible_readiness_component(
            executors_by_offering_mode=job_executors.executors_by_offering_mode(),
            execution_hosts=lambda: host_authority.execution_hosts(enabled_only=True),
            ssh_codec=ssh_codec,
        )

    return (StatusComponentProvider(name=ANSIBLE_COMPONENT, collect=ansible),)


def _inventory_views(composed_adapters):
    return composed_adapters.inventory_views


def _merge_provider_declarations(what: str, *declarations: Mapping[str, Any]) -> Mapping[str, Any]:
    """One provider -> value map from each adapter package's static declaration.

    The adapters' declarations are static because the ledger exists before any
    provider instance does. A provider declaring one thing twice is refused, as
    no order between the adapters says which declaration holds.
    """
    merged: dict[str, Any] = {}
    for declaration in declarations:
        for provider, value in declaration.items():
            if provider in merged:
                raise ValueError(f"provider {provider!r} declares its {what} twice")
            merged[provider] = value
    return MappingProxyType(merged)


def _merge_host_requirements(*requirements: Mapping[str, bool]) -> Mapping[str, bool]:
    """One provider -> needs-host map for the ledger, scheduler, and composition.

    Composition refuses to start if the result disagrees with the providers it
    registers.
    """
    return _merge_provider_declarations("host requirement", *requirements)


def _merge_delivery_deadlines(*defaults: Mapping[str, int]) -> Mapping[str, int]:
    """One provider -> default delivery deadline map for the pool-facts reader.

    The ledger's ceiling on a commit and the projected value a storefront caps
    its term at both resolve through it, so the two cannot disagree.
    """
    return _merge_provider_declarations("default delivery deadline", *defaults)


def _make_connection_codecs(cfg) -> ConnectionCodecs:
    """Every connection kind this service reaches hosts by.

    The ``ssh`` codec is the Ansible implementation's, protecting a submitted
    key with the service's decryption key.
    """
    return ConnectionCodecs([SshConnectionCodec(cfg.ssh_decryption_key)])


def host_pool_change_hooks(codecs: ConnectionCodecs) -> tuple:
    """Every check a host's pool change runs, over the host authority's codecs.

    The relays' checks are the only ones; they read a host's connection
    address through the same codecs the authority stores connections with.
    """
    return relay_host_pool_change_hooks(codecs)


def host_connection_change_hooks(codecs: ConnectionCodecs) -> tuple:
    """Every check a placed host's new connection runs, over the same codecs."""
    return relay_host_connection_change_hooks(codecs)


def _make_host_authority(session_factory, codecs):
    """The one host authority, built before any runtime is."""
    return HostAuthority(
        session_factory,
        codecs=codecs,
        pool_change_hooks=host_pool_change_hooks(codecs),
        connection_change_hooks=host_connection_change_hooks(codecs),
        pin_fields={SshConnectionCodec.kind: "host_keys"},
    )


def _make_relay_port_allocator(session_factory, cfg) -> RelayPortAllocator:
    """The one allocator, with the grant expiry grace and the port reuse margin."""
    return RelayPortAllocator(
        session_factory,
        grant_expiry_grace=timedelta(
            seconds=float(
                getattr(
                    cfg,
                    "relay_grant_expiry_grace_seconds",
                    DEFAULT_GRANT_EXPIRY_GRACE.total_seconds(),
                )
            )
        ),
        reuse_margin=timedelta(
            seconds=float(
                getattr(
                    cfg,
                    "relay_port_reuse_margin_seconds",
                    DEFAULT_PORT_REUSE_MARGIN.total_seconds(),
                )
            )
        ),
    )


def _mock_profile_active() -> bool:
    profiles = os.environ.get("ACTIVE_PROFILES", "")
    return "mock" in {profile.strip() for profile in profiles.split(",")}


def _probe_only(playbook) -> str:
    raise RuntimeError("the connectivity probe runner runs no playbook")


def _make_probe_runner(cfg):
    """The runner connectivity probes use, belonging to no domain.

    The real Ansible runner, or under the mock profile the mock, whose every
    registered host is reachable. It probes; it never runs a playbook.
    """
    if _mock_profile_active():
        return MockAnsibleRunner(default_output=_probe_only)
    return AnsibleRunner(cfg)


def _make_connectivity_probes(runner, host_authority) -> Mapping[str, Any]:
    """Each connection kind's probe; the Ansible implementation probes ``ssh``."""

    async def probe_ssh(host):
        return await probe_connectivity(
            runner, host, adopt_host_key=host_authority.adopt_host_key
        )

    return MappingProxyType({SSH_CONNECTION_KIND: probe_ssh})


def _make_host_key_probes(runner) -> Mapping[str, HostKeyProbe]:
    if issubclass(type(runner), AnsibleRunner):
        return MappingProxyType({
            SSH_CONNECTION_KIND: HostKeyProbe(describe_pins=describe_host_pins, scan=scan_host_key)
        })
    return MappingProxyType({})


def _make_job_engine(session_factory, job_executors, host_authority, cfg, recorder):
    """The one job authority every domain submits to and every route reads.

    It records its jobs' operator events through the service's recorder; a
    teardown held for a class an operator repairs is reported for the classes
    the domains raise.
    """
    return JobEngine(
        session_factory,
        executors=job_executors,
        host_lookup=host_authority.lookup,
        retry_policy=retry_policy_from(cfg),
        event_recorder=recorder,
        held_failure_classes=BARE_METAL_REPAIRABLE_FAILURES,
    )


def _make_event_service(session_factory):
    return EventService(session_factory, clock=injected_time.now_datetime)


def _make_event_delivery_worker(consumers, pruner, settings):
    return EventDeliveryWorker(
        consumers, pruner, interval_seconds=settings.delivery_interval_seconds
    )


def _make_storefront_peers(cfg, identity, principal_authority) -> tuple[StorefrontPeer, ...]:
    """The configured storefront, once for each of its two consumers: a
    consumer's cycles run one at a time, while the two consumers' may run
    together, so neither shares the other's client."""
    url = storefront_peer_url(cfg)
    return tuple(StorefrontPeer(url, identity, principal_authority) for _ in range(2))


def _make_storefront_consumers(session_factory, peers, identity):
    """The storefront peer's consumers, each over its own peer: its signed
    lease-end reports and its capacity-released callbacks, held under this
    process's runner name."""
    runner = event_runner(identity.storefront_site_id)
    reports, callbacks = peers
    return (
        lease_end_report_consumer(session_factory, reports, runner=runner),
        capacity_released_consumer(session_factory, callbacks, runner=runner),
    )


#: The consumers a lease's transitions record for: the storefront peer's.
STOREFRONT_CONSUMERS = (LEASE_END_REPORT_CONSUMER, CAPACITY_RELEASED_CONSUMER)


def _make_teardown_rerun_policy(cfg) -> TeardownRerunPolicy:
    """The one rerun policy both domains' providers dispatch by and the release
    status reads, so whether a rerun is pending is judged alike by both.

    Spaced by the job retry policy. A negative ``teardown_rerun_limit`` is
    refused, naming the setting; startup composes the providers and the
    release status, so the refusal stops the service.
    """
    return TeardownRerunPolicy(
        teardown_rerun_limit=int(cfg.teardown_rerun_limit),
        retry_policy=retry_policy_from(cfg),
    )


def _make_release_effects():
    """The one registry of what domains return with a reservation's capacity.

    Created empty, filled and frozen by adapter composition, and run by the
    site ledger in every transaction that releases capacity.
    """
    return ReleaseEffects()


def _relay_bundle(session_factory, cfg, relay_service, port_allocator):
    """The relays' release effect, definitions document, and reconciliation,
    registered once for every domain a relay carries.

    The document is read from ``relay_definitions_path`` when one is mounted;
    the reconciliation runs unless ``relay_port_reconciliation_enabled`` turns
    it off.
    """
    raw_path = str(getattr(cfg, "relay_definitions_path", "") or "").strip()
    if bool(getattr(cfg, "relay_port_reconciliation_enabled", True)):
        reconciliation = RelayReconciliationSchedule(
            poll_interval_seconds=float(
                getattr(cfg, "relay_port_reconciliation_poll_interval_seconds", 300)
            ),
            grace_seconds=float(getattr(cfg, "relay_port_reconciliation_grace_seconds", 3600)),
        )
    else:
        logger.info(
            "Relay port reconciliation disabled (relay_port_reconciliation_enabled=false)"
        )
        reconciliation = None
    return relay_contribution(
        session_factory=session_factory,
        settings=cfg,
        relay_service=relay_service,
        port_allocator=port_allocator,
        definitions_path=Path(raw_path).resolve() if raw_path else None,
        reconciliation=reconciliation,
    )


def _compose_adapters(
    relay_bundle,
    vm_bundle,
    bare_metal_bundle,
    host_requirement,
    job_executors,
    release_effects,
):
    return compose_adapter_bundles(
        [relay_bundle, vm_bundle, bare_metal_bundle],
        host_requirement=host_requirement,
        job_executors=job_executors,
        release_effects=release_effects,
    )


def _provider_registry(composed_adapters):
    return composed_adapters.provider_registry


def _pool_config_handlers(composed_adapters):
    return dict(composed_adapters.pool_config_handlers)


def _make_lease_lifecycle(
    cfg,
    site_authority,
    release_executor,
    release_status,
    event_delivery_worker,
    jobs,
):
    """The lease lifecycle, delivering what its transitions record for the
    storefront through the event delivery worker before each command returns,
    unless the worker is paused, when the worker's next cycle delivers it."""
    return LeaseLifecycleService(
        cfg,
        site_authority,
        release_executor=release_executor,
        release_status=release_status,
        deliver_events=lambda: event_delivery_worker.deliver(*STOREFRONT_CONSUMERS),
        jobs=jobs,
    )


class Container(containers.DeclarativeContainer):
    """Application-level DI container.

    The ``job_queue`` Resource provider is intentionally absent: ``AsyncJobQueue``
    is a plain synchronous object (no async initialiser needed) and is
    instantiated directly in the FastAPI lifespan after ``init_resources()``.
    This avoids the ``asyncio.get_event_loop()`` issue that affects async
    Resource providers inside AnyIO worker threads.
    """

    # ------------------------------------------------------------------
    # Config
    # ------------------------------------------------------------------
    config = providers.Object(settings)

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------
    db_engine = providers.Singleton(_make_engine)

    session_factory = providers.Singleton(
        _make_session_factory,
        engine=db_engine,
    )

    identity_context = providers.Singleton(
        resolve_identity_context,
        settings=config,
    )

    # The admission core's replay store, over the service's own database. A
    # file-backed SQLite engine opens a connection per checkout, so a replay
    # step's transaction never interleaves with a request's session.
    authenticated_request_replay_store = providers.Singleton(
        sqlalchemy_replay_store,
        engine=db_engine,
    )

    # ------------------------------------------------------------------
    # Domain runtimes are loaded through adapter entry points. Generic
    # composition never imports concrete request/action/provider models.
    # ------------------------------------------------------------------

    # Declared ahead of the ledger: the release guard the ledger consults on
    # every capacity reclaim reads the fulfillment aggregate through it.
    # market_site defines the guard protocol but cannot import
    # market_fulfillment to implement it.
    settlement_repository = providers.Singleton(SettlementRepository)

    fulfillment_teardown_port = providers.Singleton(DeferredFulfillmentTeardownPort)

    # Declared ahead of the ledger, which runs it whenever it releases capacity.
    release_effects = providers.Singleton(_make_release_effects)

    # The service's eventing system. One recorder, shared by the site ledger,
    # the job engine and, through the site's release-failure transition, the
    # lease lifecycle, records every kind in the transaction of the change it
    # reports, a lease end's signed report with it; the delivery worker
    # delivers, through the event-sink consumer and the storefront peer's two,
    # and prunes.
    events_settings = providers.Singleton(events_settings, cfg=config)
    event_catalogue = providers.Singleton(
        event_catalogue, signer=identity_context.provided.signer
    )
    event_recorder = providers.Singleton(
        event_recorder,
        catalogue=event_catalogue,
        instance=identity_context.provided.storefront_site_id,
    )
    event_sink_consumer = providers.Singleton(
        event_sink_consumer,
        session_factory=session_factory,
        catalogue=event_catalogue,
        settings=events_settings,
        signer=identity_context.provided.signer,
        instance=identity_context.provided.storefront_site_id,
    )
    event_pruner = providers.Singleton(
        event_pruner,
        session_factory=session_factory,
        catalogue=event_catalogue,
        settings=events_settings,
    )
    principal_authority = providers.Singleton(
        SqlAlchemyProvisioningPrincipalAuthority,
        session_factory=session_factory,
        bootstrap=identity_context,
    )
    storefront_peers = providers.Singleton(
        _make_storefront_peers,
        cfg=config,
        identity=identity_context,
        principal_authority=principal_authority,
    )
    storefront_consumers = providers.Singleton(
        _make_storefront_consumers,
        session_factory=session_factory,
        peers=storefront_peers,
        identity=identity_context,
    )
    event_delivery_worker = providers.Singleton(
        _make_event_delivery_worker,
        consumers=providers.Callable(
            lambda sinks, storefront: (sinks, *storefront),
            event_sink_consumer,
            storefront_consumers,
        ),
        pruner=event_pruner,
        settings=events_settings,
    )
    event_service = providers.Singleton(_make_event_service, session_factory=session_factory)

    host_requirement = providers.Object(
        _merge_host_requirements(VM_HOST_REQUIREMENT, BARE_METAL_HOST_REQUIREMENT)
    )

    delivery_deadlines = providers.Object(
        _merge_delivery_deadlines(
            VM_DEFAULT_DELIVERY_DEADLINE, BARE_METAL_DEFAULT_DELIVERY_DEADLINE
        )
    )

    lease_end_reports = providers.Singleton(LeaseEndReports, session_factory=session_factory)

    connection_codecs = providers.Singleton(_make_connection_codecs, cfg=config)

    host_authority = providers.Singleton(
        _make_host_authority,
        session_factory=session_factory,
        codecs=connection_codecs,
    )

    # Declared ahead of the ledger and the scheduling unit of work: both read
    # this report of the hosts taking new delivery, the same object, in the
    # session that decides. It is the host authority's, less the hosts of every
    # pool on a disabled relay, so a relay's drain keeps new deliveries off it.
    deliverable_hosts = providers.Singleton(
        RelayDeliverableHosts,
        hosts=host_authority,
    )

    # The site ledger reads every pool fact through this reader, which resolves
    # each pool's provider against the merged host requirement the scheduler
    # applies too, so admission and placement judge a pool's need for a host
    # alike, and each pool's delivery deadline against the providers' merged
    # defaults.
    pool_facts = providers.Singleton(
        ResourcePoolFacts,
        host_requirement=host_requirement,
        delivery_deadlines=delivery_deadlines,
    )

    capacity_ledger_service = providers.Singleton(
        CapacityLedgerService,
        session_factory=session_factory,
        pool_facts=pool_facts,
        deliverable_hosts=deliverable_hosts,
        # "gpu_count" is this domain's alias for the generic "units" claim
        # key and the dimension its legacy scalar mirrors — kept explicit here
        # rather than hardcoded in kit/site so the ledger stays domain-neutral.
        unit_claim_keys=("units", "gpu_count"),
        mirror_dimension="gpu_count",
        # Capacity returns only on fulfillment's proof that nothing remains
        # delivered, whoever asks the site to free it.
        release_guard=providers.Singleton(
            FulfillmentReleaseGuard,
            settlement_repository=settlement_repository,
        ),
        release_effect=release_effects,
        site_id=identity_context.provided.storefront_site_id,
        event_recorder=event_recorder,
    )

    # Filled and frozen by adapter composition; the job engine resolves each
    # job's executor through it.
    job_executor_table = providers.Singleton(JobExecutorTable)

    probe_runner = providers.Singleton(_make_probe_runner, cfg=config)

    connectivity_probes = providers.Singleton(
        _make_connectivity_probes, runner=probe_runner, host_authority=host_authority
    )
    host_key_probes = providers.Singleton(_make_host_key_probes, runner=probe_runner)

    job_engine = providers.Singleton(
        _make_job_engine,
        session_factory=session_factory,
        job_executors=job_executor_table,
        host_authority=host_authority,
        cfg=config,
        recorder=event_recorder,
    )

    teardown_rerun_policy = providers.Singleton(_make_teardown_rerun_policy, cfg=config)

    # Every job, a fulfillment's or an operator's, is submitted through this.
    job_submission = providers.Singleton(
        JobSubmissionService,
        engine=job_engine,
        hosts=host_authority,
        job_queue_provider=providers.Object(_resolved_job_queue),
    )

    # The family's relays: one allocator every domain leases relay ports
    # through, the administration the relay routes serve, and the resolver
    # that fills a relay's address and token into a job as it runs.
    relay_port_allocator = providers.Singleton(
        _make_relay_port_allocator, session_factory=session_factory, cfg=config
    )
    relay_service = providers.Singleton(
        RelayService,
        session_factory=session_factory,
        settings=config,
        connection_codecs=connection_codecs,
    )
    relay_execution_resolver = providers.Singleton(
        RelayExecutionResolver, session_factory=session_factory, settings=config
    )

    vm_runtime = providers.Singleton(
        build_vm_runtime,
        config=config,
        session_factory=session_factory,
        job_queue_provider=providers.Object(_resolved_job_queue),
        host_authority=host_authority,
        job_engine=job_engine,
        job_submission=job_submission,
        relay_port_allocator=relay_port_allocator,
        relay_resolver=relay_execution_resolver,
        connection_codecs=connection_codecs,
        teardown_rerun_policy=teardown_rerun_policy,
    )

    ansible_service = providers.Callable(
        _runtime_value,
        runtime=vm_runtime,
        name=providers.Object("ansible_service"),
    )
    ansible_pool_config_handler = providers.Callable(
        _runtime_value,
        runtime=vm_runtime,
        name=providers.Object("pool_config_handler"),
    )
    vm_operations_service = providers.Callable(
        _runtime_value,
        runtime=vm_runtime,
        name=providers.Object("vm_operations_service"),
    )
    host_operations_service = providers.Callable(
        _runtime_value,
        runtime=vm_runtime,
        name=providers.Object("host_operations_service"),
    )

    site_authority = providers.Singleton(
        LedgerSiteAuthority,
        ledger=capacity_ledger_service,
    )

    bare_metal_runtime = providers.Singleton(
        build_bare_metal_runtime,
        adopt_host_key=providers.Callable(_runtime_value, runtime=host_authority,
                                         name=providers.Object("adopt_host_key")),
        relay_port_allocator=relay_port_allocator,
        relay_resolver=relay_execution_resolver,
        connection_codecs=connection_codecs,
        job_engine=job_engine,
        job_submission=job_submission,
        config=config,
        teardown_rerun_policy=teardown_rerun_policy,
    )
    bare_metal_mock_executor = providers.Callable(
        _runtime_value,
        runtime=bare_metal_runtime,
        name=providers.Object("mock_executor"),
    )

    vm_adapter_bundle = providers.Singleton(_adapter_bundle, runtime=vm_runtime)

    bare_metal_adapter_bundle = providers.Singleton(
        _adapter_bundle, runtime=bare_metal_runtime
    )

    relay_adapter_bundle = providers.Singleton(
        _relay_bundle,
        session_factory=session_factory,
        cfg=config,
        relay_service=relay_service,
        port_allocator=relay_port_allocator,
    )

    composed_adapters = providers.Singleton(
        _compose_adapters,
        relay_bundle=relay_adapter_bundle,
        vm_bundle=vm_adapter_bundle,
        bare_metal_bundle=bare_metal_adapter_bundle,
        host_requirement=host_requirement,
        job_executors=job_executor_table,
        release_effects=release_effects,
    )

    inventory_views = providers.Singleton(
        _inventory_views,
        composed_adapters=composed_adapters,
    )

    composed_pool_config_handlers = providers.Singleton(
        _pool_config_handlers,
        composed_adapters=composed_adapters,
    )
    resource_pool_service = providers.Singleton(
        ResourcePoolService,
        session_factory=session_factory,
        handlers=composed_pool_config_handlers,
    )

    scheduling_unit_of_work = providers.Singleton(
        SqlAlchemySchedulingUnitOfWork,
        session_factory=session_factory,
        pool_service=resource_pool_service,
        capacity_ledger=capacity_ledger_service,
        repository=settlement_repository,
        deliverable_hosts=deliverable_hosts,
    )

    physical_settlement_scheduler = providers.Singleton(
        PhysicalSettlementScheduler,
        pool_service=resource_pool_service,
        capacity_ledger=capacity_ledger_service,
        session_factory=session_factory,
        # PhysicalSettlementScheduler does not silently default
        # resource_kind to "compute.gpu" -- the VM composition root
        # supplies it explicitly here to keep existing scheduling behavior
        # unchanged.
        default_resource_kind="compute.gpu",
        repository=settlement_repository,
        unit_of_work=scheduling_unit_of_work,
        host_requirement=host_requirement,
    )

    # ------------------------------------------------------------------
    # Fulfillment orchestration takes an already-selected SettlementResource as
    # input and never calls the scheduler itself.
    # ------------------------------------------------------------------
    capacity_reservation_watchdog = providers.Singleton(
        CapacityReservationWatchdog,
        capacity_ledger_service=capacity_ledger_service,
        settings=config,
    )

    executor_lease_service = providers.Singleton(
        ExecutorLeaseService,
        site_authority=site_authority,
    )

    provider_registry = providers.Singleton(
        _provider_registry,
        composed_adapters=composed_adapters,
    )

    release_executor = providers.Singleton(
        FulfillmentReleaseExecutor,
        settlement_repository=settlement_repository,
        session_factory=session_factory,
        teardown_port=fulfillment_teardown_port,
    )

    release_status = providers.Singleton(
        FulfillmentReleaseStatusPort,
        settlement_repository=settlement_repository,
        session_factory=session_factory,
        rerun_policy=teardown_rerun_policy,
        jobs=job_engine,
    )

    fulfillment_unit_of_work = providers.Singleton(
        SqlAlchemyFulfillmentUnitOfWork,
        session_factory=session_factory,
        pool_service=resource_pool_service,
        repository=settlement_repository,
        # So dispatch acknowledgement can record the provider's create-job
        # handle on the reservation, the same ledger the scheduling unit of
        # work above already holds.
        capacity_ledger=capacity_ledger_service,
    )

    fulfillment_service = providers.Singleton(
        FulfillmentOrchestrator,
        provider_registry=provider_registry,
        unit_of_work=fulfillment_unit_of_work,
    )

    lease_lifecycle_service = providers.Singleton(
        _make_lease_lifecycle,
        cfg=config,
        site_authority=site_authority,
        release_executor=release_executor,
        release_status=release_status,
        event_delivery_worker=event_delivery_worker,
        jobs=job_engine,
    )

    lease_route_service = providers.Singleton(
        LeaseRouteService,
        leases=executor_lease_service,
        lifecycle=lease_lifecycle_service,
        reports=lease_end_reports.provided.read,
    )

    endpoint_identity_route_service = providers.Singleton(
        EndpointIdentityRouteService,
        fulfillments=fulfillment_service,
        reservations=site_authority,
        identities=job_engine,
    )

    lease_watchdog = providers.Singleton(
        LeaseWatchdog,
        lease_lifecycle_service=lease_lifecycle_service,
        settings=config,
    )

    fulfillment_convergence_watchdog = providers.Singleton(
        FulfillmentConvergenceWatchdog,
        session_factory=session_factory,
        repository=settlement_repository,
        provider_registry=provider_registry,
        settings=config,
        capacity_ledger=capacity_ledger_service,
    )

    status_components = providers.Singleton(
        _make_status_components,
        job_executors=job_executor_table,
        host_authority=host_authority,
        connection_codecs=connection_codecs,
    )

    system_status_service = providers.Singleton(
        SystemStatusService,
        settings=config,
        session_factory=session_factory,
        job_queue_provider=providers.Object(_resolved_job_queue),
        lease_lifecycle=lease_lifecycle_service,
        job_executors=job_executor_table,
        components=status_components,
        # The startup step's own signer: the credential file is read once, and a
        # status read never reopens it.
        identity_resolver=identity_context.provider,
        event_delivery=event_delivery_worker,
        capacity_reservation_watchdog=capacity_reservation_watchdog,
    )


# Shared container instance — imported by main.py and all controllers.
container = Container()

# ---------------------------------------------------------------------------
# Resolved service instances.
# Populated once during FastAPI lifespan startup.
# Controllers reference these via Depends(lambda: resolved_X) so that
# dependency-injector's provider machinery is never invoked on the request
# path — avoiding asyncio.get_event_loop() calls inside AnyIO worker threads.
# ---------------------------------------------------------------------------
from sqlalchemy.orm import sessionmaker, Session  # noqa: E402

resolved_job_engine: "JobEngine | None" = None
resolved_session_factory: "sessionmaker[Session] | None" = None
resolved_ansible_service: Any | None = None
resolved_job_queue: "AsyncJobQueue | None" = None
resolved_system_status_service: "SystemStatusService | None" = None
resolved_inventory_views: Any | None = None
resolved_definition_documents: "tuple[Any, ...] | None" = None
resolved_background_tasks: "tuple[Any, ...] | None" = None
resolved_host_authority: "HostAuthority | None" = None
resolved_connectivity_probes: Mapping[str, Any] | None = None
resolved_host_key_probes: Mapping[str, HostKeyProbe] | None = None
resolved_vm_operations_service: Any | None = None
resolved_host_operations_service: Any | None = None
resolved_lease_lifecycle_service: "LeaseLifecycleService | None" = None
resolved_lease_watchdog: "LeaseWatchdog | None" = None
resolved_fulfillment_convergence_watchdog: "FulfillmentConvergenceWatchdog | None" = None
resolved_capacity_ledger_service: "CapacityLedgerService | None" = None
resolved_bare_metal_mock_executor: Any | None = None
resolved_executor_lease_service: "ExecutorLeaseService | None" = None
resolved_lease_route_service: "LeaseRouteService | None" = None
resolved_resource_pool_service: "ResourcePoolService | None" = None
resolved_relay_service: Any | None = None
resolved_physical_settlement_scheduler: "PhysicalSettlementScheduler | None" = None
resolved_fulfillment_service: "FulfillmentOrchestrator | None" = None
resolved_endpoint_identity_route_service: "EndpointIdentityRouteService | None" = None
resolved_capacity_reservation_watchdog: "CapacityReservationWatchdog | None" = None
resolved_event_delivery_worker: "EventDeliveryWorker | None" = None
resolved_event_service: "EventService | None" = None
