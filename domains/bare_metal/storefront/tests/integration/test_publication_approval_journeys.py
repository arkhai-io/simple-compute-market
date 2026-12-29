"""A bare-metal seller's journeys through publication approval in ``operator`` mode.

Application integration: the real app over its database, served on a loopback
port with its lifespan, and ``bare-metal-storefront publish`` signing with an
operator's ``[Administrator.credential]``. A buyer reads and negotiates with
the typed storefront client. The sites, the chain and the payments service are
in-process doubles. A restart is a second app over the same database. The loops
are held except where a journey shows what running loops do, which drives the
app in process, as the journeys holding a registry's write do.

A journey that opens ``_real_registries`` publishes to two real registry
applications (``tests.registry_app``) and reads back what the registry client
reads from each, every signature verified. The others record what each registry
is sent.

Every account, key and contact here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import shlex
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import pytest
from core_storefront.identity_config import administrator_trust
from core_storefront.multi_registry_client import MultiRegistryClient, RegistryAuthorityTrust
from custody_keysets import custody_store
from floor_database import create_floor_database
from market_arkhai_payments import PaymentSettlementData
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_capacity_publication import (
    ListingLocks,
    PublicationApprovalMode,
    SQLitePublicationApprovalStore,
    terms_digest,
)
from market_capacity_publication.approval_client import PublicationApprovalClient
from market_capacity_publication.migrations import PUBLICATION_APPROVALS
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_identity import Ed25519Signer, Identity, TrustedIdentitySet
from market_pool_overrides import PoolOverrideClient
from market_schema_migrations import SqliteMigrationConnection, migrate
from storefront_client import StorefrontClient, StorefrontClientError, SyncStorefrontClient
from typer.testing import CliRunner

from arkhai_bare_metal_storefront.cli import app as cli
from arkhai_bare_metal_storefront.lifecycle_steps import bare_metal_loop_controller
from arkhai_bare_metal_storefront.migrations import CHAIN, migrate_storefront_database
from arkhai_bare_metal_storefront.publication_composition import compose_publication_cycle
from arkhai_bare_metal_storefront.publication_service import BareMetalRegistryConfiguration
from integration.test_operator_cli import _OPERATOR, _operator_key, _operator_machine
from integration.test_rate_delivery import PAYER, approve
from integration.test_registry_dispute_authorities import _descriptor
from loopback import serving
from recurring_world import (
    DISPUTE_ENTRY,
    MECHANISM,
    PAYMENTS_SERVICE,
    payment_clause,
    recurring_world,
)
from registry_app import Registries, served_registries, signed_terms
from storefront_configuration import ADMIN
from test_http_settlement import BUYER_SIGNER
from test_http_system import (
    SELLER_SIGNER,
    _REGISTRY_TRUST,
    _ObservedCycles,
    _RecordedRegistries,
    _app,
    _derivation_runtime,
)
from test_publication_approval import CONTACT_HERE, _both_clauses
from test_publication_cycle import (
    CONFIGURED_CLAUSES_RAW,
    CONTACT_ELSEWHERE,
    REGISTRY_URL,
    RecordingRegistries,
    Site,
    _alkahest_and_contact,
    _priced,
    _rate,
    member,
    pool,
)

runner = CliRunner()

SITE = "site-a"
REGISTRY_B = "https://registry-b.example"
#: The recurring presets' period, in seconds.
PERIOD_SECONDS = 900
_PUBLISHERS = TrustedIdentitySet(identities=(SELLER_SIGNER.identity,))
_APPROVAL_TABLES = ("publication_approvals", "publication_withdrawals")
_REGISTRY_URLS = (REGISTRY_URL, REGISTRY_B)
# Development keys the two registries sign with and a buyer reads them as; they
# must never be used on a public network.
_REGISTRY_SIGNER = Ed25519Signer(b"\x73" * 32)
_REGISTRY_READER = Ed25519Signer(b"\x74" * 32)
_AVAILABLE_UNTIL = "2035-01-01T00:00:00Z"
_BOUND = 10


@dataclasses.dataclass(frozen=True)
class _ServedRegistries(BareMetalRegistryConfiguration):
    """The runtime's registry configuration over two real registry
    applications, reached through the real multi-registry client."""

    served: Registries | None = None

    def client_factory(self, signer):
        def factory() -> MultiRegistryClient:
            return MultiRegistryClient(
                list(self.urls),
                signer=signer,
                caller_role="seller",
                expected_registries=dict(self.authorities),
                client_factory=self.served.storefront_client,
            )

        return factory


@contextlib.contextmanager
def _real_registries(tmp_path: Path) -> Iterator[Registries]:
    with served_registries(
        tmp_path, _REGISTRY_URLS, signer=_REGISTRY_SIGNER, buyer=_REGISTRY_READER
    ) as registries:
        yield registries


def _served_changes(registries: Registries) -> dict[str, Any]:
    """``operator`` mode publishing to ``registries``, with the availability
    bound every listing publishes."""
    return {
        **_operator_changes(RecordingRegistries()),
        "registry_configuration": _ServedRegistries(
            authorities={
                url: RegistryAuthorityTrust(
                    authority=pinned["authority"],
                    principals=TrustedIdentitySet(identities=tuple(
                        Identity.model_validate(p) for p in pinned["principals"]
                    )),
                )
                for url, pinned in registries.authorities().items()
            },
            served=registries,
        ),
        "default_available_until_utc": _AVAILABLE_UNTIL,
    }


async def _registry_terms(registries: Registries, url: str) -> dict[str, dict[str, Any]]:
    """What the seller signed for each open listing a buyer reads at ``url``,
    keyed by host; the registry serves what was signed."""
    listings = await registries.listings(url)
    rows = {}
    for listing_id, listing in listings.items():
        terms = signed_terms(listing, SELLER_SIGNER.identity)
        # A status a later update signed is the status the registry serves.
        assert terms.pop("status", listing.status) == listing.status == "open"
        assert terms["listing_id"] == listing_id
        for field in (
            "listing_resource", "accepted_escrows", "demands", "settlement_options",
            "max_duration_seconds", "storefront_url",
        ):
            assert getattr(listing, field) == terms[field], field
        for field in ("available_until_utc", "pricing"):
            assert listing.extra.get(field) == terms.get(field), field
        rows[terms["listing_resource"]["host_id"]] = terms
    assert len(rows) == len(listings)
    return rows


def _stored_terms(row: dict[str, Any]) -> dict[str, Any]:
    """What a storefront's listing signs when it is published. An asking rate is
    signed as the listing's pricing, not on its resource; a flat-priced
    listing's rate structure is the storefront's alone, and none here."""
    assert row.get("rate_structure") is None
    resource = {
        key: value for key, value in row["listing_resource"].items() if value is not None
    }
    asking_rate = resource.pop("asking_rate", None)
    return {
        **({"pricing": {"asking_rate": asking_rate}} if asking_rate is not None else {}),
        **{
            key: row[key]
            for key in (
                "listing_id", "accepted_escrows", "demands", "settlement_options",
                "max_duration_seconds", "storefront_url", "available_until_utc",
            )
        },
        "listing_resource": resource,
    }


async def _published(
    registries: Registries, stored: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """The open listings both registries serve, keyed by host: the same at each,
    and the listings and terms ``stored``, as the storefront serves them."""
    first, second = [await _registry_terms(registries, url) for url in _REGISTRY_URLS]
    assert first == second
    assert {host: _stored_terms(row) for host, row in stored.items()} == first
    for terms in first.values():
        assert terms["available_until_utc"] == _AVAILABLE_UNTIL
    return first


def _written(registries: Registries) -> dict[str, list]:
    return {url: list(registries[url].writes) for url in _REGISTRY_URLS}


_UNWRITTEN = {url: [] for url in _REGISTRY_URLS}
_ONE_PUBLICATION = {url: [("POST", "/listings", 201)] for url in _REGISTRY_URLS}


def _operator_changes(recording: RecordingRegistries, *registries: str) -> dict[str, Any]:
    """``operator`` mode, the command's signer pinned as an administrator, and
    every configured registry answered by ``recording``."""
    return {
        "publication_approval_mode": PublicationApprovalMode.OPERATOR,
        "admin_principals": administrator_trust(
            {"automation": (ADMIN.identity,), "operator": (_OPERATOR.identity,)}
        ),
        "registry_configuration": _RecordedRegistries(
            authorities={url: _REGISTRY_TRUST for url in registries or (REGISTRY_URL,)},
            recording=recording,
        ),
    }


class _Operator:
    """``bare-metal-storefront publish`` against one served storefront."""

    def __init__(self, url: str) -> None:
        self.url = url

    def publish(self, *args: str):
        return runner.invoke(cli, ["publish", "--storefront-url", self.url, *args])

    def report(self, *args: str) -> dict[str, Any]:
        result = self.publish(*args)
        assert result.exit_code == 0, result.output
        return json.loads(result.output)

    def preview(self) -> list[dict[str, Any]]:
        """The entries the preview reports awaiting approval."""
        return _of(self.report("--dry-run"), "awaiting_approval")

    def approve(self, entry: dict[str, Any]):
        return self.publish(
            "approve", entry["derivation_key"],
            "--terms", entry.get("pending_digest") or entry["terms_digest"],
            "--epoch", str(entry["epoch"]),
        )

    def approve_all(self) -> list[dict[str, Any]]:
        previewed = self.preview()
        for entry in previewed:
            result = self.approve(entry)
            assert result.exit_code == 0, result.output
        return previewed


def _configure_operator(monkeypatch, tmp_path: Path, url: str) -> None:
    """The command's configuration on the operator's machine: the storefront's
    URL and principal, and the operator's own credential."""
    laptop = tmp_path / "laptop"
    _operator_machine(monkeypatch, laptop, url, credential=_operator_key(laptop))


@dataclasses.dataclass
class _World:
    runtime: Any
    operator: _Operator
    admin: SyncStorefrontClient
    buyer: SyncStorefrontClient
    recording: RecordingRegistries
    registries: Registries | None = None

    def published(self) -> dict[str, dict[str, Any]]:
        return asyncio.run(_published(self.registries, self.listings()))

    def terms_at(self, url: str) -> dict[str, dict[str, Any]]:
        return asyncio.run(_registry_terms(self.registries, url))

    def poll(self) -> None:
        self.admin.admin_run_lifecycle_cycle("site-projections")

    def listings(self) -> dict[str, dict[str, Any]]:
        """The open listings as the buyer's client reads them, by host."""
        page = self.buyer.list_listings(status="open", limit=200)
        rows = {}
        for listing in page.listings:
            row = {**listing.extra, **dataclasses.asdict(listing)}
            row.pop("extra", None)
            rows[row["listing_resource"]["host_id"]] = row
        return rows

    def query(self, statement: str) -> list[tuple]:
        with sqlite3.connect(self.runtime.db.db_path) as conn:
            return conn.execute(statement).fetchall()


def _of(report: dict[str, Any], action: str) -> list[dict[str, Any]]:
    return [item for item in report["actions"] if item["action"] == action]


def _terms(row: dict[str, Any]) -> dict[str, Any]:
    """A listing's identity and signed terms."""
    return {
        key: row.get(key)
        for key in (
            "listing_id", "listing_resource", "accepted_escrows", "demands",
            "settlement_options", "max_duration_seconds",
        )
    }


def _schemas(row: dict[str, Any]) -> list[str]:
    return sorted(option["settlement"]["schema"] for option in row["settlement_options"])


@contextlib.contextmanager
def _storefront(
    tmp_path: Path, monkeypatch, sites: dict[str, Site],
    recording: RecordingRegistries | None = None, *, registries: tuple[str, ...] = (),
    composition: Any = None, served: Registries | None = None, **changes: Any,
) -> Iterator[_World]:
    """One storefront process over ``tmp_path``'s database, publishing to the
    ``served`` registries, or else recording what each registry is sent."""
    recording = recording or RecordingRegistries()
    recording.urls = list(registries or (REGISTRY_URL,))
    runtime = _derivation_runtime(
        tmp_path, monkeypatch, sites,
        **{
            **(_served_changes(served) if served else _operator_changes(recording, *registries)),
            **changes,
        },
    )
    if composition is not None:
        runtime = dataclasses.replace(
            runtime,
            settlement_composition=composition,
            publication_clauses=_both_clauses(),
            introduction_custody=custody_store(runtime.db.db_path),
        )
    with serving(_app(runtime)) as url:
        _configure_operator(monkeypatch, tmp_path, url)
        with SyncStorefrontClient(
            url, signer=ADMIN, caller_role="admin", expected_publishers=_PUBLISHERS,
        ) as admin, SyncStorefrontClient(
            url, signer=BUYER_SIGNER, caller_role="buyer", expected_publishers=_PUBLISHERS,
        ) as buyer:
            yield _World(runtime, _Operator(url), admin, buyer, recording, served)


def _one_machine(*rates: dict[str, Any]) -> dict[str, Site]:
    return {SITE: Site(_priced(*rates) if rates else pool("pool-1", member("r1", "pool-1")))}


def _published_ids(recording: RecordingRegistries) -> set[str]:
    return {listing for op, listing in recording.operations() if op == "publish"}


# -- preview, restart, approve, read back ------------------------------------


async def test_previewed_inventory_stays_private_across_a_restart_and_publishes_once(
    tmp_path, monkeypatch
):
    sites = _one_machine()
    with _real_registries(tmp_path) as registries:
        with _storefront(tmp_path, monkeypatch, sites, served=registries) as before:
            (entry,) = before.operator.preview()
            before.operator.report()
            assert _written(registries) == _UNWRITTEN

        observed = _ObservedCycles()
        looping = _derivation_runtime(
            tmp_path, monkeypatch, sites,
            loop_controller_factory=bare_metal_loop_controller,
            publication_cycle_factory=observed,
            publication_interval_seconds=3600,
            **_served_changes(registries),
        )
        app = _app(looping)
        async with app.router.lifespan_context(app):
            (awaiting,) = _of(await observed.next_cycle(), "awaiting_approval")
        assert (awaiting["derivation_key"], awaiting["terms_digest"]) == (
            entry["derivation_key"], entry["terms_digest"]
        )
        assert _written(registries) == _UNWRITTEN

    # The restarted processes run off this test's loop, which the command and
    # the sync clients block.
    await asyncio.to_thread(_approve_then_restart, tmp_path, monkeypatch, sites, entry)


def _approve_then_restart(tmp_path, monkeypatch, sites, entry) -> None:
    with _real_registries(tmp_path) as registries:
        with _storefront(tmp_path, monkeypatch, sites, served=registries) as restarted:
            restarted.operator.report()
            assert _written(registries) == _UNWRITTEN and restarted.published() == {}

            approved = restarted.operator.approve(entry)
            assert approved.exit_code == 0, approved.output
            assert restarted.operator.report()["counts"]["publish"] == 1
            published = restarted.published()["machine-r1"]
            assert _written(registries) == _ONE_PUBLICATION
        with _storefront(tmp_path, monkeypatch, sites, served=registries) as again:
            report = again.operator.report()

            assert _of(report, "awaiting_approval") == [] and "publish" not in report["counts"]
            assert again.published() == {"machine-r1": published}
            assert again.query("SELECT listing_id FROM storefront_listing_bindings") == [
                (published["listing_id"],)
            ]
            assert again.query("SELECT approved_by FROM publication_approvals") == [("operator",)]


def test_terms_changed_after_the_preview_refuse_the_stale_approval(tmp_path, monkeypatch):
    sites = _one_machine(_rate("12.50"))
    with _real_registries(tmp_path) as registries, _storefront(
        tmp_path, monkeypatch, sites, served=registries
    ) as world:
        (entry,) = world.operator.preview()
        sites[SITE].serve(_priced(_rate("13.00")))
        world.poll()

        refused = world.operator.approve(entry)
        world.operator.report()
        (current,) = world.operator.preview()

        assert refused.exit_code == 1, refused.output
        assert "Refused: terms_digest_stale" in refused.output
        assert current["terms_digest"] != entry["terms_digest"]
        assert f"current terms digest: {current['terms_digest']}" in refused.output
        assert world.published() == {} and _written(registries) == _UNWRITTEN
        assert world.query("SELECT COUNT(*) FROM publication_approvals") == [(0,)]


def test_an_approved_pool_stays_current_while_another_awaits_approval(tmp_path, monkeypatch):
    second = pool("pool-2", member("r2", "pool-2"))
    sites = {SITE: Site(second)}
    with _real_registries(tmp_path) as registries, _storefront(
        tmp_path, monkeypatch, sites, served=registries
    ) as world:
        world.operator.approve_all()
        world.operator.report()
        listing_id = world.published()["machine-r2"]["listing_id"]
        first = pool("pool-1", member("r1", "pool-1"))

        sites[SITE].serve(first, pool("pool-2", member("r2", "pool-2", available=False)))
        world.poll()
        world.operator.report()
        assert world.published() == {}
        sites[SITE].serve(first, second)
        world.poll()
        world.operator.report()

        view = world.published()
        assert list(view) == ["machine-r2"]
        assert view["machine-r2"]["listing_id"] == listing_id
        assert [item["pool_id"] for item in world.operator.preview()] == ["pool-1"]
        for url in _REGISTRY_URLS:
            assert list(asyncio.run(registries.listings(url))) == [listing_id]


# -- repeated approvals, lost responses, interruptions -----------------------


def test_repeated_approvals_and_a_lost_registry_response_publish_one_listing(
    tmp_path, monkeypatch
):
    """A registry applies a publication and its answer is lost: the storefront
    records it unpublished there, and the next run sends it that registry alone."""
    sites = _one_machine()
    with _real_registries(tmp_path) as registries, _storefront(
        tmp_path, monkeypatch, sites, served=registries
    ) as world:
        registry_a, registry_b = (registries[url] for url in _REGISTRY_URLS)
        registry_b.lose_answers = True
        (entry,) = world.operator.approve_all()
        assert world.operator.approve(entry).exit_code == 0
        world.operator.report()
        published = world.published()["machine-r1"]
        # The registry that lost its answers holds the listing it was sent,
        # however many sends the run made it.
        assert registry_a.writes == _ONE_PUBLICATION[registry_a.url]
        assert set(registry_b.writes) == set(_ONE_PUBLICATION[registry_b.url])
        registry_b.lose_answers = False
        registry_a.writes.clear()
        registry_b.writes.clear()

        assert world.operator.approve(entry).exit_code == 0
        world.operator.report()

        assert registry_a.writes == []
        assert ("POST", "/listings") in {(method, path) for method, path, _ in registry_b.writes}
        assert world.published() == {"machine-r1": published}
        assert world.query("SELECT COUNT(*) FROM storefront_listing_bindings") == [(1,)]
        assert world.query("SELECT COUNT(*) FROM publication_approvals") == [(1,)]


def test_a_withdrawal_interrupted_before_its_write_has_raised_the_epoch_and_restores_nothing(
    tmp_path, monkeypatch
):
    """The epoch is raised before the narrowed listing is written: a process
    that stops between the two leaves the epoch raised and the listing
    unwritten. The next cycle withdraws the option again, and it does not
    return on the approval given before the withdrawal."""
    # A second, empty site: the contact composition names it as an origin when
    # the seller's contact for the first is removed.
    sites = {**_one_machine(), "site-b": Site()}
    here = lambda: _alkahest_and_contact(SELLER_SIGNER, contact=CONTACT_HERE)
    elsewhere = lambda: _alkahest_and_contact(SELLER_SIGNER, contact=CONTACT_ELSEWHERE)
    both = ["alkahest.v1", "contact-exchange.v1"]

    with _real_registries(tmp_path) as registries:
        _interrupted_withdrawal(tmp_path, monkeypatch, sites, registries, here, elsewhere, both)


def _interrupted_withdrawal(
    tmp_path, monkeypatch, sites, registries, here, elsewhere, both
) -> None:
    with _storefront(tmp_path, monkeypatch, sites, composition=here(), served=registries) as world:
        world.operator.approve_all()
        world.operator.report()
        assert _schemas(world.published()["machine-r1"]) == both
        listing_id = world.published()["machine-r1"]["listing_id"]

    with _storefront(tmp_path, monkeypatch, sites, composition=elsewhere(), served=registries) as interrupted:
        write = interrupted.runtime.db.update_listing

        async def stops(**kwargs):
            if "settlement_options" in kwargs:
                raise RuntimeError("the process stops before the narrowed write")
            return await write(**kwargs)

        with patch.object(interrupted.runtime.db, "update_listing", stops):
            interrupted.operator.publish()

        assert interrupted.query("SELECT epoch FROM publication_withdrawals") == [(1,)]
        assert _schemas(interrupted.published()["machine-r1"]) == both

    with _storefront(tmp_path, monkeypatch, sites, composition=elsewhere(), served=registries) as restarted:
        restarted.operator.report()
        assert _schemas(restarted.published()["machine-r1"]) == ["alkahest.v1"]

    with _storefront(
        tmp_path, monkeypatch, sites, composition=here(), served=registries
    ) as returned:
        report = returned.operator.report()

        assert len(_of(report, "awaiting_approval")) == 1
        assert _schemas(returned.published()["machine-r1"]) == ["alkahest.v1"]
        assert returned.published()["machine-r1"]["listing_id"] == listing_id
        assert returned.query("SELECT listing_id FROM storefront_listing_bindings") == [
            (listing_id,)
        ]


async def test_automatic_mode_publishes_the_same_inventory_with_no_command(
    tmp_path, monkeypatch
):
    with _real_registries(tmp_path) as registries:
        holds = [registries[url].hold_next_write(after_applying=True) for url in _REGISTRY_URLS]
        runtime = _derivation_runtime(
            tmp_path, monkeypatch, _one_machine(),
            loop_controller_factory=bare_metal_loop_controller,
            publication_interval_seconds=3600,
            **{
                **_served_changes(registries),
                "publication_approval_mode": PublicationApprovalMode.AUTOMATIC,
            },
        )
        app = _app(runtime)

        async with app.router.lifespan_context(app):
            await asyncio.wait_for(
                asyncio.gather(*(hold.arrived.wait() for hold in holds)), _BOUND
            )
            async with _client(app, BUYER_SIGNER, "buyer") as buyer:
                published = await _published(registries, await _by_host(buyer))
            for hold in holds:
                hold.release.set()

    assert list(published) == ["machine-r1"]
    with sqlite3.connect(runtime.db.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM publication_approvals").fetchone() == (0,)


# -- a stop mid-send, a registry down, a close racing a publication -----------


def _client(app: Any, signer: Any, role: str) -> StorefrontClient:
    return StorefrontClient(
        "http://seller", signer=signer, caller_role=role,
        expected_publishers=TrustedIdentitySet(
            identities=tuple(dict.fromkeys((SELLER_SIGNER.identity, signer.identity)))
        ),
        transport=httpx.ASGITransport(app=app),
    )


async def _by_host(client: StorefrontClient) -> dict[str, dict[str, Any]]:
    """The storefront's open listings as ``client`` reads them, keyed by host."""
    page = await client.list_listings(status="open", limit=200)
    rows = {}
    for listing in page.listings:
        row = {**listing.extra, **dataclasses.asdict(listing)}
        row.pop("extra", None)
        rows[row["listing_resource"]["host_id"]] = row
    return rows


@dataclasses.dataclass
class _Process:
    """One storefront process in this test's loop, its loops held."""

    runtime: Any
    app: Any
    admin: StorefrontClient
    seller: StorefrontClient

    async def cycle(self) -> dict[str, Any]:
        await self.admin.admin_run_lifecycle_cycle("site-projections")
        return await self.admin.admin_run_lifecycle_cycle("publication")

    async def approve_awaiting(self) -> None:
        approvals = PublicationApprovalClient(self.admin)
        for entry in _of(await self.cycle(), "awaiting_approval"):
            await approvals.approve_publication(
                entry["derivation_key"],
                entry.get("pending_digest") or entry["terms_digest"],
                epoch=entry["epoch"],
            )

    async def published(self, registries: Registries) -> dict[str, dict[str, Any]]:
        return await _published(registries, await _by_host(self.seller))

    def query(self, statement: str) -> list[tuple]:
        with sqlite3.connect(self.runtime.db.db_path) as conn:
            return conn.execute(statement).fetchall()


@contextlib.asynccontextmanager
async def _process(
    tmp_path: Path, monkeypatch, sites: dict[str, Site], registries: Registries,
    *, composition: Any = None, locks: ListingLocks | None = None,
):
    runtime = _derivation_runtime(tmp_path, monkeypatch, sites, **_served_changes(registries))
    if composition is not None:
        runtime = dataclasses.replace(
            runtime,
            settlement_composition=composition,
            publication_clauses=_both_clauses(),
            introduction_custody=custody_store(runtime.db.db_path),
        )
    if locks is not None:
        runtime = dataclasses.replace(runtime, listing_locks=locks)
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _client(app, ADMIN, "admin") as admin, _client(
            app, SELLER_SIGNER, "seller"
        ) as seller:
            yield _Process(runtime, app, admin, seller)


async def _stop_while_sending(process: _Process, holds: list) -> None:
    """Run a publication cycle until its sends reach ``holds``, then cancel it,
    as a process stopping there would."""
    cycling = asyncio.create_task(process.cycle())
    await asyncio.wait_for(asyncio.gather(*(hold.arrived.wait() for hold in holds)), _BOUND)
    cycling.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cycling


async def test_an_exact_retry_is_answered_its_recorded_outcome_in_a_later_epoch(
    tmp_path, monkeypatch
):
    sites = _one_machine(_rate("10.00"))
    with _real_registries(tmp_path) as registries:
        async with _process(tmp_path, monkeypatch, sites, registries) as process:
            (entry,) = _of(await process.cycle(), "awaiting_approval")
            approvals = PublicationApprovalClient(process.admin)
            arguments = (entry["derivation_key"], entry["terms_digest"])
            named = {"epoch": entry["epoch"], "request_id": "approval-retried"}
            first = await approvals.approve_publication(*arguments, **named)
            store = SQLitePublicationApprovalStore(process.runtime.db.db_path)
            await store.raise_epoch(entry["derivation_key"])

            retried = await approvals.approve_publication(*arguments, **named)

            assert retried == first
            assert process.query("SELECT COUNT(*) FROM publication_approvals") == [(1,)]


class _HeldTransport(httpx.AsyncBaseTransport):
    """Holds a signed request, built and not yet run, until released."""

    def __init__(self, app: Any) -> None:
        self._app = httpx.ASGITransport(app=app)
        self.signed = asyncio.Event()
        self.release = asyncio.Event()

    async def handle_async_request(self, request):
        self.signed.set()
        await self.release.wait()
        return await self._app.handle_async_request(request)


async def test_a_request_signed_before_a_withdrawal_and_run_after_it_records_nothing(
    tmp_path, monkeypatch
):
    sites = _one_machine(_rate("10.00"))
    with _real_registries(tmp_path) as registries:
        async with _process(tmp_path, monkeypatch, sites, registries) as process:
            (entry,) = _of(await process.cycle(), "awaiting_approval")
            held = _HeldTransport(process.app)
            async with StorefrontClient(
                "http://seller", signer=ADMIN, caller_role="admin",
                expected_publishers=TrustedIdentitySet(
                    identities=(SELLER_SIGNER.identity,)
                ),
                transport=held,
            ) as admin:
                approving = asyncio.create_task(
                    PublicationApprovalClient(admin).approve_publication(
                        entry["derivation_key"], entry["terms_digest"],
                        epoch=entry["epoch"],
                    )
                )
                await asyncio.wait_for(held.signed.wait(), _BOUND)
                store = SQLitePublicationApprovalStore(process.runtime.db.db_path)
                await store.raise_epoch(entry["derivation_key"])
                held.release.set()

                with pytest.raises(StorefrontClientError, match="offers were withdrawn since"):
                    await approving

            assert process.query("SELECT COUNT(*) FROM publication_approvals") == [(0,)]


@pytest.mark.parametrize("applied_at_first", [False, True], ids=["unsent", "one_accepted"])
async def test_a_stop_around_a_new_listings_first_send_is_repaired_with_no_approval(
    tmp_path, monkeypatch, applied_at_first
):
    sites = _one_machine()
    with _real_registries(tmp_path) as registries:
        registry_a, registry_b = (registries[url] for url in _REGISTRY_URLS)
        async with _process(tmp_path, monkeypatch, sites, registries) as process:
            await process.approve_awaiting()
            await _stop_while_sending(process, [
                registry_a.hold_next_write(after_applying=applied_at_first),
                registry_b.hold_next_write(),
            ])
            ((listing_id,),) = process.query(
                "SELECT listing_id FROM storefront_listing_bindings"
            )
            assert list(await registries.listings(registry_a.url)) == (
                [listing_id] if applied_at_first else []
            )
            assert await registries.listings(registry_b.url) == {}
        async with _process(tmp_path, monkeypatch, sites, registries) as restarted:
            report = await restarted.cycle()

            assert _of(report, "awaiting_approval") == []
            assert (await restarted.published(registries))["machine-r1"]["listing_id"] == listing_id
            assert restarted.query("SELECT COUNT(*) FROM publication_approvals") == [(1,)]
            assert restarted.query("SELECT COUNT(*) FROM storefront_listing_bindings") == [(1,)]


async def test_a_stop_after_the_narrowed_write_is_repaired_with_no_approval(
    tmp_path, monkeypatch
):
    sites = {**_one_machine(), "site-b": Site()}
    here = lambda: _alkahest_and_contact(SELLER_SIGNER, contact=CONTACT_HERE)
    elsewhere = lambda: _alkahest_and_contact(SELLER_SIGNER, contact=CONTACT_ELSEWHERE)
    both = ["alkahest.v1", "contact-exchange.v1"]
    with _real_registries(tmp_path) as registries:
        async with _process(
            tmp_path, monkeypatch, sites, registries, composition=here()
        ) as process:
            await process.approve_awaiting()
            await process.cycle()
            listing_id = (await process.published(registries))["machine-r1"]["listing_id"]
        async with _process(
            tmp_path, monkeypatch, sites, registries, composition=elsewhere()
        ) as process:
            await _stop_while_sending(
                process, [registries[url].hold_next_write() for url in _REGISTRY_URLS]
            )
            stored = (await _by_host(process.seller))["machine-r1"]
            assert _schemas(stored) == ["alkahest.v1"]
            for url in _REGISTRY_URLS:
                behind = (await _registry_terms(registries, url))["machine-r1"]
                assert _schemas(behind) == both
        async with _process(
            tmp_path, monkeypatch, sites, registries, composition=elsewhere()
        ) as restarted:
            await restarted.cycle()

            repaired = (await restarted.published(registries))["machine-r1"]
            assert _schemas(repaired) == ["alkahest.v1"]
            assert repaired["listing_id"] == listing_id
            assert restarted.query("SELECT COUNT(*) FROM publication_approvals") == [(1,)]


async def test_a_registry_down_through_a_change_is_repaired_alone(tmp_path, monkeypatch):
    sites = _one_machine(_rate("12.50"))
    with _real_registries(tmp_path) as registries:
        registry_a, registry_b = (registries[url] for url in _REGISTRY_URLS)
        async with _process(tmp_path, monkeypatch, sites, registries) as process:
            await process.approve_awaiting()
            await process.cycle()
            first = (await process.published(registries))["machine-r1"]
            registry_b.down = True
            sites[SITE].serve(_priced(_rate("13.00")))
            await process.approve_awaiting()
            await process.cycle()

            changed = (await _registry_terms(registries, registry_a.url))["machine-r1"]
            assert changed["pricing"]["asking_rate"]["amount"] == "13.00"
            assert (await _registry_terms(registries, registry_b.url))["machine-r1"] == first

            registry_b.down = False
            registry_a.writes.clear()
            await process.cycle()

            assert registry_a.writes == []
            assert await process.published(registries) == {"machine-r1": changed}
            assert changed["listing_id"] == first["listing_id"]
            # The first terms' approval and the change's: the repair took none.
            assert process.query("SELECT COUNT(*) FROM publication_approvals") == [(2,)]


class _Watched(ListingLocks):
    """Signals the next time a send turn is asked for, once a test is watching."""

    turn_asked: asyncio.Event | None = None
    turn_granted: asyncio.Event | None = None

    def send_turn(self, listing_id: str):
        turn = super().send_turn(listing_id)
        if self.turn_asked is None:
            return turn
        self.turn_asked.set()
        return self._granting(turn)

    @contextlib.asynccontextmanager
    async def _granting(self, turn):
        async with turn:
            self.turn_granted.set()
            yield


async def test_a_close_racing_a_publication_leaves_neither_registry_open(
    tmp_path, monkeypatch
):
    sites = _one_machine(_rate("12.50"))
    locks = _Watched()
    with _real_registries(tmp_path) as registries:
        async with _process(
            tmp_path, monkeypatch, sites, registries, locks=locks
        ) as process:
            await process.approve_awaiting()
            await process.cycle()
            listing_id = (await process.published(registries))["machine-r1"]["listing_id"]
            sites[SITE].serve(_priced(_rate("13.00")))
            await process.approve_awaiting()
            holds = [registries[url].hold_next_write() for url in _REGISTRY_URLS]
            cycling = asyncio.create_task(process.cycle())
            await asyncio.wait_for(
                asyncio.gather(*(hold.arrived.wait() for hold in holds)), _BOUND
            )
            locks.turn_asked = asyncio.Event()
            locks.turn_granted = asyncio.Event()
            closing = asyncio.create_task(process.seller.close_listing(listing_id))
            await asyncio.wait_for(locks.turn_asked.wait(), _BOUND)
            # The close waits while the publication still holds the turn.
            assert not locks.turn_granted.is_set()
            for hold in holds:
                hold.release.set()
            await asyncio.wait_for(asyncio.gather(cycling, closing), _BOUND)

            assert await process.published(registries) == {}
            for url in _REGISTRY_URLS:
                assert list(await registries.listings(url, status="closed")) == [listing_id]
            await process.cycle()
            assert await process.published(registries) == {}


# -- terms that cannot be read or serviced, while a change waits -------------


def test_an_unreadable_declaration_holds_a_listing_and_its_pending_change(
    tmp_path, monkeypatch
):
    sites = _one_machine(_rate("12.50"))
    with _storefront(tmp_path, monkeypatch, sites) as world:
        world.operator.approve_all()
        world.operator.report()
        approved = world.listings()["machine-r1"]
        sites[SITE].serve(_priced(_rate("13.00")))
        world.poll()
        (pending,) = world.operator.preview()

        sites[SITE].serve(pool("pool-1", member("r1", "pool-1", attributes={})))
        world.poll()
        world.operator.report()

        assert _terms(world.listings()["machine-r1"]) == _terms(approved)
        assert world.operator.preview() == []
        refused = world.operator.approve(pending)
        assert refused.exit_code == 1, refused.output
        assert "Refused: candidate_unavailable, retryable" in refused.output

        sites[SITE].serve(_priced(_rate("13.00")))
        world.poll()

        (again,) = world.operator.preview()
        assert again["pending_digest"] == pending["pending_digest"]
        assert world.query("SELECT COUNT(*) FROM publication_approvals") == [(1,)]


def _override(clauses: list[dict[str, Any]], pool_id: str = "pool-1") -> dict[str, Any]:
    return {
        "site_id": SITE, "pool_id": pool_id, "offering_mode": "bare_metal",
        "settlements": clauses,
    }


def _clauses(*, once: str = "2.5", on_demand: str = "2.5") -> list[dict[str, Any]]:
    """The recurring world's clauses, with the once and on-demand rates given."""
    payer = {"period": "PT15M", "reserve_ahead_seconds": 1800}
    return [
        dict(CONFIGURED_CLAUSES_RAW[0]),
        payment_clause(once),
        payment_clause(on_demand, recurring=payer),
        payment_clause("1.5", recurring={**payer, "payee_notice_seconds": 120}),
    ]


@contextlib.asynccontextmanager
async def _payments_world(
    tmp_path: Path, monkeypatch, *, recording: RecordingRegistries | None = None,
    served: Registries | None = None, **options: Any
):
    """The recurring payments world in ``operator`` mode, served, with the
    command configured against it, publishing to the ``served`` registries or
    else recording what each registry is sent."""
    async with recurring_world(
        tmp_path, serve=True,
        runtime_changes=(
            _served_changes(served) if served
            else _operator_changes(recording or RecordingRegistries())
        ),
        **options,
    ) as world:
        _configure_operator(monkeypatch, tmp_path, world.url)
        yield world, _Operator(world.url)


async def _open_listings(world) -> dict[str, dict[str, Any]]:
    page = await world.buyer.list_listings(status="open", limit=200)
    rows = {}
    for listing in page.listings:
        row = {**listing.extra, **dataclasses.asdict(listing)}
        row.pop("extra", None)
        rows[row["listing_resource"]["host_id"]] = row
    return rows


async def test_a_withdrawn_rate_treatment_is_withdrawn_while_a_rate_change_waits(
    tmp_path, monkeypatch
):
    def rated(row):
        return [o for o in row["settlement_options"] if "period" in o["settlement"]]

    async with _payments_world(tmp_path, monkeypatch) as (world, operator):
        operator.approve_all()
        operator.report()
        approved = (await _open_listings(world))["machine-r1"]
        assert rated(approved)

        await PoolOverrideClient(world.admin).put_pool_override(_override(_clauses(once="3")))
        operator.report()
        world.declare(frozenset({"charged"}))
        operator.report()

        kept = (await _open_listings(world))["machine-r1"]
        assert rated(kept) == []
        assert kept["settlement_options"] == [
            option for option in approved["settlement_options"]
            if "period" not in option["settlement"]
        ]
        assert len(operator.preview()) == 1


async def test_an_unread_registry_holds_a_pending_change_until_it_answers(tmp_path, monkeypatch):
    read = RecordingRegistries()
    read.descriptors[REGISTRY_URL] = _descriptor()
    # No local dispute entry: the authority the options carry is the registry's.
    carried = {"registry_recommendations": True}
    async with _payments_world(tmp_path, monkeypatch, recording=read, **carried) as (
        world, operator
    ):
        (entry,) = operator.approve_all()
        operator.report()
        approved = (await _open_listings(world))["machine-r1"]

    unread = RecordingRegistries()
    async with _payments_world(tmp_path, monkeypatch, recording=unread, **carried) as (
        world, operator
    ):
        await PoolOverrideClient(world.admin).put_pool_override(_override(_clauses(once="3")))
        report = operator.report()

        (hold,) = [i for i in _of(report, "hold") if i["reason"] == "dispute_authorities_unread"]
        assert hold["pool_id"] == "pool-1" and _of(report, "awaiting_approval") == []
        assert operator.preview() == []
        refused = operator.approve(entry)
        assert refused.exit_code == 1, refused.output
        assert "Refused: candidate_unavailable, retryable" in refused.output
        assert "reason: dispute_authorities_unread" in refused.output
        (listed,) = json.loads(operator.publish("approvals").output)["sites"]
        assert [item["reason"] for item in listed["held"]] == ["dispute_authorities_unread"]
        assert _terms((await _open_listings(world))["machine-r1"]) == _terms(approved)

        unread.descriptors[REGISTRY_URL] = _descriptor()
        report = operator.report()

        (awaiting,) = _of(report, "awaiting_approval")
        assert awaiting["approved_digest"] != awaiting["pending_digest"]
        offered = {
            option["lifecycle"]["adjudication"]["dispute"]["account"]
            for option in awaiting["terms"]["settlement_options"]
            if option["settlement"]["schema"] == MECHANISM
        }
        assert offered == {DISPUTE_ENTRY.account}
        assert _terms((await _open_listings(world))["machine-r1"]) == _terms(approved)


# -- an existing deal while a change waits -----------------------------------


async def test_a_deal_is_accepted_at_the_approved_price_and_serviced_while_a_change_waits(
    tmp_path, monkeypatch
):
    """A buyer accepts the approved on-demand price while a higher one waits,
    the deal is delivered and serviced, and another pool's withdrawn source
    closes without approval."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    pools = {"pool-1": 1200, "pool-2": 1200}
    async with _payments_world(tmp_path, monkeypatch, projected=pools, payments=payments) as (
        world, operator
    ):
        assert len(operator.approve_all()) == 2
        operator.report()
        view = await _open_listings(world)
        assert set(view) == {"machine-r1", "machine-r2"}
        listing = view["machine-r1"]
        option = next(
            o for o in listing["settlement_options"]
            if "period" in o["settlement"]
            and "payee" not in o["lifecycle"]["early_termination"]["entitlements"]
        )

        overrides = PoolOverrideClient(world.admin)
        await overrides.put_pool_override(_override(_clauses(on_demand="5")))
        operator.report()
        assert len(operator.preview()) == 1
        assert _terms((await _open_listings(world))["machine-r1"]) == _terms(listing)

        reply = await world.buyer.negotiate_new(
            listing_id=listing["listing_id"],
            # One period at the approved 2.5 an hour, in base units.
            initial_amount=int(2.5 * 10**6 * PERIOD_SECONDS / 3600),
            provision_terms={"kind": "bare_metal.v2", "version": 1, "payload": {
                "duration_seconds": 3600, "ssh_public_key": "ssh-ed25519 fixture",
                "access_method": "ssh",
            }},
            settlement_selection={
                "option_id": option["option_id"],
                "settlement": {"schema": MECHANISM, "payer_account": PAYER},
            },
            selection_only=True,
        )
        assert reply["action"] == "accept", reply
        negotiation_id = reply["agreement"]["negotiation_id"]
        thread = await world.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
        raw = thread["settlement_data"]
        data = PaymentSettlementData.parse(json.loads(raw) if isinstance(raw, str) else raw)
        approve(payments, data)
        await world.buyer.settle_agreement(negotiation_id)

        rows = world.capacity.site(SITE).response["resource_pools"]
        world.capacity.site(SITE).serve(rows[0])
        await world.admin.admin_run_lifecycle_cycle("site-projections")
        operator.report()
        # The buyer stops at the payment authority. The storefront records that
        # end only when a servicing pass reads it.
        payments.observed_at = int(time.time())
        payments.engine.submit(data.transaction_id, {
            "account": PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
        })
        unserviced = await world.buyer_lifecycle.read(negotiation_id)
        assert unserviced.delivery.recorded_end is None
        await world.admin.admin_run_lifecycle_cycle("deal-servicing")
        read = await world.buyer_lifecycle.read(negotiation_id)

        assert read.delivery.recorded_end.cause == "payer"
        assert list(await _open_listings(world)) == ["machine-r1"]
        assert len(operator.preview()) == 1
        with transaction(world.db.db_path) as conn:
            assert EndSession(conn).read(negotiation_id).available_at is not None


# -- an accepted deal through its option's withdrawal ------------------------

_HOUR_AT_2_5 = 2_500_000
"""One hour at 2.5 an hour, in the settlement asset's base units."""


def _on_demand(row: dict[str, Any]) -> dict[str, Any]:
    return next(
        o for o in row["settlement_options"]
        if "period" in o["settlement"]
        and "payee" not in o["lifecycle"]["early_termination"]["entitlements"]
    )


def _once(row: dict[str, Any]) -> dict[str, Any]:
    return next(
        o for o in row["settlement_options"]
        if o["settlement"]["schema"] == MECHANISM and "period" not in o["settlement"]
    )


async def _select(world, listing_id: str, option: dict[str, Any], amount: int) -> dict:
    """A buyer's opening under one settlement option."""
    return await world.buyer.negotiate_new(
        listing_id=listing_id,
        initial_amount=amount,
        provision_terms={"kind": "bare_metal.v2", "version": 1, "payload": {
            "duration_seconds": 3600, "ssh_public_key": "ssh-ed25519 fixture",
            "access_method": "ssh",
        }},
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": MECHANISM, "payer_account": PAYER},
        },
        selection_only=True,
    )


async def _refused(opening) -> str:
    """Why an opening is refused, as the buyer's client reports it."""
    try:
        reply = await opening
    except StorefrontClientError as refused:
        return str(refused)
    assert reply["action"] != "accept", reply
    return reply["reason"]


async def test_a_deal_is_delivered_serviced_and_ended_through_its_options_withdrawal(
    tmp_path, monkeypatch
):
    """One site serves the projection and places the deal. A buyer accepts the
    on-demand option on one machine, the configuration rules it out, and the
    seller then removes every clause. The option is refused to a new buyer
    on the machine still free, the other is negotiated on the free machine, a
    returned mechanism is not re-admitted unapproved, and the accepted rental
    is delivered, serviced and ended on its own terms."""
    payments = FakePaymentsClient(signer=PAYMENTS_SERVICE)
    with _real_registries(tmp_path) as registries:
        async with _payments_world(
            tmp_path, monkeypatch, served=registries, payments=payments,
            projected={"pool-1": 1200, "pool-2": 1200},
        ) as (world, operator):
            site = world.capacity.site(SITE)
            first, second = site.response["resource_pools"]
            taken = pool(
                "pool-1", member("r1", "pool-1", available=False),
                policy_tags=first["pool_metadata"]["policy_tags"],
            )
            taken["pool_metadata"]["delivery_deadline_seconds"] = 1200
            world.capacity.projections = ((first, second), (taken, second))

            operator.approve_all()
            operator.report()
            listings = await _published(registries, await _open_listings(world))
            rented, free = listings["machine-r1"], listings["machine-r2"]
            on_demand = _on_demand(rented)

            reply = await _select(
                world, rented["listing_id"], on_demand,
                int(2.5 * 10**6 * PERIOD_SECONDS / 3600),
            )
            assert reply["action"] == "accept", reply
            negotiation_id = reply["agreement"]["negotiation_id"]

            async def agreed() -> PaymentSettlementData:
                thread = await world.db.load_negotiation_thread_row(negotiation_id=negotiation_id)
                raw = thread["settlement_data"]
                return PaymentSettlementData.parse(
                    json.loads(raw) if isinstance(raw, str) else raw
                )

            terms = await agreed()
            approve(payments, terms)
            await world.buyer.settle_agreement(negotiation_id)
            await world.admin.admin_run_lifecycle_cycle("site-projections")

            # The configuration rules the deal's option out, and the deal has
            # taken the first machine.
            world.declare(frozenset({"charged"}))
            operator.report()
            await world.admin.admin_run_lifecycle_cycle("deal-servicing")
            offered = await _published(registries, await _open_listings(world))
            assert list(offered) == ["machine-r2"]
            narrowed = offered["machine-r2"]
            assert narrowed["listing_id"] == free["listing_id"]
            assert _on_demand(free)["option_id"] not in {
                o["option_id"] for o in narrowed["settlement_options"]
            }

            # Refused on the free machine, whose other option is negotiated.
            withdrawn = await _refused(_select(
                world, free["listing_id"], _on_demand(free),
                int(2.5 * 10**6 * PERIOD_SECONDS / 3600),
            ))
            # Refused as an option the listing does not offer.
            assert "selection does not exact-match one trusted listing option" in withdrawn
            other = await _select(
                world, free["listing_id"], _once(narrowed), _HOUR_AT_2_5
            )
            assert other["action"] == "accept", other

            # The mechanism returns; its option waits for an approval.
            world.declare(frozenset({"charged", "returned"}))
            operator.report()
            assert await _published(registries, await _open_listings(world)) == offered
            assert [entry["listing_id"] for entry in operator.preview()] == [
                free["listing_id"]
            ]
            assert await _refused(_select(
                world, free["listing_id"], _on_demand(free),
                int(2.5 * 10**6 * PERIOD_SECONDS / 3600),
            )) == withdrawn

            # The seller removes every clause: the configured list is emptied,
            # as a changed configuration replaces it.
            object.__setattr__(world.runtime, "publication_clauses", ())
            operator.report()
            assert await _published(registries, await _open_listings(world)) == {}
            for url in _REGISTRY_URLS:
                closed = await registries.listings(url, status="closed")
                assert set(closed) == {rented["listing_id"], free["listing_id"]}

            # The rental: still agreed, delivered and serviced, and ended by
            # its buyer at the payment authority.
            assert await agreed() == terms
            await world.admin.admin_run_lifecycle_cycle("deal-servicing")
            read = await world.buyer_lifecycle.read(negotiation_id)
            assert read.delivery.recorded_end is None
            with transaction(world.db.db_path) as conn:
                assert EndSession(conn).read(negotiation_id).available_at is not None
            payments.observed_at = int(time.time())
            payments.engine.submit(terms.transaction_id, {
                "account": PAYER, "requestId": "buyer-stop", "event": {"kind": "stop"},
            })
            await world.admin.admin_run_lifecycle_cycle("deal-servicing")
            read = await world.buyer_lifecycle.read(negotiation_id)
            assert read.delivery.recorded_end.cause == "payer"
            with transaction(world.db.db_path) as conn:
                (ending,) = [
                    intent for intent in EndSession(conn).intents(negotiation_id)
                    if intent.kind == "terminate"
                ]
            assert {reason for _, reason in world.provisioning.terminations} == {
                ending.intent_ref
            }
            # The site has its machine back, and nothing offers it again.
            world.capacity.return_capacity()
            await world.admin.admin_run_lifecycle_cycle("site-projections")
            operator.report()
            assert await _published(registries, await _open_listings(world)) == {}
            assert await agreed() == terms


# -- the upgrade --------------------------------------------------------------


def _migrate(chain: Any, path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        migrate(chain, SqliteMigrationConnection(connection))
    finally:
        connection.close()


def _tables(path: Path) -> set[str]:
    with sqlite3.connect(path) as conn:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _captured(path: Path) -> list[tuple]:
    with sqlite3.connect(path) as conn:
        return conn.execute(
            "SELECT listing_id, status, listing_resource, accepted_escrows, settlement_options, "
            "demands, max_duration_seconds FROM listings ORDER BY listing_id"
        ).fetchall()


async def test_an_upgraded_storefront_keeps_its_listings_and_an_old_document_approves_nothing(
    tmp_path, monkeypatch
):
    """A database at the floor, brought to the head before the approval tables
    and holding listings published there in automatic mode, is migrated and
    started in operator mode."""
    path = tmp_path / "storefront.db"
    cut = [migration.id for migration in CHAIN.migrations].index(PUBLICATION_APPROVALS.id)
    before_approval = dataclasses.replace(CHAIN, migrations=CHAIN.migrations[:cut])
    create_floor_database(path)
    _migrate(before_approval, path)
    sites = {SITE: Site(
        pool("pool-1", member("r1", "pool-1")), pool("pool-2", member("r2", "pool-2")),
    )}

    with _real_registries(tmp_path) as registries:
        captured_terms = await _publish_before_approval(
            tmp_path, monkeypatch, sites, registries, before_approval
        )
    captured = _captured(path)
    assert set(_APPROVAL_TABLES).isdisjoint(_tables(path))

    migrate_storefront_database(path)

    await asyncio.to_thread(_upgraded, tmp_path, monkeypatch, sites, path, captured, captured_terms)


async def _publish_before_approval(
    tmp_path, monkeypatch, sites, registries, before_approval
) -> dict[str, dict[str, Any]]:
    """Publish both machines before the approval tables exist, and return the
    terms a buyer reads of them."""
    # The application refuses a database behind its chain, so the earlier
    # publication is the cycle the loop composes from the runtime.
    path = tmp_path / "storefront.db"
    earlier = _derivation_runtime(
        tmp_path, monkeypatch, sites,
        migrate_database=lambda target: _migrate(before_approval, Path(target)),
        **{
            **_served_changes(registries),
            "publication_approval_mode": PublicationApprovalMode.AUTOMATIC,
        },
    )
    await earlier.site_projections.poll_once()
    assert (await compose_publication_cycle(earlier).run())["counts"] == {"publish": 2}
    first, second = [await _registry_terms(registries, url) for url in _REGISTRY_URLS]
    assert first == second and len(first) == 2
    return first


def _upgraded(tmp_path, monkeypatch, sites, path, captured, captured_terms) -> None:
    with _real_registries(tmp_path) as registries, _storefront(
        tmp_path, monkeypatch, sites, served=registries
    ) as upgraded:
        published = upgraded.published()
        assert published == captured_terms
        report = upgraded.operator.report()

        assert _of(report, "awaiting_approval") == [] and report["counts"] == {}
        assert _written(registries) == _UNWRITTEN
        assert _captured(path) == captured
        assert upgraded.published() == published
        assert {row["listing_id"] for row in published.values()} == {
            row[0] for row in captured
        }
        assert upgraded.query("SELECT COUNT(*) FROM publication_approvals") == [(0,)]

        third = pool("pool-3", member("r3", "pool-3"))
        sites[SITE].serve(
            pool("pool-1", member("r1", "pool-1")), pool("pool-2", member("r2", "pool-2")), third,
        )
        upgraded.poll()
        (waiting,) = upgraded.operator.preview()
        assert terms_digest(waiting["terms"]) == waiting["terms_digest"]
        earlier_document = terms_digest({**waiting["terms"], "terms_document": 0})
        asyncio.run(SQLitePublicationApprovalStore(path).record_approval(
            waiting["derivation_key"], earlier_document,
            epoch=waiting["epoch"], approved_by="operator",
        ))
        assert upgraded.query("SELECT terms_digest FROM publication_approvals") == [
            (earlier_document,)
        ]
        report = upgraded.operator.report()

        (current,) = _of(report, "awaiting_approval")
        assert current["terms_digest"] == waiting["terms_digest"] != earlier_document
        assert "publish" not in report["counts"]
        assert set(upgraded.published()) == {"machine-r1", "machine-r2"}


# -- the epoch the command names ---------------------------------------------


async def test_the_command_requires_the_epoch_and_runs_as_reported(tmp_path, monkeypatch):
    async with _payments_world(tmp_path, monkeypatch) as (world, operator):
        (entry,) = operator.preview()
        bare = operator.publish(
            "approve", entry["derivation_key"], "--terms", entry["terms_digest"]
        )
        stale = operator.approve({**entry, "epoch": entry["epoch"] + 1})
        (listed,) = json.loads(operator.publish("approvals").output)["sites"]
        program, *arguments = shlex.split(entry["approve_command"])
        run = runner.invoke(cli, arguments)

        assert bare.exit_code == 2, bare.output
        assert stale.exit_code == 1, stale.output
        assert "Refused: candidate_unavailable, retryable" in stale.output
        assert "reason: withdrawn_during_approval" in stale.output
        assert [item["approve_command"] for item in listed["awaiting"]] == [
            entry["approve_command"]
        ]
        assert program == "bare-metal-storefront"
        assert run.exit_code == 0, run.output
        assert json.loads(run.output)["epoch"] == entry["epoch"]


async def test_the_routes_name_the_unread_registry_where_no_option_derives(
    tmp_path, monkeypatch
):
    """The listing's only clause carries the registry's authority, so with no
    registry read its payload cannot be built at all."""
    read = RecordingRegistries()
    read.descriptors[REGISTRY_URL] = _descriptor()
    carried = {"registry_recommendations": True}
    async with _payments_world(tmp_path, monkeypatch, recording=read, **carried) as (
        world, operator
    ):
        await PoolOverrideClient(world.admin).put_pool_override(
            _override([payment_clause("2.5")])
        )
        (entry,) = operator.approve_all()
        operator.report()

    async with _payments_world(
        tmp_path, monkeypatch, recording=RecordingRegistries(), **carried
    ) as (world, operator):
        operator.report()
        (listed,) = json.loads(operator.publish("approvals").output)["sites"]
        refused = operator.approve(entry)

        assert [item["reason"] for item in listed["held"]] == ["dispute_authorities_unread"]
        assert refused.exit_code == 1, refused.output
        assert "reason: dispute_authorities_unread" in refused.output


def _approval_epochs(world) -> list[tuple]:
    with sqlite3.connect(world.db.db_path) as conn:
        return conn.execute("SELECT epoch FROM publication_approvals ORDER BY epoch").fetchall()


async def test_an_approval_of_an_epoch_before_a_withdrawal_records_nothing(
    tmp_path, monkeypatch
):
    """A rate treatment is withdrawn and declared again, so the digest is current
    again; the earlier epoch approves nothing and a fresh preview's does."""
    with _real_registries(tmp_path) as registries:
        async with _payments_world(tmp_path, monkeypatch, served=registries) as (world, operator):
            await _earlier_epoch_is_refused(world, operator, registries)


async def _earlier_epoch_is_refused(world, operator, registries) -> None:
    (entry,) = operator.approve_all()
    operator.report()
    recorded = _approval_epochs(world)
    declared = dict(world.declarations)
    world.declare(frozenset({"charged"}))
    operator.report()
    world.declarations.update(declared)

    recorded_options = (await _published(registries, await _open_listings(world)))[
        "machine-r1"
    ]["settlement_options"]
    delayed = operator.approve(entry)

    assert delayed.exit_code == 1, delayed.output
    assert "reason: withdrawn_during_approval" in delayed.output
    assert _approval_epochs(world) == recorded
    (again,) = operator.preview()
    assert again["pending_digest"] == entry["terms_digest"]
    assert again["epoch"] == entry["epoch"] + 1
    assert operator.approve(again).exit_code == 0
    operator.report()
    restored = (await _published(registries, await _open_listings(world)))["machine-r1"]
    assert len(restored["settlement_options"]) > len(recorded_options)
