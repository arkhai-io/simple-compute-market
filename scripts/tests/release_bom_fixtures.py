"""Build bills of materials in layouts 1 and 2, and scratch repositories whose
releases carry them, for the release-record tests.

Every digest these builders take is a synthetic placeholder chosen by a test; none
names a real artifact.
"""

from __future__ import annotations

import copy
import json
import subprocess
from pathlib import Path
from typing import Any

from release_bom import PATH, PUBLIC_VCS_URL


def wheel(dist: str, version: str, sha256: str) -> dict[str, Any]:
    file_name = f"{dist.replace('-', '_')}-{version}-py3-none-any.whl"
    return {
        "type": "library",
        "bom-ref": f"wheel/{dist}",
        "name": dist,
        "version": version,
        "hashes": [{"alg": "SHA-256", "content": sha256}],
        "purl": f"pkg:pypi/{dist}@{version}?file_name={file_name}",
    }


def image(name: str, sha256: str, revision: str, kind: str = "image",
          uncommitted: bool = False) -> dict[str, Any]:
    """An image, or with `kind` `dev-image` a layout-2 development image; its purl
    tag is the name the load writes."""
    tag = f"{name}-{revision[:9]}" + ("-dirty" if uncommitted else "")
    return {
        "type": "container",
        "bom-ref": f"{kind}/{name}",
        "name": name,
        "hashes": [{"alg": "SHA-256", "content": sha256}],
        "purl": f"pkg:oci/arkhai@sha256%3A{sha256}?tag={tag}",
    }


def chart(name: str, version: str, content_digest: str) -> dict[str, Any]:
    return {
        "type": "application",
        "bom-ref": f"chart/{name}",
        "name": name,
        "version": version,
        "properties": [{"name": "arkhai:content-digest", "value": content_digest}],
    }


def chart_2(name: str, version: str, sha256: str) -> dict[str, Any]:
    """A layout-2 chart, identified by its package's SHA-256."""
    return {
        "type": "application",
        "bom-ref": f"chart/{name}",
        "name": name,
        "version": version,
        "hashes": [{"alg": "SHA-256", "content": sha256}],
    }


def file(name: str, sha256: str) -> dict[str, Any]:
    """A layout-2 plain file."""
    return {
        "type": "file",
        "bom-ref": f"file/{name}",
        "name": name,
        "hashes": [{"alg": "SHA-256", "content": sha256}],
    }


def binary(name: str, sha256: str) -> dict[str, Any]:
    return {
        "type": "application",
        "bom-ref": f"binary/{name}",
        "name": name,
        "hashes": [{"alg": "SHA-256", "content": sha256}],
        "properties": [{"name": "arkhai:platform", "value": "linux/amd64"}],
    }


def npm(name: str, version: str, sha512: str) -> dict[str, Any]:
    return {
        "type": "library",
        "bom-ref": f"npm/{name}",
        "group": "@arkhai",
        "name": name,
        "version": version,
        "hashes": [{"alg": "SHA-512", "content": sha512}],
    }


def document(version: str, revision: str, components: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "lifecycles": [{"phase": "post-build"}],
            "component": {
                "type": "application",
                "bom-ref": "marketplace",
                "name": "marketplace",
                "version": version,
                "externalReferences": [{"type": "vcs", "url": PUBLIC_VCS_URL}],
                "properties": [
                    {"name": "arkhai:bom-layout", "value": "1"},
                    {"name": "arkhai:source-revision", "value": revision},
                ],
            },
        },
        "components": sorted(components, key=lambda component: component["bom-ref"]),
    }


def inventory(revision: str, components: list[dict[str, Any]],
              uncommitted: bool = False) -> dict[str, Any]:
    """A layout-2 inventory: a subject with no version, describing one build."""
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "lifecycles": [{"phase": "post-build"}],
            "component": {
                "type": "application",
                "bom-ref": "marketplace",
                "name": "marketplace",
                "externalReferences": [{"type": "vcs", "url": PUBLIC_VCS_URL}],
                "properties": [
                    {"name": "arkhai:bom-layout", "value": "2"},
                    {"name": "arkhai:source-revision", "value": revision},
                    {"name": "arkhai:uncommitted", "value": "true" if uncommitted else "false"},
                ],
            },
        },
        "components": sorted(components, key=lambda component: component["bom-ref"]),
    }


def record_transform(source: dict[str, Any], semver: str, inventory_digest: str
                     ) -> dict[str, Any]:
    """The record transform as `published-packages.md` states it for an outside
    producer: the inventory with its `dev-image` components dropped, the subject's
    version set to the release semver, and `arkhai:inventory` added, nothing else
    changing."""
    record = copy.deepcopy(source)
    subject = record["metadata"]["component"]
    subject["version"] = semver
    subject["properties"].append({"name": "arkhai:inventory",
                                  "value": f"sha256:{inventory_digest}"})
    record["components"] = [component for component in record["components"]
                            if not component["bom-ref"].startswith("dev-image/")]
    return record


def normative_inventory() -> dict[str, Any]:
    """The layout-2 inventory `docs/guidance/repository/published-packages.md` gives
    as its example ("Layout 2"), its placeholders filled."""
    revision = "97f39de5e64198c66766d574eea6088ceea633f6"
    return inventory(revision, [
        image("registry", digest("a"), revision),
        image("dev-env", digest("b"), revision, kind="dev-image"),
        chart_2("arkhai-node-operator", "0.9.0", digest("c")),
        wheel("arkhai-kit-identity", "0.8.0", digest("d")),
        binary("market", digest("e")),
    ])


def serialize(value: dict[str, Any]) -> bytes:
    """Layout 1's serialization: two-space indent, LF, a trailing newline."""
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def digest(fill: str) -> str:
    """A placeholder SHA-256 hex digest, `fill` repeated to 64 characters."""
    return (fill * 64)[:64]


DECLARATION = {
    "distributions": [
        {"key": "core", "path": "core", "dist": "arkhai-core"},
        {"key": "core-buyer", "path": "core/buyer", "dist": "arkhai-core-buyer"},
    ],
    "images": [
        {"name": "registry", "local": "registry"},
        {"name": "provisioning", "local": "compute-provisioning"},
    ],
    "chart": {"path": "helm"},
    "binaries": [{"name": "market", "target": "build-market-binary", "path": ".dist/bin/market"}],
    "development_images": [{"name": "dev-env", "local": "dev-env"}],
}


class Repository:
    """A scratch repository on `main` holding a release declaration, two projects
    and a chart, in which releases are cut as the release procedure cuts them.

    The caller isolates git from the user's configuration and gives it an identity.
    """

    def __init__(self, root: Path):
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.write({
            "manifests/release-components.json": json.dumps(DECLARATION, indent=2) + "\n",
            "core/pyproject.toml": '[project]\nname = "arkhai-core"\nversion = "0.1.0"\n',
            "core/buyer/pyproject.toml":
                '[project]\nname = "arkhai-core-buyer"\nversion = "0.1.0"\n',
            "helm/Chart.yaml": "apiVersion: v2\nname: chart\nversion: 0.1.0\n",
        })
        self.commit("the source")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, files: dict[str, str | bytes]) -> None:
        for path, content in files.items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                target.write_bytes(content)
            else:
                target.write_text(content, encoding="utf-8")

    def commit(self, message: str) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def head(self, ref: str = "HEAD") -> str:
        return self.git("rev-parse", ref)

    def cut(self, semver: str, bom: bytes | None = None, *, at: str = "main",
            branch: str | None = None, extra: dict[str, str | bytes] | None = None,
            components: list[dict[str, Any]] | None = None, revision: str | None = None,
            layout: str = "1") -> str:
        """Cut a release at `at`: a branch, one commit adding `bom` (by default a
        well-formed record of the declared components in `layout`) and an
        annotated tag."""
        point = self.head(at)
        self.git("checkout", "-q", "-b", branch or f"releases/{semver}", point)
        if bom is None:
            named = (components if components is not None
                     else declared_components(point, layout=layout))
            bom = serialize(document(semver, revision or point, named) if layout == "1"
                            else layout_2_record(semver, revision or point, named))
        self.write({PATH: bom, **(extra or {})})
        commit = self.commit(f"record marketplace {semver}")
        self.git("tag", "-a", f"marketplace-v{semver}", "-m", f"marketplace {semver}")
        self.git("checkout", "-q", "main")
        return commit


def declared_components(revision: str, *, core: tuple[str, str] = ("0.1.0", digest("1")),
                        buyer: tuple[str, str] = ("0.1.0", digest("2")),
                        chart_identity: tuple[str, str] = ("0.1.0", digest("3")),
                        layout: str = "1") -> list[dict[str, Any]]:
    """A record naming every release component `DECLARATION` declares, once, in
    `layout`; in layout 2 `chart_identity` is the package's SHA-256."""
    return [
        wheel("arkhai-core", *core),
        wheel("arkhai-core-buyer", *buyer),
        image("registry", digest("4"), revision),
        image("provisioning", digest("5"), revision),
        chart("chart", *chart_identity) if layout == "1" else chart_2("chart", *chart_identity),
        binary("market", digest("6")),
    ]


def layout_2_record(semver: str, revision: str, components: list[dict[str, Any]],
                    inventory_digest: str = digest("f")) -> dict[str, Any]:
    """A layout-2 record of `components`, through the record transform."""
    return record_transform(inventory(revision, components), semver, inventory_digest)
