"""
Integration test fixtures.

Starts the full FastAPI application with:
  - A real file-backed SQLite database (fresh per test)
  - A real AsyncJobQueue (fresh per test, with on_job_started seam)
  - Signed Ed25519 storefront/admin transports with authority-pinned responses
  - The admission core's replay store over the test's own database

Pattern for exercising the background job loop without sleeps
-------------------------------------------------------------
AsyncJobQueue accepts an ``on_job_started`` callback that fires synchronously
inside the dispatch loop the moment a job_id is dequeued.  Tests inject an
asyncio.Event via this seam and await it instead of sleeping:

    job_dispatched = asyncio.Event()
    # ... fixture injects the event ...
    response = await client.post("/api/v1/hosts/kvm1/vms/", json={...})
    await job_dispatched.wait()   # no sleep — fires exactly once per job
    # Now safe to inspect DB, assert on result, etc.

See Architecture.md — Testing Strategy — Integration Tests for the full
rationale.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import injected_time
import pytest
import pytest_asyncio
from arkhai_bare_metal import (
    BARE_METAL_ACCESS_ACTIONS,
    BARE_METAL_MOCK_OPERATION_PREFIX,
    BARE_METAL_MOCK_ROUTE_PREFIX,
)
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy.orm import Session, sessionmaker
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    RequestBinding,
    Signer,
    TrustedIdentitySet,
    sign_market_request,
    verify_market_response,
)

from compute_provisioning_service import container as _container_module
from vm_provisioning_adapter.bundle import VM_JOB_ACTIONS, build_vm_adapter_bundle
from compute_provisioning.relays import (
    RelayDeliverableHosts,
    RelayExecutionResolver,
    RelayService,
)
from compute_provisioning import JobExecutorTable, compose_adapter_bundles
from vm_provisioning_adapter.services.vm_fulfillment_plan import VmFulfillmentPlan
from vm_provisioning_adapter.services.vm_operations_service import VmOperationsService
from compute_provisioning.executor_leases import ExecutorLeaseService
from compute_provisioning.jobs.submission import JobSubmissionService
from compute_provisioning.job_fulfillment import JobFulfillmentProvider
from compute_provisioning.leases import LeaseRouteService
from compute_provisioning.release import (
    FulfillmentReleaseExecutor,
    FulfillmentReleaseGuard,
    FulfillmentReleaseStatusPort,
    FulfillmentServiceTeardownPort,
)
from market_fulfillment import (
    FulfillmentOrchestrator,
    PhysicalSettlementScheduler,
    SettlementRepository,
    SqlAlchemyFulfillmentUnitOfWork,
    SqlAlchemySchedulingUnitOfWork,
)
from vm_provisioning_operator import VM_MOCK_ROUTE_MOUNT, VmOperatorClient
from bare_metal_provisioning_adapter.codec import BareMetalAnsibleCodec
from bare_metal_provisioning_adapter.services.bare_metal_fulfillment_plan import (
    BareMetalFulfillmentPlan,
)
from bare_metal_provisioning_adapter.bundle import build_bare_metal_adapter_bundle
from bare_metal_provisioning_adapter.services.bare_metal_pool_config_handler import (
    BareMetalPoolConfigHandler,
)
from compute_provisioning_service.db.database import (
    create_db_engine,
    create_session_factory,
    migrate_database,
)

from compute_provisioning_ansible.host_import import AnsibleHostImportClient
from compute_provisioning_client import ComputeProvisioningClient, MockRuleClient
from market_resource_pools import ResourcePoolFacts
from market_resource_pools_client import ResourcePoolClient
from market_site_client import SiteCapacityAdminClient, SiteCapacityClient
from compute_provisioning_contracts import (
    ConnectivityResult,
    ProvisioningRouteMethodNotAllowed,
    ProvisioningRouteNotFound,
    ProvisioningRouteResourceUnbound,
    MockJobEvaluation,
    MockRouteMount,
    MockRuleAdded,
    MockRuleCreate,
    MockRuleDeleted,
    MockRuleResumed,
    MockRuleView,
)
from compute_provisioning_service.identity import ProvisioningIdentityContext
from compute_provisioning_service.services.lease_end_reports import LeaseEndReports
from compute_provisioning_service.services.capacity_reservation_watchdog import (
    CapacityReservationWatchdog,
)
from compute_provisioning_service.services.deal_event_sink import StorefrontPeer
from compute_provisioning_service.services.fulfillment_convergence import (
    FulfillmentConvergenceWatchdog,
)
from compute_provisioning_service.services.principal_authority import (
    SqlAlchemyProvisioningPrincipalAuthority,
)
from compute_provisioning_service.services.operator_events import (
    EventsSettings,
    event_catalogue,
    event_pruner,
    event_recorder,
    event_sink_consumer,
)

from .storefront_peer_double import StorefrontPeerDouble


# A deterministic development Fernet key (32 zero bytes) for this test suite
# only; it protects nothing and must never be used on any real deployment.
TEST_CONNECTION_KEY = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
SERVICE_SIGNER = Ed25519Signer(b"\x11" * 32)
STOREFRONT_SIGNER = Ed25519Signer(b"\x12" * 32)
ADMIN_SIGNER = Ed25519Signer(b"\x13" * 32)
SERVICE_AUTHORITIES = TrustedIdentitySet(
    identities=(SERVICE_SIGNER.identity,)
)



@dataclass(frozen=True)
class ProvisioningClients:
    """The canonical typed clients for every owner whose routes the service serves.

    Each signs as the administrator and verifies the service's signed responses.
    ``family`` is the compute family's client, and the domain, implementation,
    and pool clients wrap its transport; the site clients sign the site's
    capacity routes from the site's own contracts.
    """

    family: ComputeProvisioningClient
    vm: VmOperatorClient
    pools: ResourcePoolClient
    host_import: AnsibleHostImportClient
    site: SiteCapacityClient
    site_admin: SiteCapacityAdminClient

def provisioning_clients(transport) -> ProvisioningClients:
    """Every canonical client over one in-process transport, signed as admin."""

    family = ComputeProvisioningClient(
        "http://test",
        signer=ADMIN_SIGNER,
        caller_role="admin",
        expected_authorities=SERVICE_AUTHORITIES,
        transport=transport,
    )
    return ProvisioningClients(
        family=family,
        vm=VmOperatorClient(family),
        pools=ResourcePoolClient(family),
        host_import=AnsibleHostImportClient(family),
        site=SiteCapacityClient(
            "http://test", ADMIN_SIGNER, SERVICE_AUTHORITIES, transport=transport, caller_role="admin"
        ),
        site_admin=SiteCapacityAdminClient(
            "http://test", ADMIN_SIGNER, SERVICE_AUTHORITIES, transport=transport, caller_role="admin"
        ),
    )

# The requests the harness's signing transport sends as they are.
_UNAUTHENTICATED_PATHS = frozenset({"/health", "/docs", "/openapi.json", "/redoc"})
# A raw request carrying this header is sent unsigned, the header removed: a
# rejection-path test of a request with no request identity.
UNSIGNED_MARKER = "X-Test-Unsigned"


def _install_signed_asgi_transport(monkeypatch) -> None:
    """Sign a test's raw request under the version 3 profile, as its route requires.

    Each raw request is signed as the role its route requires -- the
    administrator, or the storefront for a route admitting the seller first --
    over the exact query and body bytes sent, naming the service as its
    audience, with the operation and target its route binds. A request already
    carrying a ``Signature`` field (one a typed client signed, or a test's own),
    one to an unauthenticated path, one marked ``X-Test-Unsigned``, and one no
    route serves are sent as they are.
    """

    original = ASGITransport.handle_async_request

    async def signed(self, request):
        if request.headers.pop(UNSIGNED_MARKER, None) is not None:
            return await original(self, request)
        if request.url.path in _UNAUTHENTICATED_PATHS or "signature" in request.headers:
            return await original(self, request)
        raw = await request.aread()
        content_type = request.headers.get("content-type", "").split(";", 1)[0]
        document = None
        if raw and (content_type == "application/json" or content_type.endswith("+json")):
            document = json.loads(raw)
        try:
            route, resource = provisioning_route_table.resolve(
                request.method, request.url.path, document
            )
        except (
            ProvisioningRouteNotFound,
            ProvisioningRouteMethodNotAllowed,
            ProvisioningRouteResourceUnbound,
        ):
            return await original(self, request)
        signer = ADMIN_SIGNER if route.required_role == "admin" else STOREFRONT_SIGNER
        # The process time source the service checks it against, so a test
        # that moves that source signs at the instant it set.
        now = injected_time.now()
        query = request.url.query
        authenticated = sign_market_request(
            signer=signer,
            request=MarketRequest(
                method=request.method,
                role=route.required_role,
                operation=route.operation,
                resource=resource,
                request_id=uuid.uuid4().hex,
                origin=now,
            ),
            body=raw,
            created=now,
            query="?" + query.decode("ascii") if query else "",
            audience=SERVICE_AUTHORITIES,
        )
        request.headers.update(authenticated.headers)
        return await original(self, request)

    monkeypatch.setattr(ASGITransport, "handle_async_request", signed)

def sign_raw(
    method: str,
    path: str,
    *,
    operation: str,
    resource: str | None = None,
    body: bytes = b"",
    role: str = "admin",
    signer: Signer = ADMIN_SIGNER,
    request_id: str | None = None,
    query: str = "",
    created: int | None = None,
) -> tuple[dict[str, str], RequestBinding]:
    """A rejection-path request's signed headers, stating what the test says.

    For a request no typed client would send: a role, principal, operation or
    instant its route refuses. Returns the headers and the binding its answer
    is verified against.
    """

    now = injected_time.now() if created is None else created
    request = MarketRequest(
        method=method,
        role=role,
        operation=operation,
        resource=resource,
        request_id=request_id or uuid.uuid4().hex,
        origin=now,
    )
    signed = sign_market_request(
        signer=signer,
        request=request,
        body=body,
        created=now,
        query=query,
        audience=SERVICE_AUTHORITIES,
    )
    headers = dict(signed.headers)
    if body:
        headers["Content-Type"] = "application/json"
    return headers, request.binding


def signed_by_the_service(response, binding: RequestBinding) -> bool:
    """Whether ``response`` is the service's signed answer to ``binding``."""

    return verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=binding,
        expected_principals=SERVICE_AUTHORITIES,
        now=injected_time.now(),
        max_skew=300,
    ).verified


# ---------------------------------------------------------------------------
# Async test client for /test/* endpoints (shared across integration tests)
# ---------------------------------------------------------------------------

class AsyncProvisioningTestClientError(Exception):
    """Non-2xx response from the provisioning test controller."""
    def __init__(self, method: str, path: str, status: int, body: str) -> None:
        self.status_code = status
        super().__init__(f"{method} {path} -> {status}: {body[:200]}")


class AsyncProvisioningTestClient:
    """Async typed client for the provisioning service /test/* endpoints.

    Used by integration tests that need to call test-mode control endpoints
    (mock rules, job evaluation). Follows the architecture rule that test
    bodies must not contain raw HTTP calls — all calls go through named methods.
    The rule and evaluate-job routes are the compute family's mock mechanism,
    reached through the family's ``MockRuleClient`` with each domain's mount;
    the shared ``/test/jobs/*`` routes are this client's own.
    """

    def __init__(self, transport: ASGITransport) -> None:
        self._client = AsyncClient(transport=transport, base_url="http://test")
        self._family = ComputeProvisioningClient(
            "http://test",
            signer=ADMIN_SIGNER,
            caller_role="admin",
            expected_authorities=SERVICE_AUTHORITIES,
            transport=transport,
        )
        self.vm_rules = MockRuleClient(self._family, VM_MOCK_ROUTE_MOUNT)
        self.bare_metal_rules = MockRuleClient(
            self._family,
            MockRouteMount(BARE_METAL_MOCK_ROUTE_PREFIX, BARE_METAL_MOCK_OPERATION_PREFIX),
        )

    async def close(self) -> None:
        await self._family.close()
        await self._client.aclose()

    async def __aenter__(self) -> "AsyncProvisioningTestClient":
        return self

    async def __aexit__(self, *_) -> None:
        await self.close()

    async def _get(self, path: str, *, params: dict | None = None, timeout: float = 15.0) -> dict:
        resp = await self._client.get(path, params=params or {}, timeout=timeout)
        if resp.status_code >= 400:
            raise AsyncProvisioningTestClientError("GET", path, resp.status_code, resp.text)
        return resp.json()

    async def add_mock_rule(self, **rule) -> MockRuleAdded:
        """Install a VM mock rule; ``rule`` holds ``MockRuleCreate``'s fields."""
        return await self.vm_rules.add_rule(MockRuleCreate(**rule))

    async def list_mock_rules(self) -> list[MockRuleView]:
        return await self.vm_rules.list_rules()

    async def delete_mock_rule(self, rule_id: str) -> MockRuleDeleted:
        return await self.vm_rules.delete_rule(rule_id)

    async def resume_rule(self, rule_id: str) -> MockRuleResumed:
        return await self.vm_rules.resume_rule(rule_id)

    async def add_bare_metal_mock_rule(self, **rule) -> MockRuleAdded:
        """Install a bare-metal mock rule; ``rule`` holds ``MockRuleCreate``'s fields."""
        return await self.bare_metal_rules.add_rule(MockRuleCreate(**rule))

    async def list_bare_metal_mock_rules(self) -> list[MockRuleView]:
        return await self.bare_metal_rules.list_rules()

    async def delete_bare_metal_mock_rule(self, rule_id: str) -> MockRuleDeleted:
        return await self.bare_metal_rules.delete_rule(rule_id)

    async def resume_bare_metal_rule(self, rule_id: str) -> MockRuleResumed:
        return await self.bare_metal_rules.resume_rule(rule_id)

    async def evaluate_bare_metal_job(self, host: str, *, action: str) -> MockJobEvaluation:
        """Dry-run a bare-metal job, described as bare metal's evaluate route reads it."""
        return await self.bare_metal_rules.evaluate_job({"host": host, "action": action})

    async def job_summary(self) -> dict:
        """GET /test/jobs/summary"""
        return await self._get("/test/jobs/summary")

    async def wait_for_job(self, job_id: str, *, timeout: float = 30.0) -> dict:
        """GET /test/jobs/{job_id}/wait -- long-poll until terminal."""
        return await self._get(
            f"/test/jobs/{job_id}/wait",
            params={"timeout": timeout},
            timeout=timeout + 5.0,
        )

    async def drain(self, *, timeout: float = 60.0) -> dict:
        """GET /test/jobs/drain"""
        return await self._get(
            "/test/jobs/drain",
            params={"timeout": timeout},
            timeout=timeout + 5.0,
        )

    async def evaluate_job(
        self,
        host: str,
        *,
        vm_target: str = "eval-target",
        ssh_pubkey: str | None = None,
        vm_action: str = "create",
    ) -> MockJobEvaluation:
        """Dry-run a VM job, described as VM's evaluate route reads it."""
        job: dict = {"host": host, "vm_target": vm_target, "vm_action": vm_action}
        if ssh_pubkey is not None:
            job["ssh_pubkey"] = ssh_pubkey
        return await self.vm_rules.evaluate_job(job)
from compute_provisioning_service.main import (
    _bare_metal_mock_router,
    _vm_mock_router,
    api,
    app,
    provisioning_route_table,
)
from compute_provisioning_ansible.runner import AnsibleRunner, MaterializedInventory
from compute_provisioning_ansible.runner import AnsibleResult, AnsibleRun
from compute_provisioning.jobs.queue import AsyncJobQueue
from compute_provisioning.hosts import ConnectionCodecs
from compute_provisioning.hosts.service import HostAuthority
from compute_provisioning_ansible import AnsibleJobExecutor, SshConnectionCodec
from vm_provisioning_adapter.codec import VmAnsibleCodec
from compute_provisioning_ansible import MockAnsibleRunner
from vm_provisioning_adapter.services.mock_output import vm_mock_output
from compute_provisioning_service.services.system_status import SystemStatusService
from fastapi import APIRouter, FastAPI
from starlette.routing import Match


def mount_unless_served(app: FastAPI, router: APIRouter) -> None:
    """Include ``router`` in ``app`` unless the app already serves every route it declares.

    The suite's fixtures share the one module-level FastAPI application the
    admission core wraps, and ``main.py`` mounts the test routers itself when
    the mock profile is active at import. The core reads the application's
    routes per request, so a router mounted here is served through it. Whether a
    route is served is asked of the app's own routing, by matching a request for
    each path and method the router declares: an included router is not listed
    by its routes' paths in ``app.routes``, and every inclusion wraps the app's
    lifespan once more, so a check by path would include the router again for
    every test until entering the lifespan exhausts the stack.
    """
    for route in router.routes:
        path = re.sub(r"\{[^}]+\}", "x", route.path)
        for method in sorted(route.methods):
            scope = {"type": "http", "path": path, "method": method, "root_path": ""}
            if not any(served.matches(scope)[0] is Match.FULL for served in app.routes):
                app.include_router(router)
                return


# ---------------------------------------------------------------------------
# Representative playbook stdout for a successful vm_create job, in the JSON
# result format. Contains a vm_creation_data JSON block that the VM codec
# will extract into the job result.  Credentials are embedded so the credential
# storage path is exercised. The codec takes evidence only from a fact naming
# the job's own guest and reporting success, so a test whose job names another
# guest renders the output for it.
# ---------------------------------------------------------------------------


def fake_create_stdout(vm_name: str) -> str:
    """The stdout of a successful create of ``vm_name``."""
    return """\
PLAY [Provision VM] ***********************************************************

TASK [debug] ******************************************************************
ok: [kvm1] => {{
    "vm_creation_data": {{
        "action": "create",
        "vm_name": "{vm_name}",
        "status": "success",
        "host": "kvm1",
        "timestamp": "2025-01-01T00:00:00Z",
        "tenant_user": "agentvm01",
        "external_ssh_port": "54321",
        "vm_ip_internal": "192.168.122.50",
        "authentication": {{
            "tenant": {{
                "password": "tenantpw",
                "key_type": "generated",
                "ssh_commands": {{
                    "internal": "ssh -i key agentvm01@192.168.122.50",
                    "external": "ssh -i key -p 54321 agentvm01@10.0.0.1"
                }}
            }},
            "root": {{
                "password": "rootpw",
                "ssh_commands": {{"internal": "ssh root@192.168.122.50"}},
                "ssh_key_path_host": "/root/.ssh/agent-vm-01_root_ed25519"
            }}
        }}
    }}
}}
""".format(vm_name=vm_name)


FAKE_CREATE_STDOUT = fake_create_stdout("agent-vm-01")


# ---------------------------------------------------------------------------
# Database fixture — file-backed SQLite per test, copied from one migrated once
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def migrated_sqlite(tmp_path_factory) -> Path:
    """The SQLite file the migration chain built once, which tests copy and none opens.

    The schema is the chain's, as the deployed service's is: the models are read
    against it and never create it."""
    path = tmp_path_factory.mktemp("provisioning-template") / "provisioning.db"
    engine = create_db_engine(f"sqlite:///{path}", is_sqlite=True)
    try:
        migrate_database(engine)
    finally:
        engine.dispose()
    assert [entry.name for entry in path.parent.iterdir()] == [path.name], (
        "the migrated database is not one file, so copying it would lose what the others hold"
    )
    return path


def _create_test_database(path: Path, migrated: Path, *, default_pool: bool = True):
    """An engine over a test's own copy, at ``path``, of the migrated database."""
    engine = create_db_engine(f"sqlite:///{shutil.copyfile(migrated, path)}", is_sqlite=True)
    # Migration creates no pool. The suite's tests place hosts and declare
    # capacity in a pool named "default", so the harness stores one, serving
    # both compute modes, unless a module asks for a site with no pool.
    if not default_pool:
        return engine
    from compute_provisioning_service.db.models import DEFAULT_POOL_ID, ResourcePool
    with Session(engine) as session:
        session.add(ResourcePool(
            id=DEFAULT_POOL_ID,
            label="Default Pool",
            provider="vm.ansible",
            policy_tags={
                "deliverable_modes": ["bare_metal", "vm"],
                "advertisable_modes": ["bare_metal", "vm"],
                "capacity_backing": "backed",
            },
        ))
        session.commit()
    return engine


@pytest.fixture
def db_engine(tmp_path, migrated_sqlite):
    # Requests and background jobs need independent transactions. Sharing one
    # in-memory connection lets one session roll back another session's writes.
    engine = _create_test_database(tmp_path / "provisioning.db", migrated_sqlite)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def session_factory(db_engine):
    return create_session_factory(db_engine)


# ---------------------------------------------------------------------------
# Fake inventory path — points at the real test inventory fixture
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Mock AnsibleService — synchronous happy-path by default
# ---------------------------------------------------------------------------



@pytest.fixture
def bare_metal_runner(fake_ansible):
    """What runs bare-metal jobs; a module overrides it to use the real mock."""
    return fake_ansible


@pytest.fixture
def job_executor_table_for():
    """Build a frozen job executor table routing every action to one runner."""
    return _job_executor_table


def _ansible_executors(runner, settings, bare_metal_runner=None, relay_resolver=None):
    """VM's and bare metal's Ansible executors, each with its mode's playbook,
    as their runtimes build them: VM's over ``runner``, bare metal's over
    ``bare_metal_runner`` (``runner`` when absent). ``relay_resolver`` fills a
    relayed job's token and signed grant as it runs, as the service's
    composition gives each codec one."""
    vm = AnsibleJobExecutor(
        runner,
        VmAnsibleCodec(relay_resolver=relay_resolver),
        settings.resolved_vm_playbook_path,
        timeout_seconds=settings.ansible_timeout_seconds,
        additional_non_retryable_errors=settings.additional_non_retryable_errors,
    )
    bare_metal = AnsibleJobExecutor(
        bare_metal_runner if bare_metal_runner is not None else runner,
        BareMetalAnsibleCodec(relay_resolver=relay_resolver),
        settings.resolved_bare_metal_playbook_path,
        timeout_seconds=settings.ansible_timeout_seconds,
        additional_non_retryable_errors=settings.additional_non_retryable_errors,
    )
    return vm, bare_metal


def _job_executor_table(runner, settings, bare_metal_runner=None):
    """A frozen table registering every VM and bare-metal job action, as
    composition registers them in the service."""
    vm, bare_metal = _ansible_executors(runner, settings, bare_metal_runner)
    table = JobExecutorTable()
    for action in VM_JOB_ACTIONS:
        table.register("vm", action, vm)
    for action in BARE_METAL_ACCESS_ACTIONS:
        table.register("bare_metal", action, bare_metal)
    table.freeze()
    return table

@pytest.fixture
def fake_ansible() -> MagicMock:
    """Ansible runner mock with a successful create playbook response."""
    mock = MagicMock(spec=AnsibleRunner)

    fake_run = AnsibleRun(
        process=MagicMock(),
        process_id=99999,
        vars_path=Path("/tmp/fake_vars.yml"),
    )
    fake_result = AnsibleResult(
        stdout=FAKE_CREATE_STDOUT,
        stderr="",
        process_id=99999,
    )

    mock.start_playbook.return_value = fake_run
    # The codec interprets this output as it would a real run's.
    mock.wait_for_playbook = AsyncMock(return_value=fake_result)

    # write_inventory — a materialized inventory the caller cleans up (content
    # irrelevant; Ansible never runs)
    import tempfile
    fake_inv_tmp = Path(tempfile.gettempdir()) / "test_inventory.ini"
    fake_inv_tmp.write_text("[kvm_hosts]\nkvm1  ansible_host=10.0.0.1  ansible_user=root\n")
    mock.write_inventory.return_value = MaterializedInventory(path=fake_inv_tmp)

    # check_connectivity_with_inventory — synchronous mock returning reachable
    from unittest.mock import AsyncMock as _AsyncMock
    mock.check_connectivity_with_inventory = _AsyncMock(
        return_value=ConnectivityResult(host="kvm1", reachable=True, detail="mock ping ok")
    )

    return mock


# ---------------------------------------------------------------------------
# App fixture — wires all overrides and starts the job processing loop
# ---------------------------------------------------------------------------
@pytest.fixture
def job_retry_options():
    return {"default_max_retries": 3, "retry_backoff_initial_seconds": 60,
            "retry_backoff_multiplier": 2.0, "retry_backoff_max_seconds": 3600}


@pytest.fixture
def teardown_rerun_limit():
    """The service's default; a module overrides this fixture to vary it."""
    return 3


@pytest.fixture
def bare_metal_plan_options():
    return {"reclaim_policy": "remove_lease_key", "working_data_policy_id": None}


@pytest.fixture
def connectivity_probe_runner(fake_ansible):
    return fake_ansible


@pytest.fixture
def storefront_peer_double() -> StorefrontPeerDouble:
    """The owning storefront's callback routes, at the storefront client's
    transport: every lease-end report and capacity-released callback the
    service delivers reaches it, acknowledged unless a test scripts otherwise."""
    return StorefrontPeerDouble(STOREFRONT_SIGNER)


@pytest.fixture
def events_config() -> dict:
    """The ``[Events]`` section the app runs under: no sinks, no routes. A module
    overrides it to route events to sinks of its own."""
    return {}


@pytest_asyncio.fixture
async def client_and_queue(
    session_factory,
    fake_ansible,
    connectivity_probe_runner,
    bare_metal_runner,
    bare_metal_plan_options,
    job_retry_options,
    teardown_rerun_limit,
    events_config,
    storefront_peer_double,
    monkeypatch,
) -> AsyncIterator[tuple[ProvisioningClients, AsyncJobQueue]]:
    """Yield an authenticated provisioning client and fresh async job queue."""

    _install_signed_asgi_transport(monkeypatch)
    mock_settings = MagicMock(
        **job_retry_options,
        teardown_rerun_limit=teardown_rerun_limit,
        ansible_timeout_seconds=30,
        additional_non_retryable_errors=["UNREACHABLE", "Domain not found"],
        frp_server_addr="",
        frp_domain="",
        frp_dashboard_password="",
        resolved_vm_playbook_path=Path("/fake/playbook.yml"),
        # A real Fernet key, not an empty string: the at-rest encryption used
        # by embedded host keys and relay tokens fails closed without one, and
        # a harness that supplies nothing can only exercise the unencrypted
        # paths. Generated per run and never used on a network.
        ssh_decryption_key=Fernet.generate_key().decode(),
        database_url=str(session_factory.kw["bind"].url),
        lease_watchdog_grace_period_seconds=300,
        lease_watchdog_enabled=False,
        relay_grant_expiry_grace_seconds=3600,
        relay_port_reuse_margin_seconds=300,
        # The storefront peer is the double at its client's transport; the
        # closed loopback port keeps any other client off ambient proxies.
        storefront_url="http://127.0.0.1:0",
        storefront_site_id="default",
        resolved_bare_metal_playbook_path=Path(
            "/fake/bare-metal-node-access.yml"
        ),
        bare_metal_reclaim_policy="remove_lease_key",
    )
    identity_context = ProvisioningIdentityContext(
        signer=SERVICE_SIGNER,
        storefront_principal=STOREFRONT_SIGNER.identity,
        admin_principal=ADMIN_SIGNER.identity,
        storefront_site_id="default",
    )
    principal_authority = SqlAlchemyProvisioningPrincipalAuthority(
        session_factory,
        identity_context,
    )
    replay_store = sqlalchemy_replay_store(session_factory.kw["bind"])
    # The service's eventing system as the container composes it: one recorder
    # the ledger, the job engine and the lease lifecycle share, a lease end's
    # report signed as it is recorded, and the delivery worker over the
    # event-sink consumer the [Events] section names and the storefront peer's
    # consumers, whose peer is the double.
    events_settings = EventsSettings.model_validate(events_config)
    catalogue = event_catalogue(identity_context.signer)
    recorder = event_recorder(catalogue, instance=identity_context.storefront_site_id)

    from market_site.ledger import CapacityLedgerService
    # The providers' host requirement exactly as the production container
    # builds it, so admission and scheduling here refuse what they refuse there.
    host_requirement = _container_module.Container.host_requirement()
    # The release-effect registry exactly as the production container builds
    # it, filled and frozen by composing the bundles below and run by the
    # ledger whenever it releases capacity.
    release_effects = _container_module._make_release_effects()
    lease_end_reports = LeaseEndReports(session_factory)
    connection_codecs = ConnectionCodecs([SshConnectionCodec(TEST_CONNECTION_KEY)])
    host_authority = HostAuthority(
        session_factory,
        codecs=connection_codecs,
        pin_fields={SshConnectionCodec.kind: "host_keys"},
        # The pool- and connection-change hooks exactly as the production
        # container composes them, so a write refused there is refused here,
        # by every host route.
        pool_change_hooks=_container_module.host_pool_change_hooks(connection_codecs),
        connection_change_hooks=_container_module.host_connection_change_hooks(
            connection_codecs
        ),
    )
    # The hosts taking new delivery as the production container reports them:
    # the host authority's, less the hosts of every pool on a disabled relay.
    deliverable_hosts = RelayDeliverableHosts(host_authority)
    capacity_ledger_service = CapacityLedgerService(
        session_factory=session_factory,
        site_id=identity_context.storefront_site_id,
        unit_claim_keys=("units", "gpu_count"), mirror_dimension="gpu_count",
        # Each pool's need for a host and its delivery deadline resolved from
        # the merged requirement and provider defaults, as the production
        # container's reader resolves them.
        pool_facts=ResourcePoolFacts(
            host_requirement, _container_module.Container.delivery_deadlines()
        ),
        # So a declaration naming a disabled or unregistered host, or a host
        # on a disabled relay, is refused and not offered here as it is there.
        deliverable_hosts=deliverable_hosts,
        # The release guard exactly as the production container composes it,
        # so capacity is freed here only on the proof it needs there.
        release_guard=FulfillmentReleaseGuard(SettlementRepository()),
        release_effect=release_effects,
        event_recorder=recorder,
    )

    from market_resource_pools import ResourcePoolService
    from vm_provisioning_adapter.services.ansible_pool_config_handler import AnsiblePoolConfigHandler
    resource_pool_service_handlers = {
        "vm.ansible": AnsiblePoolConfigHandler(
            settings=mock_settings, connection_codecs=connection_codecs
        ),
        "bare_metal.ansible": BareMetalPoolConfigHandler(
            settings=mock_settings, connection_codecs=connection_codecs
        ),
    }
    resource_pool_service = ResourcePoolService(
        session_factory=session_factory,
        # Both adapter bundles' handlers, as a composition carrying both
        # registers them: the bare-metal provider takes no pool-local
        # configuration, which is what lets a pool name a provider without
        # fabricating execution settings.
        handlers=resource_pool_service_handlers,
    )

    # The one job authority and host authority the composition root builds.
    # The executor table starts empty, as there: composing the adapter bundles
    # below fills and freezes it.
    job_executor_table = JobExecutorTable()
    job_engine = _container_module._make_job_engine(
        session_factory, job_executor_table, host_authority, mock_settings, recorder
    )
    # Every job's submission, as the container builds it; the queue is read
    # when a job is submitted, after it is created below.
    job_submission = JobSubmissionService(
        engine=job_engine,
        hosts=host_authority,
        job_queue_provider=lambda: job_queue,
    )

    connectivity_probes = _container_module._make_connectivity_probes(
        connectivity_probe_runner, host_authority,
    )
    host_key_probes = _container_module._make_host_key_probes(connectivity_probe_runner)

    physical_settlement_scheduler = PhysicalSettlementScheduler(
        pool_service=resource_pool_service,
        capacity_ledger=capacity_ledger_service,
        session_factory=session_factory,
        default_resource_kind="compute.gpu",
        host_requirement=host_requirement,
        # The same report the ledger reads, as the production container wires
        # the scheduling unit of work.
        unit_of_work=SqlAlchemySchedulingUnitOfWork(
            session_factory,
            resource_pool_service,
            capacity_ledger_service,
            deliverable_hosts=deliverable_hosts,
        ),
    )

    capacity_reservation_watchdog = CapacityReservationWatchdog(
        capacity_ledger_service=capacity_ledger_service,
        settings=mock_settings,
    )

    from market_site.authority import LedgerSiteAuthority
    site_authority = LedgerSiteAuthority(capacity_ledger_service)

    # Fresh queue per test — caller can inject on_job_started via fixture params
    job_queue = AsyncJobQueue(max_concurrent=2)

    # The family's relay administration and its one port allocator, as the
    # container builds them: the relay table is the thing under test in the
    # relay suite, and the allocator is what fulfillment leases through and the
    # release effect releases through.
    relay_port_allocator = _container_module._make_relay_port_allocator(
        session_factory, mock_settings
    )
    relay_service = RelayService(
        session_factory=session_factory,
        settings=mock_settings,
        connection_codecs=connection_codecs,
    )

    # The one rerun policy both providers and the release status hold, built
    # as the container builds it.
    teardown_rerun_policy = _container_module._make_teardown_rerun_policy(mock_settings)
    ansible_fulfillment_provider = JobFulfillmentProvider(
        plan=VmFulfillmentPlan(
            reserved_var_keys=VmAnsibleCodec().reserved_var_keys,
            vm_playbook_path=mock_settings.resolved_vm_playbook_path,
            # Without this a relay-backed pool cannot lease a port, so every
            # relay-backed fulfillment is rejected as invalid provider
            # configuration — which reads as a bad request rather than as a
            # harness that cannot reach the path.
            port_allocator=relay_port_allocator,
        ),
        submission=job_submission,
        jobs=job_engine,
        rerun_policy=teardown_rerun_policy,
    )
    fulfillment_unit_of_work = SqlAlchemyFulfillmentUnitOfWork(
        session_factory=session_factory,
        pool_service=resource_pool_service,
        # As production composes it: a dispatch records its create handle on
        # the reservation, which the release guard reads as provenance.
        capacity_ledger=capacity_ledger_service,
    )

    # Both adapter bundles composed as the container composes them: their
    # executors fill the job table, and their providers, pool handlers, and
    # inventory views are what the routes and the status read.
    relay_resolver = RelayExecutionResolver(
        session_factory=session_factory, settings=mock_settings
    )
    vm_executor, bare_metal_executor = _ansible_executors(
        fake_ansible,
        mock_settings,
        bare_metal_runner=bare_metal_runner,
        relay_resolver=relay_resolver,
    )
    composed_adapters = compose_adapter_bundles(
        [
            _container_module._relay_bundle(
                session_factory, mock_settings, relay_service, relay_port_allocator
            ),
            build_vm_adapter_bundle(
                fulfillment_provider=ansible_fulfillment_provider,
                pool_config_handler=resource_pool_service_handlers["vm.ansible"],
                job_executor=vm_executor,
            ),
            build_bare_metal_adapter_bundle(
                fulfillment_provider=JobFulfillmentProvider(
                    plan=BareMetalFulfillmentPlan(
                        playbook_path=mock_settings.resolved_bare_metal_playbook_path,
                        **bare_metal_plan_options,
                        port_allocator=relay_port_allocator,
                    ),
                    submission=job_submission,
                    jobs=job_engine,
                    rerun_policy=teardown_rerun_policy,
                ),
                pool_config_handler=resource_pool_service_handlers["bare_metal.ansible"],
                job_executor=bare_metal_executor,
            ),
        ],
        host_requirement=host_requirement,
        job_executors=job_executor_table,
        release_effects=release_effects,
    )
    fulfillment_service = FulfillmentOrchestrator(
        provider_registry=composed_adapters.provider_registry,
        unit_of_work=fulfillment_unit_of_work,
    )

    teardown_port = FulfillmentServiceTeardownPort(lambda: fulfillment_service)

    storefront_peers = tuple(
        StorefrontPeer(
            str(mock_settings.storefront_url),
            identity_context,
            principal_authority,
            transport=storefront_peer_double.transport,
        )
        for _ in range(2)
    )
    event_delivery_worker = _container_module._make_event_delivery_worker(
        (
            event_sink_consumer(
                session_factory, catalogue, events_settings,
                signer=identity_context.signer, instance=identity_context.storefront_site_id,
            ),
            *_container_module._make_storefront_consumers(
                session_factory, storefront_peers, identity_context
            ),
        ),
        event_pruner(session_factory, catalogue, events_settings),
        events_settings,
    )
    lease_lifecycle_service = _container_module._make_lease_lifecycle(
        mock_settings,
        site_authority,
        FulfillmentReleaseExecutor(
            settlement_repository=SettlementRepository(),
            session_factory=session_factory,
            teardown_port=teardown_port,
        ),
        FulfillmentReleaseStatusPort(
            settlement_repository=SettlementRepository(),
            session_factory=session_factory,
            rerun_policy=teardown_rerun_policy,
            jobs=job_engine,
        ),
        event_delivery_worker,
        job_engine,
    )
    from vm_provisioning_adapter.runtime import VmProvisioningRuntime
    from vm_provisioning_adapter.services.host_operations_service import (
        HostOperationsService,
    )
    vm_runtime = VmProvisioningRuntime(
        config=mock_settings,
        session_factory=session_factory,
        job_queue_provider=lambda: job_queue,
        ansible_service=fake_ansible,
        # The relay resolver as production composes it, so a relayed job's
        # token and grant are filled in, and its grant signed, as it runs.
        codec=VmAnsibleCodec(relay_resolver=relay_resolver),
        host_authority=host_authority,
        pool_config_handler=resource_pool_service_handlers["vm.ansible"],
        job_engine=job_engine,
        job_submission=job_submission,
        vm_operations_service=VmOperationsService(submission=job_submission),
        host_operations_service=HostOperationsService(submission=job_submission),
        relay_port_allocator=relay_port_allocator,
        teardown_rerun_policy=teardown_rerun_policy,
    )

    fulfillment_convergence_watchdog = FulfillmentConvergenceWatchdog(
        session_factory=session_factory,
        repository=SettlementRepository(),
        provider_registry=composed_adapters.provider_registry,
        settings=mock_settings,
        capacity_ledger=capacity_ledger_service,
    )
    # Status composed as production composes it: the composed executor table,
    # the lease lifecycle, and the readiness components the container builds,
    # over the harness's own host authority and connection codecs.
    system_status_service = SystemStatusService(
        settings=mock_settings,
        session_factory=session_factory,
        job_queue_provider=lambda: job_queue,
        lease_lifecycle=lease_lifecycle_service,
        job_executors=job_executor_table,
        components=_container_module._make_status_components(
            job_executor_table, host_authority, connection_codecs
        ),
        identity_resolver=lambda: identity_context,
        event_delivery=event_delivery_worker,
        capacity_reservation_watchdog=capacity_reservation_watchdog,
    )

    # Override container providers
    api.container.vm_runtime.override(vm_runtime)
    api.container.ansible_service.override(fake_ansible)
    api.container.job_engine.override(job_engine)
    api.container.system_status_service.override(system_status_service)
    api.container.session_factory.override(session_factory)
    api.container.host_authority.override(host_authority)
    api.container.connectivity_probes.override(connectivity_probes)
    api.container.site_authority.override(site_authority)
    api.container.job_submission.override(job_submission)
    api.container.lease_lifecycle_service.override(lease_lifecycle_service)
    api.container.capacity_ledger_service.override(capacity_ledger_service)
    api.container.resource_pool_service.override(resource_pool_service)
    api.container.physical_settlement_scheduler.override(physical_settlement_scheduler)
    api.container.capacity_reservation_watchdog.override(capacity_reservation_watchdog)
    api.container.fulfillment_service.override(fulfillment_service)

    api.container.identity_context.override(identity_context)
    api.container.principal_authority.override(principal_authority)
    api.container.authenticated_request_replay_store.override(replay_store)
    # Wire resolved module-level variables
    _container_module.resolved_job_engine = job_engine
    _container_module.resolved_session_factory = session_factory
    _container_module.resolved_ansible_service = fake_ansible
    _container_module.resolved_system_status_service = system_status_service
    _container_module.resolved_inventory_views = composed_adapters.inventory_views
    _container_module.resolved_definition_documents = (
        composed_adapters.definition_documents
    )
    _container_module.resolved_background_tasks = composed_adapters.background_tasks
    _container_module.resolved_fulfillment_convergence_watchdog = (
        fulfillment_convergence_watchdog
    )
    _container_module.resolved_host_authority = host_authority
    _container_module.resolved_connectivity_probes = connectivity_probes
    monkeypatch.setattr(_container_module, "resolved_host_key_probes", host_key_probes)
    _container_module.resolved_bare_metal_mock_executor = (
        bare_metal_runner if isinstance(bare_metal_runner, MockAnsibleRunner) else None
    )
    _container_module.resolved_lease_lifecycle_service = lease_lifecycle_service
    _container_module.resolved_capacity_ledger_service = capacity_ledger_service
    _container_module.resolved_resource_pool_service = resource_pool_service
    _container_module.resolved_relay_service = relay_service
    _container_module.resolved_physical_settlement_scheduler = (
        physical_settlement_scheduler
    )
    _container_module.resolved_capacity_reservation_watchdog = (
        capacity_reservation_watchdog
    )
    _container_module.resolved_fulfillment_service = fulfillment_service
    _container_module.resolved_event_delivery_worker = event_delivery_worker
    _container_module.resolved_event_service = _container_module._make_event_service(
        session_factory
    )

    _container_module.resolved_job_queue = job_queue
    _container_module.resolved_vm_operations_service = api.container.vm_operations_service()
    executor_lease_service = ExecutorLeaseService(site_authority)
    _container_module.resolved_executor_lease_service = executor_lease_service
    _container_module.resolved_lease_route_service = LeaseRouteService(
        executor_lease_service, lease_lifecycle_service, reports=lease_end_reports.read
    )
    _container_module.resolved_host_operations_service = api.container.host_operations_service()

    processing_task = asyncio.create_task(
        job_queue.start(job_engine.process_job),
        name="test-job-processing-loop",
    )

    transport = ASGITransport(app=app)

    # Mount each adapter's test routes unless ``main.py`` already did: it
    # mounts them only when the mock profile is active at import, and the suite
    # must behave the same however pytest is invoked.
    for _test_router in (_vm_mock_router(), _bare_metal_mock_router()):
        mount_unless_served(api, _test_router)

    clients = provisioning_clients(transport)
    try:
        yield clients, job_queue
    finally:
        await clients.family.close()
        for peer in storefront_peers:
            peer.close()

    processing_task.cancel()
    try:
        await processing_task
    except asyncio.CancelledError:
        pass

    api.container.identity_context.reset_override()
    api.container.principal_authority.reset_override()
    api.container.authenticated_request_replay_store.reset_override()
    # Reset container overrides
    api.container.vm_runtime.reset_override()
    api.container.ansible_service.reset_override()
    api.container.job_engine.reset_override()
    api.container.system_status_service.reset_override()
    api.container.session_factory.reset_override()
    api.container.host_authority.reset_override()
    api.container.connectivity_probes.reset_override()
    api.container.site_authority.reset_override()
    api.container.job_submission.reset_override()
    api.container.lease_lifecycle_service.reset_override()
    api.container.capacity_ledger_service.reset_override()
    api.container.fulfillment_service.reset_override()


@pytest_asyncio.fixture
async def test_client(client_and_queue) -> AsyncIterator[AsyncProvisioningTestClient]:
    """Yield an AsyncProvisioningTestClient connected to the in-process app.

    Depends on client_and_queue to ensure the full service stack (including
    the test controller router) is mounted and the container is wired.
    """
    programmable_mock = MockAnsibleRunner(default_output=vm_mock_output)

    original_ansible = _container_module.resolved_ansible_service
    _container_module.resolved_ansible_service = programmable_mock
    try:
        transport = ASGITransport(app=app)
        async with AsyncProvisioningTestClient(transport) as tc:
            yield tc
    finally:
        _container_module.resolved_ansible_service = original_ansible
