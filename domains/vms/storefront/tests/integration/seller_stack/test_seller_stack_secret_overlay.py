"""The VM seller stack's storefront reads the secret overlay ``compose/seller.yml`` mounts.

The stack's ``seller-storefront`` service runs alone, with its volume's init
container and without the provisioning service, from the storefront image
``SELLER_STACK_IMAGE`` names (see ``conftest.py``). Its public
configuration, credential and secret overlay are files this test writes, each
mounted where the stack mounts it, the overlay through ``SELLER_SECRETS_FILE``.
Every dependency the configuration names — the registry, the provisioning site,
the chain — is a loopback port nothing listens on inside the container, so the
storefront starts degraded and nothing but the storefront answers. Its signed
system status, read through the typed client signed as the administrator its
configuration lists, names the connection the overlay's
``[StorefrontConnection.installed]`` marker holds: the marker reached the
storefront only through the mounted overlay. A ``SELLER_SECRETS_FILE`` naming no
file refuses the start and creates nothing at that path.

The seller-private directory a command writes in is proven as the stack's header
documents it: the directory is owned by the image's user at mode 0700, and a
one-off ``run`` of the service mounts it writable and writes the overlay, the
operation's backup and its state record through the library's own write
functions. All three persist on the host, and the running storefront reads the
replaced overlay once restarted. A container running as root hands the directory
to the image's user and back, as the seller's ``sudo chown`` does.

A test override replaces only the image, and what a test host cannot give the
stack: the published port, bound to a loopback port Compose chooses, and the
optional ZeroTier device and capabilities, which the entrypoint does without. It
starts no VM.

Every key here is generated for the run, and every principal derives from one; no
value is used on any network.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import secrets
import subprocess
from pathlib import Path

import httpx
import pytest
from market_identity import Ed25519Signer, TrustedIdentitySet
from storefront_client import StorefrontClient, StorefrontClientError

from tests.credential_files import credential_file

pytestmark = pytest.mark.asyncio

REPO_ROOT = Path(__file__).resolve().parents[6]
STACK = REPO_ROOT / "compose/seller.yml"
SERVICE = "seller-storefront"
#: Inside the container nothing listens on the discard port, so every
#: connection the storefront makes to a dependency is refused.
_REFUSED = "http://127.0.0.1:9"
#: How long the storefront may take to answer its health route after start.
_STARTUP_SECONDS = 120.0


def _principal(signer: Ed25519Signer) -> str:
    identity = signer.identity.model_dump(mode="json")
    return f'{{ scheme = "{identity["scheme"]}", identifier = "{identity["identifier"]}" }}'


def _public_configuration(*, storefront: Ed25519Signer, admin: Ed25519Signer) -> str:
    """``config.seller.toml``'s shape, its dependencies all refused."""
    registry, site = Ed25519Signer(secrets.token_bytes(32)), Ed25519Signer(secrets.token_bytes(32))
    return f"""
agent_id = "seller_overlay"
port = 8001
base_url = "http://seller-storefront:8001/"
db_path = "./src/market_storefront/data/storefront/agent.db"
log_file_path = "./logs/seller.log"

[[storefront_domains]]
contribution = "vms"
offering_mode = "vm"
domain_identity = "compute.v1"
contract_version = "1.0"

[Identity]
credential_file = "/var/run/secrets/arkhai/storefront-identity/credential"
principal = {_principal(storefront)}

[Identity.administrators.operator]
principals = [{_principal(admin)}]

[Identity.service_peers.provisioning_default]
role = "service"
site_id = "default"
principals = [{_principal(site)}]

[registry]
urls = ["{_REFUSED}"]
discovery_timeout = 1.0

[registry.authorities."{_REFUSED}"]
authority = "registry"
principals = [{_principal(registry)}]

[Settlement]
schema_version = 1
priority = ["alkahest.v1"]

[Settlement.alkahest]
enabled = true

[Chains.base_sepolia]
chain_id = 84532
rpc_url = "ws://127.0.0.1:9"

[capacity.sites]
default = "{_REFUSED}"

[provisioning]
service_url = "{_REFUSED}"
"""


def _overlay(connection: str) -> str:
    """The secret overlay: a wallet key and the installed connection's marker."""
    token = secrets.token_hex(16)
    return f"""
[Wallet]
private_key = "0x{secrets.token_hex(32)}"

[registry.auth]
"{_REFUSED}" = "{token}"

[StorefrontConnection.installed]
connection = "{connection}"
case = "introductions"
owns = [
  {{ setting = 'registry.auth."{_REFUSED}"', sha256 = "{hashlib.sha256(token.encode()).hexdigest()}" }},
]
"""


def _override(path: Path, image: str) -> Path:
    path.write_text(
        f"""services:
  {SERVICE}-data-init:
    image: {image}
  {SERVICE}:
    image: {image}
    ports: !override
      - "127.0.0.1::8001"
    cap_add: !reset []
    devices: !reset []
""",
        encoding="utf-8",
    )
    return path


class _Stack:
    """``compose/seller.yml`` under a project of its own, with the files it mounts."""

    def __init__(
        self, directory: Path, *, image: str, secrets_file: Path, stack: Path = STACK
    ) -> None:
        self.project = f"seller-overlay-{secrets.token_hex(4)}"
        seed = secrets.token_bytes(32)
        self.storefront = Ed25519Signer(seed)
        self.admin = Ed25519Signer(secrets.token_bytes(32))
        config = directory / "config.seller.toml"
        config.write_text(
            _public_configuration(storefront=self.storefront, admin=self.admin),
            encoding="utf-8",
        )
        credential = credential_file(directory, seed)
        # The provisioning service is never started, but Compose reads every
        # variable the file requires before it starts any service.
        unused = directory / "unused"
        unused.write_text("", encoding="utf-8")
        self.files = [
            "-f", str(stack), "-f", str(_override(directory / "override.yml", image)),
        ]
        self.env = {
            **{key: value for key, value in os.environ.items() if not key.startswith("SELLER_")},
            "SELLER_CONFIG_PATH": str(config),
            "SELLER_IDENTITY_CREDENTIAL_FILE": credential,
            "SELLER_SECRETS_FILE": str(secrets_file),
            "SELLER_SSH_PRIVKEY": str(unused),
            "SELLER_HOST_DEFINITIONS": str(unused),
            "SELLER_PROVISIONING_IDENTITY_CREDENTIAL_FILE": str(unused),
            "SELLER_IDENTITY_SCHEME": "ed25519",
            "SELLER_IDENTITY_IDENTIFIER": self.storefront.identity.identifier,
            "SELLER_PROVISIONING_IDENTITY_SCHEME": "ed25519",
            "SELLER_PROVISIONING_IDENTITY_IDENTIFIER": "unused",
            "SELLER_PROVISIONING_ADMIN_IDENTITY_SCHEME": "ed25519",
            "SELLER_PROVISIONING_ADMIN_IDENTITY_IDENTIFIER": "unused",
        }

    def compose(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["docker", "compose", "-p", self.project, *self.files, *arguments],
            cwd=REPO_ROOT, env=self.env, capture_output=True, text=True,
        )

    def up(self) -> subprocess.CompletedProcess[str]:
        # The storefront and its volume's init container; provisioning stays down.
        return self.compose("up", "-d", SERVICE)

    def exited(self) -> bool:
        state = self.compose("ps", "--all", "--format", "{{.State}}", SERVICE).stdout
        return state.strip() not in ("", "running", "created", "restarting")

    def logs(self) -> str:
        return self.compose("logs", "--no-color", SERVICE).stdout

    def down(self) -> None:
        self.compose("down", "-v", "--remove-orphans")

    def admin_client(self) -> StorefrontClient:
        published = self.compose("port", SERVICE, "8001")
        assert published.returncode == 0, published.stderr
        return StorefrontClient(
            f"http://{published.stdout.strip()}",
            signer=self.admin,
            caller_role="admin",
            expected_publishers=TrustedIdentitySet(identities=(self.storefront.identity,)),
        )


async def _answering(stack: _Stack, client: StorefrontClient) -> None:
    """Returns once the storefront answers its health route, bounded by its startup."""
    deadline = asyncio.get_running_loop().time() + _STARTUP_SECONDS
    while True:
        try:
            await client.get_health()
            return
        except (httpx.HTTPError, StorefrontClientError):
            if stack.exited() or asyncio.get_running_loop().time() > deadline:
                pytest.fail(f"the storefront never answered; its log:\n{stack.logs()}")
            await asyncio.sleep(1.0)


async def test_the_stack_storefront_reports_the_connection_its_mounted_overlay_installs(
    tmp_path, seller_stack_image
):
    connection = f"sc_{secrets.token_hex(8)}"
    overlay = tmp_path / "storefront.secrets.toml"
    overlay.write_text(_overlay(connection), encoding="utf-8")
    overlay.chmod(0o644)  # read by the container's own user
    stack = _Stack(tmp_path, image=seller_stack_image, secrets_file=overlay)
    try:
        started = stack.up()
        assert started.returncode == 0, started.stderr
        async with stack.admin_client() as admin:
            await _answering(stack, admin)
            status = await admin.get_system_status()
    finally:
        stack.down()

    assert status.storefront_connection == connection


#: The image's appuser, which owns the seller-private directory.
_APPUSER = 1000

#: Runs inside a one-off container of the service: the library's input check, its
#: overlay write with the operation's backup, and its state record, over the
#: directory mounted at /secrets.
_WRITE = """
import sys
from pathlib import Path

from core_storefront.connection.inputs import check_connection_inputs
from core_storefront.connection.overlay import (
    merge_connection_values, read_overlay, write_overlay,
)
from core_storefront.connection.settings import ConnectionValues
from core_storefront.connection.state import (
    ConnectionState, create_state_record, state_record_path,
)

connection, registry, key = sys.argv[1:]
overlay = Path("/secrets/storefront.secrets.toml")
check_connection_inputs(
    config=Path("/etc/arkhai/storefront.toml"),
    secrets_file=overlay,
    credential=Path("/var/run/secrets/arkhai/storefront-identity/credential"),
)
values = ConnectionValues(
    connection=connection, case="introductions", registry_keys={registry: key}
)
snapshot = read_overlay(overlay)
write_overlay(
    snapshot, merge_connection_values(snapshot.content, values, overlay), connection
)
create_state_record(
    state_record_path(overlay),
    ConnectionState(
        connection=connection,
        service_origin="https://connect.example.test",
        environment="prod",
        case="introductions",
        registries=("arkhai",),
        phase="started",
    ),
)
"""


def _as_root(image: str, directory: Path, *command: str) -> str:
    """``command`` run as root over ``directory``, mounted at /private."""
    result = subprocess.run(
        [
            "docker", "run", "--rm", "--user", "0:0", "--entrypoint", command[0],
            "-v", f"{directory}:/private", image, *command[1:],
        ],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


async def _reported_connection(stack: _Stack) -> str | None:
    async with stack.admin_client() as admin:
        await _answering(stack, admin)
        return (await admin.get_system_status()).storefront_connection


async def test_a_one_off_run_writes_the_private_directory_and_a_restart_reads_it(
    tmp_path, seller_stack_image
):
    installed, replacement = f"sc_{secrets.token_hex(8)}", f"sc_{secrets.token_hex(8)}"
    private = tmp_path / "seller-secrets"
    private.mkdir(mode=0o700)
    overlay = private / "storefront.secrets.toml"
    original = _overlay(installed)
    overlay.write_text(original, encoding="utf-8")
    overlay.chmod(0o600)
    stack = _Stack(tmp_path, image=seller_stack_image, secrets_file=overlay)
    host_owner = f"{os.getuid()}:{os.getgid()}"
    try:
        _as_root(seller_stack_image, private, "chown", "-R", f"{_APPUSER}:{_APPUSER}", "/private")
        started = stack.up()
        assert started.returncode == 0, started.stderr
        assert await _reported_connection(stack) == installed

        written = stack.compose(
            "run", "--rm", "--no-deps", "-T", "-v", f"{private}:/secrets",
            "--entrypoint", "python", SERVICE,
            "-c", _WRITE, replacement, _REFUSED, secrets.token_hex(16),
        )
        assert written.returncode == 0, written.stderr

        kept = _as_root(
            seller_stack_image, private, "stat", "-c", "%n %u %a",
            "/private",
            "/private/storefront.secrets.toml",
            f"/private/storefront.secrets.toml.{replacement}.bak",
            "/private/storefront.secrets.toml.connection.json",
        )
        assert kept.splitlines() == [
            f"/private {_APPUSER} 700",
            f"/private/storefront.secrets.toml {_APPUSER} 600",
            f"/private/storefront.secrets.toml.{replacement}.bak {_APPUSER} 600",
            f"/private/storefront.secrets.toml.connection.json {_APPUSER} 600",
        ]
        assert _as_root(
            seller_stack_image, private,
            "cat", f"/private/storefront.secrets.toml.{replacement}.bak",
        ) == original

        restarted = stack.compose("restart", SERVICE)
        assert restarted.returncode == 0, restarted.stderr
        assert await _reported_connection(stack) == replacement
    finally:
        stack.down()
        _as_root(seller_stack_image, private, "chown", "-R", host_owner, "/private")


async def test_a_secrets_file_naming_no_file_refuses_the_start_and_creates_nothing(
    tmp_path, seller_stack_image
):
    missing = tmp_path / "storefront.secrets.toml"
    stack = _Stack(tmp_path, image=seller_stack_image, secrets_file=missing)
    try:
        started = stack.up()
    finally:
        stack.down()

    assert started.returncode != 0
    assert str(missing) in started.stderr
    assert not missing.exists()
