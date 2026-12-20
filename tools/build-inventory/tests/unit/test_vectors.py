"""Every case of layout 2's vectors, run through the reader as the manifest states
it, read through `importlib.resources` as an adopter of the built wheel reads it."""

from __future__ import annotations

from typing import Any

import pytest

from build_inventory import Bom, BomRefused, Code, Profile, parse
from tests.fixtures.vectors import (
    LAYOUT_2,
    codes_without_a_case,
    manifest,
    profile,
    vector_files,
)

MANIFEST = manifest()
CASES = MANIFEST["cases"]
VALID = [case for case in CASES if "expect" in case]
REFUSED = [case for case in CASES if "refusals" in case]


def _read(case: dict[str, Any]) -> bytes:
    return (LAYOUT_2 / case["file"]).read_bytes()


def _as_expected(bom: Bom) -> dict[str, Any]:
    return {"version": bom.version, "source_revision": bom.source_revision,
            "uncommitted": bom.uncommitted, "inventory": bom.inventory, "digest": bom.digest,
            "revision_name": bom.revision_name,
            "components": [{"bom_ref": c.bom_ref, "kind": c.kind, "name": c.name,
                            "version": c.version, "identity": c.identity, "tag": c.tag,
                            "file_name": c.file_name} for c in bom.components]}


def test_the_manifest_states_its_layout_and_profile() -> None:
    assert MANIFEST["layout"] == "2"
    assert profile(MANIFEST["profile"]) == Profile(
        subject="marketplace", vcs="https://github.com/arkhai-io/simple-compute-market",
        oci_namespace="arkhai", npm_group="@arkhai", platforms=("linux/amd64",))


def test_the_manifest_names_every_vector_and_each_case_one_kind() -> None:
    named = sorted(case["file"] for case in CASES)

    assert named == sorted(set(named))
    assert vector_files(LAYOUT_2) == sorted(["manifest.json", *named])
    assert all(("expect" in case) != ("refusals" in case) for case in CASES)
    assert all(case["file"].startswith("valid/") == ("expect" in case) for case in CASES)


def test_the_valid_cases_hold_an_inventory_and_a_record_clean_and_dirty_of_every_kind() -> None:
    expected = {case["file"]: case["expect"] for case in VALID}
    inventories = [e for e in expected.values() if e["version"] is None]
    records = [e for e in expected.values() if e["version"] is not None]

    for documents in (inventories, records):
        assert {e["uncommitted"] for e in documents} == {False, True}
    assert {c["kind"] for e in inventories for c in e["components"]} == {
        "wheel", "image", "dev-image", "chart", "binary", "file", "npm"}
    assert {c["kind"] for e in records for c in e["components"]} == {
        "wheel", "image", "chart", "binary", "file", "npm"}


@pytest.mark.parametrize("case", VALID, ids=[case["file"] for case in VALID])
def test_a_valid_case_is_read_as_its_manifest_expects(case: dict[str, Any]) -> None:
    bom = parse(_read(case), profile(MANIFEST["profile"]), source=case["file"])

    assert _as_expected(bom) == case["expect"]


@pytest.mark.parametrize("case", REFUSED, ids=[case["file"] for case in REFUSED])
def test_a_refused_case_is_refused_with_exactly_its_refusals(case: dict[str, Any]) -> None:
    with pytest.raises(BomRefused) as refused:
        parse(_read(case), profile(MANIFEST["profile"]), source=case["file"])

    assert sorted((r.code, r.where) for r in refused.value.refusals) == sorted(
        (r["code"], r["where"]) for r in case["refusals"])


def test_every_refusal_the_reader_makes_has_a_case() -> None:
    assert codes_without_a_case((code.value for code in Code), REFUSED) == []


def test_a_refusal_with_no_case_is_named() -> None:
    planted = [*(code.value for code in Code), "planted-code"]

    assert codes_without_a_case(planted, REFUSED) == ["planted-code"]
