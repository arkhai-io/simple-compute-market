"""`apicredits-storefront check-mediation` reading a registry through publication's own client.

Library integration: the command builds the real registry client from the
storefront's configuration, signed with the storefront's own credential, and that
client connects to a loopback port nothing listens on. The connection's refusal is
the registry step's failure; no registry answers, so nothing here shows one read.
Only the mediation authority is a mocked transport.
"""

from __future__ import annotations

import json
import socket

import httpx
import pytest
from market_arkhai_mediation.fixtures.authority import MediationContractFake
from market_identity import Eip191Signer
from typer.testing import CliRunner

import apicredits_storefront.cli as cli
from tests._settings_overrides import replaced_setting


# The kit's published test authority and its public development token; never use
# either on a public network.
AUTHORITY = MediationContractFake()
CREDENTIAL = {key: AUTHORITY.authority[key]
              for key in ("interface", "origin", "account", "record_key")} | {
    "api_key": "fixture-payee"}


@pytest.fixture
def refusing_registry(monkeypatch) -> str:
    """A registry URL whose connections are refused: a port the kernel just handed
    out and that nothing now listens on, reached past any ambient proxy."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{probe.getsockname()[1]}"


# A public development key; never use it on a public network.
SELLER_KEY = "11" * 32


@pytest.mark.parametrize("pinned, step", [(True, "registry"), (False, "configuration")])
def test_a_registry_that_refuses_and_one_with_no_pin_fail_their_own_steps(
    monkeypatch, tmp_path, refusing_registry, pinned, step
):
    credential_file = tmp_path / "storefront.credential"
    credential_file.write_text(SELLER_KEY + "\n", "utf-8")
    principal = Eip191Signer(bytes.fromhex(SELLER_KEY)).identity.model_dump(mode="json")
    pins = {refusing_registry: {"authority": "registry", "identities": [principal]}}
    monkeypatch.setattr(cli, "mediation_transport", AUTHORITY.transport)
    with (replaced_setting("disputecredential", [CREDENTIAL]),
          replaced_setting("dispute", []),
          replaced_setting("enable_registry_discovery", True),
          replaced_setting("identity", {**principal, "credential_file": str(credential_file)}),
          replaced_setting("registry", {"urls": [refusing_registry], "discovery_timeout": 5.0,
                                        "auth": {}, "authorities": pins if pinned else {}})):
        result = CliRunner().invoke(cli.app, [
            "check-mediation", "--origin", CREDENTIAL["origin"]])

    assert result.exit_code == 1, result.output
    outcome = json.loads(result.stdout)
    assert outcome["step"] == step
    assert (refusing_registry in outcome["detail"]) is pinned
    assert CREDENTIAL["api_key"] not in result.output
