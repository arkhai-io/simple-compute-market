"""Render each end-to-end lane's stack, and the local VM run, with Compose."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tomllib

import pytest
import yaml

from compose_stacks import REPO_ROOT, STACKS, mounts, render, render_files

DOUBLE_FIXTURES = REPO_ROOT / "tools/payments-lane-double/fixtures"
LANE_CA = REPO_ROOT / "tools/lane-double-controls/tls/lane-ca.pem"
REGISTRY_PROFILES = REPO_ROOT / "dev-env/registry"

# Each base file, which composes topology alone.
BASE_FILES = ("compose.vms.yml", "compose.apicredits.yml", "compose.bare-metal.yml")

API_CREDIT_SERVICES = {
    "api-credits-registry",
    "credits-service",
    "credits-storefront",
    "sample-app",
    "credits-buyer-cli",
}


def test_the_vm_lane_composes_no_api_credit_service() -> None:
    services = set(render("vm")["services"])
    assert {"registry", "registry-b", "bob-storefront", "alice-storefront"} <= services
    assert {"provisioning", "alice-provisioning", "buyer-cli", "anvil"} <= services
    assert not services & API_CREDIT_SERVICES
    assert "compute-registry" not in services


def test_the_api_credit_lane_composes_its_own_compute_registry() -> None:
    services = render("apicredits")["services"]
    assert set(services) == API_CREDIT_SERVICES | {
        "anvil", "compute-registry", "payments-double", "mediation-double",
    }
    registry = services["compute-registry"]
    environment = registry["environment"]
    assert environment["CONFIG_DIRECTORY"] == "/etc/arkhai/registry"
    assert environment["ACTIVE_PROFILES"] == "compute-registry,introduction-custody,payments-lane"
    # Reached on the lane's network only.
    assert not registry.get("ports")
    registry_mounts = mounts(registry)
    assert registry_mounts["/etc/arkhai/registry"] == str(REGISTRY_PROFILES)
    assert registry_mounts["/run/secrets/arkhai/registry-identity/credential"] == str(
        REPO_ROOT / "dev-env/identities/registry-a.eip191"
    )
    # Without its wallet key the storefront publishes and negotiates but cannot
    # settle; the key is in its secret overlay.
    assert mounts(services["credits-storefront"])["/etc/arkhai/storefront.secrets.toml"] == str(
        REPO_ROOT / "dev-env/identities/api-credits.storefront.secrets.toml"
    )


def test_the_api_credit_lane_runs_the_sample_app_with_no_verify_cache() -> None:
    """The lane's scenario makes one request after a top-up and expects it
    served, which holds whatever the top-up's duration only if the gate
    re-verifies every request."""
    lane = render("apicredits")["services"]["sample-app"]["environment"]
    assert lane["APICREDITS_MIDDLEWARE_VERIFY_TTL_SECONDS"] == "0"


@pytest.mark.parametrize("mode, last", [(None, "mock"), ("mock", "mock"), ("real", "real")])
@pytest.mark.parametrize("stack", ["vm", "vm-local"])
def test_vm_provisioning_takes_its_site_profile_then_the_run_mode(
    stack: str, mode: str | None, last: str
) -> None:
    services = render(stack, mode)["services"]
    for name, site in (("provisioning", "vms-bob-site"), ("alice-provisioning", "vms-alice-site")):
        environment = services[name]["environment"]
        assert environment["CONFIG_DIRECTORY"] == "/app/config"
        # The lane's injected time is its own profile, between the site's and
        # the run's mode; the local run never loads it.
        lane = "lane-time," if stack == "vm" else ""
        assert environment["ACTIVE_PROFILES"] == f"docker,{site},{lane}{last}"
        assert ("/app/config/config-lane-time.yml" in mounts(services[name])) == bool(lane)


# Each lane's payment storefront, the configuration it mounts and its settlement
# table's key, and the registries its listings reach.
PAYMENT_LANES = {
    "vm": (
        "bob-storefront", "domains/vms/storefront/storefront.bob.lane.toml", "Settlement",
        ("registry", "registry-b"),
    ),
    "apicredits": (
        "credits-storefront", "domains/apicredits/storefront/storefront.credits.lane.toml",
        "settlement", ("api-credits-registry", "compute-registry"),
    ),
    "bare-metal": (
        "bare-metal-storefront", "domains/bare_metal/storefront/storefront.dev.toml",
        "Settlement", ("bare-metal-registry",),
    ),
}


@pytest.mark.parametrize("stack", sorted(PAYMENT_LANES))
def test_each_lane_runs_the_mediation_double_after_the_payments_double(stack: str) -> None:
    """The lane runs the mediation double with no host port, started once the
    payments double it extends at answers, and healthy only on a probe that
    trusts the lane CA alone."""
    services = render(stack)["services"]
    double = services["mediation-double"]
    assert double["image"] == "arkhai:mediation-lane-double"
    assert not double.get("ports")
    assert double["depends_on"]["payments-double"]["condition"] == "service_healthy"
    probe = double["healthcheck"]["test"]
    assert probe[probe.index("--cacert") + 1] == "/opt/mediation-lane-double/tls/lane-ca.pem"
    assert probe[-1] == "https://localhost:8443/health"


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_only_the_vm_lane_runs_the_account_double(stack: str) -> None:
    """The VM lane runs the account double on the lane's injected time, with no
    host port and healthy only on a probe that trusts the lane CA alone; no other
    stack runs it."""
    services = render(stack)["services"]
    if stack != "vm":
        assert "account-double" not in services
        return
    double = services["account-double"]
    assert double["image"] == "arkhai:account-lane-double"
    assert not double.get("ports")
    assert double["environment"]["ACCOUNT_LANE_DOUBLE_TIME_SOURCE"] == "injected"
    probe = double["healthcheck"]["test"]
    assert probe[probe.index("--cacert") + 1] == "/opt/account-lane-double/tls/lane-ca.pem"
    assert probe[-1] == "https://localhost:8443/health"


@pytest.mark.parametrize("stack", sorted(PAYMENT_LANES))
def test_each_lane_settles_against_its_payments_double(stack: str) -> None:
    """The lane runs the double with no host port; its payment storefront mounts
    its lane configuration and the lane CA at the path that configuration trusts;
    and its registries layer the lane profile recommending the mediation
    double."""
    services = render(stack)["services"]
    storefront_name, configuration, settlement, registries = PAYMENT_LANES[stack]
    double = services["payments-double"]
    assert double["image"] == "arkhai:payments-lane-double"
    assert not double.get("ports")

    storefront = services[storefront_name]
    assert storefront["depends_on"]["payments-double"]["condition"] == "service_healthy"
    storefront_mounts = mounts(storefront)
    assert storefront_mounts["/etc/arkhai/storefront.toml"] == str(REPO_ROOT / configuration)
    payments = tomllib.loads((REPO_ROOT / configuration).read_text(encoding="utf-8"))[settlement][
        "arkhai_payments"
    ]
    assert storefront_mounts[payments["ca_bundle_path"]] == str(LANE_CA)

    for name in registries:
        environment = services[name]["environment"]
        assert environment["CONFIG_DIRECTORY"] == "/etc/arkhai/registry", name
        assert environment["ACTIVE_PROFILES"].split(",")[-1] == "payments-lane", name
        assert mounts(services[name])["/etc/arkhai/registry"] == str(REGISTRY_PROFILES), name


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_only_the_vm_lane_registries_trust_the_account_double(stack: str) -> None:
    """Both VM lane registries load the profile pinning the account double as an
    account issuer; no other stack's registry does."""
    services = render(stack)["services"]
    for name, service in services.items():
        profiles = (service.get("environment") or {}).get("ACTIVE_PROFILES", "").split(",")
        expected = stack == "vm" and name in ("registry", "registry-b")
        assert ("account-lane" in profiles) == expected, (stack, name)


def test_the_local_vm_run_takes_wall_time_and_no_double() -> None:
    """Only the lanes inject time and settle against the doubles: the local run
    has VM's own services alone, loads no lane profile, mounts no lane
    configuration or CA, and states no injected source."""
    services = render("vm-local")["services"]
    assert not {name for name in services if name.endswith("-double")}
    assert not set(services) & API_CREDIT_SERVICES
    for name, service in services.items():
        environment = service.get("environment") or {}
        assert "injected" not in environment.values(), name
        assert not {"lane-time", "payments-lane", "account-lane"} & set(
            environment.get("ACTIVE_PROFILES", "").split(",")
        ), name
        assert not [source for source in mounts(service).values()
                    if source.endswith((".lane.toml", "config-lane-time.yml", LANE_CA.name))], name


# A bind of one of these is a deployment's own, which only an overlay may make.
_DEVELOPMENT_SOURCES = (
    REPO_ROOT / "dev-env",
    REPO_ROOT / "tools",
    REPO_ROOT / "kit",
    REPO_ROOT / "provisioning",
    REPO_ROOT / ".e2e-buyer",
)


@pytest.mark.parametrize("files", BASE_FILES)
def test_a_base_file_renders_alone_with_no_development_bind(files: str) -> None:
    """A base file needs no variable to render, and binds no credential,
    configuration file, profile or definition document: without an overlay its
    services have nothing to fall back on."""
    services = render_files("simple-market-base", (files,))["services"]
    for name, service in services.items():
        environment = service.get("environment") or {}
        assert "ARKHAI_IDENTITY_CREDENTIAL" not in environment, name
        assert not {key for key in environment if key.startswith("REGISTRY_AUTHORITY")}, name
        for source in mounts(service).values():
            path = Path(source)
            assert not any(path.is_relative_to(root) for root in _DEVELOPMENT_SOURCES), (name, source)
            assert path.suffix not in {".toml", ".env", ".eip191", ".ed25519"}, (name, source)


LANE_TARGETS = ("test-e2e-vm", "test-e2e-bare-metal", "test-e2e-apicredits")


def _dry_run(target: str, **variables: str) -> subprocess.CompletedProcess:
    """``make -n`` of an e2e-tests target: the commands it would run. A recipe
    line naming ``$(MAKE)`` runs even under ``-n``, so ``MAKE`` is the no-op
    ``:``, and a recursive call is printed, never made."""
    env = {key: value for key, value in os.environ.items() if key != "PROVISIONING_MODE"}
    return subprocess.run(
        ["make", "-n", "-s", "--no-print-directory", "-C", "e2e-tests", target, "MAKE=:",
         *(f"{name}={value}" for name, value in variables.items())],
        cwd=REPO_ROOT, capture_output=True, text=True, env=env,
    )


@pytest.mark.parametrize("target", LANE_TARGETS)
def test_an_unknown_provisioning_mode_fails_a_lane_target(target: str) -> None:
    produced = _dry_run(target, PROVISIONING_MODE="hosted")
    assert produced.returncode != 0
    assert "PROVISIONING_MODE must be mock or real" in produced.stderr


@pytest.mark.parametrize("target", LANE_TARGETS)
def test_a_lane_target_names_only_its_files_and_runner_profiles(target: str) -> None:
    """A lane brings its stack up from its Compose files alone, with no
    environment file, and runs the runner under its committed profiles."""
    lane = target.removeprefix("test-e2e-")
    produced = _dry_run(target)
    assert produced.returncode == 0, produced.stderr
    assert "--env-file" not in produced.stdout
    profiles = f"RUNNER_PROFILES=docker,payments-lane,{lane.replace('vm', 'vms')}-lane"
    assert ": test-buyer-machine " in produced.stdout and profiles in produced.stdout
    for operation in ("down", "logs"):
        stopped = _dry_run(f"e2e-{lane}-{operation}")
        assert stopped.returncode == 0, stopped.stderr
        assert "docker compose -p simple-market-" in stopped.stdout
        assert "--env-file" not in stopped.stdout


def test_the_runner_reads_its_profiles_and_the_lane_ca_where_they_name_it() -> None:
    """test-buyer-machine selects the profiles it is given, and mounts the lane
    CA at the path the shared profile's payments and mediation sections both
    trust."""
    profile = yaml.safe_load(
        (REPO_ROOT / "e2e-tests/config/config-payments-lane.yml").read_text(encoding="utf-8")
    )
    produced = _dry_run("test-buyer-machine", RUNNER_PROFILES="docker,payments-lane,vms-lane")
    assert produced.returncode == 0, produced.stderr
    assert "-e ACTIVE_PROFILES=docker,payments-lane,vms-lane " in produced.stdout
    assert profile["mediation"]["ca_bundle_path"] == profile["payments"]["ca_bundle_path"]
    assert f"{LANE_CA}:{profile['payments']['ca_bundle_path']}:ro" in produced.stdout
    assert "--env-file" not in produced.stdout
    assert "-e ACTIVE_PROFILES=docker " in _dry_run("test-buyer-machine").stdout


def test_the_vm_lane_buyer_trusts_the_account_double_under_the_lane_ca_the_runner_mounts() -> None:
    """The VM lane runner's account section names the double's issuer and client,
    and trusts it under the lane CA at the path test-buyer-machine mounts it."""
    account = yaml.safe_load(
        (REPO_ROOT / "e2e-tests/config/config-vms-lane.yml").read_text(encoding="utf-8")
    )["account"]
    fixture = tomllib.loads(
        (REPO_ROOT / "tools/account-lane-double/fixtures/service.toml").read_text(encoding="utf-8")
    )
    assert (account["issuer"], account["client_id"], account["control_token"]) == (
        fixture["issuer"], fixture["client_id"], fixture["control_token"],
    )
    produced = _dry_run("test-buyer-machine", RUNNER_PROFILES="docker,payments-lane,vms-lane")
    assert produced.returncode == 0, produced.stderr
    assert f"{LANE_CA}:{account['ca_bundle_path']}:ro" in produced.stdout
