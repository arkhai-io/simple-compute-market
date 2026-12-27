"""The publication approval routes of the bare-metal storefront, through the
kit's typed client.

The real app, database, held projection state, settlement composition, and
publication cycle run; each site and the registry are the in-process doubles the
cycle tests use. The loops are held from the start, except where a test shows an
approval waking them. The storefront runs with
``[capacity].publication_approval`` set to ``operator``. A candidate's key and
digest are read from a previewed publication cycle or from the list route, as an
operator reads them.

Every principal and seller contact here is a development value that must never
be used on a public network.
"""

from __future__ import annotations

import contextlib
import sqlite3
from typing import Any

import pytest
from core_storefront.identity_config import administrator_trust
from market_capacity_publication import PublicationApprovalMode, terms_digest
from market_capacity_publication.approval_client import PublicationApprovalClient
from storefront_client import StorefrontClientError

from arkhai_bare_metal_storefront.lifecycle_steps import bare_metal_loop_controller
from recurring_world import recurring_world
from test_http_system import (
    ADMIN_SIGNER,
    SELLER_SIGNER,
    _REGISTRY_TRUST,
    _ObservedCycles,
    _RecordedRegistries,
    _admin_client,
    _app,
    _derivation_runtime,
)
from test_publication_cycle import (
    CONTACT_CLAUSE,
    CONFIGURED_CLAUSES_RAW,
    MACHINE_SHAPE,
    REGISTRY_URL,
    RecordingRegistries,
    Site,
    _priced,
    _rate,
    anvil_alkahest,
    member,
    pool,
    unbuildable,
    unprobed_chain,
)

pytestmark = pytest.mark.asyncio

SITE = "site-a"
SITE_B = "site-b"
_DIGEST = "sha256:" + "0" * 64
_KEY_NOBODY_DERIVES = "sha256:" + "f" * 64

_OPERATOR_MODE = {
    "publication_approval_mode": PublicationApprovalMode.OPERATOR,
    "admin_principals": administrator_trust({"operator": (ADMIN_SIGNER.identity,)}),
}


class _World:
    def __init__(self, runtime, admin) -> None:
        self.runtime = runtime
        self.admin = admin
        self.approvals = PublicationApprovalClient(admin)
        self.registries: RecordingRegistries = runtime.registry_configuration.recording

    async def cycle(self, *, dry_run: bool = False) -> dict[str, Any]:
        await self.admin.admin_run_lifecycle_cycle("site-projections")
        if dry_run:
            return await self.admin.admin_dry_run_lifecycle_cycle("publication")
        return await self.admin.admin_run_lifecycle_cycle("publication")

    async def awaiting(self, pool_id: str = "pool-1") -> dict[str, Any]:
        """The previewed entry of one pool's candidate or pending change."""
        (entry,) = [
            item for item in _of(await self.cycle(dry_run=True), "awaiting_approval")
            if item["pool_id"] == pool_id
        ]
        return entry

    async def approve(self, entry: dict[str, Any]):
        return await self.approvals.approve_publication(
            entry["derivation_key"], entry.get("pending_digest") or entry["terms_digest"], epoch=entry["epoch"]
        )

    async def open_listings(self) -> set[str]:
        page = await self.admin.list_listings(status="open", limit=200)
        return {listing.listing_id for listing in page.listings}

    async def publish_approved(self) -> dict[str, Any]:
        entry = await self.awaiting()
        await self.approve(entry)
        assert (await self.cycle())["counts"]["publish"] == 1
        return entry

    def recorded(self) -> list[tuple]:
        with sqlite3.connect(self.runtime.db.db_path) as conn:
            return conn.execute(
                "SELECT derivation_key, terms_digest, approved_by FROM publication_approvals"
            ).fetchall()


def _of(report: dict[str, Any], action: str) -> list[dict[str, Any]]:
    return [item for item in report["actions"] if item["action"] == action]


@contextlib.asynccontextmanager
async def _storefront(tmp_path, monkeypatch, sites: dict[str, Site], **changes: Any):
    """A started storefront over ``sites``; a second one over the same
    ``tmp_path`` is the storefront restarted."""
    runtime = _derivation_runtime(
        tmp_path, monkeypatch, sites, **{**_OPERATOR_MODE, **changes}
    )
    app = _app(runtime)
    async with app.router.lifespan_context(app):
        async with _admin_client(app) as admin:
            yield _World(runtime, admin)


def _one_site(*rates) -> dict[str, Site]:
    return {SITE: Site(_priced(*rates) if rates else pool("pool-1", member("r1", "pool-1")))}


async def _refused(call) -> tuple[int, dict[str, Any]]:
    with pytest.raises(StorefrontClientError) as refused:
        await call
    return refused.value.status_code, refused.value.body["detail"]


# -- the approve route's outcomes -------------------------------------------


async def test_the_current_digest_is_recorded_once_with_the_administrator_subject(
    tmp_path, monkeypatch
):
    async with _storefront(tmp_path, monkeypatch, _one_site()) as world:
        entry = await world.awaiting()

        first = await world.approve(entry)
        second = await world.approve(entry)

        assert (first.recorded, second.recorded) == (True, False)
        assert (first.site_id, first.epoch) == (SITE, 0)
        assert first.approved_by == second.approved_by == "operator"
        assert second.approved_at == first.approved_at
        assert world.recorded() == [(entry["derivation_key"], entry["terms_digest"], "operator")]
        # Approving publishes nothing by itself: the next cycle does.
        assert await world.open_listings() == set() and world.registries.operations() == []
        assert (await world.cycle())["counts"] == {"publish": 1}


async def test_refusals_of_an_unknown_key_and_of_malformed_and_stale_digests(
    tmp_path, monkeypatch
):
    sites = _one_site(_rate("12.50"))
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        entry = await world.awaiting()

        status, detail = await _refused(
            world.approvals.approve_publication(_KEY_NOBODY_DERIVES, _DIGEST, epoch=0)
        )
        assert (status, detail["code"], detail["retryable"]) == (404, "candidate_unknown", False)

        for digest in ("sha256:abc", _DIGEST.upper(), entry["terms_digest"].removeprefix("sha256:")):
            status, detail = await _refused(
                world.approvals.approve_publication(entry["derivation_key"], digest, epoch=entry["epoch"])
            )
            assert (status, detail["code"]) == (422, "terms_digest_malformed")

        earlier = terms_digest({**entry["terms"], "terms_document": 0})
        status, detail = await _refused(
            world.approvals.approve_publication(entry["derivation_key"], earlier, epoch=entry["epoch"])
        )
        assert (status, detail["code"], detail["current_digest"]) == (
            409, "terms_digest_stale", entry["terms_digest"]
        )

        sites[SITE].serve(_priced(_rate("13.00")))
        await world.admin.admin_run_lifecycle_cycle("site-projections")
        status, detail = await _refused(world.approve(entry))

        current = (await world.awaiting())["terms_digest"]
        assert (status, detail["code"]) == (409, "terms_digest_stale")
        assert detail["current_digest"] == current != entry["terms_digest"]
        assert world.recorded() == []


async def test_a_published_listings_change_is_approved_at_its_pending_digest(
    tmp_path, monkeypatch
):
    sites = _one_site(_rate("12.50"))
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        published = await world.publish_approved()
        assert (await world.approve(published)).recorded is False
        sites[SITE].serve(_priced(_rate("13.00")))

        pending = await world.awaiting()
        listed = await world.approvals.list_publication_approvals()

        assert pending["listing_id"] and pending["approved_digest"] == published["terms_digest"]
        (waiting,) = listed.sites[0].awaiting
        assert waiting["listing_id"] == pending["listing_id"]
        assert waiting["terms_digest"] == pending["pending_digest"]
        status, detail = await _refused(world.approvals.approve_publication(
            pending["derivation_key"], pending["approved_digest"], epoch=pending["epoch"]
        ))
        assert (status, detail["current_digest"]) == (409, pending["pending_digest"])
        await world.approve(pending)
        assert (await world.cycle())["counts"] == {"refresh": 1}


async def test_an_unbuildable_candidate_is_refused_and_listed_held(tmp_path, monkeypatch):
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        entry = await world.awaiting()
        sites[SITE].serve(pool("pool-1", member("r1", "pool-1"), policy_tags={
            "pricing": {"settlements": [{**CONFIGURED_CLAUSES_RAW[0], "unknown_field": True}]}
        }))
        await world.admin.admin_run_lifecycle_cycle("site-projections")

        status, detail = await _refused(world.approve(entry))
        listed = await world.approvals.list_publication_approvals()

        assert (status, detail["code"], detail["retryable"]) == (
            503, "candidate_unavailable", True
        )
        assert detail["reason"] == "payload_unbuildable"
        assert [held["reason"] for held in listed.sites[0].held] == ["payload_unbuildable"]
        assert world.recorded() == []


@pytest.mark.parametrize(
    "declared, reason",
    [
        (pool("pool-1", member("r1", "pool-1"), policy_tags={"region": None}),
         "pool_region_missing"),
        (pool("pool-1", member("r1", "pool-1"), policy_tags={
            "asking_rates": {"bare_metal": [{"shape": MACHINE_SHAPE}]}
        }), "asking_rates_unreadable"),
    ],
    ids=["regionless", "unreadable-rates"],
)
async def test_a_held_pools_listing_and_candidate_are_refused_and_listed_held(
    tmp_path, monkeypatch, declared, reason
):
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        entry = await world.publish_approved()
        recorded = world.recorded()
        sites[SITE].serve(declared)
        await world.cycle(dry_run=True)

        status, detail = await _refused(world.approve(entry))
        listed = await world.approvals.list_publication_approvals()

        assert (status, detail["code"], detail["reason"]) == (503, "candidate_unavailable", reason)
        assert [held["derivation_key"] for held in listed.sites[0].held] == [
            entry["derivation_key"]
        ]
        assert world.recorded() == recorded


@pytest.mark.parametrize(
    "declared, reason",
    [
        (member("r1", "pool-1", attributes={}), "declaration_unresolvable"),
        (unbuildable("r1"), "publication_view_unbuildable"),
    ],
    ids=["unreadable-declaration", "unbuildable-view"],
)
async def test_a_listing_whose_machine_cannot_be_read_is_refused_and_listed_held(
    tmp_path, monkeypatch, declared, reason
):
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        entry = await world.publish_approved()
        recorded = world.recorded()
        sites[SITE].serve(pool("pool-1", declared))
        await world.admin.admin_run_lifecycle_cycle("site-projections")

        status, detail = await _refused(world.approve(entry))
        listed = await world.approvals.list_publication_approvals()

        assert (status, detail["code"], detail["reason"]) == (503, "candidate_unavailable", reason)
        assert [held["derivation_key"] for held in listed.sites[0].held] == [
            entry["derivation_key"]
        ]
        assert world.recorded() == recorded


async def test_a_listing_whose_sites_projection_is_not_held_is_refused_naming_the_site(
    tmp_path, monkeypatch
):
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        entry = await world.publish_approved()
        recorded = world.recorded()
    sites[SITE].fail()
    async with _storefront(tmp_path, monkeypatch, sites) as restarted:
        status, detail = await _refused(restarted.approve(entry))
        listed = await restarted.approvals.list_publication_approvals()

        assert (status, detail["code"], detail["retryable"]) == (
            503, "candidate_unavailable", True
        )
        assert (detail["site_id"], detail["reason"]) == (SITE, "site_projection_unknown")
        (site,) = listed.sites
        assert (site.status, site.reason) == ("failed", "site_projection_unknown")
        assert restarted.recorded() == recorded


async def test_an_unknown_mechanism_holds_the_candidate_at_any_digest(tmp_path, monkeypatch):
    """An Alkahest section whose chain has not been probed is unknown."""
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        entry = await world.awaiting()
    async with _storefront(
        tmp_path, monkeypatch, sites,
        settlement_composition=anvil_alkahest(SELLER_SIGNER, chain_probe=unprobed_chain()),
    ) as restarted:
        for digest in (entry["terms_digest"], _DIGEST):
            status, detail = await _refused(
                restarted.approvals.approve_publication(entry["derivation_key"], digest, epoch=entry["epoch"])
            )
            assert (status, detail["code"], detail["retryable"]) == (
                503, "candidate_unavailable", True
            )
            assert detail["reason"] == "settlement_mechanism_unknown"
            assert detail.get("current_digest") is None
        listed = await restarted.approvals.list_publication_approvals()

        (site,) = listed.sites
        assert [held["reason"] for held in site.held] == ["settlement_mechanism_unknown"]
        assert site.awaiting == [] and restarted.recorded() == []


class _UnreadRegistries(RecordingRegistries):
    """Registries whose descriptor read fails, so none is read."""

    async def get_descriptors(self, registries=None):
        return {url: None for url in registries or ()}


async def test_an_unread_registry_holds_a_candidate_carrying_a_dispute_authority(tmp_path):
    registries = _RecordedRegistries(
        authorities={REGISTRY_URL: _REGISTRY_TRUST}, recording=_UnreadRegistries()
    )
    async with recurring_world(
        tmp_path,
        local_entry_beside_recommendations=True,
        runtime_changes={**_OPERATOR_MODE, "registry_configuration": registries},
    ) as world:
        approvals = PublicationApprovalClient(world.admin)
        report = await world.admin.admin_dry_run_lifecycle_cycle("publication")
        (hold,) = [
            item for item in _of(report, "hold")
            if item["reason"] == "dispute_authorities_unread"
        ]
        listed = await approvals.list_publication_approvals()
        (held,) = listed.sites[0].held
        assert held["reason"] == "dispute_authorities_unread"
        assert _of(report, "awaiting_approval") == [] and hold["pool_id"] == "pool-1"

        status, detail = await _refused(
            approvals.approve_publication(held["derivation_key"], _DIGEST, epoch=0)
        )

        assert (status, detail["code"], detail["reason"]) == (
            503, "candidate_unavailable", "dispute_authorities_unread"
        )
        assert detail.get("current_digest") is None
        assert listed.sites[0].approvals == []


# -- sites ------------------------------------------------------------------


async def test_a_failed_site_is_listed_as_failed_and_leaves_unmatched_keys_retryable(
    tmp_path, monkeypatch
):
    sites = {
        SITE: Site(pool("pool-1", member("r1", "pool-1"))),
        SITE_B: Site(pool("pool-1", member("r2", "pool-1"))),
    }
    sites[SITE_B].fail()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        entry = await world.awaiting()

        status, detail = await _refused(
            world.approvals.approve_publication(_KEY_NOBODY_DERIVES, _DIGEST, epoch=0)
        )
        approved = await world.approve(entry)
        listed = await world.approvals.list_publication_approvals()

        assert (status, detail["code"], detail["retryable"]) == (
            503, "candidate_unavailable", True
        )
        assert detail["failed_sites"] == [
            {"site_id": SITE_B, "reason": "site_projection_unknown"}
        ]
        assert approved.site_id == SITE
        home, other = listed.sites
        assert (home.status, home.reason, len(home.approvals)) == ("derived", None, 1)
        assert (other.status, other.reason) == ("failed", "site_projection_unknown")
        assert listed.mode == "operator" and listed.unmatched_approvals == []


async def test_listing_approvals_records_nothing_and_reaches_no_registry(
    tmp_path, monkeypatch
):
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        # A published listing beside a candidate awaiting approval, so a
        # derivation that converged or swept the registry would read it.
        await world.publish_approved()
        sites[SITE].serve(
            pool("pool-1", member("r1", "pool-1")),
            pool("pool-2", member("r2", "pool-2")),
        )
        await world.cycle()
        recorded = world.recorded()
        reads = (len(world.registries.publisher_reads), len(world.registries.sent))

        first = await world.approvals.list_publication_approvals()
        second = await world.approvals.list_publication_approvals()
        status = await world.admin.get_system_status()

        assert first == second
        (waiting,) = first.sites[0].awaiting
        (reported,) = status.publication_derivation[SITE]["awaiting_approval"]
        assert reported["derivation_key"] == waiting["derivation_key"]
        assert reported["terms_digest"] == waiting["terms_digest"]
        assert world.recorded() == recorded
        assert (
            len(world.registries.publisher_reads), len(world.registries.sent)
        ) == reads


# -- the wake ---------------------------------------------------------------


def _observed_loops(observed: _ObservedCycles) -> dict[str, Any]:
    """Loops that run on their timers, at a publication interval no test waits
    out, so a publish after the first cycle is the wake's."""
    return {
        "publication_cycle_factory": observed,
        "registry_configuration": observed.registry_configuration,
        "publication_interval_seconds": 3600,
    }


async def test_an_approval_while_the_loops_run_publishes_without_the_interval(
    tmp_path, monkeypatch
):
    observed = _ObservedCycles()
    async with _storefront(
        tmp_path, monkeypatch, _one_site(),
        loop_controller_factory=bare_metal_loop_controller, **_observed_loops(observed),
    ) as world:
        await observed.next_cycle()
        (entry,) = (await world.approvals.list_publication_approvals()).sites[0].awaiting

        await world.approvals.approve_publication(entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"])

        # A cycle already woken may run first; none publishes but on the wake.
        while not _of(await observed.next_cycle(), "publish"):
            pass


@pytest.mark.parametrize("control", ["step", "resume"])
async def test_an_approval_while_the_loops_are_held_waits_for_a_step_or_a_resume(
    tmp_path, monkeypatch, control
):
    observed = _ObservedCycles()
    async with _storefront(
        tmp_path, monkeypatch, _one_site(), **_observed_loops(observed)
    ) as world:
        entry = await world.awaiting()

        await world.approve(entry)

        held = await world.admin.admin_pause_lifecycle_loops()
        assert held["loops"]["publication"] == "paused"
        assert observed.completed.empty()
        assert await world.open_listings() == set()
        if control == "step":
            assert (await world.cycle())["counts"] == {"publish": 1}
        else:
            await world.admin.admin_resume_lifecycle_loops()
            while not _of(await observed.next_cycle(), "publish"):
                pass


# -- the epoch an approval names, and keys with no candidate ----------------


@pytest.mark.parametrize("gone", ["source withdrawn", "capacity taken"])
async def test_a_listing_with_no_candidate_is_refused_and_records_nothing(
    tmp_path, monkeypatch, gone
):
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        published = await world.publish_approved()
        recorded = world.recorded()
        sites[SITE].serve(
            pool("pool-1")
            if gone == "source withdrawn"
            else pool("pool-1", member("r1", "pool-1", available=False))
        )
        await world.admin.admin_run_lifecycle_cycle("site-projections")

        status, detail = await _refused(world.approve(published))

        assert (status, detail["code"], detail["reason"], detail["retryable"]) == (
            503, "candidate_unavailable", "no_candidate_derived", True
        )
        assert world.recorded() == recorded


async def test_a_listing_with_no_option_to_derive_is_refused_naming_that(tmp_path, monkeypatch):
    """No hold of the gate's applies, so the reason is why no payload was built:
    the pool's clause names a mechanism this storefront does not configure."""
    sites = _one_site()
    async with _storefront(tmp_path, monkeypatch, sites) as world:
        published = await world.publish_approved()
        recorded = world.recorded()
        sites[SITE].serve(pool("pool-1", member("r1", "pool-1"), policy_tags={
            "pricing": {"settlements": [CONTACT_CLAUSE]}
        }))
        await world.admin.admin_run_lifecycle_cycle("site-projections")

        status, detail = await _refused(world.approve(published))
        listed = await world.approvals.list_publication_approvals()

        assert (status, detail["code"], detail["reason"]) == (
            503, "candidate_unavailable", "no_settlement_option"
        )
        assert [held["reason"] for held in listed.sites[0].held] == ["no_settlement_option"]
        assert world.recorded() == recorded

