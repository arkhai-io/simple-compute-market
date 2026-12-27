"""A bare-metal seller's journeys through publication approval in ``operator`` mode.

Application integration: the real app over its database, served on a loopback
port with its lifespan, and ``bare-metal-storefront publish`` signing with an
operator's ``[Administrator.credential]``. A buyer reads and negotiates with
the typed storefront client. The sites, the registry, the chain and the
payments service are in-process doubles. A restart is a second app over the
same database. The loops are held except where a journey shows what running
loops do, which drives the app in process.

Every account, key and contact here is a deterministic development value; none
may be used on a public network.
"""

from __future__ import annotations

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
from core_storefront.identity_config import administrator_trust
from custody_keysets import custody_store
from floor_database import create_floor_database
from market_arkhai_payments import PaymentSettlementData
from market_arkhai_payments.fixtures import FakePaymentsClient
from market_capacity_publication import (
    PublicationApprovalMode,
    SQLitePublicationApprovalStore,
    terms_digest,
)
from market_capacity_publication.migrations import PUBLICATION_APPROVALS
from market_deal_servicing import EndSession
from market_deal_servicing.evidence import transaction
from market_identity import TrustedIdentitySet
from market_pool_overrides import PoolOverrideClient
from market_schema_migrations import SqliteMigrationConnection, migrate
from storefront_client import StorefrontClient, SyncStorefrontClient
from typer.testing import CliRunner

from arkhai_bare_metal_storefront.cli import app as cli
from arkhai_bare_metal_storefront.lifecycle_steps import bare_metal_loop_controller
from arkhai_bare_metal_storefront.migrations import CHAIN, migrate_storefront_database
from arkhai_bare_metal_storefront.publication_composition import compose_publication_cycle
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
    composition: Any = None, **changes: Any,
) -> Iterator[_World]:
    """One storefront process over ``tmp_path``'s database."""
    recording = recording or RecordingRegistries()
    recording.urls = list(registries or (REGISTRY_URL,))
    runtime = _derivation_runtime(
        tmp_path, monkeypatch, sites,
        **{**_operator_changes(recording, *registries), **changes},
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
            yield _World(runtime, _Operator(url), admin, buyer, recording)


def _one_machine(*rates: dict[str, Any]) -> dict[str, Site]:
    return {SITE: Site(_priced(*rates) if rates else pool("pool-1", member("r1", "pool-1")))}


def _published_ids(recording: RecordingRegistries) -> set[str]:
    return {listing for op, listing in recording.operations() if op == "publish"}


# -- preview, restart, approve, read back ------------------------------------


async def test_previewed_inventory_stays_private_across_a_restart_and_publishes_once(
    tmp_path, monkeypatch
):
    sites = _one_machine()
    recording = RecordingRegistries()
    with _storefront(tmp_path, monkeypatch, sites, recording) as before:
        (entry,) = before.operator.preview()
        before.operator.report()
        assert recording.sent == []

    observed = _ObservedCycles()
    looping = _derivation_runtime(
        tmp_path, monkeypatch, sites,
        loop_controller_factory=bare_metal_loop_controller,
        publication_cycle_factory=observed,
        publication_interval_seconds=3600,
        **_operator_changes(recording),
    )
    app = _app(looping)
    async with app.router.lifespan_context(app):
        (awaiting,) = _of(await observed.next_cycle(), "awaiting_approval")
    assert (awaiting["derivation_key"], awaiting["terms_digest"]) == (
        entry["derivation_key"], entry["terms_digest"]
    )
    assert recording.sent == []

    with _storefront(tmp_path, monkeypatch, sites, recording) as restarted:
        restarted.operator.report()
        assert recording.sent == [] and restarted.listings() == {}

        approved = restarted.operator.approve(entry)
        assert approved.exit_code == 0, approved.output
        assert restarted.operator.report()["counts"]["publish"] == 1
        published = _terms(restarted.listings()["machine-r1"])
    with _storefront(tmp_path, monkeypatch, sites, recording) as again:
        report = again.operator.report()

        assert _of(report, "awaiting_approval") == [] and "publish" not in report["counts"]
        assert _terms(again.listings()["machine-r1"]) == published
        assert _published_ids(recording) == {published["listing_id"]}
        assert again.query("SELECT approved_by FROM publication_approvals") == [("operator",)]


def test_terms_changed_after_the_preview_refuse_the_stale_approval(tmp_path, monkeypatch):
    sites = _one_machine(_rate("12.50"))
    with _storefront(tmp_path, monkeypatch, sites) as world:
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
        assert world.listings() == {} and world.recording.sent == []
        assert world.query("SELECT COUNT(*) FROM publication_approvals") == [(0,)]


def test_an_approved_pool_stays_current_while_another_awaits_approval(tmp_path, monkeypatch):
    second = pool("pool-2", member("r2", "pool-2"))
    sites = {SITE: Site(second)}
    with _storefront(tmp_path, monkeypatch, sites) as world:
        world.operator.approve_all()
        world.operator.report()
        listing_id = world.listings()["machine-r2"]["listing_id"]
        first = pool("pool-1", member("r1", "pool-1"))

        sites[SITE].serve(first, pool("pool-2", member("r2", "pool-2", available=False)))
        world.poll()
        world.operator.report()
        assert world.listings() == {}
        sites[SITE].serve(first, second)
        world.poll()
        world.operator.report()

        assert list(world.listings()) == ["machine-r2"]
        assert world.listings()["machine-r2"]["listing_id"] == listing_id
        assert [item["pool_id"] for item in world.operator.preview()] == ["pool-1"]
        assert _published_ids(world.recording) == {listing_id}


# -- repeated approvals, lost responses, interruptions -----------------------


def test_repeated_approvals_and_a_lost_registry_response_publish_one_listing(
    tmp_path, monkeypatch
):
    sites = _one_machine()
    recording = RecordingRegistries()
    recording.failing = {("publish", REGISTRY_B)}
    with _storefront(
        tmp_path, monkeypatch, sites, recording, registries=(REGISTRY_URL, REGISTRY_B),
    ) as world:
        (entry,) = world.operator.approve_all()
        assert world.operator.approve(entry).exit_code == 0
        # The double takes the publication and reports no success, which is how
        # a lost response reads to the storefront.
        world.operator.report()
        listing_id = world.listings()["machine-r1"]["listing_id"]
        recording.failing.clear()
        recording.sent.clear()

        assert world.operator.approve(entry).exit_code == 0
        world.operator.report()

        assert [(op, url) for op, url, _, _ in recording.sent if op == "publish"] == [
            ("publish", REGISTRY_B)
        ]
        assert world.listings()["machine-r1"]["listing_id"] == listing_id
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

    with _storefront(tmp_path, monkeypatch, sites, composition=here()) as world:
        world.operator.approve_all()
        world.operator.report()
        assert _schemas(world.listings()["machine-r1"]) == both
        listing_id = world.listings()["machine-r1"]["listing_id"]

    with _storefront(tmp_path, monkeypatch, sites, composition=elsewhere()) as interrupted:
        write = interrupted.runtime.db.update_listing

        async def stops(**kwargs):
            if "settlement_options" in kwargs:
                raise RuntimeError("the process stops before the narrowed write")
            return await write(**kwargs)

        with patch.object(interrupted.runtime.db, "update_listing", stops):
            interrupted.operator.publish()

        assert interrupted.query("SELECT epoch FROM publication_withdrawals") == [(1,)]
        assert _schemas(interrupted.listings()["machine-r1"]) == both

    with _storefront(tmp_path, monkeypatch, sites, composition=elsewhere()) as restarted:
        restarted.operator.report()
        assert _schemas(restarted.listings()["machine-r1"]) == ["alkahest.v1"]

    with _storefront(tmp_path, monkeypatch, sites, composition=here()) as returned:
        report = returned.operator.report()

        assert len(_of(report, "awaiting_approval")) == 1
        assert _schemas(returned.listings()["machine-r1"]) == ["alkahest.v1"]
        assert returned.listings()["machine-r1"]["listing_id"] == listing_id
        assert returned.query("SELECT listing_id FROM storefront_listing_bindings") == [
            (listing_id,)
        ]


async def test_automatic_mode_publishes_the_same_inventory_with_no_command(
    tmp_path, monkeypatch
):
    observed = _ObservedCycles()
    runtime = _derivation_runtime(
        tmp_path, monkeypatch, _one_machine(),
        loop_controller_factory=bare_metal_loop_controller,
        publication_cycle_factory=observed,
        registry_configuration=observed.registry_configuration,
        publication_interval_seconds=3600,
    )
    app = _app(runtime)

    async with app.router.lifespan_context(app):
        while not _of(await observed.next_cycle(), "publish"):
            pass
        async with StorefrontClient(
            "http://seller", signer=BUYER_SIGNER, caller_role="buyer",
            expected_publishers=_PUBLISHERS, transport=httpx.ASGITransport(app=app),
        ) as buyer:
            page = await buyer.list_listings(status="open", limit=200)

    assert [row.listing_resource["host_id"] for row in page.listings] == ["machine-r1"]
    with sqlite3.connect(runtime.db.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM publication_approvals").fetchone() == (0,)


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
    tmp_path: Path, monkeypatch, *, recording: RecordingRegistries | None = None, **options: Any
):
    """The recurring payments world in ``operator`` mode, served, with the
    command configured against it."""
    async with recurring_world(
        tmp_path, serve=True,
        runtime_changes=_operator_changes(recording or RecordingRegistries()),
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

    # The application refuses a database behind its chain, so the earlier
    # publication is the cycle the loop composes from the runtime.
    earlier = _derivation_runtime(
        tmp_path, monkeypatch, sites,
        migrate_database=lambda target: _migrate(before_approval, Path(target)),
    )
    await earlier.site_projections.poll_once()
    assert (await compose_publication_cycle(earlier).run())["counts"] == {"publish": 2}
    captured = _captured(path)
    assert set(_APPROVAL_TABLES).isdisjoint(_tables(path))

    migrate_storefront_database(path)

    with _storefront(tmp_path, monkeypatch, sites) as upgraded:
        report = upgraded.operator.report()

        assert _of(report, "awaiting_approval") == [] and report["counts"] == {}
        assert upgraded.recording.sent == []
        assert _captured(path) == captured
        assert {row["listing_id"] for row in upgraded.listings().values()} == {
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
        await SQLitePublicationApprovalStore(path).record_approval(
            waiting["derivation_key"], earlier_document,
            epoch=waiting["epoch"], approved_by="operator",
        )
        assert upgraded.query("SELECT terms_digest FROM publication_approvals") == [
            (earlier_document,)
        ]
        report = upgraded.operator.report()

        (current,) = _of(report, "awaiting_approval")
        assert current["terms_digest"] == waiting["terms_digest"] != earlier_document
        assert "publish" not in report["counts"]
        assert set(upgraded.listings()) == {"machine-r1", "machine-r2"}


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
    async with _payments_world(tmp_path, monkeypatch) as (world, operator):
        (entry,) = operator.approve_all()
        operator.report()
        recorded = _approval_epochs(world)
        declared = dict(world.declarations)
        world.declare(frozenset({"charged"}))
        operator.report()
        world.declarations.update(declared)

        delayed = operator.approve(entry)

        assert delayed.exit_code == 1, delayed.output
        assert "reason: withdrawn_during_approval" in delayed.output
        assert _approval_epochs(world) == recorded
        (again,) = operator.preview()
        assert again["pending_digest"] == entry["terms_digest"]
        assert again["epoch"] == entry["epoch"] + 1
        assert operator.approve(again).exit_code == 0

