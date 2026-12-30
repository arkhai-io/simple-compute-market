"""The dispute facts an entry states beside its authority, and which entry stands."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from market_deal_lifecycle.configuration import DisputeEntry, dispute_config

# Reserved example identity, never production trust.
ENTRY = {
    "interface": "example.dispute.v1",
    "origin": "https://dispute.example",
    "account": "acct_example",
    "record_key": "example-public-key",
    "params": {},
    "advertisement": {"mechanisms": ["example.payment.v1"], "minimum_dispute_window_seconds": 60},
}
FACTS = {"rule_system": "mechanical-only", "dispute_window_seconds": 1296000,
         "case_hold_max_seconds": 86400}


def _facts(entry: DisputeEntry) -> dict:
    return {key: getattr(entry, key) for key in FACTS}


@pytest.mark.parametrize("role", ["seller", "buyer"])
def test_an_entry_states_its_rule_system_window_and_case_hold(role):
    stated, silent = dispute_config({"Dispute": [
        ENTRY | FACTS, ENTRY | {"account": "acct_other"},
    ]}, role=role).authorities(role=role)
    assert _facts(stated) == FACTS
    assert _facts(silent) == dict.fromkeys(FACTS)
    # They are the entry's, not the authority's identity that terms name.
    assert stated.authority.model_dump() == {
        key: ENTRY[key] for key in ("interface", "origin", "account", "record_key", "params")
    }


@pytest.mark.parametrize("name", ["Mechanical Only", "-leading", "", "a" * 65, "name\n", None])
@pytest.mark.parametrize("role", ["seller", "buyer"])
def test_a_malformed_rule_system_is_refused_naming_the_entry_and_the_key(role, name):
    with pytest.raises(ValidationError) as refused:
        dispute_config({"Dispute": [ENTRY, ENTRY | {"rule_system": name}]}, role=role)
    assert "entries.1" in str(refused.value)
    assert "rule_system" in str(refused.value)


def test_a_case_hold_belongs_to_a_window():
    with pytest.raises(ValidationError, match="requires dispute_window_seconds"):
        DisputeEntry.model_validate(ENTRY | {"case_hold_max_seconds": 86400})
    # A null hold states none, so alone it states no pair at all.
    assert _facts(DisputeEntry.model_validate(ENTRY | {"case_hold_max_seconds": None})) == dict.fromkeys(FACTS)
    # With a window, an absent hold is unbounded, as a null one is.
    for hold in ({}, {"case_hold_max_seconds": None}):
        entry = DisputeEntry.model_validate(ENTRY | {"dispute_window_seconds": 1296000} | hold)
        assert (entry.dispute_window_seconds, entry.case_hold_max_seconds) == (1296000, None)


def test_a_local_entry_stands_whole_over_a_recommendation_of_its_authority():
    local = dispute_config({"Dispute": [ENTRY]}, role="seller")
    (entry,) = local.authorities([ENTRY | FACTS], role="seller")
    assert _facts(entry) == dict.fromkeys(FACTS)

    relying = dispute_config({}, role="seller")
    (entry,) = relying.authorities([ENTRY | FACTS], role="seller")
    assert _facts(entry) == FACTS
