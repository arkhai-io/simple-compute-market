"""A bare-metal storefront that publishes recurring payment options, for tests.

This world composes the real settlement composition over the running app with
what the composition installs itself: the payments kit's recurring preset helper
and term timing, and the payments seller stage built over the composition's own
servicing declaration. Only what a deployment configures is supplied here: the
servicing declaration, the penalty multiple, and the pool's delivery deadline.
Publication and negotiation then run through the app and its typed clients.

Every account, key and address here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

import contextlib
import dataclasses
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments.fixtures import FakePaymentsClient, dispute_lifecycle
from market_deal_lifecycle.configuration import DisputeConfig, DisputeEntry
from market_deal_lifecycle_client import LifecycleClient
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_settlement_runtime import SettlementPublicationClause
from market_settlement_runtime.rate_publication import DEFAULT_PREMATURE_STOP_PENALTY_PERIODS
from market_settlement_runtime.rate_servicing import (
    RateServicing,
    RateServicingDeclaration,
)
from market_site_client import SiteCapacityClientError
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy
from pytest import MonkeyPatch
from storefront_client import StorefrontClient

from arkhai_bare_metal_storefront.lifecycle_records import pool_bound_reader
from arkhai_bare_metal_storefront.settlement_composition import (
    build_bare_metal_settlement_registry,
)
from arkhai_bare_metal_storefront.sqlite_client import SQLiteClient
from loopback import serving
from test_http_settlement import _CapacityClient, _ProvisioningClient
from test_http_system import ADMIN_SIGNER, SELLER_SIGNER, _admin_client, _app, _derivation_runtime
from test_publication_cycle import Site, member, pool

MECHANISM = "arkhai.payments.v1"
PAYEE = "22222222-2222-4222-8222-222222222222"
_DISPUTE_ACCOUNT = "33333333-3333-4333-8333-333333333333"
#: The payments service's receipt and snapshot signer.
PAYMENTS_SERVICE = Ed25519Signer(bytes(range(1, 33)))
#: The buyer's request signer.
BUYER_SIGNER = Ed25519Signer(bytes(range(2, 34)))
SITE = "site-a"
POOL_ID = "pool-1"
#: The pool's absolute availability bound. Publication and acceptance read the
#: wall clock, so this holds only until 2035; until then the relative bound is
#: the one that limits the default horizon.
AVAILABLE_UNTIL = "2035-01-01T00:00:00Z"
MAX_DURATION_SECONDS = 7200
DELIVERY_DEADLINE_SECONDS = 1200
PERIOD = "PT15M"
PERIOD_SECONDS = 900
#: The approval window each payment clause configures, ``PT5M``.
APPROVAL_WINDOW_SECONDS = 300
#: Both treatments the recurring presets name: the payer's stop charges its
#: started period, and the payee's stop and the term end return the last one.
QUALIFIED = frozenset({"charged", "returned"})

DISPUTE_ENTRY = DisputeEntry.model_validate({
    **dispute_lifecycle(_DISPUTE_ACCOUNT)["adjudication"]["dispute"],
    "interface": MEDIATION_INTERFACE,
    "advertisement": {
        "mechanisms": [MECHANISM],
        "minimum_dispute_window_seconds": 60,
        "minimum_case_hold_seconds": None,
    },
})


def payment_clause(
    rate: str = "2.5",
    *,
    recurring: Mapping[str, Any] | None = None,
    delivery_deadline_seconds: int | None = None,
) -> dict[str, Any]:
    """One payments publication clause, recurring when ``recurring`` is given,
    configuring ``delivery_deadline_seconds`` when it is given."""
    return {
        "mechanism": MECHANISM,
        "asset": "USD/6",
        "rate": rate,
        "per": "hour",
        "mechanism_input": {
            "asset": "USD/6",
            "payee_account": PAYEE,
            "window": "PT5M",
            "dispute_window_seconds": 604800,
            **({"delivery_deadline_seconds": delivery_deadline_seconds}
               if delivery_deadline_seconds is not None else {}),
        },
        **({"recurring": dict(recurring)} if recurring is not None else {}),
    }


_PAYER = {"period": PERIOD, "reserve_ahead_seconds": 1800}


def payment_clauses(*, delivery_deadline_seconds: int | None = None) -> list[dict[str, Any]]:
    """A once payment, an on-demand and a spot preset, each configuring
    ``delivery_deadline_seconds`` when it is given."""
    deadline = {"delivery_deadline_seconds": delivery_deadline_seconds}
    return [
        payment_clause(**deadline),
        payment_clause(recurring=_PAYER, **deadline),
        payment_clause("1.5", recurring={**_PAYER, "payee_notice_seconds": 120}, **deadline),
    ]


def _settlement_root(alkahest: Mapping[str, Any], *, payments: bool = True) -> dict[str, Any]:
    """The settlement root; without ``payments`` it configures Alkahest alone,
    so the composition builds no payments stage."""
    return {
        "schema_version": 1,
        "priority": ["alkahest.v1", MECHANISM] if payments else ["alkahest.v1"],
        "alkahest": dict(alkahest),
        **({"arkhai_payments": {
            "enabled": True,
            "service_url": "http://127.0.0.1:9",
            "service_identity": PAYMENTS_SERVICE.identity.model_dump(mode="json"),
            "fee_bps": 250,
            "development_auth": True,
        }} if payments else {}),
    }


class WorldSite(_CapacityClient):
    """The capacity client over the world's one site.

    It serves the site's projection to the pool overrides, and places, commits
    and activates a deal's reservation at that site; while ``unreachable`` a
    reserve fails before its effect, as an unreachable site's does. ``clock``,
    wall time unless given, stamps the activation, as the site's own clock does.
    """

    def __init__(self, site: Site, *, clock: Callable[[], int] | None = None) -> None:
        super().__init__()
        self._site = site
        self._clock = clock
        self.unreachable = False
        #: The pools the site projects while its machines are free, and while a
        #: deal holds one. Set, a commit shows the machine taken until
        #: ``return_capacity``; unset, the projection is the test's alone.
        self.projections: tuple[tuple[Any, ...], tuple[Any, ...]] | None = None

    async def commit(self, **request: Any) -> Any:
        committed = await super().commit(**request)
        if self.projections is not None:
            self._site.serve(*self.projections[1])
        return committed

    def return_capacity(self) -> None:
        """The site returns the torn-down deal's machine."""
        assert self.projections is not None
        self._site.serve(*self.projections[0])

    async def activate_lease(self, **request: Any) -> Any:
        if self.activated_at is None and self._clock is not None:
            self.activated_at = datetime.fromtimestamp(self._clock(), timezone.utc).isoformat()
        return await super().activate_lease(**request)

    def site(self, site_id: str) -> Site:
        assert site_id == SITE
        return self._site

    async def reserve(self, **request: Any) -> dict[str, Any]:
        if self.unreachable:
            raise SiteCapacityClientError("site unreachable")
        return await super().reserve(**request)


class WorldProvisioning(_ProvisioningClient):
    """Provisioning at the world's site: it schedules the machine the pool's one
    member publishes, in that pool, and reports its fulfillment active with an
    SSH endpoint."""

    def __init__(self) -> None:
        super().__init__(scheduled_host_id="machine-r1", scheduled_physical_host_id="physical-r1")

    async def schedule_resource(self, request: Any) -> Any:
        scheduled = await super().schedule_resource(request)
        return scheduled.model_copy(update={"pool_id": POOL_ID})


@dataclass
class RecurringWorld:
    admin: StorefrontClient
    buyer: StorefrontClient
    db: Any
    #: The composition's declarations, by mechanism. Publication, acceptance and
    #: the payments stage read them at each door, so a test that changes them
    #: between publication and acceptance stands for a storefront restarted under
    #: a different declaration.
    declarations: dict[str, RateServicingDeclaration]
    #: The buyer's typed client of the app's lifecycle routes.
    buyer_lifecycle: LifecycleClient
    #: The site's capacity, where a deal's reservation is placed and activated.
    capacity: WorldSite
    #: The provisioning service's fulfillment surface at the site.
    provisioning: WorldProvisioning
    #: The app's loopback base URL when it is served, for a buyer's own commands.
    url: str | None = None
    #: The registry double the storefront publishes and reads descriptors through.
    registries: Any = None
    #: The runtime the app composes, whose site trust a test seeds before a
    #: site calls the app, and whose lifecycle clock it reads.
    runtime: Any = None
    #: The app, for a caller the world builds no client for, such as a site.
    app: Any = None

    def declare(self, treatments: frozenset[str] | None, *, setup: bool = False) -> None:
        """Declare ``treatments`` for payments, or withdraw its declaration."""
        self.declarations.clear()
        if treatments is not None:
            self.declarations[MECHANISM] = RateServicingDeclaration(MECHANISM, treatments, setup)

    async def publish(self) -> dict[str, Any]:
        """Run one publication cycle and return its report."""
        return await self.admin.admin_run_lifecycle_cycle("publication")


def undeclared(report: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The cycle's refusals for undeclared rate servicing."""
    return [item for item in report["actions"] if item.get("reason") == "rate_servicing_undeclared"]


@contextlib.asynccontextmanager
async def recurring_world(
    tmp_path: Path,
    *,
    treatments: frozenset[str] | None = QUALIFIED,
    default_penalty_periods: int = DEFAULT_PREMATURE_STOP_PENALTY_PERIODS,
    pool_deadline: int | None = DELIVERY_DEADLINE_SECONDS,
    clause_deadline: int | None = None,
    payments: FakePaymentsClient | None = None,
    clock: Callable[[], int] | None = None,
    serve: bool = False,
    payments_section: bool = True,
    registry_recommendations: bool = False,
    projected: Mapping[str, Any] | None = None,
    unconfirmed_funding_seconds: int | str | None = None,
    runtime_changes: Mapping[str, Any] | None = None,
    local_entry_beside_recommendations: bool = False,
) -> AsyncIterator[RecurringWorld]:
    """The running bare-metal app over one bounded pool, publishing the configured
    Alkahest clause beside the three payment clauses of ``payment_clauses``.

    ``treatments`` is the payments declaration the composition starts with;
    ``None`` declares none, as a composition configuring no
    ``[Settlement].rate_servicing`` does. ``default_penalty_periods`` is the
    composition's configured penalty multiple. ``pool_deadline`` is the pool's
    effective delivery deadline, ``None`` where the pool supplies none, as in a
    composition built with no pool port; ``clause_deadline`` is the one each
    payment clause configures. ``projected`` instead wires the port as the
    storefront's runtime does, to its site projection state, and maps each pool
    the site projects, one machine each, to the ``delivery_deadline_seconds`` its
    metadata carries, ``None`` for none and any other value as written; the
    world's pool is the first. ``payments`` is the payments service the
    composition's stage reads receipts and snapshots from, the in-process
    engine a buyer approves at, so a deal can settle through the app; a test
    restarting the app over the same ``tmp_path`` passes the same one, since the
    payments service outlives a storefront restart. ``clock`` is the runtime's
    lifecycle clock, wall time unless given. ``serve`` runs the app on a
    loopback port, its lifespan uvicorn's, so a buyer's own commands reach it
    over HTTP; the world's clients then use that port too. Without
    ``payments_section`` the settlement configures no payments section and
    publishes no payment clause, as a storefront whose payments section was
    removed restarts. ``registry_recommendations`` composes no local dispute
    entry and uses the registry's recommendations alone, which startup reads
    from the world's registry double. ``unconfirmed_funding_seconds`` is the
    bound every pool's policy tags state, a number or ``none``; ``None`` states
    nothing. The storefront reads a deal's bound from its site projection
    state, as its runtime wires it. ``runtime_changes`` replaces runtime fields,
    as a storefront's own configuration would, and
    ``local_entry_beside_recommendations`` composes the local dispute entry with
    registry recommendations on, so an option carries an authority whose
    registry could still move it. A settled deal is
    delivered through the real delivery path: the world's site places,
    commits and activates its reservation, and provisioning reports its
    fulfillment active, so billing starts at the payments engine and the deal
    becomes available.
    """
    declarations: dict[str, RateServicingDeclaration] = {}
    pools = []
    for index, (pool_id, deadline) in enumerate((projected or {POOL_ID: None}).items(), start=1):
        row = pool(pool_id, member(f"r{index}", pool_id), policy_tags={
            "capacity_bounds": {
                "bare_metal": {
                    "max_duration_seconds": MAX_DURATION_SECONDS,
                    "available_until_utc": AVAILABLE_UNTIL,
                },
            },
            **({"unconfirmed_funding_seconds": unconfirmed_funding_seconds}
               if unconfirmed_funding_seconds is not None else {}),
        })
        if deadline is not None:
            row["pool_metadata"]["delivery_deadline_seconds"] = deadline
        pools.append(row)
    site = Site(*pools)
    # The site stamps its activations at the lifecycle's clock.
    capacity = WorldSite(site, clock=clock)
    provisioning = WorldProvisioning()
    with MonkeyPatch.context() as patches:
        runtime = _derivation_runtime(
            tmp_path, patches, {SITE: site}, capacity_client=capacity, fulfillment_client=provisioning,
            **(runtime_changes or {}),
        )
        configured = runtime.settlement_composition
        registry = build_bare_metal_settlement_registry()
        root = _settlement_root(
            configured.config.mechanisms["alkahest"].model_dump(mode="json"), payments=payments_section,
        )
        composition = dataclasses.replace(
            configured,
            registry=registry,
            config=registry.resolve(root, role="seller"),
            disputes=RegistryDisputePolicy(
                DisputeConfig(use_registry_dispute_authorities=True)
                if registry_recommendations
                else DisputeConfig(
                    entries=[DISPUTE_ENTRY],
                    use_registry_dispute_authorities=local_entry_beside_recommendations,
                )
            ),
            # One declaration object for every door: publication, acceptance and
            # the payments stage the composition builds over it.
            rate_servicing=RateServicing(declarations),
            # Reinstalled over this composition's dispute policy: the configured
            # composition's wiring reads the authorities it was built with.
            rate_preset_helpers=None,
            rate_term_projections=None,
            delivery_deadline_for_pool=(
                runtime.site_projections.pool_delivery_deadline
                if projected is not None else (lambda _site, _pool: pool_deadline)
            ),
            default_penalty_periods=default_penalty_periods,
            payments_client_for_owner=payments,
        )
        clauses = [
            *(clause.model_dump(mode="json", exclude_none=True) for clause in runtime.publication_clauses),
            *(payment_clauses(delivery_deadline_seconds=clause_deadline) if payments_section else []),
        ]
        runtime = dataclasses.replace(
            runtime,
            # A deal's unconfirmed-funding bound is read from the runtime's site
            # projection state, as the composition root wires it.
            db=SQLiteClient(
                runtime.db.db_path, domain=runtime.domain,
                pool_bound=pool_bound_reader(runtime.site_projections),
            ),
            settlement_composition=composition,
            publication_clauses=tuple(
                SettlementPublicationClause.model_validate(clause) for clause in clauses
            ),
            **({"lifecycle_clock": clock} if clock is not None else {}),
        )
        app = _app(runtime)
        publisher = TrustedIdentitySet(identities=(SELLER_SIGNER.identity,))
        if serve:
            with serving(app) as url:
                async with StorefrontClient(
                    url, signer=ADMIN_SIGNER, caller_role="admin", expected_publishers=publisher,
                ) as admin, StorefrontClient(
                    url, signer=BUYER_SIGNER, caller_role="buyer", expected_publishers=publisher,
                ) as buyer, LifecycleClient(url, BUYER_SIGNER, publisher) as buyer_lifecycle:
                    world = RecurringWorld(
                        admin, buyer, runtime.db, declarations, buyer_lifecycle, capacity, provisioning, url,
                        registries=getattr(runtime.registry_configuration, "recording", None),
                        runtime=runtime, app=app,
                    )
                    world.declare(treatments)
                    yield world
            return
        async with app.router.lifespan_context(app):
            async with _admin_client(app) as admin, StorefrontClient(
                "http://seller",
                signer=BUYER_SIGNER,
                caller_role="buyer",
                expected_publishers=publisher,
                transport=httpx.ASGITransport(app=app),
            ) as buyer, LifecycleClient(
                "http://seller", BUYER_SIGNER, publisher,
                transport=httpx.ASGITransport(app=app),
            ) as buyer_lifecycle:
                world = RecurringWorld(
                    admin, buyer, runtime.db, declarations, buyer_lifecycle, capacity, provisioning,
                    registries=getattr(runtime.registry_configuration, "recording", None),
                    runtime=runtime, app=app,
                )
                world.declare(treatments)
                yield world
