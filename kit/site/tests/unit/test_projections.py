from market_site.projections import (
    ProjectionRevisionTracker,
    SiteProjectionService,
    canonical_digest,
    capacity_bucket_projection,
    resource_pool_projection,
)


def _resources():
    return [
        {
            "resource_id": "host-a",
            "pool_id": "pool-1",
            "resource_type": "compute.vm",
            "resource_subtype": "h100",
            "capacity": {"gpu_count": 8, "ram_gb": 512},
            "available": {"gpu_count": 8, "ram_gb": 512},
            "attributes": {"region": "eu"},
            "host_id": "host-a",
            "enabled": True,
        },
        {
            "resource_id": "host-b",
            "pool_id": "pool-1",
            "resource_type": "compute.vm",
            "resource_subtype": "h100",
            "capacity": {"ram_gb": 512, "gpu_count": 8},
            "available": {"ram_gb": 512, "gpu_count": 8},
            "attributes": {"region": "eu"},
            "host_id": "host-b",
            "enabled": True,
        },
    ]


def test_both_projections_name_the_pool_pool_id():
    """The pool's identifier carries one name on every surface, the site's
    projections included."""
    pools = resource_pool_projection(_resources())
    buckets = capacity_bucket_projection(_resources())

    assert [row["pool_id"] for row in pools] == ["pool-1"]
    assert {row["pool_id"] for row in buckets} == {"pool-1"}
    # No second spelling of the pool's identifier rides alongside.
    assert all(
        [key for key in row if key.endswith("pool_id")] == ["pool_id"]
        for row in [*pools, *buckets]
    )


def test_a_resource_recording_no_pool_is_in_neither_projection(caplog):
    """Not in `default`, nor in a pool named for the resource: both
    projections are exactly what they are without it, and it is reported."""
    poolless = {**_resources()[0], "resource_id": "host-c", "pool_id": None}

    with caplog.at_level("WARNING", logger="market_site.projections"):
        pools = resource_pool_projection([*_resources(), poolless])
        buckets = capacity_bucket_projection([*_resources(), poolless])

    assert pools == resource_pool_projection(_resources())
    assert buckets == capacity_bucket_projection(_resources())
    assert caplog.text.count("'host-c' records no pool and is not projected") == 2


def test_canonical_digest_ignores_mapping_order():
    assert canonical_digest([{"b": 2, "a": 1}]) == canonical_digest([{"a": 1, "b": 2}])


def test_resource_pool_projection_preserves_individual_inventory():
    rows = resource_pool_projection(_resources())
    assert rows[0]["pool_id"] == "pool-1"
    assert [r["physical_resource_id"] for r in rows[0]["resources"]] == ["host-a", "host-b"]
    assert rows[0]["resources"][0]["available"] == {
        "gpu_count": 8,
        "ram_gb": 512,
    }


def test_resource_pool_projection_preserves_allowlisted_publication_views():
    resources = _resources()
    resources[0]["publication_views"] = {
        "bare_metal.v2": {
            "physical_resource_id": "host-a",
            "physical_host_id": "physical-host-a",
            "host_id": "machine-a",
            "available": True,
        },
    }

    rows = resource_pool_projection(resources)

    assert rows[0]["resources"][0]["publication_views"] == {
        "bare_metal.v2": {
            "physical_resource_id": "host-a",
            "physical_host_id": "physical-host-a",
            "host_id": "machine-a",
            "available": True,
        },
    }


def test_resource_pool_projection_carries_view_problems_uninterpreted():
    """Copied as given, whatever a view's problems say, and absent when the
    resource reports none."""
    resources = _resources()
    resources[0]["publication_view_problems"] = {
        "bare_metal.v2": ["declaration names no host", "anything at all"],
    }

    rows = resource_pool_projection(resources)

    first, second = rows[0]["resources"]
    assert first["publication_view_problems"] == {
        "bare_metal.v2": ["declaration names no host", "anything at all"],
    }
    assert "publication_view_problems" not in second


def test_resource_pool_digest_changes_with_publication_availability():
    resources = _resources()
    resources[0]["publication_views"] = {
        "bare_metal.v2": {"available": True},
    }
    before = canonical_digest(resource_pool_projection(resources))
    resources[0]["publication_views"]["bare_metal.v2"]["available"] = False

    after = canonical_digest(resource_pool_projection(resources))

    assert after != before


def test_capacity_projection_vertically_groups_identical_hosts():
    rows = capacity_bucket_projection(_resources())
    assert len(rows) == 1
    assert rows[0]["resource_count"] == 2
    assert rows[0]["available"] == {"gpu_count": 8, "ram_gb": 512}
    assert "physical_resource_ids" not in rows[0]


def test_capacity_projection_regroups_after_reservation():
    resources = _resources()
    resources[1]["available"] = {"gpu_count": 7, "ram_gb": 512}
    rows = capacity_bucket_projection(resources)
    assert sorted(row["resource_count"] for row in rows) == [1, 1]


def test_projection_revisions_are_digest_driven():
    tracker = ProjectionRevisionTracker()
    first = tracker.observe([{"a": 1}])
    same = tracker.observe([{"a": 1}])
    changed = tracker.observe([{"a": 2}])
    assert same == first
    assert changed.revision == first.revision + 1
    assert changed.digest != first.digest


def test_resource_pool_revision_tracks_publication_view_changes():
    resources = _resources()
    resources[0]["publication_views"] = {
        "bare_metal.v2": {"available": True},
    }
    service = SiteProjectionService(
        object(),
        resource_inventory=lambda: resources,
    )
    first, _ = service.resource_pools()
    resources[0]["publication_views"]["bare_metal.v2"]["available"] = False

    changed, _ = service.resource_pools()

    assert changed.revision == first.revision + 1
    assert changed.digest != first.digest


# ---------------------------------------------------------------------------
# Pool metadata (label/enabled/mechanism/policy_tags/pool_views)
# ---------------------------------------------------------------------------

def test_pool_metadata_omitted_by_default():
    """No pool_metadata argument reproduces exactly what this function
    returned before pool metadata existed -- no `pool_metadata` key at all."""
    rows = resource_pool_projection(_resources())
    assert "pool_metadata" not in rows[0]


def test_pool_metadata_explicit_none_matches_omitted_default():
    with_default = resource_pool_projection(_resources())
    with_explicit_none = resource_pool_projection(_resources(), pool_metadata=None)
    assert with_default == with_explicit_none


def test_pool_absent_from_directory_has_no_pool_metadata_key():
    """A pool directory covering some but not all pools leaves the
    uncovered pool exactly as if no directory were supplied -- not an
    empty `pool_metadata: {}`, no key at all."""
    resources = _resources()
    resources.append({
        "resource_id": "host-c",
        "pool_id": "pool-2",
        "resource_type": "compute.vm",
        "resource_subtype": "h100",
        "capacity": {"gpu_count": 8},
        "available": {"gpu_count": 8},
        "attributes": {},
        "enabled": True,
    })
    rows = resource_pool_projection(
        resources, pool_metadata={"pool-1": {"label": "Pool One", "enabled": True}},
    )
    by_pool = {row["pool_id"]: row for row in rows}
    assert by_pool["pool-1"]["pool_metadata"] == {"label": "Pool One", "enabled": True}
    assert "pool_metadata" not in by_pool["pool-2"]


def test_pool_metadata_allowlist_drops_unknown_fields():
    """Provider secrets/config must be structurally dropped, not merely
    undocumented -- a field outside the allowlist never reaches the
    projected row even if the caller's directory includes it."""
    rows = resource_pool_projection(
        _resources(),
        pool_metadata={
            "pool-1": {
                "label": "Pool One",
                "enabled": True,
                "mechanism": "ansible",
                "policy_tags": {"region": "eu"},
                "provider_config": {"ssh_key": "top-secret"},
                "extra_vars": {"api_token": "also-secret"},
            },
        },
    )
    meta = rows[0]["pool_metadata"]
    assert set(meta) == {"label", "enabled", "mechanism", "policy_tags"}
    assert "provider_config" not in meta
    assert "extra_vars" not in meta


def test_pool_metadata_policy_tags_and_pool_views_are_copied_not_aliased():
    """The projection must not let a caller mutate cached state through
    the dict it handed in, or through the dict it gets back."""
    policy_tags = {"region": "eu"}
    pool_views = {"vm.ansible_pool_defaults.v1": {"default_vm_ram": 65536}}
    rows = resource_pool_projection(
        _resources(),
        pool_metadata={"pool-1": {"policy_tags": policy_tags, "pool_views": pool_views}},
    )
    meta = rows[0]["pool_metadata"]
    meta["policy_tags"]["region"] = "us"
    meta["pool_views"]["vm.ansible_pool_defaults.v1"]["default_vm_ram"] = 1
    assert policy_tags == {"region": "eu"}
    assert pool_views["vm.ansible_pool_defaults.v1"]["default_vm_ram"] == 65536


def test_pool_metadata_change_advances_digest_with_identical_resources():
    resources = _resources()
    before = canonical_digest(
        resource_pool_projection(resources, pool_metadata={"pool-1": {"enabled": True}}),
    )
    after = canonical_digest(
        resource_pool_projection(resources, pool_metadata={"pool-1": {"enabled": False}}),
    )
    assert after != before


def test_service_pool_directory_is_consulted_once_per_call():
    resources = _resources()
    calls = []

    def pool_directory():
        calls.append(1)
        return {"pool-1": {"label": "Pool One"}}

    service = SiteProjectionService(
        object(),
        resource_inventory=lambda: resources,
        pool_directory=pool_directory,
    )
    _, rows = service.resource_pools()

    assert rows[0]["pool_metadata"] == {"label": "Pool One"}
    assert len(calls) == 1


def test_service_without_pool_directory_omits_pool_metadata():
    service = SiteProjectionService(object(), resource_inventory=lambda: _resources())
    _, rows = service.resource_pools()
    assert "pool_metadata" not in rows[0]


class _OfferingLedger:
    """A ledger whose offered read can differ from its stored one."""

    def __init__(self) -> None:
        self.offered = _resources()

    def list_resources(self):
        # The stored view: every declaration enabled, as the operator declared.
        return _resources()

    def list_offered_resources(self):
        return [dict(row) for row in self.offered]


def test_capacity_buckets_are_built_from_the_offered_read():
    ledger = _OfferingLedger()
    ledger.offered[1]["enabled"] = False
    service = SiteProjectionService(ledger)

    _, rows = service.capacity_buckets()

    assert [row["resource_count"] for row in rows] == [1]


def test_capacity_bucket_revision_advances_when_only_offered_state_changes():
    ledger = _OfferingLedger()
    service = SiteProjectionService(ledger)
    first, rows = service.capacity_buckets()
    assert [row["resource_count"] for row in rows] == [2]

    ledger.offered[1]["enabled"] = False
    changed, rows = service.capacity_buckets()

    assert [row["resource_count"] for row in rows] == [1]
    assert changed.revision == first.revision + 1
    assert changed.digest != first.digest


def test_the_default_resource_pool_inventory_is_the_offered_read():
    ledger = _OfferingLedger()
    ledger.offered[1]["enabled"] = False
    service = SiteProjectionService(ledger)

    _, rows = service.resource_pools()

    enabled = {
        entry["physical_resource_id"]: entry["enabled"]
        for entry in rows[0]["resources"]
    }
    assert enabled == {"host-a": True, "host-b": False}


def test_a_pools_delivery_deadline_passes_the_allowlist_and_moves_the_revision():
    resources = _resources()
    tracker = ProjectionRevisionTracker()
    first_rows = resource_pool_projection(
        resources, pool_metadata={"pool-1": {"enabled": True, "delivery_deadline_seconds": 1800}}
    )
    first = tracker.observe(first_rows)

    changed = tracker.observe(resource_pool_projection(
        resources, pool_metadata={"pool-1": {"enabled": True, "delivery_deadline_seconds": 900}}
    ))

    assert first_rows[0]["pool_metadata"]["delivery_deadline_seconds"] == 1800
    assert changed.revision == first.revision + 1
    assert changed.digest != first.digest
