"""Every storefront, provisioning service and API-credit service takes from its
environment only what selects its configuration.

Two committed definitions decide what a service's environment holds outside a
chart: the Compose stacks, rendered here with Compose, and the images, whose
Dockerfiles are read here. In both, a storefront's holds only
``XDG_CONFIG_HOME``, and a service that loads profiles only ``CONFIG_DIRECTORY``
and ``ACTIVE_PROFILES``, with an image's ``PATH`` beside them; every setting and
every secret is in a file the configuration system loads.

Every image a stack runs is named here, so a service new to a stack is either held
to that or named as outside it. Outside it are the registry, whose own loader takes
settings from its environment beside its profiles, the lane doubles, the sample app,
the buyer CLIs, the local chain and the images others publish. The charts' own environments are the chart
renders'.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from compose_stacks import REPO_ROOT, STACKS, mounts, render

STOREFRONT = frozenset({"XDG_CONFIG_HOME"})
PROFILES = frozenset({"CONFIG_DIRECTORY", "ACTIVE_PROFILES"})

#: Each image held to its resolver variables: its Dockerfile and those variables.
SERVICE_IMAGES = {
    "arkhai:storefront": ("domains/vms/storefront/Dockerfile", STOREFRONT),
    "arkhai:bare-metal-storefront": ("domains/bare_metal/storefront/Dockerfile", STOREFRONT),
    "arkhai:apicredits-storefront": ("domains/apicredits/storefront/Dockerfile", STOREFRONT),
    "arkhai:compute-provisioning": ("provisioning/compute/service/Dockerfile", PROFILES),
    "arkhai:apicredits-service": ("domains/apicredits/service/Dockerfile", PROFILES),
}

#: The other images a stack runs, whose services take settings otherwise.
OTHER_IMAGES = {
    "arkhai:registry",
    "arkhai:payments-lane-double",
    "arkhai:mediation-lane-double",
    "arkhai:account-lane-double",
    "arkhai:apicredits-sample-app",
    # The buyer CLIs.
    "arkhai:e2e-tests",
    # The local chain.
    "arkhai:dev-env",
    "docker.io/axllent/mailpit:v1.27",
    "redis:7-alpine",
}


def _service_images(services: dict) -> Iterator[tuple[str, dict, frozenset[str]]]:
    """Each rendered service held here, by name, with its resolver variables."""
    for name, service in services.items():
        if service.get("image") in SERVICE_IMAGES:
            yield name, service, SERVICE_IMAGES[service["image"]][1]


def undeclared(services: dict) -> list[str]:
    """One line per variable a service in scope holds beside its resolver's."""
    return [
        f"{name}: {variable}"
        for name, service, resolver in _service_images(services)
        for variable in sorted(set(service.get("environment") or {}) - resolver)
    ]


def image_variables(dockerfile: str) -> set[str]:
    """The variables a Dockerfile's image holds: those its last stage sets, and
    those of each stage that one starts from."""
    stages: dict[str, tuple[str, set[str]]] = {}
    current = ""
    text = re.sub(r"^\s*#.*\n", "", dockerfile, flags=re.MULTILINE)
    for line in re.sub(r"\\\n", " ", text).splitlines():
        instruction, _, rest = line.strip().partition(" ")
        if instruction.upper() == "FROM":
            words = [word for word in rest.split() if not word.startswith("--")]
            current = words[2] if len(words) == 3 else str(len(stages))
            stages[current] = (words[0], set())
        elif instruction.upper() == "ENV":
            words = shlex.split(rest)
            # `ENV NAME value` sets one variable; `ENV NAME=value ...` each it names.
            names = [word.partition("=")[0] for word in words] if "=" in words[0] else words[:1]
            stages[current][1].update(names)
    held: set[str] = set()
    while current in stages:
        base, names = stages[current]
        held |= names
        current = base
    return held


def _composed_from(path: Path) -> set[Path]:
    """The Compose files ``path`` includes or extends a service from."""
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    named = [entry if isinstance(entry, str) else entry["path"]
             for entry in document.get("include") or []]
    named += [service["extends"]["file"] for service in (document.get("services") or {}).values()
              if "file" in (service.get("extends") or {})]
    return {(path.parent / name).resolve() for name in named}


def test_every_committed_compose_file_is_in_a_stack_held_here() -> None:
    """A Compose file is a YAML file with a top-level ``services`` or ``include``,
    wherever it is committed; one an attachment holds is evidence, not a stack."""
    tracked = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--",
         "*.yml", "*.yaml", ":!docs/attachments"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout.split()
    committed = {
        path for path in ((REPO_ROOT / name) for name in tracked)
        # A file deleted but not yet committed is still listed.
        if path.is_file()
        and re.search(r"^(services|include):", path.read_text(encoding="utf-8"), re.MULTILINE)
    }
    held = {REPO_ROOT / name for _, files in STACKS.values() for name in files}
    held |= {source for path in held for source in _composed_from(path)}

    assert committed == held


@pytest.mark.parametrize("stack", sorted(STACKS))
def test_a_stack_s_services_hold_only_their_resolver_variables(stack: str) -> None:
    services = render(stack)["services"]

    images = {service.get("image") for service in services.values()}
    assert images - set(SERVICE_IMAGES) <= OTHER_IMAGES
    assert undeclared(services) == []
    # A storefront's secrets are settings in its mounted secret overlay. Its
    # signing credential is a mounted file, which `test_committed_stack_values.py`
    # holds to the principal its configuration names.
    storefronts = [(name, service) for name, service, resolver in _service_images(services)
                   if resolver is STOREFRONT]
    assert storefronts
    for name, service in storefronts:
        assert service["environment"] == {"XDG_CONFIG_HOME": "/etc"}, name
        assert "/etc/arkhai/storefront.secrets.toml" in mounts(service), name


def test_every_service_image_runs_in_a_stack() -> None:
    images = {service.get("image") for stack in STACKS for service in render(stack)["services"].values()}

    assert set(SERVICE_IMAGES) <= images


def test_a_setting_in_a_service_s_environment_is_named() -> None:
    services = {
        "bob-storefront": {
            "image": "arkhai:storefront",
            "environment": {"XDG_CONFIG_HOME": "/etc", "PYTHONPATH": "/app"},
        },
        "provisioning": {
            "image": "arkhai:compute-provisioning",
            "environment": {"ACTIVE_PROFILES": "docker", "PROVISIONING_DATABASE_URL": "sqlite://"},
        },
        "registry": {"image": "arkhai:registry", "environment": {"DATABASE_URL": "sqlite://"}},
    }

    assert undeclared(services) == [
        "bob-storefront: PYTHONPATH", "provisioning: PROVISIONING_DATABASE_URL",
    ]


@pytest.mark.parametrize("image", sorted(SERVICE_IMAGES))
def test_an_image_sets_only_its_resolver_variables_and_path(image: str) -> None:
    dockerfile, resolver = SERVICE_IMAGES[image]
    held = image_variables((REPO_ROOT / dockerfile).read_text(encoding="utf-8"))

    assert "PATH" in held
    assert held <= resolver | {"PATH"}


def test_an_image_holds_what_its_last_stage_and_that_stage_s_bases_set() -> None:
    dockerfile = """\
FROM --platform=linux/amd64 base:1 AS builder
ENV UV_LINK_MODE=copy \\
    UV_HTTP_RETRIES=10
FROM base:1 AS runtime
ENV PATH="/venv/bin:$PATH"
# ENV COMMENTED=1
ENV LEGACY a value
FROM runtime
ENV ONE=1 TWO="a b" \\
    # a comment between continued lines
    THREE=3
"""

    assert image_variables(dockerfile) == {"PATH", "LEGACY", "ONE", "TWO", "THREE"}
