"""Hold every value a stack's committed files restate to the file it restates.

The development stacks take their configuration from committed overlays,
registry and site profiles, and secret overlays, and several of those restate a
value whose source is another file: a registry's, site's or storefront's pinned
identity, the key file its stack mounts that signs as it; a storefront's payments key, the payments double's
fixtures; the lanes' recommended dispute authority and each compute lane
storefront's credential toward it, the mediation double's fixture; the VM lane
registries' account issuer, the account double's fixture; a CA bundle path, where its overlay binds
the lane CA. Each test here fails naming both sides when one drifts. Every value
involved is a public development value, never for a public network.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tomllib

from market_identity import create_signer
import pytest
import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
DOUBLE_FIXTURES = REPO_ROOT / "tools/payments-lane-double/fixtures"
MEDIATION_AUTHORITY = REPO_ROOT / "tools/mediation-lane-double/fixtures/authority.toml"
ACCOUNT_DOUBLE_FIXTURE = REPO_ROOT / "tools/account-lane-double/fixtures/service.toml"
# The mediation double's fixture keys a registry recommends: the authority's
# identity, params and advertisement. The rest are the double's own seeds and
# tokens.
RECOMMENDED_KEYS = ("interface", "origin", "account", "record_key", "params", "advertisement")
# The keys binding a dispute credential to its authority's identity.
IDENTITY_KEYS = ("interface", "origin", "account", "record_key")
IDENTITIES = REPO_ROOT / "dev-env/identities"
REGISTRY_PROFILES = REPO_ROOT / "dev-env/registry"
# The secret profile carrying introduction custody's public development keyset,
# which each stack's registries layer.
CUSTODY_PROFILE = "introduction-custody"
RUNNER_PINS = REPO_ROOT / "e2e-tests/config/config-docker.yml"
LANE_CA = REPO_ROOT / "tools/lane-double-controls/tls/lane-ca.pem"

# Each stack's files, in the order e2e-tests/Makefile layers them.
STACKS = {
    "vm": ("compose.vms.yml", "compose.vms-local.yml", "compose.payments-double.yml",
           "compose.vms-lane.yml"),
    "apicredits": ("compose.apicredits.yml", "compose.apicredits-local.yml",
                   "compose.payments-double.yml", "compose.apicredits-lane.yml"),
    "bare-metal": ("compose.bare-metal.yml", "compose.dev.yml", "compose.payments-double.yml",
                   "compose.bare-metal-local.yml"),
    "full": ("docker-compose.yml", "compose.vms-local.yml", "compose.apicredits-local.yml"),
}
# Every overlay, which alone may bind a committed development file.
OVERLAYS = (
    "compose.vms-local.yml", "compose.vms-lane.yml", "compose.apicredits-local.yml",
    "compose.apicredits-lane.yml", "compose.bare-metal-local.yml", "compose.payments-double.yml",
)
# The Git-ignored buyer runtime directories, which a buyer service's operator
# creates before running it; every other bind source is committed.
RUNTIME_DIRECTORY = "./.e2e-buyer/"
REGISTRY_CREDENTIAL = "/run/secrets/arkhai/registry-identity/credential"


def _render(stack: str) -> dict:
    binary = os.environ.get("E2E_COMPOSE_BINARY")
    command = [binary] if binary else ["docker", "compose"]
    if not shutil.which(command[0]):
        # CI's packaging job sets COMPOSE_REQUIRED=1, where a skip is a failure.
        if os.environ.get("COMPOSE_REQUIRED") == "1":
            pytest.fail("Docker Compose is required for deployment rendering")
        pytest.skip("Docker Compose is required for deployment rendering")
    for name in STACKS[stack]:
        command += ["-f", name]
    # Each stack is read as its committed files give it, not as a lane run's mode
    # or a release candidate's image suffix would.
    env = {key: value for key, value in os.environ.items()
           if key not in ("PROVISIONING_MODE", "IMAGE_SUFFIX")}
    result = subprocess.run(
        [*command, "-p", f"values-{stack}", "--profile", "buyer", "config", "--format", "json"],
        cwd=REPO_ROOT, capture_output=True, text=True, env=env,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["services"]


def _mounts(service: dict) -> dict[str, str]:
    return {v["target"]: v["source"] for v in service.get("volumes", [])}


def _dotenv(path: Path) -> dict[str, str]:
    """A registry profile as its dotenv reader takes it: ``KEY=value`` lines,
    a value's surrounding quotes removed, comments and blank lines skipped."""
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def _toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _identity(scheme: str, credential: str) -> dict[str, str]:
    signed = create_signer(scheme, credential.strip()).identity
    return {"scheme": str(getattr(signed.scheme, "value", signed.scheme)), "identifier": signed.identifier}


def _same_identity(stated: dict, derived: dict) -> bool:
    # An eip191 address is compared case-insensitively, as its verifier does.
    if stated["scheme"] != derived["scheme"]:
        return False
    if stated["scheme"] == "eip191":
        return stated["identifier"].lower() == derived["identifier"].lower()
    return stated["identifier"] == derived["identifier"]


# --- registry profiles ---------------------------------------------------------


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_each_registry_profile_pins_the_credential_its_registry_mounts(stack: str) -> None:
    registries = {
        name: service for name, service in _render(stack).items()
        if service["image"] == "arkhai:registry"
    }
    assert registries
    for name, service in registries.items():
        environment = service["environment"]
        assert environment["CONFIG_DIRECTORY"] == "/etc/arkhai/registry", name
        directory = Path(_mounts(service)["/etc/arkhai/registry"])
        assert directory == REGISTRY_PROFILES, name
        profiles = environment["ACTIVE_PROFILES"].split(",")
        files = [directory / f"config-{profile}.env" for profile in profiles]
        assert all(path.is_file() for path in files), (name, profiles)
        own = _dotenv(files[0])
        assert own["REGISTRY_AUTHORITY_CREDENTIAL_FILE"] == REGISTRY_CREDENTIAL, name
        credential = Path(_mounts(service)[REGISTRY_CREDENTIAL]).read_text(encoding="utf-8")
        stated = {
            "scheme": own["REGISTRY_AUTHORITY_SCHEME"],
            "identifier": own["REGISTRY_AUTHORITY_IDENTIFIER"],
        }
        derived = _identity(stated["scheme"], credential)
        assert _same_identity(stated, derived), (name, files[0].name, stated, derived)


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_each_registry_offers_rfqs_over_the_development_keyset_its_profiles_carry(stack: str) -> None:
    """Every registry of every stack loads profiles turning RFQs on, among them
    the committed secret profile carrying introduction custody's keyset, a Tink
    JSON keyset; the stack mounts nothing for it."""
    registries = {
        name: service for name, service in _render(stack).items()
        if service["image"] == "arkhai:registry"
    }
    assert registries
    for name, service in registries.items():
        profiles = service["environment"]["ACTIVE_PROFILES"].split(",")
        assert CUSTODY_PROFILE in profiles, name
        assert not any("custody" in target for target in _mounts(service)), name
        settings: dict[str, str] = {}
        for profile in profiles:
            settings |= _dotenv(REGISTRY_PROFILES / f"config-{profile}.env")
        assert settings["REGISTRY_RFQS_ENABLED"] == "true", name
        keyset = json.loads(settings["REGISTRY_INTRODUCTION_CUSTODY_KEYSET"])
        assert isinstance(keyset["primaryKeyId"], int) and keyset["key"], name


def test_the_private_registry_bootstrap_key_is_the_one_its_clients_hold() -> None:
    """registry-b seeds its bootstrap key, which Bob publishes with, the
    development buyer discovers with, and the test runner reads with."""
    seeded = _dotenv(REGISTRY_PROFILES / "config-registry-b.env")["REGISTRY_BOOTSTRAP_API_KEY"]
    url = "http://registry-b:8080"
    held = {
        "bob.storefront.secrets.toml": _toml(IDENTITIES / "bob.storefront.secrets.toml")[
            "registry"]["auth"][url],
        "buyer.config.toml": _toml(IDENTITIES / "buyer.config.toml")["registry"]["auth"][url],
        "config-docker.yml": yaml.safe_load(RUNNER_PINS.read_text(encoding="utf-8"))[
            "registry"]["bootstrap_api_key"],
    }
    assert held == dict.fromkeys(held, seeded)


def test_the_lane_profile_recommends_the_mediation_double() -> None:
    recommended = _dotenv(REGISTRY_PROFILES / "config-payments-lane.env")
    authority = _toml(MEDIATION_AUTHORITY)
    # Beside the recommendation, the lanes' injected time, which the full local
    # stack, never loading this profile, does not run.
    assert set(recommended) == {"REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES",
                                "TIME_SOURCE"}
    assert recommended["TIME_SOURCE"] == "injected"
    assert json.loads(recommended["REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES"]) == [
        {key: authority[key] for key in RECOMMENDED_KEYS}
    ]


def test_the_account_lane_profile_pins_the_account_double_s_issuer_and_key() -> None:
    pinned = _dotenv(REGISTRY_PROFILES / "config-account-lane.env")
    fixture = _toml(ACCOUNT_DOUBLE_FIXTURE)
    assert set(pinned) == {"REGISTRY_ACCOUNT_ISSUERS"}
    # The audience is the market's resource, which every account certificate names.
    assert json.loads(pinned["REGISTRY_ACCOUNT_ISSUERS"]) == [{
        "issuer": fixture["issuer"],
        "audience": "urn:arkhai:market",
        "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": fixture["signing_kid"],
                  "x": fixture["signing_key_x"]}],
    }]


def test_the_mediation_double_acts_at_the_payments_double_as_the_authority_account() -> None:
    """The mediation double extends, stops, reverses and lifts with the token the
    payments double gives the authority's account."""
    authority = _toml(MEDIATION_AUTHORITY)
    at_payments = _toml(DOUBLE_FIXTURES / "accounts.toml")["accounts"]["dispute_authority"]
    assert at_payments == {"account": authority["account"], "token": authority["payments_token"]}


# --- provisioning site profiles ------------------------------------------------

# Each provisioning service, the runner's settings section that pins it, and the
# keys of that section naming its own signer and its administrator.
_SITE_PINS = {
    "provisioning": ("provisioning", "authority", "admin"),
    "alice-provisioning": ("alice_provisioning", "authority", "admin"),
    "bare-metal-provisioning": ("bare_metal_lane", "site_authority", "site_admin"),
}


def _site_profile(service: dict) -> dict:
    environment = service["environment"]
    site = environment["ACTIVE_PROFILES"].split(",")[1]
    path = _mounts(service)[f"{environment['CONFIG_DIRECTORY']}/config-{site}.yml"]
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


@pytest.mark.parametrize("stack", ["vm", "bare-metal", "full"])
def test_each_site_profile_pins_its_signer_and_the_runner_pins_the_same(stack: str) -> None:
    runner = yaml.safe_load(RUNNER_PINS.read_text(encoding="utf-8"))
    services = _render(stack)
    sites = [name for name in _SITE_PINS if name in services]
    assert sites
    for name in sites:
        service = services[name]
        profile = _site_profile(service)
        section, authority, admin = _SITE_PINS[name]
        pins = runner[section]
        # The site's own identity is the key of the credential file its profile
        # names, which the stack mounts there.
        derived = _identity(profile["identity"]["scheme"], _mounted_credential(service, profile["identity"]))
        assert _same_identity(profile["identity"], derived), (name, profile["identity"], derived)
        runner_authority = {
            "scheme": pins[f"{authority}_scheme"], "identifier": pins[f"{authority}_identifier"],
        }
        assert _same_identity(profile["identity"], runner_authority), name
        runner_admin = _identity(pins[f"{admin}_scheme"], pins[f"{admin}_credential"])
        assert _same_identity(profile["admin_identity"], runner_admin), name
        if section == "bare_metal_lane":
            assert profile["storefront_site_id"] == pins["site_id"]
            assert _same_identity(
                profile["storefront_identity"],
                {"scheme": pins["storefront_scheme"], "identifier": pins["storefront_identifier"]},
            )


def _mounted_credential(service: dict, identity: dict) -> str:
    """The credential in the file ``identity``'s ``credential_file`` names, read
    from the committed file the service mounts there, as the service reads it."""
    source = _mounts(service).get(identity["credential_file"])
    assert source, (identity["credential_file"], _mounts(service))
    return Path(source).read_text(encoding="utf-8").strip()


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_each_storefront_credential_file_signs_as_its_configured_principal(stack: str) -> None:
    """Each storefront's configuration names its credential file, the stack
    mounts a committed key there, and that key signs as the configuration's
    principal; no storefront's environment sets the retired credential variable."""
    storefronts = {
        name: service for name, service in _render(stack).items()
        if "/etc/arkhai/storefront.toml" in _mounts(service)
    }
    assert storefronts
    for name, service in storefronts.items():
        configuration = {key.lower(): value for key, value in _toml(
            Path(_mounts(service)["/etc/arkhai/storefront.toml"])).items()}
        identity = configuration["identity"]
        principal = identity.get("principal") or {
            "scheme": identity["scheme"], "identifier": identity["identifier"],
        }
        derived = _identity(principal["scheme"], _mounted_credential(service, identity))
        assert _same_identity(principal, derived), (name, principal, derived)
        assert "ARKHAI_IDENTITY_CREDENTIAL" not in (service.get("environment") or {}), name


# --- storefront secret overlays and trust --------------------------------------

# Each storefront secret overlay holding the seller's payments key, and its
# settlement table's key.
_PAYMENTS_KEYS = {
    "bob.storefront.secrets.toml": "Settlement",
    "bare-metal.storefront.secrets.toml": "Settlement",
    "api-credits.storefront.secrets.toml": "settlement",
}


@pytest.mark.parametrize(("overlay", "settlement"), sorted(_PAYMENTS_KEYS.items()))
def test_each_secret_overlay_holds_the_double_seller_token(overlay: str, settlement: str) -> None:
    seller = _toml(DOUBLE_FIXTURES / "accounts.toml")["accounts"]["seller"]
    assert _toml(IDENTITIES / overlay)[settlement]["arkhai_payments"] == {
        "api_key": seller["token"]
    }


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_each_storefront_secret_overlay_fits_the_configuration_beside_it(stack: str) -> None:
    """A storefront loads its configuration and secret overlay merged, so the
    overlay's wallet key must sign as the configuration's wallet address, and a
    payments key there admits no other key form in the configuration, enabled or
    not, since the payments section refuses two."""
    storefronts = {
        name: _mounts(service) for name, service in _render(stack).items()
        if "/etc/arkhai/storefront.secrets.toml" in _mounts(service)
    }
    assert storefronts
    for name, mounts in storefronts.items():
        secrets = {key.lower(): value for key, value in _toml(
            Path(mounts["/etc/arkhai/storefront.secrets.toml"])).items()}
        configuration = {key.lower(): value for key, value in _toml(
            Path(mounts["/etc/arkhai/storefront.toml"])).items()}
        key = secrets.get("wallet", {}).get("private_key")
        if key:
            derived = _identity("eip191", key)["identifier"]
            assert configuration["wallet"]["address"].lower() == derived.lower(), name
        if secrets.get("settlement", {}).get("arkhai_payments", {}).get("api_key"):
            stated = configuration.get("settlement", {}).get("arkhai_payments", {})
            assert not {"api_key", "api_key_env", "development_auth"} & set(stated), name


# Each compute lane's payment storefront, by the secret overlay holding its
# dispute credential.
_DISPUTE_CREDENTIALS = {
    "bob.storefront.secrets.toml": ("vm", "bob-storefront"),
    "bare-metal.storefront.secrets.toml": ("bare-metal", "bare-metal-storefront"),
}


@pytest.mark.parametrize(("overlay", "lane"), sorted(_DISPUTE_CREDENTIALS.items()))
def test_each_compute_lane_dispute_credential_is_the_sellers_at_the_mediation_double(
    overlay: str, lane: tuple[str, str],
) -> None:
    """Each compute lane storefront's credential is bound to the mediation
    double's identity, holds the seller's token there, and trusts the lane CA
    where its lane mounts it."""
    stack, service = lane
    authority = _toml(MEDIATION_AUTHORITY)
    (credential,) = _toml(IDENTITIES / overlay)["DisputeCredential"]
    assert {key: credential[key] for key in IDENTITY_KEYS} == {
        key: authority[key] for key in IDENTITY_KEYS
    }
    assert credential["api_key"] == authority["accounts"]["seller"]["token"]
    assert "api_key_env" not in credential
    mounts = _mounts(_render(stack)[service])
    assert mounts.get(credential["ca_bundle_path"]) == str(LANE_CA), credential["ca_bundle_path"]


# Each lane's payment storefront, the configuration its overlay mounts, and its
# settlement table's key.
_LANE_STOREFRONTS = {
    "vm": ("bob-storefront", "Settlement"),
    "apicredits": ("credits-storefront", "settlement"),
    "bare-metal": ("bare-metal-storefront", "Settlement"),
}


@pytest.mark.parametrize("stack", sorted(_LANE_STOREFRONTS))
def test_each_lane_ca_bundle_path_is_where_its_overlay_binds_the_lane_ca(stack: str) -> None:
    name, settlement = _LANE_STOREFRONTS[stack]
    mounts = _mounts(_render(stack)[name])
    configuration = _toml(Path(mounts["/etc/arkhai/storefront.toml"]))
    payments = configuration[settlement]["arkhai_payments"]
    assert mounts.get(payments["ca_bundle_path"]) == str(LANE_CA), (name, payments["ca_bundle_path"])
    assert "api_key_env" not in payments
    assert "api_key" not in payments


# --- overlay binds -------------------------------------------------------------


@pytest.mark.parametrize("overlay", OVERLAYS)
def test_every_overlay_bind_names_a_committed_file(overlay: str) -> None:
    """Each overlay states its binds literally, relative to the repository root;
    every source but a buyer's runtime directory exists in the checkout."""
    services = yaml.safe_load((REPO_ROOT / overlay).read_text(encoding="utf-8"))["services"]
    for name, service in services.items():
        sources = [entry.split(":", 1)[0] for entry in service.get("volumes", [])]
        sources += list(service.get("env_file", []))
        for source in sources:
            assert "$" not in source, (overlay, name, source)
            if not source.startswith(("./", "core/")):
                continue  # a named volume
            if source.startswith(RUNTIME_DIRECTORY):
                continue
            assert (REPO_ROOT / source).exists(), (overlay, name, source)
