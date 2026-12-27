"""Render the API-credit stack with Compose and read what its services would do.

The credits service and the credits storefront hold one pair of databases: the
storefront's issued credentials refer to the service's keys and grants. Each
container runs its migration command before its application, and the
storefront starts only once the service is healthy, which the service is only
once its migration has succeeded and its application answers. So the service's
database migrates first, and a failed service migration leaves the storefront
not started and its database untouched.

The credits service takes its settings from its committed profiles, so its
container's environment only selects which of them load.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

STACKS = {
    # The base topology with no overlay, which binds no profile.
    "base": ("compose.apicredits.yml",),
    # The documented bring-up: the base topology and its development overlay.
    "operator": ("compose.apicredits.yml", "compose.apicredits-local.yml"),
    # The files the API-credit lane composes (e2e-tests/Makefile).
    "lane": (
        "compose.apicredits.yml",
        "compose.apicredits-local.yml",
        "compose.payments-double.yml",
        "compose.apicredits-lane.yml",
    ),
}

#: What the base stack's credits service checks before it starts anything.
PROFILE_GUARD = "test -f /app/config/config-stack.yml || { echo "

#: The profiles each stack's credits service loads, in order.
PROFILES = {"base": "stack", "operator": "stack", "lane": "stack,lane-time"}


def _render(stack: str) -> dict:
    binary = os.environ.get("E2E_COMPOSE_BINARY")
    command = [binary] if binary else ["docker", "compose"]
    if not shutil.which(command[0]):
        # CI's packaging job sets COMPOSE_REQUIRED=1, where a skip is a failure.
        if os.environ.get("COMPOSE_REQUIRED") == "1":
            pytest.fail("Docker Compose is required for deployment rendering")
        pytest.skip("Docker Compose is required for deployment rendering")
    command += ["-p", "apicredits-render"]
    for name in STACKS[stack]:
        command += ["-f", name]
    result = subprocess.run(
        [*command, "config", "--format", "json"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)["services"]


def _configuration_binds(stack: str) -> list[dict]:
    volumes = _render(stack)["credits-service"]["volumes"]
    return [volume for volume in volumes if volume["target"] == "/app/config"]


def _script(service: dict) -> str:
    command = service["command"]
    assert command[:2] == ["sh", "-c"], command
    return command[2]


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_the_storefront_migrates_only_once_the_service_is_healthy(stack: str) -> None:
    services = _render(stack)
    service, storefront = services["credits-service"], services["credits-storefront"]

    assert storefront["depends_on"]["credits-service"]["condition"] == "service_healthy"
    # The service answers its health route only once the application runs,
    # which its command starts only after the migration succeeds.
    script = _script(service)
    port = script.rsplit("--port", 1)[1].split()[0]
    assert f"http://localhost:{port}/health" in " ".join(service["healthcheck"]["test"])
    assert script.startswith(PROFILE_GUARD)
    assert " exit 1; }; apicredits-service-migrate && exec " in script
    assert _script(storefront).startswith("apicredits-storefront-migrate && exec ")
    assert service.get("entrypoint") is None
    assert storefront.get("entrypoint") is None


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_the_credits_service_only_selects_its_committed_profiles(stack: str) -> None:
    service = _render(stack)["credits-service"]

    assert service["environment"] == {
        "CONFIG_DIRECTORY": "/app/config",
        "ACTIVE_PROFILES": PROFILES[stack],
    }


@pytest.mark.parametrize("stack", ["operator", "lane"])
def test_an_overlay_binds_the_credits_service_its_profiles(stack: str) -> None:
    [configuration] = _configuration_binds(stack)

    assert Path(configuration["source"]) == REPO_ROOT / "dev-env/apicredits"
    assert configuration["read_only"] is True
    assert (REPO_ROOT / "dev-env/apicredits/config-stack.yml").is_file()


def test_the_base_stack_binds_the_credits_service_no_profile() -> None:
    """So its command, which looks for the profile before anything else, refuses."""
    assert _configuration_binds("base") == []
