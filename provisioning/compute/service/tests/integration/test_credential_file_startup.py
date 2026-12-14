"""The service signs with the credential its ``identity.credential_file`` names.

The composition root is started in a process of its own, configured through the
loader's environment layer against a migrated file-backed SQLite database, so
its startup steps resolve the signer from the file as a deployment's do rather
than from the harness's injected identity. Started from its file, it runs its
whole lifespan and answers an administrator's signed read through the typed
client, the response verifying under its configured principal. A file holding
another key refuses its start, naming the file and the principal; the retired
variable still set refuses it naming ``credential_file``; neither prints the
credential.

External boundary: file-backed SQLite and a credential file in a temp
directory, the mock profile's runners; no network I/O.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path

from market_identity import Ed25519Signer
from sqlalchemy import create_engine

from compute_provisioning_service.db.database import migrate_database

_SERVICE_SEED = b"\x31" * 32
_SERVICE = Ed25519Signer(_SERVICE_SEED)
_STOREFRONT = Ed25519Signer(b"\x32" * 32)
_ADMIN_SEED = b"\x33" * 32
_ADMIN = Ed25519Signer(_ADMIN_SEED)

# Runs the application's lifespan, then reads the signed system health as the
# administrator, the client verifying the response under the service principal.
# "lifespan-started" is printed only once every startup step has run, so its
# absence shows a refusal came at startup, not at the first request.
_START_AND_READ = """
import asyncio, sys
import httpx
from market_identity import Ed25519Signer, Identity, TrustedIdentitySet
from compute_provisioning_client import ComputeProvisioningClient
from compute_provisioning_service.main import api, app

async def main():
    admin = Ed25519Signer(bytes.fromhex(sys.argv[1]))
    service = Identity(scheme="ed25519", identifier=sys.argv[2])
    async with api.router.lifespan_context(api):
        print("lifespan-started", flush=True)
        async with ComputeProvisioningClient(
            "http://provisioning",
            signer=admin,
            caller_role="admin",
            expected_authorities=TrustedIdentitySet(identities=(service,)),
            transport=httpx.ASGITransport(app=app),
        ) as client:
            health = await client.get_system_health()
    print("verified-health:" + health.status)

asyncio.run(main())
"""


def _encoded(seed: bytes) -> str:
    return base64.urlsafe_b64encode(seed).rstrip(b"=").decode()


def _start(tmp_path: Path, credential_seed: bytes, **environment: str) -> subprocess.CompletedProcess:
    database = tmp_path / "provisioning.db"
    engine = create_engine(f"sqlite:///{database}")
    migrate_database(engine)
    engine.dispose()
    credential_file = tmp_path / "provisioning.credential"
    credential_file.write_text(_encoded(credential_seed) + "\n", encoding="utf-8")
    env = {
        name: value
        for name, value in os.environ.items()
        if name != "ARKHAI_IDENTITY_CREDENTIAL"
    }
    env.update(
        {
            "PROVISIONING_DATABASE_URL": f"sqlite:///{database}",
            "PROVISIONING_IDENTITY__SCHEME": "ed25519",
            "PROVISIONING_IDENTITY__IDENTIFIER": _SERVICE.identity.identifier,
            "PROVISIONING_IDENTITY__CREDENTIAL_FILE": str(credential_file),
            "PROVISIONING_STOREFRONT_IDENTITY__SCHEME": "ed25519",
            "PROVISIONING_STOREFRONT_IDENTITY__IDENTIFIER": _STOREFRONT.identity.identifier,
            "PROVISIONING_ADMIN_IDENTITY__SCHEME": "ed25519",
            "PROVISIONING_ADMIN_IDENTITY__IDENTIFIER": _ADMIN.identity.identifier,
            "PROVISIONING_STOREFRONT_SITE_ID": "default",
        }
    )
    env.update(environment)
    return subprocess.run(
        [
            sys.executable,
            "-c",
            _START_AND_READ,
            _ADMIN_SEED.hex(),
            _SERVICE.identity.identifier,
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        cwd=tmp_path,
    )


def test_a_service_started_from_its_credential_file_signs_as_its_principal(tmp_path):
    started = _start(tmp_path, _SERVICE_SEED)

    assert started.returncode == 0, started.stderr
    assert started.stdout.strip().splitlines()[-1] == "verified-health:ok"
    assert _encoded(_SERVICE_SEED) not in started.stdout + started.stderr


def test_a_credential_file_holding_another_key_refuses_the_start(tmp_path):
    other = b"\x34" * 32

    started = _start(tmp_path, other)

    assert started.returncode != 0
    assert "holds the credential of another principal" in started.stderr
    assert _SERVICE.identity.identifier in started.stderr
    assert "lifespan-started" not in started.stdout
    assert _encoded(other) not in started.stdout + started.stderr


def test_the_retired_variable_still_set_refuses_the_start_naming_its_setting(tmp_path):
    started = _start(
        tmp_path, _SERVICE_SEED, ARKHAI_IDENTITY_CREDENTIAL=_encoded(_SERVICE_SEED)
    )

    assert started.returncode != 0
    assert (
        "RetiredSettingsError: ARKHAI_IDENTITY_CREDENTIAL is retired: move the "
        "credential into a file and name its path in the 'credential_file' setting"
    ) in started.stderr
    assert "lifespan-started" not in started.stdout
    assert _encoded(_SERVICE_SEED) not in started.stdout + started.stderr
