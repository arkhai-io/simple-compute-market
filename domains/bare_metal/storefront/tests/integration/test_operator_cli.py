"""`bare-metal-storefront` administers its storefront from an operator's machine.

Application integration: the storefront is the real app, served on a loopback
port with its lifespan, started from the configuration files a deployment
renders. The CLI then reads the files an operator keeps on their own machine --
the storefront's URL and principal, and the ``[Administrator.credential]``
reference to the operator's key -- and talks to it over HTTP.

Every principal here is a deterministic development fixture; never use one on
a public network.
"""

from __future__ import annotations

import base64
import json
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from core_storefront.identity_authority import SERVICE_PEER_AUTHORITY
from market_identity import CredentialReference, Ed25519Signer, Eip191Signer, Signer
from market_identity.credential_file import RETIRED_CREDENTIAL_VARIABLE
from typer.testing import CliRunner

from arkhai_bare_metal_storefront.cli import app as cli
from arkhai_bare_metal_storefront.domain_runtime import get_market_domain_contract
from arkhai_bare_metal_storefront.migrations import migrate_storefront_database
from arkhai_bare_metal_storefront.runtime import build_runtime_from_configuration
from arkhai_bare_metal_storefront.server import (
    build_bare_metal_storefront_app,
    build_bare_metal_storefront_registry,
)
from held_loops import held_loop_controller
from loopback import serving
from signed_sites import SignedSite, SignedSites
from storefront_configuration import (
    ADMIN,
    SELLER,
    SITE,
    publishable_configuration,
    write_configuration,
)

_OPERATOR_SEED = b"\x91" * 32
_OPERATOR = Ed25519Signer(_OPERATOR_SEED)
_OTHER_STOREFRONT = Eip191Signer(bytes.fromhex("92" * 32))
_UNBOUND_PEER = Eip191Signer(bytes.fromhex("93" * 32))
_EIP191_OPERATOR_KEY = bytes.fromhex("94" * 32)
_EIP191_OPERATOR = Eip191Signer(_EIP191_OPERATOR_KEY)
#: Nothing listens on the discard port, so a request sent there is refused.
_NOTHING_LISTENS = "http://127.0.0.1:9"

runner = CliRunner()


def _principal(signer: Signer) -> dict:
    return signer.identity.model_dump(mode="json")


def _administrators(**subjects: tuple[Signer, ...]) -> dict:
    return {
        subject: {"principals": [_principal(signer) for signer in signers]}
        for subject, signers in subjects.items()
    }


def _operator_key(directory: Path, *, scheme: str = "ed25519") -> str:
    """The operator's key file in ``scheme``'s encoding, owner-only in an
    owner-only directory, as the secret-file provider requires."""
    keys = directory / "keys"
    keys.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = keys / "administrator.key"
    if scheme == "eip191":
        encoded = _EIP191_OPERATOR_KEY.hex()
    else:
        encoded = base64.urlsafe_b64encode(_OPERATOR_SEED).rstrip(b"=").decode("ascii")
    path.write_text(encoded + "\n", encoding="utf-8")
    path.chmod(0o600)
    return str(path)


def _operator_machine(
    monkeypatch, directory: Path, base_url: str, *, principal: Signer = SELLER,
    credential: str | None = None, scheme: str = "ed25519",
) -> None:
    """Write the operator's ``storefront.toml`` and point the loader at it."""
    lines = [
        f'base_url = "{base_url}"',
        "",
        "[Identity.principal]",
        f'scheme = "{principal.identity.scheme.value}"',
        f'identifier = "{principal.identity.identifier}"',
    ]
    if credential is not None:
        lines += [
            "",
            "[Administrator]",
            f'scheme = "{scheme}"',
            "",
            "[Administrator.credential]",
            'provider = "secret_file.v1"',
            f'locator = "{credential}"',
        ]
    write_configuration(
        monkeypatch, directory, toml="\n".join(lines) + "\n", custody_keyset=None
    )


@pytest.fixture
def storefront(monkeypatch, tmp_path):
    """Serves the storefront on a loopback port, as often as a test restarts it,
    over one migrated database, its configuration naming the administrators
    and the site peer's principals each start gives; yields its URL."""
    monkeypatch.delenv(RETIRED_CREDENTIAL_VARIABLE, raising=False)
    database = tmp_path / "storefront.db"
    migrate_storefront_database(database)

    @contextmanager
    def start(administrators: dict, *, peer: tuple[Signer, ...] = (SITE,)):
        document = publishable_configuration(database)
        document["Identity"]["administrators"] = administrators
        document["Identity"]["service_peers"]["site_a_authority"]["principals"] = [
            _principal(signer) for signer in peer
        ]
        write_configuration(monkeypatch, tmp_path, document)
        sites = SignedSites({"site-a.test": SignedSite(SITE)})
        domain = get_market_domain_contract()
        app = build_bare_metal_storefront_app(
            registry=build_bare_metal_storefront_registry(domain=domain),
            runtime_factory=lambda: replace(
                build_runtime_from_configuration(domain=domain, site_clients=sites.factories()),
                loop_controller_factory=held_loop_controller,
            ),
        )
        with serving(app) as base_url:
            yield base_url

    return start


def _status(*flags: str):
    return runner.invoke(cli, ["status", *flags])


def test_an_operator_key_pinned_under_its_own_subject_administers(
    storefront, monkeypatch, tmp_path
):
    """Spec scenarios "An operator's pinned key administers from its own
    machine" and "An operator reads the whole status": the storefront admits the
    operator's signature, the answer verifies as the configured storefront's, and
    ``status`` prints every field of it, the bare-metal fields the canonical
    client does not name among them."""
    key = _operator_key(tmp_path / "laptop")
    with storefront(_administrators(operator=(ADMIN,), alice=(_OPERATOR,))) as base_url:
        _operator_machine(monkeypatch, tmp_path / "laptop", base_url, credential=key)
        listed = runner.invoke(cli, ["pool-override", "list"])
        status = _status()

    assert listed.exit_code == 0, listed.output
    assert json.loads(listed.stdout) == {"overrides": []}
    assert status.exit_code == 0, status.output
    printed = json.loads(status.stdout)
    assert printed["identity"] == {"inactive_configured": []}
    assert {"status", "checks", "lifecycle", "time", "principal", "sites"} <= printed.keys()


def test_an_eip191_operator_key_administers_in_the_scheme_its_configuration_states(
    storefront, monkeypatch, tmp_path
):
    """Spec scenario "An operator's EIP-191 key administers": the key signs in
    the scheme ``[Administrator] scheme`` states."""
    key = _operator_key(tmp_path / "laptop", scheme="eip191")
    with storefront(
        _administrators(operator=(ADMIN,), alice=(_EIP191_OPERATOR,))
    ) as base_url:
        _operator_machine(
            monkeypatch, tmp_path / "laptop", base_url, credential=key, scheme="eip191"
        )
        result = runner.invoke(cli, ["pool-override", "list"])

    assert result.exit_code == 0, result.output


def test_an_operator_key_not_pinned_is_refused(storefront, monkeypatch, tmp_path):
    """Spec scenario "An operator's key is not pinned": a signed 403, and the
    command exits 1 with the storefront's refusal."""
    key = _operator_key(tmp_path / "laptop")
    with storefront(_administrators(operator=(ADMIN,))) as base_url:
        _operator_machine(monkeypatch, tmp_path / "laptop", base_url, credential=key)
        result = _status()

    assert result.exit_code == 1
    assert "403" in result.output


def test_a_configuration_naming_another_storefront_is_refused_as_misaddressed(
    storefront, monkeypatch, tmp_path
):
    """Spec scenario "The configuration names another storefront's principal":
    the request's audience is the principal the operator's configuration pins,
    which is not this storefront's, so the storefront refuses it with a 421;
    its answer is signed by its own principal, not the one pinned, so the CLI
    refuses to read the answer's code rather than trust it. The command is a
    read, so the scenario's "nothing is changed" is not what this shows."""
    key = _operator_key(tmp_path / "laptop")
    with storefront(_administrators(operator=(ADMIN,), alice=(_OPERATOR,))) as base_url:
        _operator_machine(
            monkeypatch, tmp_path / "laptop", base_url,
            principal=_OTHER_STOREFRONT, credential=key,
        )
        result = _status()

    assert result.exit_code == 1
    assert "HTTP 421" in result.output
    assert "wrong_principal" in result.output


def test_in_the_pod_with_no_operator_credential_it_signs_as_the_storefront(storefront):
    """Spec scenario "In-pod use is unchanged": with no ``[Administrator]`` the
    command signs as the storefront from the credential file its configuration
    names, admitted where its own principal is pinned as an administrator."""
    with storefront(_administrators(operator=(ADMIN,), storefront=(SELLER,))) as base_url:
        result = _status("--storefront-url", base_url)

    assert result.exit_code == 0, result.output


def test_an_operator_credential_that_cannot_be_loaded_is_refused_before_any_request(
    monkeypatch, tmp_path
):
    """A missing key file is refused naming the reference's fingerprint, before
    the command sends anything to the URL, at which nothing answers."""
    absent = str(tmp_path / "laptop" / "keys" / "absent.key")
    _operator_machine(monkeypatch, tmp_path / "laptop", _NOTHING_LISTENS, credential=absent)

    result = _status()

    assert result.exit_code == 2, result.output
    assert "[Administrator.credential]" in result.output
    assert CredentialReference(provider="secret_file.v1", locator=absent).fingerprint in (
        result.output
    )
    assert absent not in result.output
    assert "no storefront answered" not in result.output


@pytest.mark.parametrize(
    ("command", "in_pod"),
    [
        (["publish", "--abort-all"], "bare-metal-storefront publish --abort-all"),
        (
            ["redeliver-introduction", "--obligation-ref", "0xREF"],
            "bare-metal-storefront redeliver-introduction",
        ),
    ],
    ids=["publish-abort-all", "redeliver-introduction"],
)
def test_a_seller_command_refuses_in_operator_mode_before_any_request(
    monkeypatch, tmp_path, command, in_pod
):
    """Spec scenario "A seller command runs in operator mode", for each seller
    command: it refuses, naming itself and that it runs in the storefront's pod,
    before it sends anything: its storefront URL is one nothing answers at."""
    key = _operator_key(tmp_path / "laptop")
    _operator_machine(monkeypatch, tmp_path / "laptop", _NOTHING_LISTENS, credential=key)

    result = runner.invoke(cli, command)

    assert result.exit_code == 2, result.output
    assert in_pod in result.output
    assert "storefront's pod" in result.output
    assert "no storefront answered" not in result.output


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


def test_status_lists_an_inactive_configured_principal(storefront, monkeypatch, tmp_path):
    """Spec scenario "An operator reads an inactive configured principal": on a
    bare-metal storefront, whose administrators are configuration alone, the
    durable subjects are its service peers, and a second principal configured
    under the seeded peer is never bound."""
    with storefront(_administrators(operator=(ADMIN,))):
        pass
    key = _operator_key(tmp_path / "laptop")
    with storefront(
        _administrators(operator=(ADMIN,), alice=(_OPERATOR,)), peer=(SITE, _UNBOUND_PEER)
    ) as base_url:
        _operator_machine(monkeypatch, tmp_path / "laptop", base_url, credential=key)
        result = _status()

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["identity"] == {
        "inactive_configured": [
            {
                "authority": SERVICE_PEER_AUTHORITY,
                "subject": "site_a_authority",
                "principal": _principal(_UNBOUND_PEER),
                "cause": "never_bound",
            }
        ]
    }


def test_an_operator_lists_and_approves_publication_with_its_own_key(
    storefront, monkeypatch, tmp_path
):
    """The approval commands sign with the operator's credential and the
    storefront admits them; a derivation key nothing derives is refused by its
    code."""
    key = _operator_key(tmp_path / "laptop")
    with storefront(_administrators(operator=(ADMIN,), alice=(_OPERATOR,))) as base_url:
        _operator_machine(monkeypatch, tmp_path / "laptop", base_url, credential=key)
        listed = runner.invoke(cli, ["publish", "approvals"])
        refused = runner.invoke(cli, [
            "publish", "approve",
            "storefront-derivation.v1:" + "0" * 62, "--terms", "sha256:" + "0" * 64,
            "--epoch", "0",
        ])

    assert listed.exit_code == 0, listed.output
    assert json.loads(listed.stdout)["mode"] == "automatic"
    assert refused.exit_code == 1, refused.output
    assert "Refused: candidate_unknown" in refused.output
