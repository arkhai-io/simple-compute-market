"""The storefront's listing derivation, as its container composes it.

Library integration: the container's ``LISTING_DERIVATION`` and its quota
publication over the storefront's real SQLite persistence and the publication
kit's projection state. The credits service is a double standing in for the
capacity runtime, registering routes that carry the API-credit route view; the
settlement composition and, where a test sends to one, the registry are
doubled where the container resolves them. Each pass polls the double, as the
``listing-derivation`` step does, unless a test runs the capacity-event
reconciler or the failure policy's reopen, which read the projections already
held.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from jsonschema import Draft202012Validator

from core_storefront.capacity import CapacityDelta
from core_storefront.multi_registry_client import RegistryListings
from market_alkahest import ALKAHEST_CONFIG_KEY, AlkahestSettlementConfig
from market_alkahest.dev_chain import anvil_address_book_path
from market_capacity_publication import CapacityReconcileContext, SiteProjectionState
from market_config.config_loader import ChainConfig
from market_core.schemas import SettlementOption
from registry_client.models import ListingSummary

from arkhai_api_selling.derivation import POOL_UNRESOLVABLE, SITE_PROJECTION_UNKNOWN
from arkhai_api_selling.migrations import migrate_storefront_database
from arkhai_api_selling.persistence import refuse_unbound_listings
from arkhai_api_selling.quota_listing import listing_source

from apicredits_storefront import container
from apicredits_storefront.domain_runtime import get_market_domain_contract
from apicredits_storefront.migrate import CHAIN
from apicredits_storefront.container import (
    SELLER_STAGES,
    SELLING_CONTRIBUTIONS,
    storefront_sqlite_client,
)
from apicredits_storefront.utils import config as storefront_config
from market_identity import Ed25519Signer
from market_settlement_runtime import MechanismReadiness, ReadinessBlocker
from tests._settings_overrides import replaced_setting, settings_overrides
from tests.credit_routes import OPENAPI_URL, CreditsAuthority
from tests.integration.credit_negotiation import payment_option
from tests.listing_bindings import upsert_bound_listing

_SELLER_SIGNER = Ed25519Signer(bytes.fromhex("22" * 32))
SELLER_PRINCIPAL = _SELLER_SIGNER.identity
SITE = "tokens"
SERVICE = "Acme"

_ALKAHEST_ESCROW = {
    "chain_name": "anvil",
    "escrow_address": "0x" + "11" * 20,
    "literal_fields": {"token": "0x" + "01" * 20},
    "rates": [{"field": "amount", "per": "token", "value": "100"}],
}

#: The credits service's capacity site; a deterministic development principal
#: on a reserved domain, never used on any network.
_SITES = {
    SITE: {
        "url": "http://tokens.invalid:8082",
        "expected_authorities": {
            "identities": [Ed25519Signer(bytes.fromhex("33" * 32)).identity.model_dump(mode="json")]
        },
    }
}


def _offer(service: str = SERVICE, **terms) -> dict:
    return {"service": service, **(terms or {"accepted_escrows": [dict(_ALKAHEST_ESCROW)]})}


class _AnvilAddressBook:
    """An Alkahest section naming only the development chain's address book."""

    def mechanism_config(self, key):
        if key != ALKAHEST_CONFIG_KEY:
            return None
        return AlkahestSettlementConfig.model_validate(
            {"address_books": {"anvil": str(anvil_address_book_path())}}
        )


class _SettlementComposition:
    """Stands in for settlement: Alkahest ready, so the escrows an offer
    states publish, their release conditions derived from the development
    chain's address book."""

    stages = SELLER_STAGES
    settlement_config = _AnvilAddressBook()
    mechanism_resources = {
        "chains": {"anvil": ChainConfig(name="anvil", rpc_url="http://anvil.test", chain_id=31337)}
    }

    async def readiness(self, *, accepted_escrows=()) -> tuple[MechanismReadiness, ...]:
        return (
            MechanismReadiness(
                mechanism="alkahest.v1", configured=True, enabled=True, ready=True
            ),
        )

    async def publication_artifacts(self, _facts, _clauses):
        return [], [], ()

    def canonical_mechanism(self, name: str) -> str:
        return name


class _ChainJudgedComposition(_SettlementComposition):
    """Alkahest ready on the clauses' chain and unready for its configuration
    on the chains of the escrows an offer states, each readiness reported as
    the composition judges it."""

    async def readiness(self, *, accepted_escrows=()):
        return (
            MechanismReadiness(
                mechanism="alkahest.v1",
                configured=True,
                enabled=True,
                ready=False,
                blockers=(
                    ReadinessBlocker(
                        code="alkahest.chain_unconfigured",
                        message="no chain configured",
                        kind="configuration",
                    ),
                ),
            ),
        )

    async def publication_artifacts(self, _facts, _clauses):
        return (
            [dict(_ALKAHEST_ESCROW)],
            [],
            (
                MechanismReadiness(
                    mechanism="alkahest.v1", configured=True, enabled=True, ready=True
                ),
            ),
        )


class _PaymentComposition(_SettlementComposition):
    """Publishes one Arkhai payments option, as a payments-composed storefront does."""

    def __init__(self, option: dict) -> None:
        self._option = option

    async def publication_artifacts(self, _facts, _clauses):
        return [], [dict(self._option)], ()


@pytest.fixture
async def db(tmp_path):
    migrate_storefront_database(CHAIN, tmp_path / "derivation.db")
    return storefront_sqlite_client(db_path=str(tmp_path / "derivation.db"))


@pytest.fixture
def credits(db, monkeypatch):
    """The credits service at ``SITE``, registering ``svc-quota`` for ``SERVICE``,
    and the one offer for it, composed as the lifespan composes the derivation."""
    authority = CreditsAuthority(SITE)
    authority.route("svc-quota", SERVICE)
    monkeypatch.setattr(container.QUOTA_CAPACITY, "runtime", authority.runtime)
    monkeypatch.setattr(container, "_sqlite_client", db)
    monkeypatch.setattr(container, "resolved_market_domain", get_market_domain_contract())
    monkeypatch.setattr(container, "resolved_settlement_composition", _SettlementComposition())
    monkeypatch.setattr(
        container,
        "resolved_site_projections",
        SiteProjectionState(authority.client(), on_resource_pool_change=lambda: None),
    )
    monkeypatch.setattr(
        storefront_config,
        "resolve_identity_config",
        lambda: SimpleNamespace(principal=SELLER_PRINCIPAL),
    )
    capacity = {**dict(storefront_config.settings.get("capacity") or {}), "sites": _SITES}
    with replaced_setting("capacity", capacity), replaced_setting("offers", [_offer()]):
        yield authority


async def _pass(db) -> dict:
    """One poll of the credits service and one derivation pass."""
    return await container.LISTING_DERIVATION.step(db)


async def _reconcile(db, authority, kind: str = "released") -> None:
    """The capacity-event reconciler, entered as the ledger feeds a delta."""
    await container.LISTING_DERIVATION.reconciler(lambda: db)(
        CapacityReconcileContext(
            projections=(),
            availability=await authority.availability(),
            delta=CapacityDelta(kind=kind, version=2, site=SITE),
        )
    )


async def _listings(db) -> dict[str, dict]:
    """Every listing, by the resource its route is."""
    return {_resource(row)["resource_id"]: row for row in await db.list_listings(limit=50)}


def _resource(row: dict) -> dict:
    resource = row["listing_resource"]
    return json.loads(resource) if isinstance(resource, str) else resource


def _of(report: dict, action: str) -> list[dict]:
    return [item for item in report["actions"] if item["action"] == action]


# -- derivation ---------------------------------------------------------------


async def test_a_registered_route_and_its_offer_publish_a_listing_bound_to_the_route(db, credits):
    await _pass(db)

    (row,) = (await _listings(db)).values()
    assert row["status"] == "open"
    assert _resource(row) == {
        "kind": "api_credits.v1",
        "service_name": SERVICE,
        "description": None,
        "openapi_url": OPENAPI_URL,
        "base_url": None,
        "resource_id": "svc-quota",
        "capacity_site_id": SITE,
        "offering_mode": "api_credits",
    }
    binding = await db.load_listing_binding(listing_id=row["listing_id"])
    assert (binding.site_id, binding.pool_id, binding.physical_resource_id) == (
        SITE,
        "default",
        "svc-quota",
    )
    assert binding.capacity_backing == "backed"
    assert binding.binding.offering_mode == "api_credits"
    source = await listing_source(db, row["listing_id"])
    assert (source.derived_from_route, source.service_identity) == (True, SERVICE)


async def test_an_offer_states_the_listings_description(db, credits):
    with replaced_setting("offers", [_offer(description="Acme's API", accepted_escrows=[_ALKAHEST_ESCROW])]):
        await _pass(db)

    (row,) = (await _listings(db)).values()
    assert _resource(row)["description"] == "Acme's API"


@pytest.mark.parametrize(
    "stated", [{"base_url": "https://api.acme.example"}, {"openapi_url": "https://other.example/openapi.json"}]
)
async def test_an_offer_stating_what_its_route_serves_derives_no_listing(db, credits, stated):
    """The address and the interface description are the route's."""
    with replaced_setting("offers", [_offer(accepted_escrows=[_ALKAHEST_ESCROW], **stated)]):
        report = await _pass(db)

    assert await _listings(db) == {}
    assert [item["resource_id"] for item in _of(report, "refuse")] == ["svc-quota"]


async def test_a_route_with_no_units_left_publishes_no_listing(db, credits):
    credits.set_units("svc-quota", 0)

    await _pass(db)

    assert await _listings(db) == {}


async def test_an_unbacked_credits_pool_yields_no_listing(db, credits):
    credits.backing = "unbacked"

    report = await _pass(db)

    assert await _listings(db) == {}
    assert [item["resource_id"] for item in _of(report, "refuse")] == ["svc-quota"]


async def test_escrows_an_offer_states_are_judged_on_their_own_chains_beside_clauses(
    db, credits, monkeypatch
):
    """An escrow an offer states publishes only while Alkahest is ready on its
    own chain, whatever the clauses beside it compile; unready there for its
    configuration, it is left out and the clauses' escrow publishes."""
    monkeypatch.setattr(container, "resolved_settlement_composition", _ChainJudgedComposition())
    offer = _offer(
        accepted_escrows=[{**_ALKAHEST_ESCROW, "chain_name": "base"}],
        settlement_clauses=[{"mechanism": "alkahest.v1", "asset": "0x" + "01" * 20}],
    )
    with replaced_setting("offers", [offer]):
        await _pass(db)

    (row,) = (await _listings(db)).values()
    escrows = row["accepted_escrows"]
    escrows = json.loads(escrows) if isinstance(escrows, str) else escrows
    assert [escrow["chain_name"] for escrow in escrows] == ["anvil"]


# -- what a pass closes and reopens ---------------------------------------------


async def test_capacity_events_close_an_exhausted_listing_and_the_failure_reopen_reopens_it(
    db, credits
):
    """The capacity-event reconciler closes the listing whose route has no unit
    left; the failure policy's reopen, given released availability, reopens it."""
    credits.route("svc-dry", "Dry")
    with replaced_setting("offers", [_offer(), _offer("Dry")]):
        await _pass(db)
        listings = await _listings(db)

        credits.set_units("svc-dry", 0)
        await _reconcile(db, credits, kind="committed")
        assert (await db.load_listing(listing_id=listings["svc-dry"]["listing_id"]))["status"] == "closed"
        assert (await db.load_listing(listing_id=listings["svc-quota"]["listing_id"]))["status"] == "open"

        credits.set_units("svc-dry", 5)
        reopened = await container.LISTING_DERIVATION.reopen(db, await credits.availability())

    assert reopened == [listings["svc-dry"]["listing_id"]]
    assert (await db.load_listing(listing_id=listings["svc-dry"]["listing_id"]))["status"] == "open"


async def test_a_capacity_release_does_not_reopen_a_listing_its_seller_closed(db, credits):
    """The reconciler, entered as a released delta, leaves a seller's close alone
    while reopening a listing exhaustion closed."""
    credits.route("svc-b", "Bravo")
    with replaced_setting("offers", [_offer(), _offer("Bravo")]):
        await _pass(db)
        listings = await _listings(db)
        withdrawn, exhausted = listings["svc-quota"]["listing_id"], listings["svc-b"]["listing_id"]
        await container.QUOTA_PUBLICATION.close(db, withdrawn)
        credits.set_units("svc-quota", 0)
        credits.set_units("svc-b", 0)
        await _reconcile(db, credits, kind="committed")
        assert (await db.load_listing(listing_id=withdrawn))["closed_by"] == "seller"
        assert (await db.load_listing(listing_id=exhausted))["closed_by"] == "reconciliation"

        credits.set_units("svc-quota", 5)
        credits.set_units("svc-b", 5)
        await _reconcile(db, credits)

    row = await db.load_listing(listing_id=withdrawn)
    assert (row["status"], row["closed_by"]) == ("closed", "seller")
    assert (await db.load_listing(listing_id=exhausted))["status"] == "open"


async def test_a_route_registered_as_not_enabled_closes_its_listing(db, credits):
    """The route is withdrawn: the next pass closes its listing, whatever quota remains."""
    await _pass(db)
    (row,) = (await _listings(db)).values()

    credits.route("svc-quota", SERVICE, enabled=False)
    await _pass(db)

    closed = await db.load_listing(listing_id=row["listing_id"])
    assert (closed["status"], closed["closed_by"]) == ("closed", "reconciliation")


async def test_an_offer_removed_closes_its_listing(db, credits):
    await _pass(db)
    (row,) = (await _listings(db)).values()

    with replaced_setting("offers", []):
        await _pass(db)

    closed = await db.load_listing(listing_id=row["listing_id"])
    assert (closed["status"], closed["closed_by"]) == ("closed", "reconciliation")


@pytest.mark.parametrize("change", ["unbacked", "other-pool"])
async def test_a_listing_whose_pool_changed_closes_with_quota_left(db, credits, change):
    """A pool declaring the opposite backing, or the route moved to another pool
    declaring the same, does not support the listing bound to the pool it was in."""
    await _pass(db)
    (row,) = (await _listings(db)).values()

    if change == "unbacked":
        credits.backing = "unbacked"
    else:
        credits.pool_id = "other"
    await _pass(db)

    closed = await db.load_listing(listing_id=row["listing_id"])
    assert (closed["status"], closed["closed_by"]) == ("closed", "reconciliation")


async def test_a_pass_over_a_pool_whose_declarations_do_not_resolve_closes_nothing(db, credits):
    """Declarations that cannot be read confirm nothing of a listing's source."""
    await _pass(db)
    (row,) = (await _listings(db)).values()

    credits.backing = "no-such-backing"
    report = await _pass(db)
    credits.set_units("svc-quota", 0)
    await _reconcile(db, credits, kind="committed")

    assert [item["reason"] for item in _of(report, "refuse")] == [POOL_UNRESOLVABLE]
    assert (await db.load_listing(listing_id=row["listing_id"]))["status"] == "open"


async def test_a_credits_service_that_cannot_be_read_closes_no_open_listing(tmp_path, monkeypatch):
    """Never loaded, the site decides nothing: the pass holds it."""
    migrate_storefront_database(CHAIN, tmp_path / "unread.db")
    db = storefront_sqlite_client(db_path=str(tmp_path / "unread.db"))
    authority = CreditsAuthority(SITE)
    authority.route("svc-quota", SERVICE)
    authority.error = ConnectionError("credits service unreachable")
    monkeypatch.setattr(container.QUOTA_CAPACITY, "runtime", authority.runtime)
    monkeypatch.setattr(container, "resolved_market_domain", get_market_domain_contract())
    monkeypatch.setattr(container, "resolved_settlement_composition", _SettlementComposition())
    monkeypatch.setattr(
        container,
        "resolved_site_projections",
        SiteProjectionState(authority.client(), on_resource_pool_change=lambda: None),
    )
    monkeypatch.setattr(
        storefront_config,
        "resolve_identity_config",
        lambda: SimpleNamespace(principal=SELLER_PRINCIPAL),
    )
    await _held_listing(db)
    capacity = {**dict(storefront_config.settings.get("capacity") or {}), "sites": _SITES}
    with replaced_setting("capacity", capacity), replaced_setting("offers", [_offer()]):
        report = await _pass(db)

    assert SITE_PROJECTION_UNKNOWN in {item["reason"] for item in _of(report, "hold")}
    assert (await db.load_listing(listing_id="L-held"))["status"] == "open"


async def _held_listing(db) -> None:
    """An open listing derived from ``svc-quota`` in an earlier run."""
    await upsert_bound_listing(
        db,
        listing_id="L-held",
        status="open",
        created_at=datetime.now().isoformat(),
        updated_at=datetime.now().isoformat(),
        listing_resource={
            "kind": "api_credits.v1",
            "service_name": SERVICE,
            "openapi_url": OPENAPI_URL,
            "resource_id": "svc-quota",
            "capacity_site_id": SITE,
            "offering_mode": "api_credits",
        },
        accepted_escrows=[dict(_ALKAHEST_ESCROW)],
        fulfillment_resource=None,
        max_duration_seconds=None,
        storefront_url="http://seller:8002",
        seller_principal=SELLER_PRINCIPAL,
    )


async def test_a_database_with_an_unbound_listing_is_refused(tmp_path):
    path = str(tmp_path / "unbound.db")
    migrate_storefront_database(CHAIN, path)
    refuse_unbound_listings(path, SELLING_CONTRIBUTIONS)
    db = storefront_sqlite_client(db_path=path)
    await db.upsert_listing(
        listing_id="L-old",
        status="open",
        created_at=datetime.now().isoformat(),
        updated_at=datetime.now().isoformat(),
        listing_resource={
            "kind": "api_credits.v1",
            "service_name": SERVICE,
            "resource_id": "svc-quota",
            "capacity_site_id": SITE,
            "offering_mode": "api_credits",
        },
        accepted_escrows=[_ALKAHEST_ESCROW],
        fulfillment_resource=None,
        max_duration_seconds=None,
        storefront_url="http://seller:8002",
        seller_principal=SELLER_PRINCIPAL,
    )

    with pytest.raises(RuntimeError, match="L-old.*no durable listing binding") as refused:
        refuse_unbound_listings(path, SELLING_CONTRIBUTIONS)
    assert "fresh database" not in str(refused.value)


# -- the registries -------------------------------------------------------------

_REGISTRY_URL = "https://registry.example"


class _SweptRegistry:
    """Stands where ``MultiRegistryClient`` wraps the one configured registry.

    Its read of the storefront's open listings returns what a test planted, and
    a close it is sent removes the listing; ``closes`` records each close.
    """

    urls = (_REGISTRY_URL,)

    def __init__(self) -> None:
        self.open: list[ListingSummary] = []
        self.closes: list[str] = []
        self.publisher_reads: list = []

    def plant(self, listing_id: str, offering_mode: str) -> None:
        self.open.append(
            ListingSummary(
                id=listing_id,
                status="open",
                listing_resource={"offering_mode": offering_mode},
            )
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def list_publisher_listings_per_registry(self, principal):
        self.publisher_reads.append(principal)
        return [RegistryListings(_REGISTRY_URL, tuple(self.open))]

    async def update_listing_per_registry(self, *, listing_id, payloads):
        assert {request.to_dict()["status"] for request in payloads.values()} == {"closed"}
        self.closes.append(listing_id)
        self.open = [item for item in self.open if item.id != listing_id]
        return [{"registry_url": url, "success": True} for url in payloads]


async def test_the_sweep_closes_registry_listings_the_storefront_does_not_hold(
    db, monkeypatch
):
    """The sweep each pass ends with, over the storefront's database, reads
    the registry under the storefront's principal: an API-credit listing it
    does not hold closes there, the listing it holds stays open, and a VM
    listing another storefront publishes under the same principal is left
    alone. The registry client is the container's own factory, replaced on
    that module."""
    await _held_listing(db)
    registry = _SweptRegistry()
    registry.plant("L-orphaned", "api_credits")
    registry.plant("L-held", "api_credits")
    registry.plant("vm-1", "vm")
    monkeypatch.setattr(container, "registry_client", lambda: registry)
    monkeypatch.setattr(container, "resolved_marketplace_signer", _SELLER_SIGNER)

    with settings_overrides(enable_registry_discovery=True, registry__urls=[_REGISTRY_URL]):
        await container.QUOTA_PUBLICATION.retire_unheld(db)

    assert registry.closes == ["L-orphaned"]
    assert [item.id for item in registry.open] == ["L-held", "vm-1"]
    assert registry.publisher_reads == [SELLER_PRINCIPAL]
    assert (await db.load_listing(listing_id="L-held"))["status"] == "open"


#: The API-credit registry's own listing schema, as the registry validates a
#: publication against it.
_CREDITS_SPEC = Path(__file__).resolve().parents[5] / "domains/apicredits/registry/filter-spec.yaml"


def _credits_schema_errors(body: dict) -> list[str]:
    shape = yaml.safe_load(_CREDITS_SPEC.read_text())["listing_shape"]
    return [
        f"{list(error.absolute_path)}: {error.message}"
        for error in Draft202012Validator(shape).iter_errors(body)
    ]


class _RecordingRegistry:
    """Stands where ``MultiRegistryClient`` wraps the one configured registry,
    recording each request as the JSON the client would send. While
    ``failing`` the registry refuses every publication."""

    urls = (_REGISTRY_URL,)

    def __init__(self) -> None:
        self.published: list[dict] = []
        self.failing = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def publish_listing_per_registry(self, *, payloads):
        results = []
        for url, request in payloads.items():
            self.published.append(request.to_dict())
            results.append(
                {"registry_url": url, "success": False, "error": "unreachable"}
                if self.failing
                else {"registry_url": url, "success": True, "response": {"ok": True}}
            )
        return results

    async def update_listing_per_registry(self, *, listing_id, payloads):
        return [{"registry_url": url, "success": True, "response": {"ok": True}} for url in payloads]

    async def list_publisher_listings_per_registry(self, _principal):
        return [RegistryListings(_REGISTRY_URL, ())]


async def test_every_publication_path_sends_a_document_the_credits_registry_admits(
    db, credits, monkeypatch
):
    """A listing carrying the market's settlement option, as a payments-composed
    storefront publishes it: its first publication, refused by the registry, and
    the repair the next pass makes through the domain's publication candidate
    each send a document the API-credit registry's schema admits. Credits state
    no listing price, so neither carries a ``pricing`` term, and no address."""
    option = payment_option().model_dump(mode="json")
    registry = _RecordingRegistry()
    registry.failing = True
    monkeypatch.setattr(container, "registry_client", lambda: registry)
    monkeypatch.setattr(container, "resolved_marketplace_signer", _SELLER_SIGNER)
    monkeypatch.setattr(container, "resolved_settlement_composition", _PaymentComposition(option))

    with settings_overrides(enable_registry_discovery=True, registry__urls=[_REGISTRY_URL]), replaced_setting(
        "offers", [{"service": SERVICE}]
    ):
        await _pass(db)
        first = registry.published[0]
        registry.failing = False
        await _pass(db)

    repair = registry.published[-1]
    (row,) = (await _listings(db)).values()
    assert repair["listing_id"] == first["listing_id"] == row["listing_id"]
    for body in (first, repair):
        assert _credits_schema_errors(body) == []
        assert body["settlement_options"] == [option]
        assert "pricing" not in body
        assert "base_url" not in body["listing_resource"] or body["listing_resource"]["base_url"] is None
    assert repair == first


async def test_a_published_payment_option_is_stored_as_its_json_value(db, credits, monkeypatch):
    option = payment_option().model_dump(mode="json")
    monkeypatch.setattr(container, "resolved_settlement_composition", _PaymentComposition(option))

    with replaced_setting("offers", [{"service": SERVICE}]):
        await _pass(db)

    (row,) = (await _listings(db)).values()
    stored = await db.load_listing(listing_id=row["listing_id"])
    assert stored["settlement_options"] == [option]
    # A buyer reading the stored listing decodes the same typed option.
    assert [SettlementOption.model_validate(item) for item in stored["settlement_options"]] == [
        payment_option()
    ]
