"""An inference listing is rechecked against the route it was derived from.

External boundary: the storefront's own SQLite repository, holding a listing
and the binding a derivation pass gave it from the route ``svc-quota``; the
check is the selling library's, over the storefront's contributions, and the
inference authority is the site double answering its pool projection and its
availability. The storefront is started only to derive that listing.
"""

from __future__ import annotations

from arkhai_api_selling.quota_listing import build_listing_source_check

from inference_storefront import container
from tests.cards import route_view
from tests.integration.conftest import derive, open_listing, running


async def _verdicts(monkeypatch, quota_site, change):
    """The check's verdict on a derived listing before and after ``change`` to its site."""
    check = build_listing_source_check(container.SELLING_CONTRIBUTIONS, lambda _repository: quota_site)
    async with running(monkeypatch) as clients:
        await derive(clients.admin)
        listing = await open_listing(clients.public)
        db = container.resolved_sqlite_client
        before = await check(db, listing.listing_id)
        change(quota_site)
        after = await check(db, listing.listing_id)
    return before, after


async def test_a_route_registered_as_not_enabled_is_a_declared_mismatch(
    storefront, quota_site, registries, monkeypatch
):
    """The route is withdrawn: its listing is refused whatever quota remains."""
    before, after = await _verdicts(
        monkeypatch, quota_site, lambda site: site.route("svc-quota", route_view(), enabled=False)
    )

    assert before.outcome == "matches"
    assert after.outcome == "declared_mismatch"
    assert "is not enabled" in after.reason


async def test_a_route_serving_another_model_is_a_declared_mismatch(
    storefront, quota_site, registries, monkeypatch
):
    before, after = await _verdicts(
        monkeypatch, quota_site, lambda site: site.route("svc-quota", route_view("stub-coder"))
    )

    assert before.outcome == "matches"
    assert after.outcome == "declared_mismatch"
    assert "serves another service" in after.reason


async def test_an_unreadable_site_leaves_the_source_unverifiable(
    storefront, quota_site, registries, monkeypatch
):
    before, after = await _verdicts(
        monkeypatch, quota_site, lambda site: setattr(site, "error", ConnectionError("site down"))
    )

    assert before.outcome == "matches"
    assert after.outcome == "unverifiable"
