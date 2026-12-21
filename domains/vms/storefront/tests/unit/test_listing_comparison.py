"""A stored listing against a fresh derivation of its own source."""

from __future__ import annotations

from market_resource_pools_contracts.backing import UNBACKED, capacity_backing

from arkhai_vms_listings.listing_comparison import (
    BACKING_DISAGREES,
    BACKING_UNDISCLOSED,
    IDENTITY_DIFFERS,
    IDENTITY_FIELDS,
    TERM_LISTING_FIELDS,
    TERM_RESOURCE_FIELDS,
    TERMS_DIFFER,
    UNCHANGED,
    compare_listing,
    refreshed_listing_resource,
    terms_fields,
)
from market_capacity_publication import TermsDocument

_RESOURCE = {
    "offering_mode": "vm",
    "pool_id": "broker-a",
    "gpu_model": "H100",
    "gpu_count": 4,
    "region": "us-east",
    "sla": 99.0,
    "capacity_backing": "unbacked",
}
_TERMS = {"settlement_options": [{"option_id": "o1"}], "max_duration_seconds": 3600}


def _compare(stored=None, fresh=None, stored_terms=None, fresh_terms=None, **kw):
    return compare_listing(
        stored_resource=stored or dict(_RESOURCE),
        stored_terms=stored_terms or dict(_TERMS),
        fresh_resource=fresh or dict(_RESOURCE),
        fresh_terms=fresh_terms or dict(_TERMS),
        binding_backing=capacity_backing(kw.get("binding_backing", "unbacked")),
        source_backing=capacity_backing(kw.get("source_backing", "unbacked")),
    )


def test_an_unchanged_listing_is_unchanged():
    assert _compare().outcome == UNCHANGED


def test_a_changed_term_is_refreshed_in_place():
    comparison = _compare(fresh_terms={**_TERMS, "max_duration_seconds": 7200})

    assert comparison.outcome == TERMS_DIFFER
    assert comparison.differing_fields == ("max_duration_seconds",)


def test_a_changed_published_identity_field_is_refused():
    comparison = _compare(fresh={**_RESOURCE, "region": "eu-west"})

    assert comparison.outcome == IDENTITY_DIFFERS
    assert comparison.differing_fields == ("region",)


def test_a_field_the_listing_does_not_publish_is_no_commitment():
    fresh = {**_RESOURCE, "ram_gb": 256}

    assert _compare(fresh=fresh).outcome == UNCHANGED


def test_a_listing_that_does_not_disclose_backing_is_refreshed():
    stored = {k: v for k, v in _RESOURCE.items() if k != "capacity_backing"}

    assert _compare(stored=stored).outcome == BACKING_UNDISCLOSED


def test_a_source_whose_backing_disagrees_with_the_binding_is_refused():
    comparison = _compare(source_backing="backed")

    assert comparison.outcome == BACKING_DISAGREES


def test_a_refresh_keeps_stored_identity_and_takes_fresh_terms():
    stored = {k: v for k, v in _RESOURCE.items() if k != "capacity_backing"}
    fresh = {**_RESOURCE, "sla": 99.9, "ram_gb": 256}

    refreshed = refreshed_listing_resource(
        stored_resource=stored,
        fresh_resource=fresh,
        binding_backing=UNBACKED,
    )

    assert refreshed["sla"] == 99.9
    assert refreshed["capacity_backing"] == "unbacked"
    assert "ram_gb" not in refreshed
    assert refreshed["gpu_model"] == "H100"


def test_a_field_the_source_does_not_resolve_is_not_a_divergence():
    """A region the pool does not tag and no fallback supplies is not contradicted."""
    fresh = {**_RESOURCE, "region": None}

    assert _compare(fresh=fresh).outcome == UNCHANGED


def test_a_field_the_source_resolves_differently_still_diverges():
    fresh = {**_RESOURCE, "gpu_model": "A100"}

    comparison = _compare(fresh=fresh)

    assert comparison.outcome == IDENTITY_DIFFERS
    assert comparison.differing_fields == ("gpu_model",)


def test_every_vm_dimension_is_an_identity_field():
    from arkhai_vms import DIMENSION_KEYS

    from arkhai_vms_listings.listing_comparison import IDENTITY_FIELDS

    assert set(DIMENSION_KEYS) <= set(IDENTITY_FIELDS)
    # Identity is what a listing is and where; the dimensions are listed once,
    # from the domain vocabulary.
    assert len(IDENTITY_FIELDS) == len(set(IDENTITY_FIELDS))


def test_a_changed_rate_structure_is_a_term_not_identity():
    structure = {"gpu": [{"asset": "usd", "rate": "2", "per": "hour"}]}
    changed = {"gpu": [{"asset": "usd", "rate": "3", "per": "hour"}]}

    comparison = _compare(
        stored_terms={**_TERMS, "rate_structure": structure},
        fresh_terms={**_TERMS, "rate_structure": changed},
    )

    assert comparison.outcome == TERMS_DIFFER
    assert comparison.differing_fields == ("rate_structure",)


def test_a_listing_becoming_flat_priced_is_a_term_change():
    structure = {"gpu": [{"asset": "usd", "rate": "2", "per": "hour"}]}

    comparison = _compare(
        stored_terms={**_TERMS, "rate_structure": structure},
        fresh_terms={**_TERMS, "rate_structure": None},
    )

    assert comparison.outcome == TERMS_DIFFER


def test_a_terms_document_holds_exactly_the_fields_the_comparison_names():
    fields = terms_fields(
        {**_RESOURCE, "asking_rate": {"amount": "1"}},
        {**_TERMS, "rate_structure": {"gpu": "2"}},
    )

    assert set(fields) == {*IDENTITY_FIELDS, *TERM_RESOURCE_FIELDS, *TERM_LISTING_FIELDS}
    assert "rate_structure" in fields
    assert "capacity_backing" not in fields


def test_a_principal_rotation_leaves_the_terms_digest_unchanged():
    rotated = {**_RESOURCE, "publisher_principal": "new-principal"}

    assert (
        TermsDocument.of(terms_fields(_RESOURCE, _TERMS)).digest
        == TermsDocument.of(terms_fields(rotated, _TERMS)).digest
    )


def test_a_digest_moves_exactly_where_the_comparison_reports_a_term():
    changed = {**_TERMS, "max_duration_seconds": 7200}

    assert _compare(fresh_terms=changed).outcome == TERMS_DIFFER
    assert (
        TermsDocument.of(terms_fields(_RESOURCE, _TERMS)).digest
        != TermsDocument.of(terms_fields(_RESOURCE, changed)).digest
    )
