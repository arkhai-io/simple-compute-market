"""`bare-metal-storefront check-mediation` reads the storefront's own
configuration, prints one outcome, and exits by it.

The command runs in process over its real configuration read: each case writes the
configuration files the server reads under a temporary ``XDG_CONFIG_HOME``. The
command module's ``mediation_transport`` factory stands in for the network under
the real mediation client, and ``registry_client`` for the client that reads the
storefront's registry. One case runs the command in a fresh interpreter against a
loopback port nothing listens on, to show that a check whose own entry settles the
authority loads none of the storefront's database or runtime.
Spec scenario "A bare-metal or API-credits seller checks its authority".
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from typer.testing import CliRunner

import arkhai_bare_metal_storefront.cli as cli
from storefront_configuration import publishable_configuration, write_configuration

# A public test-only value that authenticates to nothing; never use it on a
# public network.
TOKEN = "bare-metal-storefront-mediation-check-canary"
# A loopback origin nothing listens at. Every in-process case injects the
# transport, under which httpx reads no proxy setting.
ORIGIN = "https://127.0.0.1:9"
REGISTRY = "https://registry.example"
EMPTY_LISTING = {"cases": [], "next_after": "", "has_more": False}
DESCRIPTION = MediationContractFake().description
DESCRIPTION["dispute"]["origin"] = ORIGIN

runner = CliRunner()


def credential() -> dict[str, Any]:
    """The credential stating its token, as the storefront's Secret overlay does."""
    authority = DESCRIPTION["dispute"]
    return {
        "interface": authority["interface"], "origin": ORIGIN,
        "account": authority["account"], "record_key": authority["record_key"],
        "api_key": TOKEN,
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


def configure(monkeypatch, tmp_path: Path, *, entries: list[dict[str, Any]],
              credentials: list[dict[str, Any]] | None = None) -> Path:
    """Write a configuration stating ``entries`` and, unless given, the credential."""
    document = publishable_configuration(tmp_path / "never.db")
    document["Dispute"] = entries
    document["DisputeCredential"] = [credential()] if credentials is None else credentials
    return write_configuration(monkeypatch, tmp_path, document)


def invoke(monkeypatch, handler=answering):
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    monkeypatch.setattr(cli, "mediation_transport", lambda: httpx.MockTransport(answer))
    return runner.invoke(cli.app, ["check-mediation", "--origin", ORIGIN]), requests


def test_the_configured_entry_and_credential_print_the_rule_system_taken(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path, entries=[entry(rule_system="mechanical-only")])

    result, requests = invoke(monkeypatch)

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {
        "check": "mediation", "outcome": "ok", "origin": ORIGIN,
        "rule_system": "mechanical-only", "mechanical_rules": True,
    }
    assert [(r.url.path, r.headers["Authorization"]) for r in requests] == [
        ("/respondent", f"Bearer {TOKEN}"), ("/", f"Bearer {TOKEN}"),
    ]
    assert not (tmp_path / "never.db").exists()


def test_a_recommended_rule_system_is_read_from_the_registry(monkeypatch, tmp_path):
    configure(monkeypatch, tmp_path, entries=[])
    registry = Registry([entry(rule_system="default")])
    monkeypatch.setattr(cli, "registry_client", lambda: registry)

    result, _ = invoke(monkeypatch)

    assert result.exit_code == 0, result.output
    outcome = json.loads(result.stdout)
    assert (outcome["rule_system"], outcome["mechanical_rules"]) == ("default", False)
    assert registry.reads == 1


def refusing(request: httpx.Request) -> httpx.Response:
    return httpx.Response(401, json={"code": "authentication_required", "message": TOKEN})


@pytest.mark.parametrize("entries, credentials, handler, step", [
    ([entry()], [], answering, "configuration"),
    ([entry()], None, refusing, "refused"),
    ([entry(rule_system="mechanical-ony")], None, answering, "rule_system"),
], ids=["no-credential", "refused", "not-held"])
def test_each_failure_prints_its_step_and_exits_one(
    monkeypatch, tmp_path, entries, credentials, handler, step
):
    configure(monkeypatch, tmp_path, entries=entries, credentials=credentials)

    result, _ = invoke(monkeypatch, handler)

    assert result.exit_code == 1, result.output
    outcome = json.loads(result.stdout)
    assert (outcome["outcome"], outcome["step"]) == ("failed", step)
    assert TOKEN not in result.output


def test_a_malformed_origin_is_a_usage_error():
    result = runner.invoke(cli.app, ["check-mediation", "--origin", "mediation.example"])

    assert result.exit_code == 2
    assert "--origin" in result.output


_LOADED_BY_CHECK = """
import json
import sys
from typer.testing import CliRunner
from arkhai_bare_metal_storefront.cli import app

result = CliRunner().invoke(app, ["check-mediation", "--origin", sys.argv[1]])
assert result.exit_code == 1, result.output
# The client was built and its connection refused: the run reached the network.
assert json.loads(result.output)["step"] == "transport", result.output
print(sorted(name for name in sys.modules if name.startswith("arkhai_bare_metal_storefront")))
"""


def test_a_check_reading_no_registry_loads_none_of_the_storefronts_database_or_runtime(monkeypatch, tmp_path):
    """In a fresh interpreter, against an authority nothing answers at, the command
    imports none of the storefront's database layer or runtime and creates no
    database. Reading a registry imports publication's module, which imports the
    database layer and opens nothing."""
    configure(monkeypatch, tmp_path, entries=[entry()])
    # The interpreter's client has no injected transport, so it would follow a proxy.
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    completed = subprocess.run(
        [sys.executable, "-c", _LOADED_BY_CHECK, ORIGIN],
        capture_output=True, text=True, timeout=120, check=True,
    )

    loaded = set(ast.literal_eval(completed.stdout.strip().splitlines()[-1]))
    for module in ("sqlite_client", "runtime", "server", "migrations"):
        assert f"arkhai_bare_metal_storefront.{module}" not in loaded
    assert not (tmp_path / "never.db").exists()
