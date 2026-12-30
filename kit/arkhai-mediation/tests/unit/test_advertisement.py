"""Authority policy remains schema data; hosted defaults are not consumer policy."""

from copy import deepcopy

from jsonschema.exceptions import ValidationError
import pytest

from market_deal_lifecycle.terms import Adjudication

from market_arkhai_mediation.contract import schema, validate, vectors
from market_arkhai_mediation.rule_systems import rule_system_taken


@pytest.mark.parametrize("minimum", [0, 60, 1209600, 9007199254740991])
def test_advertised_window_is_a_nonnegative_safe_integer(minimum):
    description = deepcopy(vectors()["description"])
    description["minimum_dispute_window_seconds"] = minimum
    assert validate("Description", description) == description


@pytest.mark.parametrize("minimum", [-1, 0.5, 9007199254740992, True, "60", None])
def test_malformed_or_unsafe_advertised_window_is_refused(minimum):
    description = deepcopy(vectors()["description"])
    description["minimum_dispute_window_seconds"] = minimum
    with pytest.raises(ValidationError):
        validate("Description", description)


def test_published_default_description_is_unchanged():
    description = vectors()["description"]
    assert description["minimum_dispute_window_seconds"] == 14 * 86400
    assert validate("Description", description) == description


def _mechanical_link(body):
    return next(link for system in body["rule_systems"] for link in system["chain"]
                if link["id"] == "mechanical")


@pytest.mark.parametrize("change", [
    lambda body: _mechanical_link(body).update(rules="every_claim"),
    lambda body: _mechanical_link(body)["rules"].update(
        delivery_end="payee_endorsed_delivery_end_once_per_agreement"),
    lambda body: _mechanical_link(body)["rules"]["delivery_end"]["revisions"].update(cause="payer"),
    lambda body: _mechanical_link(body)["rules"]["delivery_end"].pop("first_claim"),
    lambda body: body.pop("default_rule_system"),
    lambda body: body.update(rule_systems=[]),
    lambda body: body.update(automatic_rulings={}),
], ids=["unpublished-rules", "single-string-delivery-end", "payer-revisions", "no-first-claim",
        "no-default-rule-system", "no-rule-systems", "rules-outside-a-rule-system"])
def test_a_description_outside_the_published_schema_is_refused(change):
    description = deepcopy(vectors()["description"])
    change(description)
    with pytest.raises(ValidationError):
        validate("Description", description)


def test_a_deal_s_terms_admit_the_names_the_contract_admits():
    named = Adjudication.model_json_schema()["properties"]["rule_system"]["anyOf"][0]
    published = schema()["$defs"]["RuleSystemId"]
    assert (named["type"], named["pattern"]) == (published["type"], published["pattern"])


ADJUDICATOR = {"id": "contested-payer-end", "key": vectors()["keys"]["record_key"]}


def _described():
    """The published description, a person ruling every case by default, beside a rule
    system whose adjudicator follows the mechanical rules."""
    description = deepcopy(vectors()["description"])
    description["default_rule_system"] = "default"
    description["rule_systems"].append({
        "id": "arbiter-second", "accepted_dispute_types": ["delivery_end"],
        "chain": [deepcopy(_mechanical_link(description)), ADJUDICATOR],
    })
    return validate("Description", description)


def test_a_case_naming_a_rule_system_the_authority_holds_takes_it():
    description = _described()
    taken = rule_system_taken(description, "arbiter-second")
    assert taken.id == "arbiter-second"
    assert taken.accepted_dispute_types == ("delivery_end",)
    assert taken.chain == (_mechanical_link(description), ADJUDICATOR)
    assert taken.mechanical_rules == _mechanical_link(description)["rules"]


@pytest.mark.parametrize("name", ["mechanical-ony", None], ids=["not-held", "none"])
def test_a_case_naming_no_held_rule_system_takes_the_default(name):
    taken = rule_system_taken(_described(), name)
    assert taken.id == "default"
    assert taken.chain == ()
    assert taken.mechanical_rules is None
