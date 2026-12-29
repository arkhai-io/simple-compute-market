"""The publication approval routes of the VM storefront, through the kit's
typed client against ``tests.publication_app``.

The storefront runs with ``[capacity].publication_approval`` set to
``operator``. A candidate's key and digest are read from a previewed
publication cycle, as an operator reads them. Settlement mechanisms are the
harness's doubles, whose readiness a test sets.

Every principal and seller contact here is a development value that must never
be used on a public network.
"""

from __future__ import annotations

import asyncio
import sqlite3
from typing import Any

import httpx
import pytest
from market_capacity_publication import (
    SiteDerivationLog,
    SQLitePublicationApprovalStore,
    terms_digest,
)
from market_capacity_publication.approval_client import PublicationApprovalClient
from market_core.schemas import derive_settlement_option_id
from market_deal_lifecycle.configuration import DisputeConfig
from market_identity import TrustedIdentitySet
from market_settlement_runtime import ReadinessBlocker
from market_storefront_kit.dispute_configuration import RegistryDisputePolicy
from storefront_client import StorefrontClient, StorefrontClientError

import market_storefront.container as container
from market_storefront import lifecycle
from market_storefront.startup import _start_lifecycle_loops

from tests._settings_overrides import replaced_setting
from tests.publication_app import (
    ADMIN_SIGNER,
    SITE,
    SITE_B,
    TEST_MARKETPLACE_SIGNER,
    SettlementCompositionDouble,
    pool,
    publication_app,
    settlement_clause,
)

pytestmark = pytest.mark.asyncio

_UNBACKED_PUBLISHABLE = {"alkahest.v1": False, "arkhai.payments.v1": True}
_UNREACHED = ReadinessBlocker(
    code="alkahest.chain_unreachable",
    message="chain anvil has not been probed",
    kind="reachability",
)
_RULED_OUT = ReadinessBlocker(
    code="alkahest.no_chains",
    message="no chain is configured",
    kind="configuration",
)
_DIGEST = "sha256:" + "0" * 64
_KEY_NOBODY_DERIVES = "sha256:" + "f" * 64


@pytest.fixture
def operator_mode():
    with replaced_setting("capacity.publication_approval", "operator"):
        yield


@pytest.fixture
async def world(tmp_path, operator_mode):
    async with publication_app(tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE) as app:
        yield app


@pytest.fixture
async def lifecycle_registry():
    """A clean loop registry and pause flag, as a fresh process has; any timer
    a test started is cancelled and awaited before its event loop closes."""
    await lifecycle.reset_for_tests()
    yield
    await lifecycle.reset_for_tests()


def _approvals(world) -> PublicationApprovalClient:
    return PublicationApprovalClient(world.client)


async def _cycle(world, *, dry_run: bool = False) -> dict:
    await world.client.admin_run_lifecycle_cycle("site-projections")
    if dry_run:
        return await world.client.admin_dry_run_lifecycle_cycle("publication")
    return await world.client.admin_run_lifecycle_cycle("publication")


def _of(report: dict, action: str) -> list[dict]:
    return [item for item in report["actions"] if item["action"] == action]


async def _awaiting(world, pool_id: str = "broker-a") -> dict[str, Any]:
    """The previewed entry of one pool's candidate or pending change."""
    (entry,) = [
        item for item in _of(await _cycle(world, dry_run=True), "awaiting_approval")
        if item["pool_id"] == pool_id
    ]
    return entry


async def _listing_ids(world) -> set[str]:
    page = await world.client.list_listings(status="open", limit=200)
    return {listing.listing_id for listing in page.listings}


async def _published(world, pool_id: str = "broker-a") -> dict[str, Any]:
    """Publish one pool's candidate through the approve route."""
    world.pools.append(pool(pool_id, backing="unbacked"))
    entry = await _awaiting(world, pool_id)
    await _approvals(world).approve_publication(entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"])
    assert (await _cycle(world))["counts"]["publish"] == 1
    return entry


async def _refused(call) -> tuple[int, dict[str, Any]]:
    with pytest.raises(StorefrontClientError) as refused:
        await call
    return refused.value.status_code, refused.value.body["detail"]


def _recorded(world) -> list[tuple]:
    with sqlite3.connect(world.db.db_path) as conn:
        return conn.execute(
            "SELECT derivation_key, terms_digest, approved_by FROM publication_approvals"
        ).fetchall()


# -- the approve route's outcomes -------------------------------------------


async def test_the_current_digest_is_recorded_once_and_a_repeat_succeeds(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)

    first = await _approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    )
    second = await _approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    )

    assert (first.recorded, second.recorded) == (True, False)
    assert (first.site_id, first.epoch) == (SITE, 0)
    assert second.approved_at == first.approved_at
    ((key, digest, approved_by),) = _recorded(world)
    assert (key, digest) == (entry["derivation_key"], entry["terms_digest"])
    assert approved_by == first.approved_by == "operator"
    # Approving publishes nothing by itself: the next cycle does.
    assert await _listing_ids(world) == set() and world.registries.sent == []
    assert (await _cycle(world))["counts"] == {"publish": 1}


async def test_a_key_nothing_derives_and_a_malformed_digest_are_refused(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)

    status, detail = await _refused(
        _approvals(world).approve_publication(_KEY_NOBODY_DERIVES, _DIGEST, epoch=0)
    )
    assert (status, detail["code"], detail["retryable"]) == (404, "candidate_unknown", False)

    for digest in ("sha256:abc", _DIGEST.upper(), entry["terms_digest"].removeprefix("sha256:")):
        status, detail = await _refused(
            _approvals(world).approve_publication(entry["derivation_key"], digest, epoch=entry["epoch"])
        )
        assert (status, detail["code"]) == (422, "terms_digest_malformed")
    assert _recorded(world) == []


async def test_a_stale_digest_is_refused_naming_the_current_one(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    previewed = await _awaiting(world)
    world.set_settlement_clauses([settlement_clause(rate="250")])

    status, detail = await _refused(_approvals(world).approve_publication(
        previewed["derivation_key"], previewed["terms_digest"], epoch=previewed["epoch"]
    ))

    current = (await _awaiting(world))["terms_digest"]
    assert (status, detail["code"]) == (409, "terms_digest_stale")
    assert detail["current_digest"] == current != previewed["terms_digest"]
    assert _recorded(world) == []


async def test_a_digest_of_an_earlier_document_version_is_stale(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)
    earlier = terms_digest({**entry["terms"], "terms_document": 0})

    status, detail = await _refused(
        _approvals(world).approve_publication(entry["derivation_key"], earlier, epoch=entry["epoch"])
    )

    assert (status, detail["code"], detail["current_digest"]) == (
        409, "terms_digest_stale", entry["terms_digest"]
    )
    assert _recorded(world) == []


async def test_a_seller_closed_listings_candidate_can_be_approved(world):
    published = await _published(world)
    (listing_id,) = await _listing_ids(world)
    await world.seller.close_listing(listing_id)
    world.set_settlement_clauses([settlement_clause(rate="250")])
    assert _of(await _cycle(world, dry_run=True), "awaiting_approval") == []
    status, detail = await _refused(_approvals(world).approve_publication(
        published["derivation_key"], published["terms_digest"], epoch=published["epoch"]
    ))
    assert (status, detail["code"]) == (409, "terms_digest_stale")

    approved = await _approvals(world).approve_publication(
        published["derivation_key"], detail["current_digest"], epoch=published["epoch"]
    )

    assert approved.recorded is True
    assert await _listing_ids(world) == set()


async def test_terms_that_cannot_be_read_leave_the_key_unavailable(world, monkeypatch):
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)

    async def unreadable() -> None:
        raise ConnectionError("readiness could not be read")

    monkeypatch.setattr(world.composition, "readiness", unreadable)
    status, detail = await _refused(_approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    ))

    assert (status, detail["code"], detail["reason"]) == (
        503, "candidate_unavailable", "publication_approval_unreadable"
    )
    assert _recorded(world) == []


async def test_a_listing_whose_member_cannot_be_read_is_refused_and_listed_held(world):
    """A held member yields no candidate, so its listing's key is judged by the
    member's hold."""
    tags = {"listing_cardinality_mode": "specific_resource"}
    world.pools.append(pool("broker-a", backing="unbacked", **tags))
    entry = await _awaiting(world)
    await _approvals(world).approve_publication(entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"])
    assert (await _cycle(world))["counts"]["publish"] == 1
    recorded = _recorded(world)
    world.pools[:] = [pool(
        "broker-a", backing="unbacked", capacity={"gpu_count": "unreadable"}, **tags
    )]
    await world.client.admin_run_lifecycle_cycle("site-projections")

    status, detail = await _refused(_approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    ))
    listed = await _approvals(world).list_publication_approvals()

    assert (status, detail["code"], detail["reason"]) == (
        503, "candidate_unavailable", "member_gpu_count_unreadable"
    )
    (held,) = listed.sites[0].held
    assert held["derivation_key"] == entry["derivation_key"]
    assert held["physical_resource_id"]
    assert _recorded(world) == recorded


async def test_a_published_listings_pending_change_is_approved_at_its_pending_digest(world):
    published = await _published(world)
    unchanged = await _approvals(world).approve_publication(
        published["derivation_key"], published["terms_digest"], epoch=published["epoch"]
    )
    assert unchanged.recorded is False

    world.set_settlement_clauses([settlement_clause(rate="250")])
    pending = await _awaiting(world)
    assert pending["listing_id"] and pending["approved_digest"] == published["terms_digest"]
    listed = await _approvals(world).list_publication_approvals()
    (waiting,) = listed.sites[0].awaiting
    assert waiting["listing_id"] == pending["listing_id"]
    assert waiting["terms_digest"] == pending["pending_digest"]
    assert waiting["fields"] == pending["fields"]

    status, detail = await _refused(_approvals(world).approve_publication(
        pending["derivation_key"], pending["approved_digest"], epoch=pending["epoch"]
    ))
    assert (status, detail["current_digest"]) == (409, pending["pending_digest"])
    await _approvals(world).approve_publication(
        pending["derivation_key"], pending["pending_digest"], epoch=pending["epoch"]
    )
    assert (await _cycle(world))["counts"] == {"refresh": 1}


async def test_an_unbuildable_candidate_is_refused_as_unavailable(world):
    """A candidate whose payload cannot be built, here for a clause in its
    pool's hint that cannot be read, has no terms to approve."""
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)
    world.pools[:] = [pool(
        "broker-a",
        backing="unbacked",
        pricing={"gpu": {"H100": {"settlements": [
            {**settlement_clause(), "unknown_field": True}
        ]}}},
    )]
    await world.client.admin_run_lifecycle_cycle("site-projections")

    status, detail = await _refused(_approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    ))
    listed = await _approvals(world).list_publication_approvals()

    assert (status, detail["code"], detail["retryable"]) == (503, "candidate_unavailable", True)
    assert detail["reason"] == "payload_unbuildable"
    assert [held["reason"] for held in listed.sites[0].held] == ["payload_unbuildable"]
    assert _recorded(world) == []


async def test_a_candidate_with_no_settlement_option_is_refused_as_unavailable(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)

    with replaced_setting("pricing.settlements", []):
        status, detail = await _refused(_approvals(world).approve_publication(
            entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
        ))

    assert (status, detail["code"], detail["reason"]) == (
        503, "candidate_unavailable", "no_settlement_option"
    )
    assert _recorded(world) == []


async def test_a_listing_whose_pools_shapes_cannot_be_read_is_refused_and_listed_held(world):
    """A held pool yields no candidate, so the listing's own key is judged by
    its pool's hold."""
    entry = await _published(world)
    recorded = _recorded(world)
    world.pools[:] = [pool("broker-a", backing="unbacked", listing_shapes="unreadable")]
    await world.client.admin_run_lifecycle_cycle("site-projections")

    status, detail = await _refused(_approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    ))
    listed = await _approvals(world).list_publication_approvals()

    assert (status, detail["code"], detail["reason"]) == (
        503, "candidate_unavailable", "listing_shapes_unreadable"
    )
    (held,) = listed.sites[0].held
    assert (held["derivation_key"], held["pool_id"]) == (entry["derivation_key"], "broker-a")
    assert _recorded(world) == recorded


@pytest.mark.parametrize("bound", [False, True], ids=["new candidate", "published listing"])
async def test_a_pool_whose_declaration_cannot_be_read_refuses_its_key(world, bound):
    if bound:
        entry = await _published(world)
    else:
        world.pools.append(pool("broker-a", backing="unbacked"))
        entry = await _awaiting(world)
    recorded = _recorded(world)
    world.pools[:] = [pool("broker-a", backing="unbacked", region=None)]
    await world.client.admin_run_lifecycle_cycle("site-projections")

    status, detail = await _refused(_approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    ))

    assert (status, detail["code"], detail["reason"]) == (
        503, "candidate_unavailable", "pool_region_missing"
    )
    assert _recorded(world) == recorded


@pytest.mark.parametrize("bound", [False, True], ids=["new candidate", "published listing"])
async def test_a_held_candidate_is_refused_at_any_digest_and_listed_as_held(world, bound):
    if bound:
        entry = await _published(world)
    else:
        world.pools.append(pool("broker-a", backing="unbacked"))
        entry = await _awaiting(world)
    recorded = _recorded(world)
    world.composition.alkahest_blocker = _UNREACHED

    for digest in (entry["terms_digest"], _DIGEST):
        status, detail = await _refused(
            _approvals(world).approve_publication(entry["derivation_key"], digest, epoch=entry["epoch"])
        )
        assert (status, detail["code"], detail["retryable"]) == (
            503, "candidate_unavailable", True
        )
        assert detail["reason"] == "settlement_mechanism_unknown"
        assert "current_digest" not in detail
    listed = await _approvals(world).list_publication_approvals()

    (site,) = listed.sites
    (held,) = site.held
    assert (held["derivation_key"], held["reason"]) == (
        entry["derivation_key"], "settlement_mechanism_unknown"
    )
    assert site.awaiting == [] and _recorded(world) == recorded


class _UnreadableRegistry:
    """A registry client whose descriptor read fails, so the registry is unread."""

    urls = ["http://registry-a.test"]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def get_descriptors(self, registries=None):
        return {url: None for url in self.urls}


class _DisputedComposition(SettlementCompositionDouble):
    """The harness's composition with every option naming a dispute authority,
    as a mechanism's lifecycle terms do, and registry recommendations on."""

    def __init__(self, mechanism_fulfillment):
        super().__init__(mechanism_fulfillment)
        self.disputes = RegistryDisputePolicy(
            DisputeConfig(use_registry_dispute_authorities=True)
        )

    async def publication_artifacts(self, resources, clauses=None):
        accepted, options, readiness = await super().publication_artifacts(
            resources, clauses
        )
        for option in options:
            option["lifecycle"] = {"adjudication": {"dispute": {"origin": "x"}}}
            option["option_id"] = derive_settlement_option_id(
                settlement=option["settlement"],
                price=option.get("price"),
                lifecycle=option["lifecycle"],
            )
        return accepted, options, readiness


async def test_an_unread_registry_holds_a_candidate_carrying_a_dispute_authority(
    tmp_path, operator_mode
):
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=_UNBACKED_PUBLISHABLE,
        settlement_composition_factory=_DisputedComposition,
    ) as world:
        await world.composition.disputes.refresh(_UnreadableRegistry)
        world.pools.append(pool("broker-a", backing="unbacked"))
        report = await _cycle(world, dry_run=True)
        listed = await _approvals(world).list_publication_approvals()
        (held,) = listed.sites[0].held

        status, detail = await _refused(
            _approvals(world).approve_publication(held["derivation_key"], _DIGEST, epoch=0)
        )

        assert _of(report, "awaiting_approval") == []
        assert (held["pool_id"], held["reason"]) == ("broker-a", "dispute_authorities_unread")
        assert (status, detail["code"], detail["reason"]) == (
            503, "candidate_unavailable", "dispute_authorities_unread"
        )
        assert detail.get("current_digest") is None
        assert _recorded(world) == []


# -- sites ------------------------------------------------------------------


async def test_a_failed_site_is_listed_as_failed_and_leaves_unmatched_keys_retryable(
    tmp_path, operator_mode
):
    async with publication_app(
        tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE,
        second_site=True, unreachable_sites=(SITE_B,),
    ) as world:
        published = await _published(world)
        world.pools.append(pool("broker-b", backing="unbacked"))
        entry = await _awaiting(world, "broker-b")

        status, detail = await _refused(
            _approvals(world).approve_publication(_KEY_NOBODY_DERIVES, _DIGEST, epoch=0)
        )
        assert (status, detail["code"], detail["retryable"]) == (
            503, "candidate_unavailable", True
        )
        assert detail["failed_sites"] == [
            {"site_id": SITE_B, "reason": "site_projection_unknown"}
        ]

        # A key the answering site derives, and one its listing holds, are
        # judged against that site alone.
        approved = await _approvals(world).approve_publication(
            entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
        )
        repeated = await _approvals(world).approve_publication(
            published["derivation_key"], published["terms_digest"], epoch=published["epoch"]
        )
        assert (approved.site_id, repeated.site_id) == (SITE, SITE)

        listed = await _approvals(world).list_publication_approvals()

    home, other = listed.sites
    assert (home.site_id, home.status, home.reason) == (SITE, "derived", None)
    assert [item["pool_id"] for item in home.awaiting] == []
    assert {record.derivation_key for record in home.approvals} == {
        published["derivation_key"], entry["derivation_key"]
    }
    assert (other.site_id, other.status, other.reason) == (
        SITE_B, "failed", "site_projection_unknown"
    )
    assert listed.mode == "operator" and listed.unmatched_approvals == []


async def test_a_listing_whose_sites_projection_is_not_held_is_refused_naming_the_site(
    tmp_path, operator_mode
):
    async with publication_app(tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE) as first:
        published = await _published(first)
    async with publication_app(
        tmp_path, mechanism_fulfillment=_UNBACKED_PUBLISHABLE, unreachable_sites=(SITE,)
    ) as restarted:
        status, detail = await _refused(_approvals(restarted).approve_publication(
            published["derivation_key"], published["terms_digest"], epoch=published["epoch"]
        ))
        listed = await _approvals(restarted).list_publication_approvals()

        assert (status, detail["code"], detail["retryable"]) == (
            503, "candidate_unavailable", True
        )
        assert (detail["site_id"], detail["reason"]) == (SITE, "site_projection_unknown")
        (site,) = listed.sites
        assert (site.status, site.reason) == ("failed", "site_projection_unknown")
        assert len(_recorded(restarted)) == 1


async def test_listing_approvals_records_nothing_and_reaches_no_registry(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    await _cycle(world)

    first = await _approvals(world).list_publication_approvals()
    second = await _approvals(world).list_publication_approvals()
    status = await world.client.get_system_status()

    assert first == second
    (waiting,) = first.sites[0].awaiting
    (reported,) = status.publication_derivation[SITE]["awaiting_approval"]
    assert reported["derivation_key"] == waiting["derivation_key"]
    assert reported["terms_digest"] == waiting["terms_digest"]
    assert _recorded(world) == [] and world.registries.sent == []


# -- the wake ---------------------------------------------------------------


class _RecordingDerivationLog(SiteDerivationLog):
    """Signals each publication cycle that derived, so a test knows the loop's
    first cycle ran before it approves."""

    def __init__(self) -> None:
        super().__init__()
        self.recorded = asyncio.Event()

    def record(self, source, report, site_ids) -> None:
        super().record(source, report, site_ids)
        if not report.dry_run:
            self.recorded.set()


@pytest.fixture
def long_interval():
    """A publication interval no test waits out, so a publish after the first
    cycle is the wake's."""
    with replaced_setting("capacity.publication_interval_seconds", 3600):
        yield


async def test_an_approval_while_the_loops_run_publishes_without_the_interval(
    world, lifecycle_registry, long_interval
):
    log = _RecordingDerivationLog()
    container.resolved_site_derivation_log = log
    world.pools.append(pool("broker-a", backing="unbacked"))
    await world.client.admin_run_lifecycle_cycle("site-projections")
    _start_lifecycle_loops()
    await asyncio.wait_for(log.recorded.wait(), timeout=5)
    (entry,) = (await _approvals(world).list_publication_approvals()).sites[0].awaiting
    assert world.registries.sent == []

    await _approvals(world).approve_publication(entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"])

    await asyncio.wait_for(world.registries.published.wait(), timeout=5)


@pytest.mark.parametrize("control", ["step", "resume"])
async def test_an_approval_while_the_loops_are_held_waits_for_a_step_or_a_resume(
    world, lifecycle_registry, long_interval, control
):
    await world.client.admin_pause_lifecycle_loops()
    _start_lifecycle_loops()
    held = await world.client.admin_pause_lifecycle_loops()
    assert held["loops"]["publication"] == "paused"
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)

    await _approvals(world).approve_publication(entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"])

    still = await world.client.admin_pause_lifecycle_loops()
    assert still["loops"]["publication"] == "paused"
    assert await _listing_ids(world) == set() and world.registries.sent == []
    if control == "step":
        assert (await _cycle(world))["counts"] == {"publish": 1}
    else:
        await world.client.admin_resume_lifecycle_loops()
        await asyncio.wait_for(world.registries.published.wait(), timeout=5)


# -- the epoch an approval names, and keys with no candidate ----------------


async def test_an_approval_of_an_epoch_before_a_withdrawal_records_nothing(world):
    """The option is withdrawn and returns, so the digest is current again; an
    approval naming the epoch previewed before it first runs after it."""
    published = await _published(world)
    key, digest = published["derivation_key"], published["terms_digest"]
    recorded = _recorded(world)
    world.composition.alkahest_blocker = _RULED_OUT
    await _cycle(world)
    world.composition.alkahest_blocker = None

    status, detail = await _refused(_approvals(world).approve_publication(
        key, digest, epoch=published["epoch"]
    ))
    assert (status, detail["code"], detail["reason"], detail["retryable"]) == (
        503, "candidate_unavailable", "withdrawn_during_approval", True
    )
    assert _recorded(world) == recorded
    assert "reopen" not in (await _cycle(world))["counts"]

    again = await _awaiting(world)
    assert (again["pending_digest"], again["epoch"]) == (digest, published["epoch"] + 1)
    approved = await _approvals(world).approve_publication(
        key, digest, epoch=again["epoch"]
    )
    assert approved.recorded is True
    assert (await _cycle(world))["counts"] == {"reopen": 1}


class _HeldTransport(httpx.AsyncBaseTransport):
    """Holds a signed request, built and not yet run, until released."""

    def __init__(self, app) -> None:
        self._app = httpx.ASGITransport(app=app)
        self.signed = asyncio.Event()
        self.release = asyncio.Event()

    async def handle_async_request(self, request):
        self.signed.set()
        await self.release.wait()
        return await self._app.handle_async_request(request)


async def test_a_request_signed_before_a_withdrawal_and_run_after_it_records_nothing(world):
    published = await _published(world)
    recorded = _recorded(world)
    held = _HeldTransport(world.app)
    async with StorefrontClient(
        "http://test", signer=ADMIN_SIGNER, caller_role="admin",
        expected_publishers=TrustedIdentitySet(
            identities=(TEST_MARKETPLACE_SIGNER.identity,)
        ),
        transport=held,
    ) as admin:
        approving = asyncio.create_task(
            PublicationApprovalClient(admin).approve_publication(
                published["derivation_key"], published["terms_digest"],
                epoch=published["epoch"],
            )
        )
        await asyncio.wait_for(held.signed.wait(), 5)
        world.composition.alkahest_blocker = _RULED_OUT
        await _cycle(world)
        world.composition.alkahest_blocker = None
        held.release.set()

        status, detail = await _refused(approving)

    assert (status, detail["reason"]) == (503, "withdrawn_during_approval")
    assert _recorded(world) == recorded


async def test_an_exact_retry_is_answered_its_recorded_outcome_in_a_later_epoch(world):
    world.pools.append(pool("broker-a", backing="unbacked"))
    entry = await _awaiting(world)
    arguments = (entry["derivation_key"], entry["terms_digest"])
    named = {"epoch": entry["epoch"], "request_id": "approval-retried"}
    first = await _approvals(world).approve_publication(*arguments, **named)
    await SQLitePublicationApprovalStore(world.db.db_path).raise_epoch(
        entry["derivation_key"]
    )

    retried = await _approvals(world).approve_publication(*arguments, **named)

    assert retried == first
    assert len(_recorded(world)) == 1


async def test_a_listing_with_no_option_left_is_refused_naming_that(world):
    """No hold of the gate's applies, so the reason is why no payload was built."""
    published = await _published(world)
    recorded = _recorded(world)
    world.composition.alkahest_blocker = _RULED_OUT

    status, detail = await _refused(_approvals(world).approve_publication(
        published["derivation_key"], published["terms_digest"], epoch=published["epoch"]
    ))
    listed = await _approvals(world).list_publication_approvals()

    assert (status, detail["code"], detail["reason"]) == (
        503, "candidate_unavailable", "no_settlement_option"
    )
    assert [held["reason"] for held in listed.sites[0].held] == ["no_settlement_option"]
    assert _recorded(world) == recorded


@pytest.mark.parametrize("gone", ["source withdrawn", "capacity taken"])
async def test_a_listing_with_no_candidate_is_refused_and_records_nothing(world, gone):
    world.pools.append(pool("broker-a", backing="backed"))
    entry = await _awaiting(world)
    await _approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    )
    assert (await _cycle(world))["counts"]["publish"] == 1
    recorded = _recorded(world)
    world.pools[:] = (
        [] if gone == "source withdrawn"
        else [pool("broker-a", backing="backed", available={"gpu_count": 0})]
    )
    await world.client.admin_run_lifecycle_cycle("site-projections")

    status, detail = await _refused(_approvals(world).approve_publication(
        entry["derivation_key"], entry["terms_digest"], epoch=entry["epoch"]
    ))

    assert (status, detail["code"], detail["reason"], detail["retryable"]) == (
        503, "candidate_unavailable", "no_candidate_derived", True
    )
    assert _recorded(world) == recorded
