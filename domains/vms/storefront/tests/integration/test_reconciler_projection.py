"""Which source derivation reads, what it holds, and what it prices.

These cases call production derivation directly against a real SQLite
database: an empty projection derives nothing, an unknown configured site is
held rather than read as empty, another market's stored overrides do not
reach VM derivation, and asking rates resolve, hold, and refresh as the
precedence rules say. No application runs, so under
docs/guidance/engineering/test-levels.md they are focused evidence for
derivation's own rules rather than integration evidence. The storefront's
integration evidence for the same paths drives the real app through its typed
clients, in test_pool_overrides_api.py. The migrated database fixture and
seeding helpers are tests/_reconciler_cases.py's.
"""

from __future__ import annotations

from arkhai_vms_listings.reconciler import ReconciliationScope

from market_resource_pools_contracts.backing import BACKED
import asyncio
import sqlite3

from arkhai_vms.storefront_adapter import vm_listing_resource_for_listing
from arkhai_vms_listings.listing_comparison import (
    TERMS_DIFFER,
    compare_listing,
    refreshed_listing_resource,
)
from arkhai_vms_listings.pricing_resolution import GpuPricingFields
from arkhai_vms_listings.reconciler import (
    PoolHintResolutionSettings,
    stored_listing_key,
)
from market_storefront.publication_binding import prepare_vm_listing_binding
from market_pool_overrides import PoolOverrideRecord, SQLitePoolOverrideStore

from tests._reconciler_cases import (  # noqa: F401  (db_path is a fixture)
    _BIG,
    available_compute_slices,
    _SMALL_SHAPE,
    _available_vm_slices,
    _member,
    _seed_listing,
    _shape_slices,
    _shaped_pool,
    _site_report,
    db_path,
    stale_open_listing_ids,
)


def test_an_empty_projection_derives_nothing_and_holds_every_configured_site(db_path):
    """No site's projection is known: nothing derives, and every configured
    site is held."""
    holds: set = set()
    slices = _available_vm_slices(
        db_path, site_pool_projection={},
        configured_sites=("site-a", "site-b"), holds=holds,
    )
    assert slices == []
    assert holds == {("site", "site-a", ""), ("site", "site-b", "")}


def test_an_unknown_sites_listing_is_held_while_an_empty_known_sites_is_stale(db_path):
    _seed_listing(db_path, listing_id="at-b", pool_id="gpu-pool", site_id="site-b")

    unknown = stale_open_listing_ids(
        db_path, configured_sites=("site-a", "site-b"),
        site_pool_projection={"site-a": []}, scope=ReconciliationScope.SOURCE,
    )
    known_empty = stale_open_listing_ids(
        db_path, configured_sites=("site-a", "site-b"),
        site_pool_projection={"site-a": [], "site-b": []}, scope=ReconciliationScope.SOURCE,
    )

    assert unknown == []
    assert known_empty == ["at-b"]


def test_another_modes_stored_override_does_not_reach_vm_derivation(db_path):
    asyncio.run(
        SQLitePoolOverrideStore(db_path).replace(
            PoolOverrideRecord(
                site_id="site-a", pool_id="gpu", offering_mode="kube_pod",
                listing_shapes=[{"gpu": {"count": 8, "model": "H100"}}],
            )
        )
    )

    slices = _shape_slices(
        db_path, [_shaped_pool("gpu", [_member("m1", capacity=_BIG)], shapes=[_SMALL_SHAPE])]
    )

    assert {row["shape_source"] for row in slices} == {"pool_hint"}


def test_an_undecodable_stored_override_holds_its_pool(db_path):
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO pool_overrides (site_id, pool_id, offering_mode, terms) "
                "VALUES ('site-a', 'gpu', 'vm', '{not json')"
            )
    finally:
        conn.close()
    holds: set = set()

    slices = _shape_slices(
        db_path,
        [_shaped_pool("gpu", [_member("m1", capacity=_BIG)], shapes=[_SMALL_SHAPE])],
        holds=holds,
    )

    # Unreadable is not absent: the pool is held, not published from its hint.
    assert slices == []
    assert ("pool", "site-a", "gpu") in holds
    assert _site_report()["unreadable_shapes"]["gpu"] == [
        "storefront_override: terms: the stored value is not JSON"
    ]


# ---------------------------------------------------------------------------
# Asking rates
# ---------------------------------------------------------------------------

_LARGE_SHAPE = {"gpu": {"count": 2, "model": "H100"}, "memory": {"gib": 128}}


def _rate(shape, amount, *, asset="usd", period="hour"):
    return {"shape": shape, "amount": amount, "asset": asset, "period": period}


def _priced_pool(rates, *, shapes=(_SMALL_SHAPE, _LARGE_SHAPE)):
    pool = _shaped_pool("gpu", [_member("m1", capacity=_BIG)], shapes=list(shapes))
    pool["pool_metadata"]["policy_tags"]["asking_rates"] = {"vm": rates}
    return pool


def _store_override(db_path, **stated):
    asyncio.run(
        SQLitePoolOverrideStore(db_path).replace(
            PoolOverrideRecord(offering_mode="vm", **stated)
        )
    )


def _rates_by_gpu_count(slices):
    return {row["gpu_count"]: row.get("asking_rate") for row in slices}


def test_a_pool_declaration_prices_each_shape_it_names(db_path):
    slices = _shape_slices(
        db_path,
        [_priced_pool([_rate(_SMALL_SHAPE, "2.10"), _rate(_LARGE_SHAPE, "16.00")])],
    )

    assert _rates_by_gpu_count(slices) == {
        1: {"amount": "2.10", "asset": "usd", "period": "hour"},
        2: {"amount": "16.00", "asset": "usd", "period": "hour"},
    }


def test_a_shape_nothing_prices_publishes_no_rate_field(db_path):
    slices = _shape_slices(db_path, [_priced_pool([_rate(_SMALL_SHAPE, "2.10")])])

    large = next(row for row in slices if row["gpu_count"] == 2)
    assert "asking_rate" not in large


def test_a_storefront_with_pricing_defaults_and_no_declaration_publishes_no_rate(db_path):
    """No configuration default supplies a rate, whatever pricing is configured."""
    slices = available_compute_slices(
        db_path,
        site_pool_projection={
            "site-a": [_shaped_pool("gpu", [_member("m1", capacity=_BIG)], shapes=[_SMALL_SHAPE])]
        },
        hint_resolution=PoolHintResolutionSettings(
            # Development fixture address; never used on a public network.
            gpu_pricing_flat_default=GpuPricingFields(
                settlements=[
                    {"mechanism": "alkahest.v1", "asset": "0x" + "22" * 20,
                     "rate": "2", "per": "hour"},
                ],
            ),
            # Family rates price a shape for negotiation; they never become an
            # asking rate.
            family_rate_defaults={
                "gpu": {"H100": {"rates": [
                    {"asset": "0x" + "22" * 20, "rate": "2", "per": "hour"},
                ]}},
            },
        ),
    )

    assert slices and all("asking_rate" not in row for row in slices)
    assert all(row["family_rates"] for row in slices)


def test_an_override_at_a_non_first_site_replaces_that_sites_declared_rates(db_path):
    _store_override(
        db_path, site_id="site-b", pool_id="gpu", asking_rates=[_rate(_SMALL_SHAPE, "1.90")]
    )
    pool = _priced_pool([_rate(_SMALL_SHAPE, "2.10"), _rate(_LARGE_SHAPE, "16.00")])

    slices = available_compute_slices(
        db_path,
        site_pool_projection={"site-a": [pool], "site-b": [pool]},
        configured_sites=("site-a", "site-b"),
    )
    by_site = {
        site: _rates_by_gpu_count([r for r in slices if r["site_id"] == site])
        for site in ("site-a", "site-b")
    }

    assert by_site["site-a"][1]["amount"] == "2.10"
    assert by_site["site-a"][2]["amount"] == "16.00"
    # The override replaces the list as a whole: the large shape it does not
    # price publishes no rate, rather than inheriting the pool's.
    assert by_site["site-b"] == {
        1: {"amount": "1.90", "asset": "usd", "period": "hour"},
        2: None,
    }


def test_an_empty_override_withholds_every_rate(db_path):
    _store_override(db_path, site_id="site-a", pool_id="gpu", asking_rates=[])

    slices = _shape_slices(
        db_path,
        [_priced_pool([_rate(_SMALL_SHAPE, "2.10"), _rate(_LARGE_SHAPE, "16.00")])],
    )

    assert slices and all("asking_rate" not in row for row in slices)


def test_an_unreadable_declaration_holds_its_pool(db_path):
    holds: set = set()
    slices = _shape_slices(
        db_path, [_priced_pool([_rate(_SMALL_SHAPE, "2.10", period="month")])], holds=holds
    )

    assert slices == []
    assert ("pool", "site-a", "gpu") in holds
    assert "period" in _site_report()["unreadable_asking_rates"]["gpu"][0]


def test_an_asking_rate_asset_outside_the_registry_pattern_holds_its_pool(db_path):
    """The registry refuses an asking-rate asset that is not a code, so the
    storefront holds the pool at configuration rather than publish it."""
    holds: set = set()
    slices = _shape_slices(
        db_path, [_priced_pool([_rate(_SMALL_SHAPE, "2.10", asset="US dollar")])], holds=holds
    )

    assert slices == []
    assert ("pool", "site-a", "gpu") in holds
    assert "asset" in _site_report()["unreadable_asking_rates"]["gpu"][0]


def test_a_currency_code_asking_rate_asset_publishes_with_its_rate(db_path):
    slices = _shape_slices(
        db_path, [_priced_pool([_rate(_SMALL_SHAPE, "2.10", asset="USD")], shapes=[_SMALL_SHAPE])]
    )

    assert _rates_by_gpu_count(slices) == {1: {"amount": "2.10", "asset": "USD", "period": "hour"}}


def test_an_unreadable_override_holds_its_pool_rather_than_falling_through(db_path):
    """The override names a shape outside the VM vocabulary. A valid pool
    declaration is below it, and must not speak for it."""
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO pool_overrides (site_id, pool_id, offering_mode, asking_rates) "
                "VALUES ('site-a', 'gpu', 'vm', ?)",
                ('[{"shape": {"gpu": {"count": 1}}, "amount": "1", "asset": "usd", '
                 '"period": "hour"}]',),
            )
    finally:
        conn.close()
    holds: set = set()

    slices = _shape_slices(db_path, [_priced_pool([_rate(_SMALL_SHAPE, "2.10")])], holds=holds)

    assert slices == []
    assert ("pool", "site-a", "gpu") in holds


def test_a_rate_for_a_shape_the_pool_does_not_publish_is_reported(db_path):
    unlisted = {"gpu": {"count": 4, "model": "H100"}}
    slices = _shape_slices(
        db_path,
        [_priced_pool([_rate(_SMALL_SHAPE, "2.10"), _rate(unlisted, "8.00")],
                      shapes=[_SMALL_SHAPE])],
    )

    assert _rates_by_gpu_count(slices) == {1: {"amount": "2.10", "asset": "usd", "period": "hour"}}
    (reported,) = _site_report()["unpublished_asking_rates"]["gpu"]
    assert reported["shape"] == unlisted


def test_a_rate_change_or_removal_refreshes_in_place(db_path):
    """Price is a term of sale: a changed or withdrawn rate keeps the listing's
    key and refreshes the published resource, never closing the listing."""
    def _derive(rates):
        (row,) = [
            r for r in _shape_slices(db_path, [_priced_pool(rates, shapes=[_SMALL_SHAPE])])
        ]
        return row["resource_key"], vm_listing_resource_for_listing(row)

    key, stored = _derive([_rate(_SMALL_SHAPE, "2.10")])
    for changed in (
        [_rate(_SMALL_SHAPE, "2.40")],
        [_rate(_SMALL_SHAPE, "2.10", asset="eur")],
        [],
    ):
        fresh_key, fresh = _derive(changed)
        assert fresh_key == key

        comparison = compare_listing(
            stored_resource=stored,
            stored_terms={},
            fresh_resource=fresh,
            fresh_terms={},
            binding_backing=BACKED,
            source_backing=BACKED,
        )
        assert comparison.outcome == TERMS_DIFFER
        assert comparison.differing_fields == ("asking_rate",)

        refreshed = refreshed_listing_resource(
            stored_resource=stored, fresh_resource=fresh, binding_backing=BACKED
        )
        assert refreshed.get("asking_rate") == fresh.get("asking_rate")


def test_a_constrained_shapes_stored_key_is_the_one_the_inventory_guard_derives(db_path):
    """Publication binds a constrained shape by its base shape, so the key its
    binding records is the key the guard's declared re-derivation produces."""
    pool = _shaped_pool(
        "gpu", [_member("m1", capacity=_BIG)],
        shapes=[{"gpu": {"model": "H100", "count": {"offer": 2, "max": 4}},
                 "memory": {"gib": {"max": 512}}}],
    )
    projection = {"site-a": [pool]}
    (published,) = available_compute_slices(
        db_path, site_pool_projection=projection,
    )
    binding = prepare_vm_listing_binding(listing_id="constrained", candidate=published)

    (rederived,) = available_compute_slices(
        db_path, site_pool_projection=projection, declared_range=True,
    )
    stored = stored_listing_key(binding.source_envelope_json, {}, "site-a")
    assert stored == published["resource_key"] == rederived["resource_key"]


def _regionless_pool() -> dict:
    pool = _shaped_pool("gpu", [_member("m1", capacity=_BIG)], shapes=[_SMALL_SHAPE])
    del pool["pool_metadata"]["policy_tags"]["region"]
    return pool


def test_a_pool_stating_no_region_is_reported_and_still_derived(db_path):
    """Publication holds the pool; derivation still yields its rows, because
    availability reconciliation keys on them and region does not bear on
    capacity."""
    holds: set = set()

    slices = _shape_slices(db_path, [_regionless_pool()], holds=holds)

    assert slices and all(row["region"] is None for row in slices)
    assert holds == set()
    assert _site_report()["regionless_pools"] == ["gpu"]
