"""Which derivation keys a preview's report and bound listings hold or fail."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from market_capacity_publication import (
    ApprovalKeys,
    ApprovedTerms,
    CandidateTerms,
    TermsDocument,
)

_DOCUMENT = TermsDocument.of({"rate": "1"})


def _bound(key: str, *, site: str = "site-a", pool: str = "pool-1", resource: str | None = None):
    return SimpleNamespace(
        derivation_key=key, site_id=site, pool_id=pool, physical_resource_id=resource
    )


def _approved(hold: str | None) -> ApprovedTerms:
    return ApprovedTerms(
        approved=_DOCUMENT,
        narrowed=_DOCUMENT,
        remaining_options=1,
        ruled_out=(),
        hold=hold,
        detail={},
        payload=None,
    )


def _by_key(derivation) -> dict:
    return {derived.derivation_key: derived for derived in derivation.candidates}


def test_either_sides_hold_holds_a_key_and_names_no_digest():
    keys = ApprovalKeys()
    keys.note("plain", {"site_id": "site-a"}, CandidateTerms(_DOCUMENT))
    keys.note(
        "held-fresh",
        {"site_id": "site-a"},
        CandidateTerms(_DOCUMENT, "settlement_mechanism_unknown", {"mechanisms": ["a"]}),
    )
    keys.note(
        "held-approved",
        {"site_id": "site-a"},
        CandidateTerms(_DOCUMENT),
        _approved("dispute_authorities_unread"),
    )
    keys.unreadable("unread", {"site_id": "site-a"})
    keys.underivable("underivable", {"site_id": "site-a"}, "payload_unbuildable")

    (site,) = keys.site_derivations([], listings=[], site_ids=["site-a"])
    derived = _by_key(site)

    assert derived["plain"].terms_digest == _DOCUMENT.digest
    assert derived["plain"].hold is None
    assert {
        key: (item.terms_digest, item.hold)
        for key, item in derived.items()
        if key != "plain"
    } == {
        "held-fresh": (None, "settlement_mechanism_unknown"),
        "held-approved": (None, "dispute_authorities_unread"),
        "unread": (None, "publication_approval_unreadable"),
        "underivable": (None, "payload_unbuildable"),
    }


def test_a_listing_with_no_derived_key_is_held_for_its_pool_or_member():
    actions = [
        {"action": "hold", "site_id": "site-a", "pool_id": "pool-1", "reason": "pool_held"},
        {
            "action": "report",
            "site_id": "site-a",
            "pool_id": "pool-2",
            "physical_resource_id": "r2",
            "reason": "publication_view_unbuildable",
        },
    ]

    (site,) = ApprovalKeys().site_derivations(
        actions,
        listings=[
            ("l-1", _bound("in-held-pool")),
            ("l-2", _bound("unbuildable", pool="pool-2", resource="r2")),
            ("l-3", _bound("other-member", pool="pool-2", resource="r3")),
            ("l-4", _bound("elsewhere", site="site-b")),
        ],
        site_ids=["site-a"],
        holding_reports={"publication_view_unbuildable"},
    )
    derived = _by_key(site)

    assert {key: item.hold for key, item in derived.items()} == {
        "in-held-pool": "pool_held",
        "unbuildable": "publication_view_unbuildable",
    }
    assert site.listing_keys == {"in-held-pool", "unbuildable", "other-member"}
    assert site.failure is None


def test_a_site_held_whole_has_failed_and_a_report_marks_awaiting_keys():
    keys = ApprovalKeys()
    keys.note("new", {"site_id": "site-a"}, CandidateTerms(_DOCUMENT))

    site_a, site_b = keys.site_derivations(
        [
            {"action": "awaiting_approval", "site_id": "site-a", "derivation_key": "new"},
            {"action": "hold", "site_id": "site-b", "reason": "site_projection_refused"},
        ],
        listings=[],
        site_ids=["site-a", "site-b"],
    )

    assert [(item.derivation_key, item.awaiting) for item in site_a.candidates] == [("new", True)]
    assert (site_a.failure, site_b.failure) == (None, "site_projection_refused")


@pytest.mark.parametrize("reason", ["settlement_mechanism_unknown", "dispute_authorities_unread"])
def test_the_gates_hold_of_a_listing_names_its_key_over_why_no_payload_was_built(reason):
    keys = ApprovalKeys()
    keys.underivable("unbuilt", {"site_id": "site-a", "pool_id": "pool-1"}, "no_settlement_option")
    actions = [
        {"action": "hold", "site_id": "site-a", "pool_id": "pool-1", "listing_id": listing,
         "reason": reason}
        for listing in ("l-1", "l-2")
    ]

    (site,) = keys.site_derivations(
        actions,
        listings=[("l-1", _bound("unbuilt")), ("l-2", _bound("no-candidate"))],
        site_ids=["site-a"],
    )
    derived = _by_key(site)

    assert {key: (item.hold, item.terms_digest) for key, item in derived.items()} == {
        "unbuilt": (reason, None),
        "no-candidate": (reason, None),
    }
    assert derived["no-candidate"].entry["listing_id"] == "l-2"


def test_a_listings_other_hold_leaves_why_no_payload_was_built():
    keys = ApprovalKeys()
    keys.underivable("unbuilt", {"site_id": "site-a"}, "no_settlement_option")

    (site,) = keys.site_derivations(
        [{"action": "hold", "site_id": "site-a", "listing_id": "l-1",
          "reason": "no_settlement_option"}],
        listings=[("l-1", _bound("unbuilt"))],
        site_ids=["site-a"],
    )

    assert _by_key(site)["unbuilt"].hold == "no_settlement_option"

