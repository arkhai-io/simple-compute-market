"""The image installs exactly the Ansible collections the domains declare, from the
archives committed beside its Dockerfile."""

from __future__ import annotations

import json
import tarfile
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[5]
SERVICE = REPO_ROOT / "provisioning/compute/service"
ARCHIVES = SERVICE / "collections"
DOMAIN_REQUIREMENTS = sorted(
    REPO_ROOT.glob("domains/*/provisioning/iac/ansible/requirements.yml")
)


def _declared() -> set[str]:
    declared = set()
    for path in DOMAIN_REQUIREMENTS:
        for collection in yaml.safe_load(path.read_text())["collections"]:
            name = collection["name"].replace(".", "-")
            declared.add(f"{name}-{collection['version']}")
    return declared


def test_every_domain_that_runs_playbooks_declares_its_collections() -> None:
    domains = {path.relative_to(REPO_ROOT).parts[1] for path in DOMAIN_REQUIREMENTS}
    assert {"vms", "bare_metal"} <= domains


def test_the_committed_archives_are_the_union_of_the_domains_collections() -> None:
    archives = {path.name.removesuffix(".tar.gz") for path in ARCHIVES.glob("*.tar.gz")}

    assert archives == _declared()


def test_each_archive_holds_the_collection_its_name_states() -> None:
    for path in ARCHIVES.glob("*.tar.gz"):
        with tarfile.open(path) as archive:
            manifest = archive.extractfile("MANIFEST.json")
            assert manifest is not None
            stated = json.load(manifest)["collection_info"]
        assert path.name == (
            f"{stated['namespace']}-{stated['name']}-{stated['version']}.tar.gz"
        )


def test_the_image_installs_every_archive_and_asks_galaxy_for_none() -> None:
    dockerfile = (SERVICE / "Dockerfile").read_text()
    admitted = (SERVICE / "Dockerfile.dockerignore").read_text().splitlines()

    assert (
        "RUN --mount=type=bind,source=provisioning/compute/service/collections,"
        "target=/tmp/collections \\\n"
        "    /home/appuser/ansible-venv/bin/ansible-galaxy collection install --offline \\\n"
        "        /tmp/collections/*.tar.gz\n"
    ) in dockerfile
    assert "galaxy.ansible.com" not in dockerfile
    assert "!provisioning/compute/service/collections/*.tar.gz" in admitted
