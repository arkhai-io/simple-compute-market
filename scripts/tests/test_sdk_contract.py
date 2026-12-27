"""The discovery contract: what the committed bundle declares, and what its check
refuses over altered copies of it."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

import sdk_contract

DESCRIPTOR = "get_registry_descriptor__well_known_arkhai_registry_descriptor_json_get"
FILTER_SPEC = "get_filter_spec_filter_spec_get"
SEARCH = "query_listings_listings_get"
DETAIL = "get_listing_listings__listing_id__get"
BASELINE = sdk_contract.BUNDLE / "baseline" / "marketplace-v0.5.0"

SIGNED_READ = {
    "version": "1", "access": "signed",
    "request_profile": "arkhai.market-request-signature.v3",
    "response_profile": "arkhai.market-response-signature.v3",
    "audience": "registry-authority", "roles": ["buyer", "seller", "service"],
    "credential_policy": "registry.read-key", "exact_retry": "rerun",
}


def _operations(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["operationId"]: item for methods in document["paths"].values() for item in methods.values()}


def _committed() -> dict[str, Any]:
    return sdk_contract.Bundle(sdk_contract.BUNDLE).document


class _Copy:
    """A copy of the committed bundle that a test alters."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        shutil.copytree(sdk_contract.BUNDLE, directory, ignore=shutil.ignore_patterns("baseline"))

    def alter(self, name: str, change: Callable[[dict[str, Any]], object]) -> None:
        path = self.directory / name
        value = json.loads(path.read_text("utf-8"))
        change(value)
        path.write_text(json.dumps(value), encoding="utf-8")

    def problems(self) -> list[str]:
        """The copy's problems, its file digests brought up to date first."""

        sdk_contract.refresh_manifest(self.directory)
        return sdk_contract.problems(sdk_contract.Bundle(self.directory))


@pytest.fixture
def copy(tmp_path: Path) -> _Copy:
    return _Copy(tmp_path / "discovery")


def test_the_committed_bundle_is_accepted(capsys: pytest.CaptureFixture[str]) -> None:
    assert sdk_contract.main(["validate"]) == 0

    assert capsys.readouterr().out == (
        "OK: the discovery contract 0.1.0 holds 4 declared operations and matches its manifest.\n")


def test_the_descriptor_is_declared_public_asking_for_nothing() -> None:
    assert _operations(_committed())[DESCRIPTOR]["x-scm-operation"] == {
        "version": "1", "signed_operation": "registry.descriptor.read", "access": "public",
        "request_profile": "arkhai.market-request-signature.v3",
        "response_profile": "arkhai.market-response-signature.v3",
        "audience": None, "roles": [], "resource": None, "credential_policy": None, "exact_retry": None,
    }


@pytest.mark.parametrize(("operation_id", "signed_operation", "resource"), [
    (FILTER_SPEC, "filter.get", None),
    (SEARCH, "listing.list", None),
    (DETAIL, "listing.get", {"parameter": "listing_id"}),
])
def test_each_signed_read_declares_its_admission(
        operation_id: str, signed_operation: str, resource: dict[str, str] | None) -> None:
    assert _operations(_committed())[operation_id]["x-scm-operation"] == {
        **SIGNED_READ, "signed_operation": signed_operation, "resource": resource}


def test_the_readme_s_table_states_the_declarations() -> None:
    text = (sdk_contract.BUNDLE / "README.md").read_text("utf-8")
    header = next(line for line in text.splitlines() if line.startswith("| `signed_operation` | `access`"))
    columns = header.replace("`", "").strip("| ").split(" | ")
    stated = [dict(zip(columns, line.replace("`", "").strip("| ").split(" | ")))
              for line in text.split(header)[1].splitlines()[2:6]]

    def cell(name: str, value: Any) -> str:
        if name == "roles":
            return ", ".join(value) or "none"
        return value["parameter"] if isinstance(value, dict) else value or "null"

    declarations = [item["x-scm-operation"] for item in _operations(_committed()).values()]
    assert stated == [{name: cell(name, declaration[name]) for name in columns} for declaration in declarations]


def test_each_operation_keeps_its_released_identity() -> None:
    released = json.loads((BASELINE / "operations.json").read_text("utf-8"))["operations"]
    document = _committed()

    assert len(released) == 4
    for read in released:
        item = document["paths"][read["path"]][read["method"].lower()]
        assert item["operationId"] == read["operation_id"]
        assert item["x-scm-operation"]["signed_operation"] == read["signed_operation"]


def _answers() -> list[Any]:
    exchanges = json.loads((BASELINE / "exchanges.json").read_text("utf-8"))["exchanges"]
    return [pytest.param(exchange, id=exchange["case"]) for exchange in exchanges]


def _response_schema(document: dict[str, Any], signed_operation: str, status: int) -> dict[str, Any]:
    (item,) = [item for item in _operations(document).values()
               if item["x-scm-operation"]["signed_operation"] == signed_operation]
    response = item["responses"][str(status)]
    if "$ref" in response:
        response = document["components"]["responses"][response["$ref"].rsplit("/", 1)[1]]
    return {**response["content"]["application/json"]["schema"], "components": document["components"]}


@pytest.mark.parametrize("exchange", _answers())
def test_a_released_answer_satisfies_its_schema(exchange: dict[str, Any]) -> None:
    operation = exchange["request"]["headers"]["Market-Operation"]
    schema = _response_schema(_committed(), operation, exchange["answer"]["status"])

    Draft202012Validator(schema).validate(json.loads(exchange["answer"]["body"]))


@pytest.mark.parametrize(("signed_operation", "answer"), [
    ("listing.list", {"items": [], "count": 0}),
    ("listing.list", {"items": [], "total_after_filter": 0}),
    ("listing.list", {"count": 0, "total_after_filter": 0}),
    ("listing.get", {}),
    ("filter.get", {"version": 1, "etag": "e", "listing_shape": {}}),
])
def test_an_answer_lacking_a_required_field_is_refused(signed_operation: str, answer: dict[str, Any]) -> None:
    assert not Draft202012Validator(_response_schema(_committed(), signed_operation, 200)).is_valid(answer)


def _descriptor(case: str) -> dict[str, Any]:
    exchanges = json.loads((BASELINE / "exchanges.json").read_text("utf-8"))["exchanges"]
    return json.loads(next(e for e in exchanges if e["case"] == case)["answer"]["body"])


@pytest.mark.parametrize(("case", "field", "value"), [
    ("descriptor", "rfqs", {"offered": False, "retention": None}),
    ("descriptor-rfqs-on", "rfqs", {"offered": True}),
    ("descriptor-read-gate-on", "access", {"posture": "key-gated"}),
    ("descriptor", "access", {"posture": "public", "acquisitionPointer": None}),
])
def test_a_descriptor_field_absent_is_not_a_null_one(case: str, field: str, value: Any) -> None:
    validator = Draft202012Validator(_response_schema(_committed(), "registry.descriptor.read", 200))
    released = _descriptor(case)

    assert validator.is_valid(released)
    assert not validator.is_valid({**released, field: value})


def _declaration(document: dict[str, Any], operation_id: str) -> dict[str, Any]:
    return _operations(document)[operation_id]["x-scm-operation"]


def _set(operation_id: str, name: str, value: Any) -> Callable[[dict[str, Any]], object]:
    return lambda document: _declaration(document, operation_id).update({name: value})


def _drop(operation_id: str, name: str) -> Callable[[dict[str, Any]], object]:
    return lambda document: _declaration(document, operation_id).pop(name)


@pytest.mark.parametrize(("change", "problem"), [
    pytest.param(_drop(SEARCH, "exact_retry"),
                 f"{SEARCH}: x-scm-operation.exact_retry is missing", id="retry-policy-dropped"),
    pytest.param(_set(SEARCH, "exact_retry", None),
                 f"{SEARCH}: x-scm-operation.exact_retry: None is unknown; it is one of recorded, rerun",
                 id="retry-policy-null"),
    pytest.param(lambda d: _operations(d)[DETAIL].pop("x-scm-operation"),
                 f"{DETAIL}: x-scm-operation is missing", id="declaration-dropped"),
    pytest.param(_set(FILTER_SPEC, "version", "2"),
                 f"{FILTER_SPEC}: x-scm-operation.version: '2' is not a version of the extension this check knows",
                 id="unknown-extension-version"),
    pytest.param(_set(FILTER_SPEC, "version", None),
                 f"{FILTER_SPEC}: x-scm-operation.version: None is not a version of the extension this check knows",
                 id="null-extension-version"),
    pytest.param(_set(FILTER_SPEC, "exact_retry", ["rerun"]),
                 f"{FILTER_SPEC}: x-scm-operation.exact_retry: ['rerun'] is unknown; it is one of recorded, rerun",
                 id="wrongly-typed-value"),
    pytest.param(_set(FILTER_SPEC, "request_profile", "arkhai.market-request-signature.v2"),
                 f"{FILTER_SPEC}: x-scm-operation.request_profile: 'arkhai.market-request-signature.v2' is unknown; "
                 "it is one of arkhai.market-request-signature.v3", id="unknown-request-profile"),
    pytest.param(_set(FILTER_SPEC, "response_profile", "x"),
                 f"{FILTER_SPEC}: x-scm-operation.response_profile: 'x' is unknown; "
                 "it is one of arkhai.market-response-signature.v3", id="unknown-response-profile"),
    pytest.param(_set(FILTER_SPEC, "audience", None),
                 f"{FILTER_SPEC}: x-scm-operation.audience: None is unknown; it is one of registry-authority",
                 id="signed-with-no-audience"),
    pytest.param(_set(FILTER_SPEC, "signed_operation", ""),
                 f"{FILTER_SPEC}: x-scm-operation.signed_operation names no operation", id="empty-signed-operation"),
    pytest.param(_set(FILTER_SPEC, "access", "keyed"),
                 f"{FILTER_SPEC}: x-scm-operation.access: 'keyed' is unknown; it is one of public, signed",
                 id="unknown-access"),
    pytest.param(_set(DETAIL, "resource", "listing_id"),
                 f"{DETAIL}: x-scm-operation.resource is null, or an object naming its path parameter alone",
                 id="malformed-resource"),
    pytest.param(lambda d: _operations(d)[FILTER_SPEC].pop("operationId"),
                 "GET /filter-spec: operationId is missing", id="no-operation-id"),
    pytest.param(_drop(FILTER_SPEC, "version"),
                 f"{FILTER_SPEC}: x-scm-operation.version is missing", id="undeclared-extension-version"),
    pytest.param(_set(FILTER_SPEC, "credential", "x"),
                 f"{FILTER_SPEC}: x-scm-operation.credential is not a field of the extension", id="unknown-field"),
    pytest.param(_set(DETAIL, "credential_policy", "registry.other-key"),
                 f"{DETAIL}: x-scm-operation.credential_policy: 'registry.other-key' is unknown; "
                 "it is one of registry.read-key", id="unknown-policy"),
    pytest.param(_set(DETAIL, "roles", ["buyer", "admin"]),
                 f"{DETAIL}: x-scm-operation.roles: 'admin' is unknown; a role is one of buyer, seller, service",
                 id="unknown-role"),
    pytest.param(_set(DETAIL, "roles", []),
                 f"{DETAIL}: x-scm-operation.roles: a signed operation lists each role it admits once",
                 id="no-role"),
    pytest.param(_set(DETAIL, "resource", {"parameter": "listing"}),
                 f"{DETAIL}: x-scm-operation.resource: 'listing' is no parameter of the path /listings/{{listing_id}}",
                 id="resource-absent-from-path"),
    pytest.param(_set(DESCRIPTOR, "roles", ["buyer"]),
                 f'{DESCRIPTOR}: x-scm-operation.roles: a public operation declares [], not ["buyer"]',
                 id="public-with-roles"),
    pytest.param(_set(DESCRIPTOR, "resource", {"parameter": "x"}),
                 f'{DESCRIPTOR}: x-scm-operation.resource: a public operation declares null, not {{"parameter": "x"}}',
                 id="public-with-a-resource"),
    pytest.param(_set(DESCRIPTOR, "credential_policy", "registry.read-key"),
                 f"{DESCRIPTOR}: x-scm-operation.credential_policy: a public operation declares null, "
                 'not "registry.read-key"', id="public-with-a-credential"),
    pytest.param(_set(FILTER_SPEC, "signed_operation", "listing.list"),
                 "GET /listings: x-scm-operation.signed_operation: 'listing.list' is also GET /filter-spec's",
                 id="duplicate-signed-operation"),
    pytest.param(lambda d: _operations(d)[SEARCH].update(operationId=FILTER_SPEC),
                 f"GET /listings: operationId: '{FILTER_SPEC}' is also GET /filter-spec's",
                 id="duplicate-operation-id"),
    pytest.param(lambda d: _operations(d)[SEARCH]["responses"]["200"]["content"]["application/json"].update(
                     schema={"$ref": "#/components/schemas/Absent"}),
                 f"{SEARCH}: responses.200.content.application/json.schema.$ref: "
                 "#/components/schemas/Absent resolves to nothing", id="unresolved-reference"),
    pytest.param(lambda d: _operations(d)[SEARCH]["parameters"][0].update({"in": "body"}),
                 "openapi.json: paths./listings.get.parameters.0.in: "
                 "'body' is not one of ['query', 'header', 'path', 'cookie']", id="not-openapi"),
])
def test_an_altered_document_is_refused(copy: _Copy, change: Callable[[dict[str, Any]], object], problem: str) -> None:
    copy.alter("openapi.json", change)

    assert problem in copy.problems()


def test_two_python_method_names_that_become_one_are_refused(copy: _Copy) -> None:
    copy.alter("manifest.json", lambda m: m["methods"]["python"].update({FILTER_SPEC: "getListing"}))

    assert copy.problems() == [
        f"{DETAIL}: manifest.json: methods.python: 'get_listing' becomes 'get_listing', "
        f"which is also {FILTER_SPEC}'s name"]


@pytest.mark.parametrize(("name", "converted"), [
    ("get_listing", "get_listing"), ("getListing", "get_listing"), ("get-listing.v2", "get_listing_v2"),
    ("import", "import_"),
])
def test_a_method_name_becomes_a_python_one(name: str, converted: str) -> None:
    assert sdk_contract.python_name(name) == converted


@pytest.mark.parametrize(("change", "problem"), [
    (lambda m: m.update(version="0.2.0"), "manifest.json: version: '0.2.0' is not the document's '0.1.0'"),
    (lambda m: m["extension_profile"].update(version="2"),
     "manifest.json: extension_profile: declares no version of x-scm-operation this check knows"),
    (lambda m: m["identity_profiles"].pop(),
     "manifest.json: identity_profiles are not those the declarations name, in order"),
    (lambda m: m["methods"]["python"].pop(DETAIL), f"{DETAIL}: manifest.json: methods.python gives it no name"),
    (lambda m: m["methods"]["python"].update(other="other"),
     "other: manifest.json: methods.python names an operation the document lacks"),
    (lambda m: m["methods"]["python"].update({DETAIL: "2nd"}),
     f"{DETAIL}: manifest.json: methods.python: '2nd' makes no method name"),
    (lambda m: m["methods"]["python"].update({DETAIL: None}),
     "manifest.json: methods.python is not a table of names by operationId"),
    (lambda m: m["methods"].pop("python"), "manifest.json: methods: names one table per language, for python"),
])
def test_a_manifest_that_disagrees_with_the_document_is_refused(
        copy: _Copy, change: Callable[[dict[str, Any]], object], problem: str) -> None:
    copy.alter("manifest.json", change)

    assert problem in copy.problems()


def test_a_manifest_that_disagrees_with_the_files_is_refused(copy: _Copy) -> None:
    (copy.directory / "README.md").write_text("changed", encoding="utf-8")
    (copy.directory / "added.json").write_text("{}", encoding="utf-8")
    copy.alter("manifest.json", lambda m: m["files"].append({"path": "gone.json", "sha256": "0"}))

    found = sdk_contract.problems(sdk_contract.Bundle(copy.directory))

    assert [line.split(" ")[2:5] for line in found[:3]] == [
        ["README.md", "has", "sha256"], ["added.json", "is", "not"], ["gone.json", "is", "listed"]]
    assert len(found) == 4 and found[3].startswith("manifest.json: digest: the files' digest is ")


def test_a_malformed_file_list_is_refused(copy: _Copy) -> None:
    copy.alter("manifest.json", lambda m: m.update(files=[{"path": "README.md"}]))

    assert sdk_contract.problems(sdk_contract.Bundle(copy.directory)) == [
        "manifest.json: files: is not a list of each file's path and sha256"]


@pytest.mark.parametrize(("content", "problem"), [
    ("{", "manifest.json cannot be read"), ("[]", "manifest.json is not a JSON object"),
])
def test_an_unreadable_manifest_is_refused(
        copy: _Copy, capsys: pytest.CaptureFixture[str], content: str, problem: str) -> None:
    (copy.directory / "manifest.json").write_text(content, encoding="utf-8")

    assert sdk_contract.main(["validate", "--bundle", str(copy.directory)]) == 1
    assert problem in capsys.readouterr().err


def test_a_field_given_twice_is_refused(copy: _Copy) -> None:
    path = copy.directory / "openapi.json"
    text = path.read_text("utf-8")
    path.write_text(text.replace('"access": "public"', '"access": "public", "access": "signed"'), encoding="utf-8")

    with pytest.raises(sdk_contract.ContractError, match="openapi.json: the field access is given twice"):
        copy.problems()


def test_a_refused_bundle_fails_the_command_naming_the_operation(
        copy: _Copy, capsys: pytest.CaptureFixture[str]) -> None:
    copy.alter("openapi.json", lambda d: _operations(d)[DETAIL].pop("x-scm-operation"))
    sdk_contract.refresh_manifest(copy.directory)

    assert sdk_contract.main(["validate", "--bundle", str(copy.directory)]) == 1

    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == f"ERROR: {DETAIL}: x-scm-operation is missing\n"
