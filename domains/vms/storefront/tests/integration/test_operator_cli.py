"""`market-storefront` administers its storefront from an operator's machine.

Application integration: the CLI reads the configuration an operator keeps,
signs with the credential its ``[Administrator.credential]`` references, and
talks over HTTP to the real storefront app, served on a loopback port with its
lifespan, which admits administrators by the subjects its own configuration
pins. The CLI and the storefront share one settings object in this process, as
they never do deployed: the storefront reads its configuration at startup, and
what a test states afterwards is the operator's.

Every principal here is a deterministic development fixture; never use one on
a public network.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
from market_identity import CredentialReference, Ed25519Signer, Eip191Signer, Signer
from market_identity.credential_file import RETIRED_CREDENTIAL_VARIABLE
from typer.testing import CliRunner

import market_storefront.server as server
from market_storefront import lifecycle
from market_storefront.cli import app as cli
from market_storefront.domain_runtime import (
    build_vm_storefront_domain,
    build_vm_storefront_registry,
)
from market_storefront.utils import config as storefront_config
from market_storefront.utils import sqlite_client as sqlite_module
from market_storefront.utils.migrations import migrate_storefront_database
from tests._settings_overrides import replaced_setting
from tests.credential_files import credential_file
from tests.integration.test_degraded_startup import (
    _CHAINS,
    _CONFIGURATION,
    _ADMIN_SEED,
    _SEED,
    ADMIN,
    SIGNER,
    _Chain,
    _principal,
)
from tests.loopback import serving

_OPERATOR_SEED = b"\x91" * 32
_OPERATOR = Ed25519Signer(_OPERATOR_SEED)
_OTHER_STOREFRONT = Ed25519Signer(b"\x92" * 32)
_UNBOUND = Ed25519Signer(b"\x93" * 32)
_EIP191_OPERATOR_KEY = bytes.fromhex("94" * 32)
_EIP191_OPERATOR = Eip191Signer(_EIP191_OPERATOR_KEY)
#: Nothing listens on the discard port, so a request sent there is refused.
_NOTHING_LISTENS = "http://127.0.0.1:9"

runner = CliRunner()


def _administrators(**subjects: tuple[Signer, ...]) -> dict:
    return {
        subject: {"principals": [_principal(signer) for signer in signers]}
        for subject, signers in subjects.items()
    }


def _operator_key(directory: Path, seed: bytes) -> str:
    """An operator's key file, owner-only in an owner-only directory, as the
    secret-file provider requires."""
    keys = directory / "operator"
    keys.mkdir(mode=0o700, exist_ok=True)
    path = Path(credential_file(keys, seed))
    path.chmod(0o600)
    return str(path)


def _eip191_operator_key(directory: Path) -> str:
    """An EIP-191 operator key file, hexadecimal, owner-only in an owner-only
    directory."""
    keys = directory / "operator"
    keys.mkdir(mode=0o700, exist_ok=True)
    path = keys / "administrator.eip191"
    path.write_text(_EIP191_OPERATOR_KEY.hex() + "\n", encoding="utf-8")
    path.chmod(0o600)
    return str(path)


def _operator_mode(path: str, scheme: str = "ed25519"):
    return replaced_setting(
        "administrator",
        {"scheme": scheme, "credential": {"provider": "secret_file.v1", "locator": path}},
    )


@pytest.fixture
def storefront(tmp_path, monkeypatch):
    """Serves the storefront on a loopback port, as often as a test restarts it,
    over one migrated database, configured with the administrators each start
    names; yields its URL."""
    for variable in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(variable, raising=False)
        monkeypatch.delenv(variable.lower(), raising=False)
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)
    db_path = str(tmp_path / "storefront.db")
    migrate_storefront_database(db_path)
    credential = credential_file(tmp_path, _SEED)

    @contextmanager
    def start(administrators: dict):
        # Each start is a fresh process's: no loop is left registered and no
        # database client is held from the last.
        asyncio.run(lifecycle.reset_for_tests())
        monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
        chain = _Chain()
        app = server.build_vm_storefront_app(
            registry=build_vm_storefront_registry(build_vm_storefront_domain()),
            seams=server.VmCompositionSeams(
                alkahest_client_constructor=chain.constructor,
                alkahest_json_rpc=chain.rpc,
            ),
        )
        configuration = {
            **_CONFIGURATION,
            "db_path": db_path,
            "identity": {
                **_CONFIGURATION["identity"],
                "credential_file": credential,
                "administrators": administrators,
            },
        }
        with ExitStack() as stack:
            for key, value in configuration.items():
                stack.enter_context(replaced_setting(key, value))
            stack.enter_context(patch.dict(storefront_config.CHAINS, _CHAINS, clear=True))
            yield stack.enter_context(serving(app))
        asyncio.run(lifecycle.reset_for_tests())

    return start


def _status(base_url: str):
    return runner.invoke(cli, ["status", "--storefront-url", base_url])


def test_an_operator_key_pinned_under_its_own_subject_administers(storefront, tmp_path):
    """Spec scenarios "An operator's pinned key administers from its own
    machine" and "An operator reads the whole status": the storefront admits the
    operator's signature, the answer verifies as the configured storefront's, and
    ``status`` prints every field of it."""
    key = _operator_key(tmp_path, _OPERATOR_SEED)
    with storefront(_administrators(operator=(ADMIN,), alice=(_OPERATOR,))) as base_url:
        with _operator_mode(key):
            listed = runner.invoke(cli, ["pool-override", "list", "--storefront-url", base_url])
            status = _status(base_url)

    assert listed.exit_code == 0, listed.output
    assert status.exit_code == 0, status.output
    printed = json.loads(status.stdout)
    assert printed["identity"] == {"inactive_configured": []}
    assert {"status", "checks", "paused", "lifecycle", "time"} <= printed.keys()


def test_an_operator_lists_and_approves_publication_with_its_own_key(storefront, tmp_path):
    """The approval commands sign with the operator's credential: the storefront
    admits them. Its one site answers nothing, so a derivation key nothing
    derives is refused as unavailable, naming that site."""
    key = _operator_key(tmp_path, _OPERATOR_SEED)
    with storefront(_administrators(operator=(ADMIN,), alice=(_OPERATOR,))) as base_url:
        with _operator_mode(key):
            listed = runner.invoke(
                cli, ["publish", "approvals", "--storefront-url", base_url]
            )
            refused = runner.invoke(cli, [
                "publish", "--storefront-url", base_url, "approve",
                "storefront-derivation.v1:" + "0" * 62, "--terms", "sha256:" + "0" * 64,
                "--epoch", "0",
            ])

    assert listed.exit_code == 0, listed.output
    assert json.loads(listed.stdout)["mode"] == "automatic"
    assert refused.exit_code == 1, refused.output
    assert "Refused: candidate_unavailable, retryable" in refused.output
    assert "failed site default: site_projection_unknown" in refused.output


def test_an_eip191_operator_key_administers_in_the_scheme_its_configuration_states(
    storefront, tmp_path
):
    """Spec scenario "An operator's EIP-191 key administers": the key signs in
    the scheme ``[Administrator] scheme`` states."""
    key = _eip191_operator_key(tmp_path)
    with storefront(_administrators(operator=(ADMIN,), alice=(_EIP191_OPERATOR,))) as base_url:
        with _operator_mode(key, "eip191"):
            result = _status(base_url)

    assert result.exit_code == 0, result.output


def test_an_operator_credential_that_cannot_be_loaded_is_refused_before_any_request(
    tmp_path,
):
    """A missing key file is refused naming the reference's fingerprint, before
    the command sends anything to the URL, at which nothing answers."""
    absent = str(tmp_path / "operator" / "absent.key")
    with replaced_setting("identity", _CONFIGURATION["identity"]), _operator_mode(absent):
        result = _status(_NOTHING_LISTENS)

    assert result.exit_code == 2, result.output
    assert "[Administrator.credential]" in result.output
    assert CredentialReference(provider="secret_file.v1", locator=absent).fingerprint in (
        result.output
    )
    assert absent not in result.output
    assert "no storefront answered" not in result.output


def test_an_operator_key_not_pinned_is_refused(storefront, tmp_path):
    """Spec scenario "An operator's key is not pinned": a signed 403, and the
    command exits 1 with the storefront's refusal."""
    key = _operator_key(tmp_path, _OPERATOR_SEED)
    with storefront(_administrators(operator=(ADMIN,))) as base_url:
        with _operator_mode(key):
            result = _status(base_url)

    assert result.exit_code == 1
    assert "403" in result.output


def test_a_configuration_naming_another_storefront_is_refused_as_misaddressed(
    storefront, tmp_path
):
    """Spec scenario "The configuration names another storefront's principal":
    the request's audience is the principal the operator's configuration pins,
    which is not this storefront's, so the storefront refuses it with a 421;
    its answer is signed by its own principal, not the one pinned, so the CLI
    refuses to read the answer's code rather than trust it. The command is a
    read, so the scenario's "nothing is changed" is not what this shows."""
    key = _operator_key(tmp_path, _OPERATOR_SEED)
    with storefront(_administrators(operator=(ADMIN,), alice=(_OPERATOR,))) as base_url:
        other = {
            **_CONFIGURATION["identity"],
            "principal": _principal(_OTHER_STOREFRONT),
        }
        with _operator_mode(key), replaced_setting("identity", other):
            result = _status(base_url)

    assert result.exit_code == 1
    assert "HTTP 421" in result.output
    assert "wrong_principal" in result.output


def test_in_the_pod_with_no_operator_credential_it_signs_as_the_storefront(storefront):
    """Spec scenario "In-pod use is unchanged": with no ``[Administrator]`` the
    command signs as the storefront from its credential file, admitted where the
    storefront's own principal is pinned as an administrator."""
    with storefront(_administrators(operator=(ADMIN,), storefront=(SIGNER,))) as base_url:
        result = _status(base_url)

    assert result.exit_code == 0, result.output


@pytest.mark.parametrize(
    "command",
    [
        ["publish", "--abort-all", "--storefront-url", _NOTHING_LISTENS],
        [
            "escrow", "claim", "listing-1", "--escrow-uid", "0x01",
            "--fulfillment-uid", "0x02", "--storefront-url", _NOTHING_LISTENS,
        ],
        [
            "escrow", "refund", "listing-1", "--buyer", "0x" + "00" * 20,
            "--buyer-scheme", "ed25519", "--buyer-identifier", _principal(ADMIN)["identifier"],
            "--storefront-url", _NOTHING_LISTENS,
        ],
        ["settlement", "contact", "redeliver", "--obligation-ref", "0xREF"],
    ],
    ids=["publish-abort-all", "escrow-claim", "escrow-refund", "contact-redeliver"],
)
def test_a_seller_command_refuses_in_operator_mode_before_any_request(
    tmp_path, monkeypatch, command
):
    """Spec scenario "A seller command runs in operator mode", for each seller
    command: it refuses,
    naming itself and that it runs in the storefront's pod, before it sends
    anything -- its storefront URL is one nothing answers at, and the contact
    re-delivery opens no database."""
    key = _operator_key(tmp_path, _OPERATOR_SEED)
    # No database client is held from an earlier test, so one opened here would
    # create the absent file.
    monkeypatch.setattr(sqlite_module, "_sqlite_client", None)
    with ExitStack() as stack:
        for name, value in _CONFIGURATION.items():
            stack.enter_context(replaced_setting(name, value))
        stack.enter_context(replaced_setting("db_path", str(tmp_path / "absent.db")))
        stack.enter_context(_operator_mode(key))
        result = runner.invoke(cli, command)

    assert result.exit_code == 2, result.output
    in_pod = "market-storefront " + " ".join(
        part for part in command if not part.startswith(("listing-", "0x", "http"))
    ).split(" --")[0]
    assert in_pod in result.output
    assert "storefront's pod" in result.output
    assert "no storefront answered" not in result.output
    assert not (tmp_path / "absent.db").exists()


def test_create_key_generates_into_a_file_and_refuses_an_existing_one(tmp_path):
    """Spec scenarios "An operator generates a key" and "An operator generates a
    key over an existing one"."""
    directory = tmp_path / "operator"
    directory.mkdir(mode=0o700)
    path = directory / "administrator.key"
    command = ["administrator", "create-key", "--reference", f"secret_file.v1:{path}"]

    created = runner.invoke(cli, command)
    secret = path.read_text(encoding="utf-8")
    again = runner.invoke(cli, command)

    assert created.exit_code == 0, created.output
    printed = json.loads(created.stdout)
    assert printed["administrator"] == {"principals": [printed["principal"]]}
    assert secret.strip() not in created.output
    assert again.exit_code == 2
    assert "already exists" in again.output
    assert path.read_text(encoding="utf-8") == secret


def test_create_key_refuses_the_environment_provider(monkeypatch):
    """Spec scenario "An operator generates a key into an environment
    variable"."""
    monkeypatch.delenv("ARKHAI_OPERATOR_KEY", raising=False)

    result = runner.invoke(
        cli, ["administrator", "create-key", "--reference", "environment.v1:ARKHAI_OPERATOR_KEY"]
    )

    assert result.exit_code == 2
    assert "environment.v1" in result.output
    assert "read-only" in result.output


def test_status_lists_an_inactive_configured_principal(storefront, tmp_path):
    """Spec scenario "An operator reads an inactive configured principal": a
    second person's key named under the existing subject is never bound. The
    operator signs with ADMIN's key, the subject's principal already bound."""
    with storefront(_administrators(operator=(ADMIN,))):
        pass
    key = _operator_key(tmp_path, _ADMIN_SEED)
    with storefront(_administrators(operator=(ADMIN, _UNBOUND))) as base_url:
        with _operator_mode(key):
            result = _status(base_url)

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["identity"] == {
        "inactive_configured": [
            {
                "authority": "storefront.administrator",
                "subject": "operator",
                "principal": _principal(_UNBOUND),
                "cause": "never_bound",
            }
        ]
    }
