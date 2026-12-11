"""Render each end-to-end lane's stack, and the full local stack, with Compose."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tomllib

import pytest
import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
DOUBLE_FIXTURES = REPO_ROOT / "tools/payments-lane-double/fixtures"
LANE_CA = REPO_ROOT / "tools/lane-double-controls/tls/lane-ca.pem"
REGISTRY_PROFILES = REPO_ROOT / "dev-env/registry"

# Each stack: its compose project and its files, in the order e2e-tests/Makefile
# layers them. No stack reads an environment file.
STACKS = {
    "vm": (
        "simple-market-service",
        (
            "compose.vms.yml",
            "compose.vms-local.yml",
            "compose.payments-double.yml",
            "compose.vms-lane.yml",
        ),
    ),
    "apicredits": (
        "simple-market-apicredits",
        (
            "compose.apicredits.yml",
            "compose.apicredits-local.yml",
            "compose.payments-double.yml",
            "compose.apicredits-lane.yml",
        ),
    ),
    "inference": (
        "simple-market-inference",
        (
            "compose.inference.yml",
            "compose.inference-local.yml",
            "compose.payments-double.yml",
            "compose.inference-lane.yml",
        ),
    ),
    "bare-metal": (
        "simple-market-bare-metal",
        (
            "compose.bare-metal.yml",
            "compose.dev.yml",
            "compose.payments-double.yml",
            "compose.bare-metal-local.yml",
        ),
    ),
    "full": (
        "simple-market-full",
        (
            "docker-compose.yml",
            "compose.vms-local.yml",
            "compose.apicredits-local.yml",
            "compose.inference-local.yml",
        ),
    ),
}

# Each base file, which composes topology alone.
BASE_FILES = (
    "compose.vms.yml",
    "compose.apicredits.yml",
    "compose.inference.yml",
    "compose.bare-metal.yml",
    "docker-compose.yml",
)

API_CREDIT_SERVICES = {
    "api-credits-registry",
    "credits-service",
    "credits-storefront",
    "sample-app",
    "credits-buyer-cli",
}

INFERENCE_SERVICES = {
    "inference-registry",
    "inference-service",
    "inference-gateway",
    "inference-storefront",
    "model-stub",
    "inference-buyer-cli",
}

VM_SERVICES = {"registry", "registry-b", "bob-storefront", "alice-storefront", "provisioning"}

# Names a storefront would read a provisioning mode under; none may reach one.
PROVISIONING_MODE_NAMES = {
    "ARKHAI_PROVISIONING_MODE",
    "MOCK_PROVISIONING_SUCCESS",
    "PROVISIONING_MODE",
}

def _compose() -> list[str]:
    binary = os.environ.get("E2E_COMPOSE_BINARY")
    command = [binary] if binary else ["docker", "compose"]
    if not shutil.which(command[0]):
        pytest.skip("Docker Compose is required for deployment rendering")
    return command


def _render_files(
    project: str,
    files: tuple[str, ...],
    mode: str | None = None,
    *,
    profiles: tuple[str, ...] = (),
    environment: dict[str, str] | None = None,
) -> dict:
    """Render ``files`` from the repository root with no environment file; the
    one variable the stacks read, PROVISIONING_MODE, is ``mode`` or unset, and
    ``environment`` adds a run's own variables."""
    env = dict(os.environ)
    env.pop("PROVISIONING_MODE", None)
    if mode is not None:
        env["PROVISIONING_MODE"] = mode
    env.update(environment or {})
    command = [*_compose(), "-p", project, "--profile", "buyer"]
    for profile in profiles:
        command += ["--profile", profile]
    for name in files:
        command += ["-f", name]
    result = subprocess.run(
        [*command, "config", "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _render(stack: str, mode: str | None = None) -> dict:
    project, files = STACKS[stack]
    return _render_files(project, files, mode)


def _mounts(service: dict) -> dict[str, str]:
    return {v["target"]: v["source"] for v in service.get("volumes", [])}


def test_the_vm_lane_composes_no_api_credit_service() -> None:
    services = set(_render("vm")["services"])
    assert {"registry", "registry-b", "bob-storefront", "alice-storefront"} <= services
    assert {"provisioning", "alice-provisioning", "buyer-cli", "anvil"} <= services
    assert not services & API_CREDIT_SERVICES
    assert not services & INFERENCE_SERVICES
    assert "compute-registry" not in services


def test_the_api_credit_lane_composes_its_own_compute_registry() -> None:
    services = _render("apicredits")["services"]
    assert set(services) == API_CREDIT_SERVICES | {
        "anvil", "compute-registry", "payments-double", "mediation-double",
    }
    registry = services["compute-registry"]
    environment = registry["environment"]
    assert environment["CONFIG_DIRECTORY"] == "/etc/arkhai/registry"
    assert environment["ACTIVE_PROFILES"] == "compute-registry,introduction-custody,payments-lane"
    # Reached on the lane's network only.
    assert not registry.get("ports")
    mounts = _mounts(registry)
    assert mounts["/etc/arkhai/registry"] == str(REGISTRY_PROFILES)
    assert mounts["/run/secrets/arkhai/registry-identity/credential"] == str(
        REPO_ROOT / "dev-env/identities/registry-a.eip191"
    )
    # Without its wallet key the storefront publishes and negotiates but cannot
    # settle; the key is in its secret overlay, not its environment.
    storefront = services["credits-storefront"]
    assert not {
        name for name in storefront.get("environment") or {} if "PRIVATE_KEY" in name
    }
    assert _mounts(storefront)["/etc/arkhai/storefront.secrets.toml"] == str(
        REPO_ROOT / "dev-env/identities/api-credits.storefront.secrets.toml"
    )


def test_the_inference_lane_composes_its_own_compute_and_api_credit_registries() -> None:
    services = _render("inference")["services"]
    assert set(services) == INFERENCE_SERVICES | {
        "anvil", "compute-registry", "api-credits-registry", "payments-double", "mediation-double",
    }
    assert not set(services) & (VM_SERVICES | API_CREDIT_SERVICES - {"api-credits-registry"})
    for name, profile, credential in (
        ("compute-registry", "compute-registry", "registry-a.eip191"),
        ("api-credits-registry", "api-credits-registry", "api-credits-registry.ed25519"),
    ):
        registry = services[name]
        environment = registry["environment"]
        assert environment["ACTIVE_PROFILES"] == f"{profile},introduction-custody,payments-lane"
        # The descriptor names the registry's address on the lane's network.
        assert environment.get("REGISTRY_DESCRIPTOR_BASE_URL", f"http://{name}:8080") == f"http://{name}:8080"
        assert not registry.get("ports")
        mounts = _mounts(registry)
        assert mounts["/etc/arkhai/registry"] == str(REGISTRY_PROFILES)
        assert mounts["/run/secrets/arkhai/registry-identity/credential"] == str(
            REPO_ROOT / "dev-env/identities" / credential
        )
    assert (
        services["inference-registry"]["environment"]["ACTIVE_PROFILES"]
        == "inference-registry,payments-lane"
    )
    double = services["mediation-double"]
    assert not double.get("ports")
    assert double["depends_on"]["payments-double"]["condition"] == "service_healthy"
    # Without its wallet key the storefront publishes and negotiates but cannot
    # settle; the key is in its secret overlay, not its environment.
    storefront = services["inference-storefront"]
    assert not {
        name for name in storefront.get("environment") or {} if "PRIVATE_KEY" in name
    }
    assert _mounts(storefront)["/etc/arkhai/storefront.secrets.toml"] == str(
        REPO_ROOT / "dev-env/identities/inference.storefront.secrets.toml"
    )


def test_the_gateway_fronts_the_stub_unless_the_vllm_upstream_is_named() -> None:
    project, files = STACKS["inference"]
    default = _render_files(project, files)["services"]
    assert "model-server" not in default
    gateway = default["inference-gateway"]["environment"]
    assert gateway["INFERENCE_GATEWAY_UPSTREAM_BASE_URL"] == "http://model-stub:8000/v1"

    vllm = _render_files(
        project, files, profiles=("vllm",),
        environment={"INFERENCE_MODEL_BASE_URL": "http://model-server:8000/v1"},
    )["services"]
    command = vllm["model-server"]["command"]
    # Served under the seeded card's model name, so the listing still describes it.
    assert command[command.index("--served-model-name") + 1] == "stub-instruct"
    gateway = vllm["inference-gateway"]["environment"]
    assert gateway["INFERENCE_GATEWAY_UPSTREAM_BASE_URL"] == "http://model-server:8000/v1"


def test_only_the_inference_lane_runs_its_service_gateway_and_storefront_on_injected_time() -> None:
    """The lane sets the service's and the gateway's source in their
    environment, trusts its operator as the service's `admin`, gives the gateway
    its control token, and mounts the storefront's lane configuration; the full
    local stack does none of it, so its gateway serves no time control."""
    lane, full = _render("inference")["services"], _render("full")["services"]
    storefront = "/etc/arkhai/storefront.toml"
    profiles = REPO_ROOT / "domains/inference/storefront"

    assert lane["inference-service"]["environment"]["INFERENCE_TIME__SOURCE"] == "injected"
    assert lane["inference-gateway"]["environment"]["INFERENCE_GATEWAY_TIME_SOURCE"] == "injected"
    assert lane["inference-gateway"]["environment"]["INFERENCE_GATEWAY_CONTROL_TOKEN"]
    assert '"admin"' in lane["inference-service"]["environment"]["INFERENCE_TRUSTED_PRINCIPALS"]
    assert _mounts(lane["inference-storefront"])[storefront] == str(
        profiles / "storefront.inference.lane.toml")

    assert "INFERENCE_TIME__SOURCE" not in full["inference-service"]["environment"]
    assert not {name for name in full["inference-gateway"]["environment"]
                if name.endswith(("_TIME_SOURCE", "_CONTROL_TOKEN"))}
    assert '"admin"' not in full["inference-service"]["environment"]["INFERENCE_TRUSTED_PRINCIPALS"]
    assert _mounts(full["inference-storefront"])[storefront] == str(
        profiles / "storefront.inference.toml")
    # The model stub has no time source in either stack.
    for services in (lane, full):
        assert not {name for name in services["model-stub"].get("environment") or {}
                    if "TIME" in name}


def test_only_the_api_credit_lane_runs_the_sample_app_with_no_verify_cache() -> None:
    """The lane's scenario makes one request after a top-up and expects it
    served, which holds whatever the top-up's duration only if the gate
    re-verifies every request; the local stack keeps its short cache."""
    lane = _render("apicredits")["services"]["sample-app"]["environment"]
    full = _render("full")["services"]["sample-app"]["environment"]
    assert lane["APICREDITS_MIDDLEWARE_VERIFY_TTL_SECONDS"] == "0"
    assert full["APICREDITS_MIDDLEWARE_VERIFY_TTL_SECONDS"] == "3"


def test_the_full_stack_has_one_chain_and_no_lane_registry() -> None:
    model = _render("full")
    services = set(model["services"])
    assert API_CREDIT_SERVICES <= services
    assert INFERENCE_SERVICES <= services
    registries = [name for name, service in model["services"].items()
                  if service.get("image") == "arkhai:registry"]
    assert sorted(registries) == ["api-credits-registry", "inference-registry", "registry", "registry-b"]
    assert {"registry", "bob-storefront", "alice-storefront"} <= services
    assert "compute-registry" not in services
    assert [name for name, service in model["services"].items()
            if service.get("container_name") == "anvil"] == ["anvil"]


@pytest.mark.parametrize("mode, last", [(None, "mock"), ("mock", "mock"), ("real", "real")])
@pytest.mark.parametrize("stack", ["vm", "full"])
def test_vm_provisioning_takes_its_site_profile_then_the_run_mode(
    stack: str, mode: str | None, last: str
) -> None:
    services = _render(stack, mode)["services"]
    for name, site in (("provisioning", "vms-bob-site"), ("alice-provisioning", "vms-alice-site")):
        environment = services[name]["environment"]
        assert environment["CONFIG_DIRECTORY"] == "/app/config"
        # The lane's injected time is its own profile, between the site's and
        # the run's mode; the full local stack never loads it.
        lane = "lane-time," if stack == "vm" else ""
        assert environment["ACTIVE_PROFILES"] == f"docker,{site},{lane}{last}"
        assert ("/app/config/config-lane-time.yml" in _mounts(services[name])) == bool(lane)
        assert not {key for key in environment if key.startswith("PROVISIONING_")} - {
            "PROVISIONING_DATABASE_URL", "PROVISIONING_STOREFRONT_URL",
        }, name


def test_the_full_local_stack_runs_wall_time() -> None:
    """Only the lanes inject time: the full local stack loads no lane profile,
    mounts no lane configuration, and states no injected source."""
    for name, service in _render("full")["services"].items():
        environment = service.get("environment") or {}
        assert "injected" not in environment.values(), name
        assert "lane-time" not in environment.get("ACTIVE_PROFILES", ""), name
        assert "payments-lane" not in environment.get("ACTIVE_PROFILES", ""), name
        assert not [source for source in _mounts(service).values()
                    if source.endswith((".lane.toml", "config-lane-time.yml"))], name


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_no_storefront_carries_a_provisioning_mode(stack: str) -> None:
    services = _render(stack)["services"]
    storefronts = [name for name in services if "storefront" in name]
    assert storefronts
    for name in storefronts:
        assert not set(services[name].get("environment") or {}) & PROVISIONING_MODE_NAMES, name


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_no_storefront_reads_a_secret_from_its_environment(stack: str) -> None:
    """A storefront's environment carries its configuration directory and its
    signing credential, kept from the loader; every secret setting is in its
    mounted secret overlay."""
    services = _render(stack)["services"]
    for name, service in services.items():
        if "storefront" not in name:
            continue
        environment = set(service.get("environment") or {})
        assert environment <= {"XDG_CONFIG_HOME", "PYTHONPATH", "ARKHAI_IDENTITY_CREDENTIAL"}, name
        assert "/etc/arkhai/storefront.secrets.toml" in _mounts(service), name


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
    services = _render(stack)["services"]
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
    services = _render(stack)["services"]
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
    services = _render(stack)["services"]
    storefront_name, configuration, settlement, registries = PAYMENT_LANES[stack]
    double = services["payments-double"]
    assert double["image"] == "arkhai:payments-lane-double"
    assert not double.get("ports")

    storefront = services[storefront_name]
    assert storefront["depends_on"]["payments-double"]["condition"] == "service_healthy"
    mounts = _mounts(storefront)
    assert mounts["/etc/arkhai/storefront.toml"] == str(REPO_ROOT / configuration)
    payments = tomllib.loads((REPO_ROOT / configuration).read_text(encoding="utf-8"))[settlement][
        "arkhai_payments"
    ]
    assert mounts[payments["ca_bundle_path"]] == str(LANE_CA)

    for name in registries:
        environment = services[name]["environment"]
        assert environment["CONFIG_DIRECTORY"] == "/etc/arkhai/registry", name
        assert environment["ACTIVE_PROFILES"].split(",")[-1] == "payments-lane", name
        assert _mounts(services[name])["/etc/arkhai/registry"] == str(REGISTRY_PROFILES), name


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_only_the_vm_lane_registries_trust_the_account_double(stack: str) -> None:
    """Both VM lane registries load the profile pinning the account double as an
    account issuer; no other stack's registry does."""
    services = _render(stack)["services"]
    for name, service in services.items():
        profiles = (service.get("environment") or {}).get("ACTIVE_PROFILES", "").split(",")
        expected = stack == "vm" and name in ("registry", "registry-b")
        assert ("account-lane" in profiles) == expected, (stack, name)


def test_the_full_stack_runs_no_payments_double() -> None:
    services = _render("full")["services"]
    assert "payments-double" not in services
    assert "mediation-double" not in services
    for name, configuration in (
        ("bob-storefront", "domains/vms/storefront/storefront.bob.toml"),
        ("credits-storefront", "domains/apicredits/storefront/storefront.credits.toml"),
    ):
        mounts = _mounts(services[name])
        assert mounts["/etc/arkhai/storefront.toml"] == str(REPO_ROOT / configuration), name
        assert str(LANE_CA) not in mounts.values(), name
    for name in ("registry", "registry-b", "api-credits-registry"):
        assert "payments-lane" not in services[name]["environment"]["ACTIVE_PROFILES"], name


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
    services = _render_files("simple-market-base", (files,))["services"]
    for name, service in services.items():
        environment = service.get("environment") or {}
        assert "ARKHAI_IDENTITY_CREDENTIAL" not in environment, name
        assert not {key for key in environment if key.startswith("REGISTRY_AUTHORITY")}, name
        for source in _mounts(service).values():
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


def test_the_inference_lane_target_names_only_its_files() -> None:
    """The inference lane brings its stack up from its Compose files with no
    environment file, layers the lane doubles its registries recommend, and runs
    the runner under the shared lane profile and its own."""
    produced = _dry_run("test-e2e-inference")
    assert produced.returncode == 0, produced.stderr
    assert "--env-file" not in produced.stdout
    assert "-f compose.payments-double.yml -f compose.inference-lane.yml" in produced.stdout
    assert ": test-buyer-machine " in produced.stdout
    assert "RUNNER_PROFILES=docker,payments-lane,inference-lane" in produced.stdout
    for operation in ("down", "logs"):
        stopped = _dry_run(f"e2e-inference-{operation}")
        assert stopped.returncode == 0, stopped.stderr
        assert "docker compose -p simple-market-inference" in stopped.stdout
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


@pytest.mark.parametrize(
    ("stack", "authority", "variable", "document"),
    [
        ("inference", "inference-service", "INFERENCE_ROUTE_DEFINITIONS_PATH", "domains/inference/routes.inference.lane.yaml"),
        ("full", "inference-service", "INFERENCE_ROUTE_DEFINITIONS_PATH", "domains/inference/routes.inference.yaml"),
        ("apicredits", "credits-service", "APICREDITS_ROUTE_DEFINITIONS_PATH", "domains/apicredits/routes.credits.yaml"),
        ("full", "credits-service", "APICREDITS_ROUTE_DEFINITIONS_PATH", "domains/apicredits/routes.credits.yaml"),
    ],
)
def test_each_api_family_authority_applies_the_route_document_its_stack_mounts(
    stack: str, authority: str, variable: str, document: str
) -> None:
    service = _render(stack)["services"][authority]

    path = service["environment"][variable]
    assert _mounts(service)[path] == str(REPO_ROOT / document)


@pytest.mark.parametrize(
    ("stack", "storefront", "authority"),
    [
        ("inference", "inference-storefront", "inference-service"),
        ("full", "inference-storefront", "inference-service"),
        ("apicredits", "credits-storefront", "credits-service"),
        ("full", "credits-storefront", "credits-service"),
    ],
)
def test_each_api_family_storefront_starts_once_its_authority_is_healthy(
    stack: str, storefront: str, authority: str
) -> None:
    """An authority reports healthy only once it has applied its routes, so a
    storefront started before then would derive from none."""
    services = _render(stack)["services"]

    assert services[storefront]["depends_on"][authority]["condition"] == "service_healthy"
