"""The committed Compose stacks, and how these tests render one.

Each stack is its Compose project and its files, in the order ``e2e-tests/Makefile``
layers them, and ``vm-local`` is the VM lane's base and development files alone,
which a run outside the lanes layers. A stack's command names no environment file.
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
    "bare-metal": (
        "simple-market-bare-metal",
        (
            "compose.bare-metal.yml",
            "compose.dev.yml",
            "compose.payments-double.yml",
            "compose.bare-metal-local.yml",
        ),
    ),
    "vm-local": ("simple-market-vm-local", ("compose.vms.yml", "compose.vms-local.yml")),
}

#: Every variable a stack's files interpolate but the operator's ``HOME``. A render
#: takes none from the machine it runs on, nor from the ``.env`` Compose would read
#: at the repository root.
STACK_VARIABLES = (
    "BARE_METAL_PROVISIONING_PORT",
    "BARE_METAL_REGISTRY_PORT",
    "BARE_METAL_STOREFRONT_IMAGE",
    "BARE_METAL_STOREFRONT_PORT",
    "IMAGE_SUFFIX",
    "PROVISIONING_MODE",
)


def compose_command() -> list[str]:
    """The Compose command, skipping the test without one, or failing it where
    ``COMPOSE_REQUIRED=1`` says a skip is a failure."""
    binary = os.environ.get("E2E_COMPOSE_BINARY")
    command = [binary] if binary else ["docker", "compose"]
    if not shutil.which(command[0]):
        if os.environ.get("COMPOSE_REQUIRED") == "1":
            pytest.fail("Docker Compose is required for deployment rendering")
        pytest.skip("Docker Compose is required for deployment rendering")
    return command


def render_files(project: str, files: tuple[str, ...], mode: str | None = None) -> dict:
    """``files`` rendered from the repository root, the buyer services among them,
    with ``PROVISIONING_MODE`` as ``mode`` or unset."""
    env = {key: value for key, value in os.environ.items() if key not in STACK_VARIABLES}
    if mode is not None:
        env["PROVISIONING_MODE"] = mode
    command = [*compose_command(), "--env-file", os.devnull, "-p", project, "--profile", "buyer"]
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


def render(stack: str, mode: str | None = None) -> dict:
    project, files = STACKS[stack]
    return render_files(project, files, mode)


def mounts(service: dict) -> dict[str, str]:
    """What a rendered service mounts: each target and its source."""
    return {volume["target"]: volume["source"] for volume in service.get("volumes", [])}
