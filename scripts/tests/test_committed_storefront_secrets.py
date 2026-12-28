"""No committed storefront configuration names a variable holding a secret.

A storefront's payments key and dispute credentials are settings in its secret
overlay. The shared payments and dispute models also read ``api_key_env``, the
name of a variable holding the key, for a buyer, whose own process holds it; a
storefront's environment holds no key, so a configuration naming one would leave
it without. Refused here is ``api_key_env``, keys in any case, under
``[Settlement.arkhai_payments]`` and in a ``[[DisputeCredential]]`` entry, or as
the end of a variable naming either, in:

- each storefront chart's ``values.yaml`` and production examples;
- the umbrella's values files under ``helm/``, and the charts' render fixtures
  under ``helm/fixtures/``;
- every storefront file under ``domains/``, a storefront's packaged settings among
  them;
- every file a Compose stack mounts into a storefront's configuration directory,
  whatever its name, read from the rendered stack;
- ``dev-env/``;
- every committed ``.example``.

Buyer configuration is outside it: the buyers' files under ``dev-env/``, and the
umbrella values' ``e2e-tests`` section, which configures the end-to-end runner's
buyer. A refusal names the file and the key's path.
"""

from __future__ import annotations

import subprocess
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

import pytest
import yaml

from compose_stacks import REPO_ROOT, STACKS, mounts, render
from test_service_environments import SERVICE_IMAGES, STOREFRONT

#: Where a storefront's container finds its configuration files.
CONFIGURATION_DIRECTORY = PurePosixPath("/etc/arkhai")

#: The umbrella values' section holding the end-to-end runner's buyer.
BUYER_SECTION = "e2e-tests"

SECTIONS = ("arkhai_payments", "disputecredential")


def _committed(*patterns: str) -> list[Path]:
    """The files Git tracks, or would, matching each pattern."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", *patterns],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout.split("\n")
    # A file deleted but not yet committed is still listed.
    return sorted({REPO_ROOT / name for name in listed if name and (REPO_ROOT / name).is_file()})


def storefront_files() -> list[Path]:
    """Every committed configuration file this check reads."""
    development = [
        path for path in _committed("dev-env")
        if path.suffix in {".toml", ".yml", ".yaml", ".env"} and "buyer" not in path.name
    ]
    return [
        *_committed(
            ":(glob)helm/*values*.yaml",
            ":(glob)helm/fixtures/**/*.yaml",
            ":(glob)helm/charts/*storefront/values.yaml",
            ":(glob)helm/charts/*storefront/examples/*.yaml",
            ":(glob)domains/*/storefront/storefront*.toml",
            ":(glob)domains/*/storefront/src/*/settings.toml",
            "*.example",
        ),
        *development,
    ]


def _read(path: Path, name: str) -> Any:
    """``path``'s settings, read in the format ``name``'s suffix gives."""
    text = path.read_text(encoding="utf-8")
    suffix = Path(name.removesuffix(".example")).suffix
    if suffix == ".toml":
        return tomllib.loads(text)
    if suffix in {".yml", ".yaml"}:
        return yaml.safe_load(text)
    # A dotenv or INI file: its `name=value` lines.
    lines = (line for line in text.splitlines() if "=" in line and not line.startswith("#"))
    return dict(line.split("=", 1) for line in lines)


def _references(value: Any, path: tuple[str, ...] = ()) -> Iterator[str]:
    """The dotted path of every ``api_key_env`` under ``value`` a storefront would
    read as its own secret's."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            here = (*path, str(key))
            dotted = ".".join(here)
            named = dotted.lower().replace("__", ".")
            if named.endswith("api_key_env") and any(name in named for name in SECTIONS):
                yield dotted
            yield from _references(item, here)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _references(item, (*path, str(index)))


def refusals(files: Iterable[Path] | Mapping[Path, str], *, root: Path = REPO_ROOT) -> list[str]:
    """One line per file and key naming a variable for a storefront's secret, each
    file read under its own name or the one ``files`` maps it to."""
    names = files if isinstance(files, Mapping) else {path: path.name for path in files}
    found = []
    for path, name in names.items():
        document = _read(path, name)
        if path.parent in (root / "helm", root / "helm/fixtures"):
            document = {key: item for key, item in document.items() if key != BUYER_SECTION}
        for key in _references(document):
            found.append(
                f"{path.relative_to(root)}: {key} names a variable; a storefront's "
                "secrets are settings in its secret overlay"
            )
    return found


SUFFIX = "names a variable; a storefront's secrets are settings in its secret overlay"


def mounted_files(services: Mapping[str, dict]) -> dict[Path, str]:
    """Every file rendered services mount into a storefront's configuration
    directory, a mounted directory's own files among them, with the name the
    storefront finds it under."""
    found: dict[Path, str] = {}
    for service in services.values():
        _, resolver = SERVICE_IMAGES.get(service.get("image", ""), ("", None))
        if resolver != STOREFRONT:
            continue
        for target, source in mounts(service).items():
            if not PurePosixPath(target).is_relative_to(CONFIGURATION_DIRECTORY):
                continue
            path = Path(source)
            if path.is_dir():
                found |= {file: file.name for file in path.rglob("*") if file.is_file()}
            else:
                found[path] = PurePosixPath(target).name
    return found


@pytest.mark.parametrize("stack", STACKS)
def test_no_file_a_stack_mounts_into_a_storefront_names_a_variable_for_a_secret(
    stack: str,
) -> None:
    files = mounted_files(render(stack)["services"])

    assert files
    assert refusals(files) == []


@pytest.mark.parametrize("target, source, name", [
    ("/etc/arkhai/storefront.toml", "site.toml", "site.toml"),
    ("/etc/arkhai/storefront.toml", "site.conf", "site.conf"),
    ("/etc/arkhai", ".", "site.toml"),
])
def test_a_mounted_file_is_read_whatever_its_name(
    tmp_path: Path, target: str, source: str, name: str
) -> None:
    configuration = tmp_path / name
    configuration.write_text(
        '[Settlement.arkhai_payments]\napi_key_env = "EXAMPLE_KEY"\n', encoding="utf-8"
    )
    services = {
        "seller": {
            "image": "arkhai:storefront",
            "volumes": [{"target": target, "source": str(tmp_path / source)}],
        },
        "buyer": {
            "image": "arkhai:e2e-tests",
            "volumes": [{"target": target, "source": str(tmp_path / "buyer.toml")}],
        },
    }

    files = mounted_files(services)

    assert list(files) == [configuration]
    assert refusals(files, root=tmp_path) == [
        f"{name}: Settlement.arkhai_payments.api_key_env {SUFFIX}"
    ]


def test_each_family_of_storefront_configuration_is_read() -> None:
    names = {str(path.relative_to(REPO_ROOT)) for path in storefront_files()}

    assert names >= {
        "helm/values.yaml",
        "helm/local-values.yaml",
        "helm/bare-metal-release-values.yaml",
        "helm/fixtures/payments-ed25519-values.yaml",
        "helm/charts/storefront/values.yaml",
        "helm/charts/storefront/examples/production-values.yaml",
        "helm/charts/bare-metal-storefront/values.yaml",
        "helm/charts/bare-metal-storefront/examples/production-values.yaml",
        "domains/vms/storefront/storefront.bob.toml",
        "domains/vms/storefront/storefront.bob.lane.toml",
        "domains/bare_metal/storefront/storefront.dev.toml",
        "domains/apicredits/storefront/storefront.credits.lane.toml",
        "domains/vms/storefront/src/market_storefront/settings.toml",
        "dev-env/identities/bob.storefront.secrets.toml",
        "e2e-tests/.env.example",
    }
    assert not {name for name in names if "buyer" in name}


def test_no_committed_storefront_configuration_names_a_variable_for_a_secret() -> None:
    assert refusals(storefront_files()) == []


@pytest.mark.parametrize("name, text, key", [
    (
        "storefront.toml",
        '[Settlement.arkhai_payments]\nenabled = true\napi_key_env = "EXAMPLE_KEY"\n',
        "Settlement.arkhai_payments.api_key_env",
    ),
    (
        "storefront.secrets.toml",
        '[[DisputeCredential]]\nname = "a"\napi_key = "k"\n'
        '[[DisputeCredential]]\nname = "b"\napi_key_env = "EXAMPLE_KEY"\n',
        "DisputeCredential.1.api_key_env",
    ),
    (
        "values.yaml",
        "config:\n  settlement:\n    ARKHAI_PAYMENTS:\n      Api_Key_Env: EXAMPLE_KEY\n",
        "config.settlement.ARKHAI_PAYMENTS.Api_Key_Env",
    ),
    (
        ".env.example",
        "STOREFRONT_SETTLEMENT__ARKHAI_PAYMENTS__API_KEY_ENV=EXAMPLE_KEY\n",
        "STOREFRONT_SETTLEMENT__ARKHAI_PAYMENTS__API_KEY_ENV",
    ),
])
def test_each_form_naming_a_variable_is_refused(
    tmp_path: Path, name: str, text: str, key: str
) -> None:
    configuration = tmp_path / name
    configuration.write_text(text, encoding="utf-8")

    assert refusals([configuration], root=tmp_path) == [f"{name}: {key} {SUFFIX}"]


def test_a_key_in_the_overlay_and_a_buyer_s_reference_pass(tmp_path: Path) -> None:
    overlay = tmp_path / "storefront.secrets.toml"
    overlay.write_text(
        '[Settlement.arkhai_payments]\napi_key = "k"\n[[DisputeCredential]]\napi_key = "k"\n',
        encoding="utf-8",
    )
    umbrella = tmp_path / "helm/local-values.yaml"
    umbrella.parent.mkdir()
    umbrella.write_text(
        "e2e-tests:\n  arkhai_payments:\n    api_key_env: EXAMPLE_BUYER_KEY\n", encoding="utf-8"
    )

    assert refusals([overlay, umbrella], root=tmp_path) == []
