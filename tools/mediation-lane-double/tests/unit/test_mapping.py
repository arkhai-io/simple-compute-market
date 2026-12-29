"""The authority's mapping of an Agreement's terms, against the contract's vectors."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
from typing import Any

import pytest
from market_arkhai_mediation.contract import validate, vectors

from mediation_lane_double.mapping import MAPPING_EVIDENCE, mapped_terms, mapping_evidence

ACCOUNT = "33333333-3333-4333-8333-333333333333"
VECTORS = {vector["name"]: vector for vector in vectors()["mappings"]}


@pytest.mark.parametrize("name", VECTORS)
def test_the_terms_map_as_the_contracts_vector_maps_them(name: str) -> None:
    result: dict[str, Any] = VECTORS[name]["result"]
    # A vector over a mandate states its check, whose mapping is the terms'.
    assert mapped_terms(VECTORS[name]["agreement"]) == result.get("mapping", result)


def test_the_envelope_is_the_one_the_contracts_traces_record() -> None:
    """The first ruling trace's Agreement, mapped at the instant its filing was
    recorded, gives the envelope its filed entry holds."""
    filed = vectors()["ruling_traces"][0]["records"][0]["entry"]
    (recorded,) = filed["filing"]["items"]

    envelope = mapping_evidence(filed["filing"]["agreement"], account=recorded["producer"],
                                at=filed["at"])

    assert envelope == recorded


def test_an_agreement_stating_no_terms_gives_an_unreadable_mapping() -> None:
    body = _body(mapping_evidence({"listing": "without terms"}, account=ACCOUNT, at=1))
    check = json.loads(body)
    validate("MappingCheck", check)
    assert check["mapping"]["status"] == "unreadable"


ADJUDICATION = "settlement.lifecycle.adjudication"


@pytest.mark.parametrize(("path", "value"), [
    ("duration_seconds", "3600"),
    ("duration_seconds", True),
    ("start_utc", None),
    ("start_utc", "not a time"),
    ("start_utc", "2027-01-15T08:00:00"),
    (f"{ADJUDICATION}.dispute_window_seconds", None),
    (f"{ADJUDICATION}.case_hold_max_seconds", "86400"),
    (f"{ADJUDICATION}.dispute.account", "not an account"),
])
def test_a_malformed_term_gives_an_unreadable_mapping_naming_it(path: str, value: Any) -> None:
    agreement = copy.deepcopy(VECTORS["timed-once-and-rate"]["agreement"])
    *parents, name = path.split(".")
    holder = agreement
    for parent in parents:
        holder = holder[parent]
    holder[name] = value

    result = mapped_terms(agreement)

    validate("MappingResult", result)
    assert result["status"] == "unreadable"
    assert [issue["path"] for issue in result["issues"]] == [path]


def _body(envelope: dict[str, Any]) -> bytes:
    encoded = envelope["bytes"]
    raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
    assert hashlib.sha256(raw).hexdigest() == envelope["sha256"]
    return raw
