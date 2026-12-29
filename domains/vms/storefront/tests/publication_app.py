"""The VM storefront app as its publication loop runs, for integration tests.

The app is built from the routers under test with the container wired the way the
composition root wires it, and it is driven only through the canonical
``StorefrontClient``. Settlement is configured for real — ``[Settlement]`` and
``[pricing].settlements`` — so each publication cycle compiles its clauses through
the request path a deployed storefront runs. The external boundaries are replaced
where this codebase wraps them: the capacity site is the in-memory fake the other
storefront suites use, the storefront's projection state is built over fake sites
serving the harness's pool lists, and the settlement composition is a double
standing where the mechanism clients would.

The settings select both compute domains, as a combined storefront does, so every
cycle rebuilds the two-registration registry a deployed loop builds.
"""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace
from copy import deepcopy
from collections.abc import AsyncIterator, Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
from core_storefront import multi_registry_client
from core_storefront.multi_registry_client import RegistryListings
from fastapi import FastAPI
from registry_client.models import ListingSummary
from market_config.config_loader import ChainConfig
from market_capacity_publication import ListingLocks, SiteDerivationLog
from market_capacity_publication.capacity_remote import reset_site_event_cursors
from market_site_client.fixtures.resource_pools import (
    build_projected_resource,
    build_resource_pool_row,
)
import market_policy.negotiation_thread as thread_store
from market_contact_exchange import MECHANISM as CONTACT_MECHANISM
from market_contact_exchange import ContactExchangeClient
from market_core.schemas import RateValue, derive_settlement_option_id
from core_storefront.service_peers import ServicePeerTrust
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_policy.identity import Identity as PolicyIdentity
from market_settlement_runtime.rate_servicing import RateServicing
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy
from market_settlement_runtime import (
    MechanismReadiness,
    ReadinessBlocker,
    SettlementRuntime,
    SettlementSQLiteRepository,
)
from storefront_client.client import StorefrontClient

from market_alkahest.dev_chain import anvil_address_book_path
import market_storefront.container as container
import market_storefront.admission as admission

# The server module completes the controllers' import cycle, as the admin API
# tests rely on; importing a controller first leaves it partially initialized.
import market_storefront.server  # noqa: F401  (import order, see above)
from market_storefront.server import build_pool_override_service
from market_storefront.services.publication_terms import (
    parse_configured_admissibility_default,
)
import market_storefront.negotiation_runtime as negotiation_runtime
from market_storefront.contact_exchange import build_vm_contact_exchange
from market_storefront.controllers.admin_controller import (
    pool_overrides_router,
    publication_approvals_router,
)
from market_storefront.controllers.admin_controller import router as admin_router
from market_storefront.controllers.introductions_controller import (
    router as introductions_router,
)
from market_storefront.controllers.listings_controller import (
    admin_router as listings_admin_router,
)
from market_storefront.controllers.listings_controller import router as listings_router
from market_storefront.controllers.negotiate_controller import router as negotiate_router
from market_storefront.controllers.negotiations_controller import (
    router as negotiations_router,
)
from market_storefront.controllers.system_controller import router as system_router
from market_storefront.services.listing_service import ListingService
from market_storefront.services.publication_permissions import vm_acceptance_guard
from market_storefront.services.publication_loop import wake_publication_loop
from market_storefront.services.system_service import SystemService
from market_storefront.settlement_composition import (
    build_storefront_settlement_registry,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils.migrations import migrate_storefront_database
from market_storefront.utils.sqlite_client import SQLiteClient
from tests._settings_overrides import replaced_setting, settings_overrides
from tests.custody_keysets import keyset_text
from tests.fake_site import (
    TEST_MARKETPLACE_SIGNER,
    FakeProjectionSite,
    FakeSite,
    capacity_runtime_over_sites,
    site_projection_state,
)

SITE = "site-a"
#: The second configured site, composed only when a test asks for it.
SITE_B = "site-b"

# Development signers and addresses; none is ever used on a public network.
ADMIN_SIGNER = Ed25519Signer(b"\x71" * 32)
BUYER_SIGNER = Ed25519Signer(b"\x72" * 32)
REGISTRY_SIGNER = Ed25519Signer(b"\x73" * 32)
#: The provisioning service's signer, for the capacity-released callback.
SERVICE_SIGNER = Ed25519Signer(b"\x74" * 32)
_ADMINISTRATORS = TrustedIdentitySet(identities=(ADMIN_SIGNER.identity,))
_PUBLISHERS = TrustedIdentitySet(identities=(TEST_MARKETPLACE_SIGNER.identity,))
#: The storefront's configured seller wallet; a development value, never used
#: on a public network.
SELLER_WALLET = "0x" + "33" * 20
#: The token and escrow contract the harness's Alkahest options name;
#: development values, never used on a public network.
_TOKEN = "0x" + "22" * 20
_ESCROW_ADDRESS = "0x" + "11" * 20

STOREFRONT_DOMAINS = [
    {
        "contribution": "vms",
        "offering_mode": "vm",
        "domain_identity": "compute.v1",
        "contract_version": "1.0",
    },
    {
        "contribution": "bare_metal",
        "offering_mode": "bare_metal",
        "domain_identity": "bare_metal.v1",
        "contract_version": "1.0",
    },
]
SETTLEMENT = {
    "schema_version": 1,
    "priority": ["alkahest.v1"],
    # The development chain's address book, which the kit installs.
    "alkahest": {
        "enabled": True,
        "address_books": {"anvil": str(anvil_address_book_path())},
    },
}


#: The seller contacts a contact-exchange app reveals, one per configured site.
#: Development values on a reserved domain.
SITE_CONTACTS = {
    "site-a": {"email": "sales@site-a.invalid"},
    "site-b": {"email": "sales@site-b.invalid"},
}


def contact_settlement(origins: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:
    """``[Settlement]`` composing contact exchange beside Alkahest, keyed by site."""
    return {
        **SETTLEMENT,
        "priority": ["alkahest.v1", CONTACT_MECHANISM],
        "contact": {
            "enabled": True,
            "origins": {
                site: {"contact_payload": dict(contact)} for site, contact in origins.items()
            },
            "profiles": {
                "default": {"channel": "email", "terms": "Quoted per engagement."}
            },
        },
    }


def contact_clause() -> dict[str, Any]:
    """One contact-exchange publication clause, as a pool override states it."""
    return {
        "mechanism": CONTACT_MECHANISM,
        "asset": "introduction",
        "mechanism_input": {"profile": "default"},
    }


def settlement_clause(rate: str = "100") -> dict[str, Any]:
    """One Alkahest publication clause, as `[pricing].settlements` holds it.

    The rate is integral so the composition double can carry it into an escrow
    rate, which is in base units, without the token-decimal conversion the real
    Alkahest composition performs.
    """
    return {
        "mechanism": "alkahest.v1",
        "asset": _TOKEN,
        "rate": rate,
        "per": "hour",
        "mechanism_input": {
            "chain": "anvil",
            "escrow_kind": "erc20_escrow_obligation_default",
        },
    }


class SettlementCompositionDouble:
    """The settlement composition at the mechanism boundary.

    Clauses compile against the real configuration registry and settlement
    configuration. Artifact construction, which the real composition delegates to
    mechanism clients, yields one accepted escrow and its exact option per Alkahest clause; a
    contact-exchange clause, which needs no client, is built by the real
    registry, and so is acceptance. ``mechanism_fulfillment`` is the per-test
    declaration of which mechanisms VM fulfils through capacity, exposed as the
    ``fulfils_through_capacity`` of each seller stage, as the real stage table
    declares it.
    """

    #: A blocker Alkahest readiness reports, or ``None`` for a ready Alkahest.
    #: While one is set, publication suppresses Alkahest's clauses as the real
    #: composition does: no accepted escrow, no option, and Alkahest unready.
    alkahest_blocker: ReadinessBlocker | None = None
    #: Several blockers Alkahest readiness reports together, as
    #: ``alkahest_blocker`` reports one.
    alkahest_blockers: tuple[ReadinessBlocker, ...] = ()
    #: Blockers by chain, reported where readiness judges that chain: the
    #: chains asked about, or every configured one when none is.
    chain_blockers: Mapping[str, ReadinessBlocker] = {}

    def __init__(self, mechanism_fulfillment: Mapping[str, bool]) -> None:
        self.rate_servicing = RateServicing()
        # Every registry read: none unread, so no dispute authority is withheld.
        self.disputes = RegistryDisputePolicy.from_document({})
        self.rate_term_projections = {}
        self.configuration_registry = build_storefront_settlement_registry()
        self.settlement_config = self.configuration_registry.resolve(
            storefront_config.settlement_config_mapping(), role="seller"
        )
        self.seller_stages = {
            mechanism: SimpleNamespace(fulfils_through_capacity=fulfils)
            for mechanism, fulfils in mechanism_fulfillment.items()
        }

    async def _registry_options(self, resources, clauses) -> list[dict[str, Any]]:
        contact = [clause for clause in clauses or () if clause.mechanism == CONTACT_MECHANISM]
        if not contact or CONTACT_MECHANISM not in self.settlement_config.priority:
            return []
        readiness = {
            status.mechanism: status
            for status in await self.configuration_registry.ordered_readiness(
                self.settlement_config, role="seller"
            )
        }
        status = readiness.get(CONTACT_MECHANISM)
        if status is None or not status.ready:
            return []
        options: list[dict[str, Any]] = []
        for clause in contact:
            built = self.configuration_registry.build_option(
                status,
                self.settlement_config,
                role="seller",
                resources={**resources, "publication_clause": clause},
            )
            options.extend(built["settlement_options"])
        return options

    def accepted_obligation_dispatch(self) -> dict[str, Any]:
        """The real registry dispatch, as the composition root installs it."""
        dispatch: dict[str, Any] = {}
        for mechanism_id in self.settlement_config.priority:
            registration = self.configuration_registry.registration(mechanism_id)
            if registration.accepted_obligation_builder is None:
                continue

            def build(option, context, *, _mechanism_id: str = mechanism_id):
                return self.configuration_registry.build_accepted_obligation(
                    _mechanism_id,
                    option,
                    self.settlement_config,
                    role="seller",
                    context=context,
                )

            dispatch[mechanism_id] = build
        return dispatch

    async def readiness(self, *, chains=()):
        """Each mechanism's readiness, evaluated by the real registry.

        Alkahest's preflight reads the chain probe the container holds, as the
        real composition hands it, and the harness's seller wallet and chains.
        """
        resources = {
            "wallet": {"address": SELLER_WALLET},
            "chains": dict(storefront_config.CHAINS),
            "default_chain": "anvil",
        }
        if container.resolved_alkahest_chain_probe is not None:
            resources["chain_probe"] = container.resolved_alkahest_chain_probe
        statuses = await self.configuration_registry.ordered_readiness(
            self.settlement_config, role="seller", resources=resources
        )
        blockers = self.alkahest_blockers or (
            (self.alkahest_blocker,) if self.alkahest_blocker is not None else ()
        )
        blockers += tuple(
            self.chain_blockers[chain]
            for chain in (chains or storefront_config.CHAINS)
            if chain in self.chain_blockers
        )
        if not blockers:
            return statuses
        # The blocker a test sets is what publication reports, so readiness
        # reports it too.
        return tuple(
            MechanismReadiness(
                mechanism=status.mechanism,
                configured=True,
                enabled=True,
                ready=False,
                blockers=blockers,
            )
            if status.mechanism == "alkahest.v1"
            else status
            for status in statuses
        )

    async def publication_artifacts(self, resources, clauses=None):
        options = await self._registry_options(resources, clauses)
        blockers = self.alkahest_blockers or (
            (self.alkahest_blocker,) if self.alkahest_blocker is not None else ()
        )
        if blockers:
            return [], options, (
                MechanismReadiness(
                    mechanism="alkahest.v1",
                    configured=True,
                    enabled=True,
                    ready=False,
                    blockers=blockers,
                ),
            )
        accepted = [
            {
                "chain_name": str(clause.mechanism_input["chain"]),
                "escrow_address": _ESCROW_ADDRESS,
                "literal_fields": {"token": clause.asset},
                "rates": [
                    {"field": "amount", "per": clause.per, "value": clause.rate}
                ],
            }
            for clause in clauses or ()
            if clause.mechanism == "alkahest.v1"
        ]
        if accepted:
            built = self.configuration_registry.build_option(
                MechanismReadiness(
                    mechanism="alkahest.v1", configured=True, enabled=True, ready=True
                ),
                self.settlement_config,
                role="seller",
                resources={
                    "accepted_escrows": accepted,
                    "wallet": {"address": SELLER_WALLET},
                    "chains": dict(storefront_config.CHAINS),
                },
            )
            options.extend(built["settlement_options"])
        # Release conditions are derived only under a ready Alkahest, so the
        # double reports Alkahest ready wherever it builds Alkahest options, as
        # the real composition's readiness does.
        readiness = (
            (
                MechanismReadiness(
                    mechanism="alkahest.v1", configured=True, enabled=True, ready=True
                ),
            )
            if accepted
            else ()
        )
        return accepted, options, readiness


REGISTRY_URLS = ("http://registry-a.test", "http://registry-b.test")


def _refuse_registry_probe(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


#: System status's registry health probes, refused as by registries that are
#: down: ``RecordingRegistries`` stands in for publication's registry client and
#: serves no health route, so no probe leaves the process.
REFUSED_REGISTRY_PROBES = httpx.MockTransport(_refuse_registry_probe)


class RecordingRegistries:
    """The storefront's registry client, recording what each registry is sent.

    Stands where ``MultiRegistryClient`` wraps the independently operated
    registries, so publication runs its real fan-out and result recording and
    every registry answers success. ``sent`` holds, in order,
    ``(operation, registry_url, listing_id, request)`` with each request as the
    JSON the client would serialize.

    A registry's read of the storefront's open listings returns only what a
    test planted there with :meth:`plant` -- a listing the storefront did not
    publish through this double -- and a close it is sent removes it.
    ``publisher_reads`` records the principal each read named.

    A registry's descriptor read returns what ``descriptors`` holds for it, its
    descriptor as the real client returns it once verified, or ``None``
    for a registry whose read fails, as every registry's does until a test
    sets one; ``descriptor_reads`` records the registries each read selected.
    """

    def __init__(self) -> None:
        self.urls = REGISTRY_URLS
        self.sent: list[tuple[str, str, str, dict[str, Any]]] = []
        # (operation, registry_url) pairs that fail until removed; an update's
        # operation is the status it sets.
        self.failing: set[tuple[str, str]] = set()
        self.planted: dict[str, list[ListingSummary]] = {url: [] for url in REGISTRY_URLS}
        self.publisher_reads: list[Any] = []
        self.descriptors: dict[str, Any] = {url: None for url in REGISTRY_URLS}
        self.descriptor_reads: list[list[str]] = []
        #: Set whenever a publish is sent, for a test waiting on a cycle a
        #: loop runs on its own.
        self.published = asyncio.Event()

    async def get_descriptors(self, registries=None):
        selected = [url for url in self.urls if registries is None or url in registries]
        self.descriptor_reads.append(selected)
        return {url: self.descriptors[url] for url in selected}

    def plant(self, url: str, listing_id: str, *, offering_mode: str) -> None:
        """An open listing at ``url``, under the storefront's principal."""
        self.planted[url].append(
            ListingSummary(
                id=listing_id,
                status="open",
                listing_resource={"offering_mode": offering_mode},
            )
        )

    async def list_publisher_listings_per_registry(self, principal):
        self.publisher_reads.append(principal)
        return [RegistryListings(url, tuple(self.planted[url])) for url in self.urls]

    def __call__(self, *_args: Any, **_kwargs: Any) -> "RecordingRegistries":
        return self

    async def __aenter__(self) -> "RecordingRegistries":
        return self

    async def __aexit__(self, *_exc: Any) -> bool:
        return False

    @staticmethod
    def _json(request: Any) -> dict[str, Any]:
        return request.to_dict()

    def _result(self, operation: str, url: str) -> dict[str, Any]:
        if (operation, url) in self.failing:
            return {"registry_url": url, "success": False, "error": "unreachable"}
        return {"registry_url": url, "success": True, "response": {"ok": True}}

    async def publish_listing_per_registry(self, *, payloads):
        results = []
        for url, request in payloads.items():
            body = self._json(request)
            self.sent.append(("publish", url, str(body.get("listing_id")), body))
            self.published.set()
            # Each result carries the payload sent, as the real client's does.
            results.append({**self._result("publish", url), "payload": body})
        return results

    async def update_listing_per_registry(self, *, listing_id, payloads):
        results = []
        for url, request in payloads.items():
            body = self._json(request)
            self.sent.append(("update", url, listing_id, body))
            result = self._result(str(body.get("status")), url)
            if result["success"] and body.get("status") == "closed":
                self.planted[url] = [
                    item for item in self.planted[url] if item.id != listing_id
                ]
            results.append(result)
        return results

    def to(self, operation: str, listing_id: str) -> list[tuple[str, dict[str, Any]]]:
        """``(registry_url, request)`` for one operation on one listing."""
        return [
            (url, body)
            for sent, url, listing, body in self.sent
            if sent == operation and listing == listing_id
        ]


@contextlib.contextmanager
def recorded_registries() -> Iterator[RecordingRegistries]:
    """Configure the two test registries, each pinned to its authority, with
    ``RecordingRegistries`` standing for their client.

    A storefront publishes to every configured registry, so a test that
    publishes, closes, or reopens a listing needs registries to reach.
    """
    recording = RecordingRegistries()
    with contextlib.ExitStack() as stack:
        stack.enter_context(replaced_setting("registry.urls", list(REGISTRY_URLS)))
        stack.enter_context(
            replaced_setting(
                "registry.authorities",
                {
                    url: {
                        "authority": f"registry-{index}",
                        "principals": [REGISTRY_SIGNER.identity.model_dump(mode="json")],
                    }
                    for index, url in enumerate(REGISTRY_URLS)
                },
            )
        )
        stack.enter_context(
            patch.object(multi_registry_client, "MultiRegistryClient", recording)
        )
        yield recording


def pool(
    pool_id: str,
    *,
    backing: str,
    gpu_model: str | None = "H100",
    gpu_count: int = 1,
    enabled: bool = True,
    capacity: dict[str, int] | None = None,
    available: dict[str, int] | None = None,
    **tags: Any,
) -> dict[str, Any]:
    """One projected fungible pool with a single member.

    ``capacity`` declares every dimension of the member; without it the member
    declares ``gpu_count`` only. ``available`` defaults to the capacity. A
    member with ``gpu_model=None`` declares no GPU model, as a machine without
    GPUs does.

    Built by the site client's contract fixture, the shape the provisioning
    service's own tests validate its projection against.
    """
    policy_tags = {"listing_cardinality_mode": "fungible", "region": "us-east", **tags}
    attributes = {"region": policy_tags["region"]}
    if gpu_model is not None:
        attributes["gpu_model"] = gpu_model
    return build_resource_pool_row(
        pool_id,
        capacity_backing=backing,
        enabled=enabled,
        policy_tags=policy_tags,
        resources=[
            build_projected_resource(
                f"{pool_id}-res",
                capacity=capacity if capacity is not None else {"gpu_count": gpu_count},
                available=available,
                # A claim matches region against the declaration itself, so the
                # member declares the region its pool advertises.
                attributes=attributes,
            )
        ],
    )


class HarnessProjectionSite(FakeProjectionSite):
    """The harness's pool list as its site serves it to the projection state.

    Tests edit the list in place, and the storefront holds it as of its last
    poll or refresh, as it holds any site's projection. With a ``site``, each
    resource-pool fetch also writes that fake site's live availability into
    every member it holds, so a reservation there reaches the storefront exactly
    when the storefront refreshes the site, and never otherwise. Its
    capacity-bucket family is derived from the same list. ``failing``
    fails every call, as a site mid-outage does.
    """

    def __init__(self, pools: list[dict[str, Any]], site: "FakeSite | None" = None) -> None:
        super().__init__(resource_pools=pools, derive_buckets=True)
        self.site = site

    @property
    def pools(self) -> list[dict[str, Any]]:
        return self.resource_pools

    def _write_availability(self) -> None:
        if self.site is not None and not self.failing:
            for projected in self.pools:
                for member in projected.get("resources") or []:
                    resource_id = member.get("physical_resource_id")
                    if resource_id in self.site.resources:
                        member["available"] = self.site.available_dimensions(resource_id)

    async def resource_pool_projection(self) -> dict[str, Any]:
        self._write_availability()
        return await super().resource_pool_projection()

    async def capacity_bucket_projection(self) -> dict[str, Any]:
        self._write_availability()
        return await super().capacity_bucket_projection()


@dataclass
class PublicationApp:
    client: StorefrontClient
    seller: StorefrontClient
    db: SQLiteClient
    pools: list[dict[str, Any]]
    composition: SettlementCompositionDouble
    site: FakeSite
    buyer: StorefrontClient | None = None
    registries: RecordingRegistries | None = None
    projection: HarnessProjectionSite | None = None
    site_b: FakeSite | None = None
    pools_b: list[dict[str, Any]] | None = None
    projection_b: HarnessProjectionSite | None = None
    service: StorefrontClient | None = None
    app: FastAPI | None = None
    contact_exchange: Any = None
    site_projections: Any = None
    #: One entry per publication wake the projection state raised.
    wakes: list[None] | None = None

    def set_settlement_clauses(self, clauses: list[dict[str, Any]]) -> None:
        """Replace `[pricing].settlements`, the storefront-wide durable terms."""
        storefront_config.settings.set(
            "pricing.settlements", deepcopy(clauses), merge=False
        )


#: The harness's introduction custody keyset, one per test process, so an app
#: restarted over another's database holds the key its contacts were stored under.
HARNESS_KEYSET = keyset_text()


@contextlib.asynccontextmanager
async def publication_app(
    tmp_path: Path,
    *,
    mechanism_fulfillment: Mapping[str, bool] | None = None,
    negotiation: bool = False,
    negotiation_options: Mapping[str, Any] | None = None,
    second_site: bool = False,
    contacts: Mapping[str, Mapping[str, str]] | None = None,
    admissibility_default: Mapping[str, Any] | None = None,
    unreachable_sites: Collection[str] = (),
    settlement_configuration: Mapping[str, Any] | None = None,
    settlement_composition_factory: Callable[[Mapping[str, bool]], Any] = SettlementCompositionDouble,
    custody_keyset: str | None = None,
    migrate_database: Callable[[Path], Any] = migrate_storefront_database,
    registries: Callable[[], contextlib.AbstractContextManager[Any]] = recorded_registries,
) -> AsyncIterator[PublicationApp]:
    """Run the VM storefront app for publication tests.

    ``mechanism_fulfillment`` defaults to the VM composition's own declaration,
    under which an unbacked listing has no settlement option it may publish.
    ``negotiation`` adds the negotiation route, its runtime, and a buyer client,
    so a listing the loop published can be negotiated in the same app.
    Publication goes to two registries, recorded by ``RecordingRegistries``, as
    a storefront always publishes to every configured registry. ``registries``
    configures them and supplies the app's ``registries``, for a test that
    serves real ones.
    ``second_site`` configures ``SITE_B`` after ``SITE``, with its own fake site,
    pool list, and projection cache; ``SITE`` stays the home site.
    ``contacts`` composes contact exchange, keyed by site, as the lifespan composes
    it: the real registry builds its options and acceptance, a real settlement
    runtime over the app's database drives its obligation, and the introduction
    routes are mounted. Implies ``negotiation``. Its introductions are held in
    custody under ``custody_keyset``, ``[introduction_custody] keyset``, or the
    harness's own keyset, which every app in the process shares so a restart
    reads what the first app stored.
    ``admissibility_default`` is configured as ``[admissibility.defaults.vm]``
    and parsed as the lifespan parses it, so publication, reconciliation, and the
    override write check all judge against it.
    ``unreachable_sites`` fail their projections from the first load, as sites
    a restarting storefront cannot reach; a test clears ``failing`` to bring
    one back. A second app over the same ``tmp_path`` reopens the first's
    database, which is how a test restarts the storefront. ``migrate_database``
    brings that database to a chain's head, the image's own unless a test
    passes an earlier chain.
    """
    negotiation = negotiation or contacts is not None
    pools: list[dict[str, Any]] = []
    projection = HarnessProjectionSite(pools)
    pools_b: list[dict[str, Any]] = []
    projection_b = HarnessProjectionSite(pools_b)
    projection.failing = SITE in unreachable_sites
    projection_b.failing = SITE_B in unreachable_sites
    # Each app has a fresh fake site whose events restart at version one, while
    # the capacity-event cursor is process-wide; a cursor left by an earlier app
    # would skip this site's first events.
    reset_site_event_cursors()
    chains = {
        "anvil": ChainConfig(name="anvil", rpc_url="http://anvil.test", chain_id=31337)
    }
    with contextlib.ExitStack() as stack:
        recording = stack.enter_context(registries())
        stack.enter_context(settings_overrides(**{"wallet.address": SELLER_WALLET}))
        # Replaced rather than overridden: an override merges into the test
        # configuration's own values, which would append to its lists.
        stack.enter_context(replaced_setting("storefront_domains", STOREFRONT_DOMAINS))
        stack.enter_context(
            replaced_setting(
                "settlement",
                settlement_configuration if settlement_configuration is not None
                else contact_settlement(contacts) if contacts is not None else SETTLEMENT,
            )
        )

        stack.enter_context(
            replaced_setting("pricing.settlements", [settlement_clause()])
        )
        stack.enter_context(
            replaced_setting(
                "introduction_custody",
                {"keyset": custody_keyset if custody_keyset is not None else HARNESS_KEYSET},
            )
        )
        if admissibility_default is not None:
            # Replaced at its root: unsetting a dotted key leaves the table behind.
            stack.enter_context(
                replaced_setting(
                    "admissibility", {"defaults": {"vm": admissibility_default}}
                )
            )
        stack.enter_context(patch.dict(storefront_config.CHAINS, chains, clear=True))

        stack.enter_context(
            patch.object(
                admission,
                "administrator_configs",
                lambda: {"operator": _ADMINISTRATORS},
            )
        )
        registry = storefront_config.storefront_domain_registry()
        # A second app over the same path finds the database migrated and
        # applies nothing.
        migrate_database(tmp_path / "storefront.db")
        db = SQLiteClient(db_path=str(tmp_path / "storefront.db"), registry=registry)
        composition = settlement_composition_factory(
            mechanism_fulfillment
            if mechanism_fulfillment is not None
            else {"alkahest.v1": True, "arkhai.payments.v1": True}
        )
        site = FakeSite(deliverable_modes={"vm"})
        # The site's live answer is the same list the storefront's cache holds,
        # until a test gives the site a different generation.
        site.pool_projection = pools
        projection.site = site
        site_b = FakeSite(deliverable_modes={"vm"}) if second_site else None
        if site_b is not None:
            site_b.pool_projection = pools_b
            projection_b.site = site_b
        capacity = capacity_runtime_over_sites(
            {SITE: site, **({SITE_B: site_b} if site_b is not None else {})},
            sqlite_client_factory=lambda: db,
            # Bound to the projection state built below, as the root binds it.
            site_projections=lambda: site_projections,
        )
        # The storefront's one projection state, over the harness's sites,
        # loaded as startup loads it. Each wake is recorded, then raised as
        # production raises it.
        wakes: list[None] = []

        def wake() -> None:
            wakes.append(None)
            wake_publication_loop()

        site_projections = site_projection_state(
            {SITE: projection, **({SITE_B: projection_b} if second_site else {})},
            on_resource_pool_change=wake,
        )
        await site_projections.poll_once()
        registration = registry.resolve_mode("vm")
        listings = ListingService(
            registry=registry,
            binding=registration.binding,
            domain=registration.contract,
            capacity_runtime=capacity,
            site_projections=site_projections,
            sqlite_client=db,
            marketplace_signer=TEST_MARKETPLACE_SIGNER,
            alkahest_clients={},
            settlement_composition_provider=lambda: composition,
        )
        previous = {
            name: getattr(container, name, None)
            for name in (
                "resolved_sqlite_client",
                "resolved_listing_service",
                "resolved_capacity_runtime",
                "resolved_listing_locks",
                "resolved_site_projections",
                "resolved_site_derivation_log",
                "resolved_domain_registry",
                "resolved_marketplace_signer",
                "resolved_system_service",
                "resolved_pool_override_service",
                "resolved_admissibility_default",
                "resolved_contact_exchange",
                "resolved_service_peer_trust",
            )
        }
        container.resolved_sqlite_client = db
        container.resolved_listing_service = listings
        container.resolved_capacity_runtime = capacity
        container.resolved_listing_locks = ListingLocks()
        container.resolved_site_projections = site_projections
        container.resolved_site_derivation_log = SiteDerivationLog()
        container.resolved_domain_registry = registry
        container.resolved_marketplace_signer = TEST_MARKETPLACE_SIGNER
        container.resolved_system_service = SystemService(
            sqlite_client=db,
            marketplace_signer=TEST_MARKETPLACE_SIGNER,
            site_projections=site_projections,
            registry_probe_transport=REFUSED_REGISTRY_PROBES,
        )
        container.resolved_admissibility_default = (
            parse_configured_admissibility_default()
        )
        container.resolved_pool_override_service = build_pool_override_service(
            sqlite_client=db,
            capacity_runtime=capacity,
            site_projections=site_projections,
            admissibility_default=container.resolved_admissibility_default,
        )
        routers: tuple[Any, ...] = ()
        if negotiation:
            previous["resolved_negotiation_runtime"] = getattr(
                container, "resolved_negotiation_runtime", None
            )
            thread_store.get_thread_store(
                sqlite_client=db,
                identity=PolicyIdentity(agent_url="http://test-seller:8001"),
            )
            container.resolved_negotiation_runtime = (
                negotiation_runtime.build_vm_negotiation_runtime(
                    registration.contract,
                    registry=registry,
                    binding=registration.binding,
                    capacity_runtime=capacity,
                    site_projections=site_projections,
                    rate_servicing=composition.rate_servicing,
                    rate_term_projections=composition.rate_term_projections,
                    **{
                        "accepted_obligation_dispatch": (
                            composition.accepted_obligation_dispatch()
                            if contacts is not None else None
                        ),
                        # The composition's stage, as the composition root hands
                        # it; the double composes none.
                        "arkhai_payments_stage": getattr(composition, "arkhai_payments_stage", None),
                        # As the composition root composes it: none in
                        # `automatic` mode.
                        "acceptance_guard": vm_acceptance_guard(
                            composition=lambda: composition,
                            site_projections=site_projections,
                            admissibility_default=container.resolved_admissibility_default,
                        ),
                        **(negotiation_options or {}),
                    },
                )
            )
            routers = (negotiate_router, negotiations_router)
        contact_exchange = None
        if contacts is not None:
            repository = SettlementSQLiteRepository(db.db_path)
            composition.repository = repository
            composition.runtime = SettlementRuntime(
                repository, {CONTACT_MECHANISM: ContactExchangeClient()}
            )
            contact_exchange = build_vm_contact_exchange(
                sqlite_client=db,
                settlement_composition=composition,
                known_origins=capacity.site_ids,
                delivery=None,
            )
            container.resolved_contact_exchange = contact_exchange
            routers = (*routers, introductions_router)
        try:
            admission.initialize_administrator_identities(db.db_path)
            # The provisioning service's capacity-released callback authenticates
            # as a service peer trusted for the home site, seeded as the lifespan
            # seeds it.
            service_peer_trust = ServicePeerTrust(
                db.db_path,
                {
                    "provisioning": (
                        "service",
                        SITE,
                        TrustedIdentitySet(identities=(SERVICE_SIGNER.identity,)),
                    )
                },
            )
            service_peer_trust.seed()
            container.resolved_service_peer_trust = service_peer_trust
            app = FastAPI()
            for router in (
                system_router,
                admin_router,
                pool_overrides_router,
                publication_approvals_router,
                listings_router,
                listings_admin_router,
                *routers,
            ):
                app.include_router(router)
            app = admission.install_admission(app)
            transport = httpx.ASGITransport(app=app)
            async with StorefrontClient(
                "http://test",
                transport=transport,
                signer=ADMIN_SIGNER,
                caller_role="admin",
                expected_publishers=_PUBLISHERS,
            ) as client, StorefrontClient(
                "http://test",
                transport=transport,
                signer=TEST_MARKETPLACE_SIGNER,
                caller_role="seller",
                expected_publishers=_PUBLISHERS,
            ) as seller, StorefrontClient(
                "http://test",
                transport=transport,
                signer=BUYER_SIGNER,
                caller_role="buyer",
                expected_publishers=_PUBLISHERS,
            ) as buyer, StorefrontClient(
                "http://test",
                transport=transport,
                signer=SERVICE_SIGNER,
                caller_role="service",
                expected_publishers=_PUBLISHERS,
            ) as service:
                yield PublicationApp(
                    client,
                    seller,
                    db,
                    pools,
                    composition,
                    site,
                    buyer if negotiation else None,
                    recording,
                    projection,
                    site_b,
                    pools_b if second_site else None,
                    projection_b if second_site else None,
                    service,
                    app,
                    contact_exchange,
                    site_projections,
                    wakes,
                )
        finally:
            reset_site_event_cursors()
            thread_store._thread_store = None
            for name, value in previous.items():
                setattr(container, name, value)
