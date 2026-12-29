"""Authority selection admits options by the buyer's entries and keeps why it refused."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from market_deal_lifecycle.configuration import NO_DISPUTE_AUTHORITIES, DisputeEntry
from market_deal_lifecycle.selection import AuthoritySelection
from market_deal_lifecycle.terms import TermContext


def test_each_distinct_refusal_is_kept_once_in_the_order_first_met():
    selection = AuthoritySelection({}, contexts={
        "hosted.v1": TermContext(mechanism="hosted.v1", has_adapter=True),
    })
    lifecycle = {"adjudication": {
        "version": 1,
        "dispute": {"interface": "example.dispute.v1", "origin": "https://dispute.example",
                    "account": "a", "record_key": "k", "params": {}},
        "dispute_window_seconds": 60, "case_hold_max_seconds": None,
    }}
    for value in (None, lifecycle, lifecycle):
        with pytest.raises(ValueError):
            selection.rank("hosted.v1", value)
    assert selection.rank("plain.v1", None) == 0
    assert list(selection.refusals) == [
        "a lifecycle adapter requires adjudication", NO_DISPUTE_AUTHORITIES,
    ]


def test_an_option_under_another_rule_system_is_passed_over_for_one_the_entry_states():
    authority = {"interface": "example.dispute.v1", "origin": "https://dispute.example",
                 "account": "a", "record_key": "k", "params": {}}
    # The window and case hold are what a seller offers: neither bears on a buyer.
    entry = DisputeEntry.model_validate({
        **authority, "rule_system": "mechanical-only",
        "dispute_window_seconds": 86400, "case_hold_max_seconds": 3600,
        "advertisement": {"mechanisms": ["hosted.v1"], "minimum_dispute_window_seconds": 60,
                          "minimum_case_hold_seconds": 0},
    })
    selection = AuthoritySelection({"": (entry,)}, contexts={"hosted.v1": TermContext(
        mechanism="hosted.v1", has_adapter=True, dispute_interfaces=frozenset({"example.dispute.v1"}),
    )})

    def option(**named):
        return SimpleNamespace(settlement_schema="hosted.v1", lifecycle={"adjudication": {
            "version": 1, "dispute": authority,
            "dispute_window_seconds": 60, "case_hold_max_seconds": 0, **named,
        }})

    offered = [option(rule_system="arbiter-first"), option(), option(rule_system="mechanical-only")]
    assert [selection(item, {}) for item in offered] == [None, None, 0]
    another, none = selection.refusals
    assert "mechanical-only" in another and "arbiter-first" in another
    assert "mechanical-only" in none and "the authority's default applies" in none
