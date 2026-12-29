"""The services whose API is a specification, and where each one's files are.

Every script that checks a specification, generates from one or compares one reads
`SERVICES`, and so do the Make targets that run them. A service's package holds
`openapi.json` and, beside it, `api-classes.toml`, which names the hand-written class
that stands in for a schema. The classes generated from a specification go into the
service package's `generated/` folder and its client into the client package's.
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from uv_project import projects

ROOT = Path(__file__).resolve().parents[1]
SPECIFICATION_FILE = "openapi.json"
CLASS_MAPPING_FILE = "api-classes.toml"
GENERATED_FOLDER = "generated"


@dataclass(frozen=True)
class Service:
    """One service: its name, and the directories of its package and its client's,
    relative to the repository."""

    name: str
    package: str
    client: str

    @property
    def specification(self) -> str:
        return f"{self.package}/{SPECIFICATION_FILE}"

    @property
    def class_mapping(self) -> str:
        return f"{self.package}/{CLASS_MAPPING_FILE}"


SERVICES: tuple[Service, ...] = (
    Service("registry", package="core/registry/src/core_registry", client="core/registry-client/src/registry_client"),
)

#: The clients the build generates for a kit's own tests, into those tests: of a fixture
#: service, whose classes are written by hand and whose specification no script over
#: `SERVICES` reads.
FIXTURE_CLIENTS: tuple[Service, ...] = (
    Service(
        "shelf",
        package="kit/authenticated-requests/src/market_authenticated_requests/fixtures",
        client="kit/signed-http/tests/shelf_client",
    ),
)


def mapped_classes(root: Path, service: Service) -> dict[str, str]:
    """The import path of the class standing in for each schema the mapping names."""

    path = root / service.class_mapping
    return dict(tomllib.loads(path.read_text("utf-8")).get("classes", {})) if path.is_file() else {}


def unlisted_specifications(root: Path, services: Sequence[Service] = SERVICES) -> list[str]:
    """The specifications in a project's `src/` that no service of the list names, but a
    client's copy and a package's fixtures."""

    listed = {service.specification for service in services}
    found = []
    for project in projects(root):
        for path in sorted((project / "src").glob(f"**/{SPECIFICATION_FILE}")):
            inside = path.relative_to(project).parts
            if GENERATED_FOLDER not in inside and "fixtures" not in inside:
                found.append(path.relative_to(root).as_posix())
    return [specification for specification in found if specification not in listed]


def without_generated(source: Path, modules: Iterable[Path]) -> list[Path]:
    """`modules` without those of a generated folder of a package under `source`.

    A repository check that walks a project's source answers for what is written by hand,
    and so the same whether or not the folders are there.
    """

    def generated(module: Path) -> bool:
        parts = PurePosixPath(module.relative_to(source)).parts
        return len(parts) > 2 and parts[1] == GENERATED_FOLDER

    return [module for module in modules if not generated(module)]
