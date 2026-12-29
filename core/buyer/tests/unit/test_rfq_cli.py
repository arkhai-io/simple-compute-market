"""The buyer's ``market rfq`` commands, against a stand-in registry.

Unit: the assembled ``market`` app, its registry client built by the command
module's factory over an in-process transport answering as a registry does, every
answer signed over the request identity it states.
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

import httpx
import injected_time
import pytest
from market_core import (
    MARKET_DOMAIN_CONTRACT_VERSION,
    DomainCapability,
    DomainIdentity,
    ImmutableBuyerCapability,
    ImmutableCodecCapability,
    MarketDomainContract,
)
from market_identity import RequestBinding, TrustedIdentitySet
from market_identity.fixtures.messages import build_signed_response, development_authority, development_signer
from registry_client import RegistryClient, signed_client
from typer.testing import CliRunner

import core_buyer.rfq_cli as rfq_cli
from core_buyer.account_certificates import RegistryAttachment
from core_buyer.cli import build_app

_REGISTRY = development_authority()
_URL = "http://registry.test"
_DESCRIPTOR_PATH = "/.well-known/arkhai/registry-descriptor.json"
_RESPOND_BY = "2026-12-19T13:05:00Z"
_NOTE = "Thirty percent deposit.\nBalance monthly."

_DETAIL = {
    "rfq_id": "r-1",
    "registry": "test-registry",
    "state": "open",
    "version": 2,
    "created_at": "2026-12-09T13:05:00Z",
    "respond_by": _RESPOND_BY,
    "latest_respond_by": "2027-03-09T13:05:00Z",
    "buyer_reference": "br_0123",
    "replacement": None,
    "note": _NOTE,
    "responses": [],
    "node_count": 4,
}
_RETENTION = {"window_seconds": 2_592_000, "basis": "reveal", "scope": "contacts"}
_RESPONSE = {
    "response_id": "resp-1", "rfq_id": "r-1", "respondent_reference": "rp_0456", "state": "pending",
    "node_count": 2, "created_at": "2026-12-09T14:00:00Z", "introduction_id": None,
}
_SELECTED = {**_RESPONSE, "state": "selected", "introduction_id": "i-1"}
_INTRODUCTION = {
    "introduction_id": "i-1", "rfq_id": "r-1", "respondent_reference": "rp_0456",
    "counterparty_contact": {"email": "buyer@buyer.example.test"}, "revealed_at": "2026-12-09T15:00:00Z",
    "retention": _RETENTION,
}
_SUMMARY = {k: _DETAIL[k] for k in ("rfq_id", "state", "created_at", "respond_by", "node_count")}
_OWN = {"rfq_id": "r-1", "state": "open", "respond_by": _RESPOND_BY, "version": 2,
        "created_at": "2026-12-09T13:05:00Z", "request_id": "req-1"}


def _declaration(schema_id: str = "compute.market") -> dict:
    return {
        "version": 1,
        "etag": "rfq-etag",
        "derived_from": {"id": schema_id, "version": 10, "etag": "listing-etag"},
        "rfq_shape": {
            "type": "object",
            "properties": {
                "requirements": {
                    "type": "object",
                    "properties": {
                        "gpu_model": {"type": "string", "enum": ["B300", "H200"]},
                        "gpu_count": {"type": "integer"},
                        "sla": {"type": "number"},
                        "nvlink": {"type": "boolean"},
                    },
                }
            },
        },
        "filters": [
            {"name": "sla", "query_aliases": ["sla_min"], "path": "$.requirements.sla", "op": "range",
             "value_type": "number", "alias_kind": "lower_bound", "on_missing": "fail"},
            {"name": "region", "path": "$.regions", "op": "in", "value_type": "region", "on_missing": "fail"},
        ],
    }


class StandInRegistry:
    """A registry answering the RFQ routes, offering RFQs unless told not to,
    and recording each request it receives."""

    def __init__(self, *, offered: bool = True, schema_id: str = "compute.market") -> None:
        self.offered = offered
        self.schema_id = schema_id
        self.unreachable: set[tuple[str, str]] = set()
        self.requests: list[httpx.Request] = []
        self.refusals: dict[tuple[str, str], tuple[int, dict]] = {}
        self.answers: dict[tuple[str, str], tuple[int, dict]] = {}
        self.roles: list[str] = []

    def _answer(self, request: httpx.Request) -> tuple[int, dict]:
        route = (request.method, request.url.path)
        if route in self.refusals:
            return self.refusals[route]
        if route in self.answers:
            return self.answers[route]
        if route == ("GET", _DESCRIPTOR_PATH):
            return 200, self._descriptor()
        return {
            ("GET", "/rfqs/filter-spec"): (200, _declaration(self.schema_id)),
            ("POST", "/rfqs"): (201, _DETAIL),
            ("GET", "/rfqs/r-1"): (200, _DETAIL),
            ("GET", "/rfqs"): (200, {"items": [_SUMMARY], "count": 1}),
            ("GET", "/rfqs/own"): (200, {"items": [_OWN], "count": 1}),
            ("POST", "/rfqs/r-1/deadline"): (200, {**_DETAIL, "version": 3, "respond_by": "2026-12-29T13:05:00Z"}),
            ("POST", "/rfqs/r-1/close"): (200, {**_DETAIL, "state": "closed", "version": 3, "replacement": "r-2"}),
            ("POST", "/rfqs/r-1/responses"): (201, _RESPONSE),
            ("POST", "/rfqs/r-1/responses/rp_0456/withdraw"): (200, {**_RESPONSE, "state": "withdrawn"}),
            ("POST", "/rfqs/r-1/responses/rp_0456/dismiss"): (200, {**_RESPONSE, "state": "dismissed"}),
            ("GET", "/rfqs/responses/own"): (200, {"items": [{**_RESPONSE, "request_id": "req-2"}], "count": 1}),
            ("POST", "/rfqs/r-1/select"): (200, _SELECTED),
            ("GET", "/rfqs/introductions/i-1"): (200, _INTRODUCTION),
            ("POST", "/rfqs/introductions/i-1/end"): (
                200,
                {"code": "introduction_payloads_deleted", "introduction_id": "i-1",
                 "payloads_deleted_at": "2026-12-09T16:00:00Z"},
            ),
        }[route]

    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if (request.method, request.url.path) in self.unreachable:
                raise httpx.ConnectError("connection refused", request=request)
            status, body = self._answer(request)
            binding = RequestBinding(
                method=request.method,
                operation=request.headers["Market-Operation"],
                resource=request.headers.get("Market-Resource"),
                request_id=request.headers["Market-Request-ID"],
            )
            signed = build_signed_response(
                signer=_REGISTRY, request=binding, status=status, body=json.dumps(body).encode(),
                created=injected_time.now(),
            )
            return httpx.Response(signed.status, headers=signed.headers, content=signed.body)

        return httpx.MockTransport(handler)

    def signed(self) -> list[httpx.Request]:
        """The requests the CLI signed: every one but the descriptor's public read."""

        return [request for request in self.requests if request.url.path != _DESCRIPTOR_PATH]

    def _descriptor(self) -> dict:
        return {
            "access": {"posture": "public"},
            "authority": {"name": "test-registry", "principals": [
                {"scheme": "ed25519", "identifier": _REGISTRY.identity.identifier}]},
            "baseUrl": _URL,
            "displayName": "Stand-in registry",
            "operatorIdentity": "operator",
            "schema": {"id": "compute.market", "version": "10"},
            "accountIssuers": [],
            "writeAdmission": {"gated": True},
            "rfqs": (
                {"offered": True, "retention": _RETENTION}
                if self.offered
                else {"offered": False}
            ),
        }


def _domain(*schema_ids: str) -> MarketDomainContract:
    def normalize(value):
        return value

    return MarketDomainContract(
        identity=DomainIdentity("compute.example"),
        contract_version=MARKET_DOMAIN_CONTRACT_VERSION,
        codecs=ImmutableCodecCapability(
            normalize_listing=normalize, normalize_message=normalize, normalize_terms=normalize,
            normalize_materialization=normalize, normalize_receipt=normalize, normalize_result=normalize,
        ),
        declared_capabilities=frozenset({DomainCapability.BUYER}),
        buyer=ImmutableBuyerCapability(
            identity_injection_contract="core.resolved-buyer-identity.v1",
            register_commands=lambda app: None,
            build_provision_terms=lambda **kwargs: kwargs,
            select_policy=lambda: object(),
            decode_result=normalize,
            listing_schema_ids=frozenset(schema_ids),
        ),
    )


@pytest.fixture
def registry(monkeypatch) -> StandInRegistry:
    stand_in = StandInRegistry()

    def client(url: str, role: str = "buyer") -> RegistryClient:
        stand_in.roles.append(role)
        return signed_client(
            url,
            signer=development_signer(),
            role=role,
            trusted=TrustedIdentitySet(identities=(_REGISTRY.identity,)),
            transport=stand_in.transport(),
        )

    monkeypatch.setattr(rfq_cli, "registry_urls", lambda: [_URL])
    monkeypatch.setattr(rfq_cli, "registry_client", client)
    # A buyer whose profile is bound to no account: the attachment has no source.
    monkeypatch.setattr(rfq_cli, "registry_attachment", lambda: RegistryAttachment(lambda: None))
    return stand_in


def _market(tmp_path: Path, *arguments: str, domains=None, input: str | None = None):
    config = tmp_path / "buyer.toml"
    config.write_text("", encoding="utf-8")
    app = build_app(domains=[_domain("compute.market")] if domains is None else domains)
    return CliRunner().invoke(app, ["--config", str(config), "rfq", *arguments], input=input)


def _sent(request: httpx.Request) -> dict:
    return json.loads(request.content)


# -- The registry's checks, before anything RFQ is signed -----------------------------


@pytest.mark.parametrize("path", [_DESCRIPTOR_PATH, "/rfqs/filter-spec"], ids=["descriptor", "declaration"])
def test_an_answer_that_cannot_be_read_is_told_as_the_registrys(registry, tmp_path, path) -> None:
    whole = registry._descriptor() if path == _DESCRIPTOR_PATH else _declaration()
    field = "displayName" if path == _DESCRIPTOR_PATH else "etag"
    registry.answers[("GET", path)] = (200, {name: value for name, value in whole.items() if name != field})

    result = _market(tmp_path, "create", "--node-count", "4")

    assert result.exit_code == 1, result.output
    assert "gave an answer this command cannot read" in result.output and field in result.output
    assert "cannot be sent" not in result.output
    assert all(request.method == "GET" for request in registry.requests)


def test_a_registry_not_offering_rfqs_is_refused_signing_nothing(registry, tmp_path) -> None:
    registry.offered = False

    result = _market(tmp_path, "create", "--node-count", "4")

    assert result.exit_code == 2, result.output
    assert "does not offer RFQs" in result.output
    assert registry.signed() == []


def test_a_registry_stating_rfqs_in_a_schema_no_domain_reads_is_refused(registry, tmp_path) -> None:
    registry.schema_id = "api_credits"

    result = _market(tmp_path, "create", "--node-count", "4")

    assert result.exit_code == 2, result.output
    assert "'api_credits'" in result.output and "compute.market" in result.output
    # The declaration's signed read is all that was sent: no RFQ operation.
    assert [request.url.path for request in registry.signed()] == ["/rfqs/filter-spec"]


def test_with_no_domain_reading_a_listing_schema_every_registry_is_refused(registry, tmp_path) -> None:
    result = _market(tmp_path, "list", domains=[_domain()])

    assert result.exit_code == 2, result.output
    assert "they read: none" in result.output


def test_with_several_registries_configured_one_must_be_selected(registry, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(rfq_cli, "registry_urls", lambda: [_URL, "http://other.test"])

    unselected = _market(tmp_path, "list")
    selected = CliRunner().invoke(
        build_app(domains=[_domain("compute.market")]),
        ["--config", str(tmp_path / "buyer.toml"), "rfq", "--registry", _URL + "/", "list"],
    )

    assert unselected.exit_code == 2 and "--registry" in unselected.output
    assert selected.exit_code == 0, selected.output


# -- The note, shown only in the detail ----------------------------------------------


def test_only_show_renders_the_note(registry, tmp_path) -> None:
    shown = _market(tmp_path, "show", "r-1")
    found = _market(tmp_path, "search")
    listed = _market(tmp_path, "list")
    created = _market(tmp_path, "create")

    assert shown.exit_code == 0, shown.output
    assert json.loads(shown.stdout)["note"] == _NOTE
    for result in (found, listed, created):
        assert result.exit_code == 0, result.output
        assert "note" not in result.output and "Thirty percent" not in result.output


# -- Each command's request ----------------------------------------------------------


def test_create_reads_a_file_and_lays_the_options_over_it(registry, tmp_path) -> None:
    rfq = tmp_path / "rfq.json"
    rfq.write_text(json.dumps({"node_count": 2, "requirements": {"gpu_model": "H200"}, "note": _NOTE}))

    result = _market(
        tmp_path, "create", "--file", str(rfq), "--node-count", "4", "--region", "DE", "--region", "150",
        "--requirement", "gpu_count=8", "--requirement", "sla=99.9", "--requirement", "nvlink=true",
        "--start-earliest", "2027-01-15T00:00:00Z", "--term-seconds", "15552000",
        "--target-rate", "20.00", "--target-rate-asset", "USD", "--target-rate-period", "hour",
        "--respond-by", _RESPOND_BY,
    )

    assert result.exit_code == 0, result.output
    (create,) = [request for request in registry.signed() if request.method == "POST"]
    assert _sent(create) == {
        "node_count": 4,
        "requirements": {"gpu_model": "H200", "gpu_count": 8, "sla": 99.9, "nvlink": True},
        "regions": ["DE", "150"],
        "start_window": {"earliest": "2027-01-15T00:00:00Z"},
        "term_seconds": 15552000,
        "target_rate": {"amount": "20.00", "asset": "USD", "period": "hour"},
        "respond_by": _RESPOND_BY,
        "note": _NOTE,
    }
    answer = json.loads(result.stdout)
    assert answer["rfq_id"] == "r-1"
    assert answer["request_id"] == create.headers["Market-Request-ID"]


def test_options_lay_over_the_file_s_objects_field_by_field(registry, tmp_path) -> None:
    rfq = tmp_path / "rfq.json"
    rfq.write_text(json.dumps({
        "target_rate": {"amount": "20.00", "asset": "USD", "period": "hour"},
        "start_window": {"earliest": "2027-01-15T00:00:00Z"},
    }))

    result = _market(
        tmp_path, "create", "--file", str(rfq), "--target-rate", "25.00", "--start-latest", "2027-02-01T00:00:00Z"
    )

    assert result.exit_code == 0, result.output
    (create,) = [request for request in registry.signed() if request.method == "POST"]
    assert _sent(create) == {
        "target_rate": {"amount": "25.00", "asset": "USD", "period": "hour"},
        "start_window": {"earliest": "2027-01-15T00:00:00Z", "latest": "2027-02-01T00:00:00Z"},
    }


def test_a_requirement_not_of_its_declared_type_is_refused_before_sending(registry, tmp_path) -> None:
    result = _market(tmp_path, "create", "--requirement", "gpu_count=eight")

    assert result.exit_code == 2, result.output
    assert "gpu_count takes a value of type integer" in result.output
    assert not [request for request in registry.signed() if request.method == "POST"]


def test_search_compiles_its_query_against_the_declaration(registry, tmp_path) -> None:
    result = _market(tmp_path, "search", "--query", "sla>=90 region=DE", "--limit", "20")

    assert result.exit_code == 0, result.output
    search = registry.signed()[-1]
    query = urllib.parse.parse_qs(search.url.query.decode())
    assert search.url.path == "/rfqs"
    assert query["filter_spec_etag"] == ["rfq-etag"]
    assert query["limit"] == ["20"]
    assert query["region"] == ["DE"]
    assert query["sla"] == ["90"]
    assert json.loads(result.stdout)["items"][0]["request"]["node_count"] == 4


def test_a_query_outside_the_declaration_is_refused_before_searching(registry, tmp_path) -> None:
    result = _market(tmp_path, "search", "--query", "listing_id=l-1")

    assert result.exit_code == 2, result.output
    assert [request.url.path for request in registry.signed()] == ["/rfqs/filter-spec"]


def test_list_shows_each_create_s_request_id(registry, tmp_path) -> None:
    result = _market(tmp_path, "list", "--offset", "50")

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["items"][0]["request_id"] == "req-1"
    assert urllib.parse.parse_qs(registry.signed()[-1].url.query.decode())["offset"] == ["50"]


def test_extend_names_the_version_it_read(registry, tmp_path) -> None:
    result = _market(tmp_path, "extend", "r-1", "--respond-by", "2026-12-29T13:05:00Z")

    assert result.exit_code == 0, result.output
    read, move = registry.signed()[-2:]
    assert (read.method, read.url.path) == ("GET", "/rfqs/r-1")
    assert _sent(move) == {"version": 2, "respond_by": "2026-12-29T13:05:00Z"}
    assert json.loads(result.stdout)["version"] == 3


def test_close_names_its_replacement(registry, tmp_path) -> None:
    result = _market(tmp_path, "close", "r-1", "--replacement", "r-2")

    assert result.exit_code == 0, result.output
    assert _sent(registry.signed()[-1]) == {"replacement": "r-2"}
    assert json.loads(result.stdout)["replacement"] == "r-2"


# -- Refusals ------------------------------------------------------------------------


def test_a_registry_refusal_names_its_code_and_problems(registry, tmp_path) -> None:
    registry.refusals[("POST", "/rfqs")] = (
        422, {"code": "rfq_invalid", "detail": "The RFQ is not valid", "problems": ["node_count: 0 is less than 1"]}
    )

    result = _market(tmp_path, "create", "--node-count", "0")

    assert result.exit_code == 1
    assert "rfq_invalid: The RFQ is not valid" in result.output
    assert "node_count: 0 is less than 1" in result.output


def test_a_write_refused_for_want_of_a_grant_is_explained_with_its_remedy(registry, tmp_path) -> None:
    registry.refusals[("POST", "/rfqs/r-1/close")] = (
        403, {"code": "admission_required", "detail": "No grant", "accepts": ["write_key", "account"]}
    )

    result = _market(tmp_path, "close", "r-1")

    assert result.exit_code == 1
    assert "write_key or account" in result.output
    assert "market login" in result.output


def test_a_create_that_cannot_reach_the_registry_names_its_request_id(registry, tmp_path) -> None:
    registry.unreachable.add(("POST", "/rfqs"))

    result = _market(tmp_path, "create")

    assert result.exit_code == 1, result.output
    (create,) = [request for request in registry.requests if request.method == "POST"]
    assert f"create request ID {create.headers['Market-Request-ID']}" in result.output
    assert "could not be reached" in result.output and "Traceback" not in result.output


def test_a_configuration_the_command_cannot_read_is_reported_not_raised(registry, monkeypatch, tmp_path) -> None:
    def unconfigured(url: str, role: str = "buyer"):
        raise RuntimeError("Missing required [registry.authorities] identity pins")

    monkeypatch.setattr(rfq_cli, "registry_client", unconfigured)

    result = _market(tmp_path, "list")

    assert result.exit_code == 2
    assert "Missing required [registry.authorities] identity pins" in result.output


# -- Responding, selecting and introductions ---------------------------------------


def _contact_file(tmp_path: Path, contact: dict | None = None) -> Path:
    path = tmp_path / "contact.json"
    path.write_text(json.dumps(contact or {"email": "capacity@seller.example.test"}), encoding="utf-8")
    return path


def _posted(registry: StandInRegistry, path: str) -> list[httpx.Request]:
    return [request for request in registry.requests if request.method == "POST" and request.url.path == path]


def test_a_respond_shows_what_it_consents_to_and_sends_once_confirmed(registry, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(rfq_cli, "interactive", lambda: True)

    result = _market(
        tmp_path, "respond", "r-1", "--node-count", "2", "--contact-file", str(_contact_file(tmp_path)), input="y\n"
    )

    assert result.exit_code == 0, result.output
    assert "share this contact with br_0123" in result.output
    assert "email: capacity@seller.example.test" in result.output
    assert "retention: 2592000 seconds, basis reveal, scope contacts" in result.output
    assert "latest deadline: 2027-03-09T13:05:00Z" in result.output
    assert "response rp_0456 to RFQ r-1 is pending" in result.output
    (sent,) = _posted(registry, "/rfqs/r-1/responses")
    assert _sent(sent) == {
        "counterparty": "br_0123",
        "consent": True,
        "disclosed": {"retention": _RETENTION, "latest_respond_by": "2027-03-09T13:05:00Z"},
        "contact": {"email": "capacity@seller.example.test"},
        "node_count": 2,
    }
    assert registry.roles == ["seller"]


def test_a_respond_declined_at_the_terminal_sends_nothing(registry, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(rfq_cli, "interactive", lambda: True)

    result = _market(tmp_path, "respond", "r-1", "--contact-file", str(_contact_file(tmp_path)), input="n\n")

    assert result.exit_code == 1
    assert "nothing was sent" in result.output
    assert _posted(registry, "/rfqs/r-1/responses") == []


@pytest.mark.parametrize("omitted", ["--consent", "--counterparty", "--contact-file"])
def test_a_respond_without_a_terminal_missing_an_input_sends_nothing_and_names_it(registry, tmp_path, omitted) -> None:
    arguments = {"--counterparty": ["--counterparty", "br_0123"],
                 "--contact-file": ["--contact-file", str(_contact_file(tmp_path))], "--consent": ["--consent"]}
    given = [item for flag, items in arguments.items() if flag != omitted for item in items]

    result = _market(tmp_path, "respond", "r-1", *given)

    assert result.exit_code == 2
    assert f"with {omitted}; nothing was sent" in result.output
    assert registry.requests == []


def test_a_respond_without_a_terminal_echoes_the_disclosure_and_answers_in_json(registry, tmp_path) -> None:
    result = _market(
        tmp_path, "respond", "r-1", "--counterparty", "br_0123", "--contact-file", str(_contact_file(tmp_path)),
        "--consent", "--json",
    )

    assert result.exit_code == 0, result.output
    assert "consenting to share a contact with br_0123" in result.stderr
    assert "retention: 2592000 seconds" in result.stderr
    answer = json.loads(result.stdout)
    (sent,) = _posted(registry, "/rfqs/r-1/responses")
    assert answer == {**_RESPONSE, "request_id": sent.headers["Market-Request-ID"]}
    assert registry.roles == ["seller"]


@pytest.mark.parametrize(
    ("current", "named", "shown", "unchanged"),
    [
        (
            {"retention": {**_RETENTION, "window_seconds": 604_800}, "latest_respond_by": "2027-03-09T13:05:00Z"},
            "the contact retention changed", "retention: 604800 seconds", "latest deadline",
        ),
        (
            {"retention": _RETENTION, "latest_respond_by": "2027-02-01T00:00:00Z"},
            "the RFQ's latest deadline changed", "latest deadline: 2027-02-01T00:00:00Z", "retention:",
        ),
    ],
)
def test_a_stale_consent_is_explained_naming_what_changed(registry, tmp_path, current, named, shown, unchanged) -> None:
    registry.refusals[("POST", "/rfqs/r-1/responses")] = (
        409, {"code": "stale_disclosure", "detail": "What the response consents to has changed", "disclosed": current}
    )

    result = _market(
        tmp_path, "respond", "r-1", "--counterparty", "br_0123", "--contact-file", str(_contact_file(tmp_path)),
        "--consent",
    )

    assert result.exit_code == 1
    explained = result.stderr.split("stale_disclosure", 1)[1]
    assert f"{named} since you consented" in explained and shown in explained
    assert unchanged not in explained


def test_a_changed_counterparty_is_explained_naming_the_rfq_s_reference(registry, tmp_path) -> None:
    registry.refusals[("POST", "/rfqs/r-1/responses")] = (
        409, {"code": "rfq_counterparty_changed", "detail": "Not the RFQ's buyer reference", "counterparty": "br_0123"}
    )

    result = _market(
        tmp_path, "respond", "r-1", "--counterparty", "br_other", "--contact-file", str(_contact_file(tmp_path)),
        "--consent",
    )

    assert result.exit_code == 1
    assert "the RFQ's buyer reference is br_0123" in result.output


def test_a_select_shares_the_owner_s_contact_with_the_named_respondent(registry, tmp_path) -> None:
    contact = _contact_file(tmp_path, {"email": "buyer@buyer.example.test"})

    result = _market(
        tmp_path, "select", "r-1", "--counterparty", "rp_0456", "--contact-file", str(contact), "--consent", "--json"
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == _SELECTED
    (sent,) = _posted(registry, "/rfqs/r-1/select")
    assert _sent(sent) == {
        "counterparty": "rp_0456",
        "consent": True,
        "disclosed": {"retention": _RETENTION},
        "contact": {"email": "buyer@buyer.example.test"},
    }
    assert registry.roles == ["buyer"]


def test_a_select_at_a_terminal_shows_what_it_consents_to_and_a_decline_sends_nothing(
    registry, monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(rfq_cli, "interactive", lambda: True)
    contact = _contact_file(tmp_path, {"email": "buyer@buyer.example.test"})

    result = _market(tmp_path, "select", "r-1", "--counterparty", "rp_0456", "--contact-file", str(contact), input="n\n")

    assert result.exit_code == 1
    assert "share this contact with rp_0456, the respondent to RFQ r-1" in result.output
    assert "email: buyer@buyer.example.test" in result.output
    assert "retention: 2592000 seconds, basis reveal, scope contacts" in result.output
    assert "nothing was sent" in result.output
    assert _posted(registry, "/rfqs/r-1/select") == []


def test_withdraw_responses_and_dismiss_sign_under_each_part_s_role(registry, tmp_path) -> None:
    withdrawn = _market(tmp_path, "withdraw", "r-1", "rp_0456")
    listed = _market(tmp_path, "responses")
    dismissed = _market(tmp_path, "dismiss", "r-1", "rp_0456")

    assert json.loads(withdrawn.output)["state"] == "withdrawn"
    assert json.loads(listed.output)["items"][0]["request_id"] == "req-2"
    assert json.loads(dismissed.output)["state"] == "dismissed"
    assert registry.roles == ["seller", "seller", "buyer"]


def test_an_introduction_is_shown_and_ended_under_the_part_named(registry, tmp_path) -> None:
    shown = _market(tmp_path, "introduction", "show", "i-1", "--role", "seller")
    as_json = _market(tmp_path, "introduction", "show", "i-1", "--json")
    ended = _market(tmp_path, "introduction", "end", "i-1", "--role", "seller")

    assert shown.exit_code == 0, shown.output
    assert "email: buyer@buyer.example.test" in shown.output
    assert "retention: 2592000 seconds" in shown.output
    assert json.loads(as_json.stdout)["counterparty_contact"] == {"email": "buyer@buyer.example.test"}
    assert json.loads(ended.output)["payloads_deleted_at"] == "2026-12-09T16:00:00Z"
    assert registry.roles == ["seller", "buyer", "seller"]


def test_show_lists_the_responses_its_reader_may_see(registry, tmp_path) -> None:
    registry.answers[("GET", "/rfqs/r-1")] = (200, {**_DETAIL, "responses": [_RESPONSE]})

    result = _market(tmp_path, "show", "r-1")

    assert json.loads(result.output)["responses"] == [_RESPONSE]
