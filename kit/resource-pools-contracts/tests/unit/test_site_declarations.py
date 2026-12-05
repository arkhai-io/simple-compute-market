"""Projected pool declarations are judged jointly per site generation."""

from __future__ import annotations

import pytest

from market_resource_pools_contracts import (
    POOL_DELIVERY_DEADLINE_UNREADABLE,
    POOL_ENABLEMENT_UNDECLARED,
    UnreadableDeliveryDeadline,
    UnreadableUnconfirmedFunding,
    projected_delivery_deadline,
    projected_unconfirmed_funding,
    read_site_declarations,
)
from market_resource_pools_contracts.backing import (
    BACKED,
    UNBACKED,
    legacy_producer_backing,
)


def _pool(pool_id: str, *, enabled: bool | None = True, **tags) -> dict:
    metadata: dict = {"policy_tags": {"deliverable_modes": ["vm"], **tags}}
    if enabled is not None:
        metadata["enabled"] = enabled
    return {"pool_id": pool_id, "pool_metadata": metadata, "resources": []}


_DECLARED = {"advertisable_modes": ["vm"], "capacity_backing": "backed"}


def test_a_generation_with_neither_declaration_reads_as_an_older_producer():
    reading = read_site_declarations([_pool("p1"), _pool("p2", enabled=None)])

    assert reading.compatibility_rule is True
    assert reading.unresolvable == {}
    for pool_id in ("p1", "p2"):
        declaration = reading.resolved[pool_id]
        assert declaration.backing is legacy_producer_backing()
        assert declaration.advertises("vm")
        assert declaration.enabled


def test_an_older_producer_advertises_exactly_what_it_delivers():
    reading = read_site_declarations(
        [_pool("p1", deliverable_modes=["bare_metal"])]
    )

    assert not reading.resolved["p1"].advertises("vm")


def test_a_generation_declaring_every_pool_resolves_normally():
    reading = read_site_declarations(
        [
            _pool("backed", **_DECLARED),
            _pool(
                "unbacked",
                deliverable_modes=[],
                advertisable_modes=["vm"],
                capacity_backing="unbacked",
            ),
        ]
    )

    assert reading.compatibility_rule is False
    assert reading.resolved["backed"].backing is BACKED
    assert reading.resolved["unbacked"].backing is UNBACKED
    assert reading.resolved["unbacked"].advertises("vm")


def test_one_pool_omitting_both_declarations_is_unresolvable_not_defaulted():
    reading = read_site_declarations([_pool("p1", **_DECLARED), _pool("p3")])

    assert "p1" in reading.resolved
    assert "p3" in reading.unresolvable
    assert "p3" not in reading.resolved


def test_a_generation_carrying_only_backing_is_not_an_older_producer():
    reading = read_site_declarations(
        [_pool("p1", capacity_backing="backed"), _pool("p2"), _pool("p3")]
    )

    assert reading.compatibility_rule is False
    assert set(reading.unresolvable) == {"p1", "p2", "p3"}


def test_an_unrecognized_backing_value_gets_no_tolerant_reading():
    reading = read_site_declarations(
        [_pool("p1", advertisable_modes=["vm"], capacity_backing="Backed")]
    )

    assert "p1" in reading.unresolvable


def test_a_backed_pool_advertising_what_it_does_not_deliver_is_unresolvable():
    reading = read_site_declarations(
        [
            _pool(
                "p1",
                deliverable_modes=[],
                advertisable_modes=["vm"],
                capacity_backing="backed",
            )
        ]
    )

    assert "p1" in reading.unresolvable


def test_a_disabled_pool_resolves_as_disabled():
    reading = read_site_declarations([_pool("p1", enabled=False, **_DECLARED)])

    assert reading.resolved["p1"].enabled is False


def test_a_current_producer_that_omits_enablement_is_unresolvable():
    reading = read_site_declarations([_pool("p1", enabled=None, **_DECLARED)])

    assert reading.unresolvable["p1"] == (POOL_ENABLEMENT_UNDECLARED,)


def test_a_generation_with_no_pools_is_not_read_as_an_older_producer():
    reading = read_site_declarations([])

    assert reading.compatibility_rule is False
    assert (dict(reading.resolved), dict(reading.unresolvable)) == ({}, {})


def test_a_generation_whose_only_pool_has_no_id_has_no_pools_to_read():
    reading = read_site_declarations([_pool("")])

    assert reading.compatibility_rule is False
    assert dict(reading.resolved) == {}


def _with_deadline(pool: dict, value) -> dict:
    return {**pool, "pool_metadata": {**pool["pool_metadata"], "delivery_deadline_seconds": value}}


def test_a_projected_delivery_deadline_reads_as_its_seconds_or_nothing():
    assert projected_delivery_deadline(_with_deadline(_pool("p1"), 1800)) == 1800
    assert projected_delivery_deadline(_pool("p1")) is None
    assert projected_delivery_deadline({"pool_id": "p1"}) is None


@pytest.mark.parametrize("value", [0, -1, 1.5, 1800.0, "1800", True, False, None, [1800], {"seconds": 1800}])
def test_a_projected_delivery_deadline_that_is_not_positive_whole_seconds_is_unreadable(value):
    with pytest.raises(UnreadableDeliveryDeadline):
        projected_delivery_deadline(_with_deadline(_pool("p1"), value))


def test_an_unreadable_delivery_deadline_holds_its_pool_alone():
    """A present value it cannot read is not an omission: the pool is
    unresolvable, as for an unreadable declaration, and the site's other pools
    resolve."""
    reading = read_site_declarations([
        _with_deadline(_pool("held", **_DECLARED), "1800"),
        _with_deadline(_pool("timed", **_DECLARED), 900),
        _pool("open", **_DECLARED),
    ])

    assert reading.unresolvable == {"held": (POOL_DELIVERY_DEADLINE_UNREADABLE,)}
    assert set(reading.resolved) == {"timed", "open"}


def test_an_older_producer_s_unreadable_deadline_holds_its_pool_too():
    reading = read_site_declarations([_with_deadline(_pool("p1"), 7200), _with_deadline(_pool("p2"), 0)])

    assert reading.compatibility_rule is True
    assert set(reading.resolved) == {"p1"}
    assert reading.unresolvable == {"p2": (POOL_DELIVERY_DEADLINE_UNREADABLE,)}



def test_a_pool_stating_a_number_projects_its_bound():
    assert projected_unconfirmed_funding(
        _pool("p1", **_DECLARED, unconfirmed_funding_seconds=900)
    ) == 900


def test_a_pool_stating_none_projects_no_bound():
    assert projected_unconfirmed_funding(
        _pool("p1", **_DECLARED, unconfirmed_funding_seconds="none")
    ) is None


def test_a_pool_stating_nothing_projects_no_bound():
    """No provider declares a default, so a pool whose tags omit the bound,
    whose metadata carries no policy tags, or which projects no metadata at
    all bounds nothing."""
    assert projected_unconfirmed_funding(_pool("p1", **_DECLARED)) is None
    assert projected_unconfirmed_funding(
        {"pool_id": "p1", "pool_metadata": {"enabled": True}}
    ) is None
    assert projected_unconfirmed_funding({"pool_id": "p1"}) is None


@pytest.mark.parametrize(
    "value", [0, -1, 1.5, 900.0, "900", "None", "", True, False, None, [900], {"seconds": 900}]
)
def test_a_malformed_bound_is_unreadable_not_absent(value):
    with pytest.raises(UnreadableUnconfirmedFunding, match="unconfirmed_funding_seconds"):
        projected_unconfirmed_funding(
            _pool("p1", **_DECLARED, unconfirmed_funding_seconds=value)
        )


@pytest.mark.parametrize("pool", [
    {"pool_id": "p1", "pool_metadata": ["policy_tags"]},
    {"pool_id": "p1", "pool_metadata": {"policy_tags": ["unconfirmed_funding_seconds"]}},
    {"pool_id": "p1", "pool_metadata": None},
    {"pool_id": "p1", "pool_metadata": {"enabled": True, "policy_tags": None}},
], ids=["metadata", "policy-tags", "null-metadata", "null-policy-tags"])
def test_metadata_that_cannot_be_read_is_unreadable_not_absent(pool):
    """A null is present, not absent: the site omits a field it has no value
    for, so a null names nothing the deal may be held to as none."""
    with pytest.raises(UnreadableUnconfirmedFunding, match="must be a mapping"):
        projected_unconfirmed_funding(pool)
