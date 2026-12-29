"""`market-storefront check-mediation` prints one outcome and exits by it.

Unit: the command module's own factories are its seams. ``dispute_preferences``
stands in for the storefront's configuration, ``mediation_transport`` for the
network under the real mediation client, and ``registry_client`` for the client
that reads the storefront's registries, so each case runs the real kit check over
a mocked HTTP boundary. One case reads the storefront's settings as loaded. Spec
scenarios of "A storefront checks its mediation configuration from its own
container": access (an empty
listing; a full one is the kit's unit case), no credential for the origin, an
unresolvable token, an untrusted authority (the transport error httpx raises for
an untrusted certificate, with no handshake), a refused token, a rule system held,
not held and not named, an authority not offered, and a registry that cannot be
read. A CA bundle that cannot be loaded is the kit's unit case.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_deal_lifecycle.configuration import dispute_config

import market_storefront.cli as cli
from tests._settings_overrides import replaced_setting

# Public test-only values that authenticate to nothing; never use them on a
# public network.
TOKEN = "vm-storefront-mediation-check-canary"
TOKEN_ENV = "VM_SELLER_MEDIATION_TOKEN"
# Nothing listens here: every case injects the transport, under which httpx
# reads no proxy setting, so no request leaves the process.
ORIGIN = "https://127.0.0.1:8443"
REGISTRY = "https://registry.example"
EMPTY_LISTING = {"cases": [], "next_after": "", "has_more": False}
DESCRIPTION = MediationContractFake().description
DESCRIPTION["dispute"]["origin"] = ORIGIN


def credential() -> dict[str, Any]:
    """The credential as the storefront's secret overlay would state it."""
    authority = DESCRIPTION["dispute"]
    return {
        "interface": authority["interface"], "origin": ORIGIN,
        "account": authority["account"], "record_key": authority["record_key"],
        "api_key_env": TOKEN_ENV,
    }


def entry(**facts: Any) -> dict[str, Any]:
    """An entry for the authority, a storefront's own or a registry's, stating ``facts``."""
    return {
        **DESCRIPTION["dispute"], **facts,
        "advertisement": {
            "mechanisms": ["arkhai.payments.v1"],
            "minimum_dispute_window_seconds": DESCRIPTION["minimum_dispute_window_seconds"],
        },
    }


class Registry:
    """The storefront's one registry, recommending ``recommended``, or answering no
    read where that is None. ``reads`` counts the reads it was asked for."""

    urls = [REGISTRY]

    def __init__(self, recommended: list[dict[str, Any]] | None) -> None:
        self.recommended = recommended
        self.reads = 0

    async def __aenter__(self) -> Registry:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    async def get_descriptors(self, registries: Any = None) -> dict[str, Any]:
        self.reads += 1
        if self.recommended is None:
            return {REGISTRY: None}
        return {REGISTRY: SimpleNamespace(recommended_dispute_authorities=self.recommended)}


def answering(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=DESCRIPTION if request.url.path == "/" else EMPTY_LISTING)


def untrusted(request: httpx.Request) -> httpx.Response:
    # What httpx raises when the origin's certificate is not trusted; the text
    # carries the token to show it never reaches the output.
    raise httpx.ConnectError(f"[SSL: CERTIFICATE_VERIFY_FAILED] {TOKEN}", request=request)


def refusing(request: httpx.Request) -> httpx.Response:
    return httpx.Response(401, json={"code": "authentication_required", "message": TOKEN})


def invoke(monkeypatch, runner, app, *, configured: Any = None, handler=answering,
           environment: dict[str, str] | None = None, origin: str = ORIGIN,
           registry: Registry | None = None):
    """The command's run under ``configured``, the storefront's root dispute
    sections, by default its credential and its own entry naming no rule system."""
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    def read_preferences():
        if isinstance(configured, Exception):
            raise configured
        document = {"Dispute": [entry()], "DisputeCredential": [credential()]}
        return dispute_config(document if configured is None else configured, role="seller")

    monkeypatch.setattr(cli, "dispute_preferences", read_preferences)
    monkeypatch.setattr(cli, "registry_client", lambda: registry)
    monkeypatch.setattr(cli, "mediation_transport", lambda: httpx.MockTransport(answer))
    monkeypatch.delenv(TOKEN_ENV, raising=False)
    for name, value in ({TOKEN_ENV: TOKEN} if environment is None else environment).items():
        monkeypatch.setenv(name, value)
    result = runner.invoke(app, ["check-mediation", "--origin", origin])
    return result, requests


def test_a_reachable_authority_prints_the_rule_system_taken_and_exits_zero(monkeypatch, runner, app):
    result, requests = invoke(monkeypatch, runner, app)

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {
        "check": "mediation", "outcome": "ok", "origin": ORIGIN,
        "rule_system": "mechanical-only", "mechanical_rules": True,
    }
    assert [(r.method, r.url.path, r.headers["Authorization"]) for r in requests] == [
        ("GET", "/respondent", f"Bearer {TOKEN}"), ("GET", "/", f"Bearer {TOKEN}"),
    ]


def test_a_recommended_rule_system_is_read_from_the_registry(monkeypatch, runner, app):
    registry = Registry([entry(rule_system="default")])

    result, _ = invoke(monkeypatch, runner, app, registry=registry,
                       configured={"DisputeCredential": [credential()]})

    assert result.exit_code == 0, result.output
    outcome = json.loads(result.stdout)
    assert (outcome["rule_system"], outcome["mechanical_rules"]) == ("default", False)
    assert registry.reads == 1


def test_an_authority_not_offered_passes_and_says_so(monkeypatch, runner, app):
    result, _ = invoke(monkeypatch, runner, app, registry=Registry([]),
                       configured={"DisputeCredential": [credential()]})

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "check": "mediation", "outcome": "ok", "origin": ORIGIN,
        "detail": "the storefront's options do not name the authority",
    }


@pytest.mark.parametrize("configured, step, named", [
    ({"Dispute": [entry(rule_system="mechanical-ony")], "DisputeCredential": [credential()]},
     "rule_system", "mechanical-ony"),
    ({"DisputeCredential": [credential()]}, "registry", REGISTRY),
], ids=["not-held", "unread-registry"])
def test_an_unusable_rule_system_or_registry_fails_naming_it(
    monkeypatch, runner, app, configured, step, named
):
    result, _ = invoke(monkeypatch, runner, app, configured=configured, registry=Registry(None))

    assert result.exit_code == 1, result.output
    outcome = json.loads(result.stdout)
    assert (outcome["outcome"], outcome["step"]) == ("failed", step)
    assert named in outcome["detail"]
    assert TOKEN not in result.output


@pytest.mark.parametrize(
    "configured, environment, handler, step",
    [
        ({}, None, answering, "configuration"),
        (ValueError("unreadable"), None, answering, "configuration"),
        (None, {}, answering, "credential"),
        (None, None, untrusted, "transport"),
        (None, None, refusing, "refused"),
    ],
    ids=["no-credential", "unreadable-configuration", "unset-token", "untrusted-origin",
         "refused"],
)
def test_each_failure_prints_its_step_and_exits_one(
    monkeypatch, runner, app, configured, environment, handler, step
):
    result, _ = invoke(monkeypatch, runner, app, configured=configured,
                       environment=environment, handler=handler)

    assert result.exit_code == 1, result.output
    outcome = json.loads(result.output)
    assert outcome["outcome"] == "failed" and outcome["step"] == step
    assert outcome["origin"] == ORIGIN
    if step == "refused":
        assert outcome["code"] == "authentication_required"
    assert TOKEN not in result.output


def stated_credential() -> dict[str, Any]:
    """The credential stating its token, as the storefront's secret overlay does."""
    return {key: value for key, value in credential().items() if key != "api_key_env"} | {
        "api_key": TOKEN}


def test_preferences_are_read_from_the_storefronts_configuration(monkeypatch, runner, app):
    """The real configuration reader, over the storefront's settings as loaded:
    only the network is replaced."""
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return answering(request)

    monkeypatch.setattr(cli, "mediation_transport", lambda: httpx.MockTransport(answer))
    with (replaced_setting("disputecredential", [stated_credential()]),
          replaced_setting("dispute", [entry(rule_system="default")])):
        result = runner.invoke(app, ["check-mediation", "--origin", ORIGIN])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["rule_system"] == "default"
    assert [(r.url.path, r.headers["Authorization"]) for r in requests] == [
        ("/respondent", f"Bearer {TOKEN}"), ("/", f"Bearer {TOKEN}"),
    ]


def test_a_malformed_origin_is_a_usage_error_before_any_request(monkeypatch, runner, app):
    result, requests = invoke(monkeypatch, runner, app, origin="mediation-double:8443")

    assert result.exit_code == 2
    assert "--origin" in result.output
    assert requests == []
