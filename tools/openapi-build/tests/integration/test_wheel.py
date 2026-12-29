"""The component as another repository meets it: its wheel, installed beside a package of
that repository's own rules, and its source run by an interpreter with nothing installed."""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from collections.abc import Mapping
from pathlib import Path

import pytest

from openapi_build import programs
from tests.fixtures.boundary import CHECK, PACKAGE, files, market_terms, third_party_imports
from tests.fixtures.git import git, repository
from tests.fixtures.orders import (
    CLASSES,
    CLIENT,
    SPECIFICATION,
    TEST_CLIENT,
    edit_specification,
    orders_repository,
)
from tests.fixtures.programs import need_node, need_oasdiff, need_openapi_generator, need_typescript

COMPONENT = Path(__file__).resolve().parents[2]
FOLDERS = (CLASSES, CLIENT, TEST_CLIENT)
RULES = '''"""What a shop asks of its own specifications."""


def problems(document):
    return [f"operation {stated['operationId']}: states no owner"
            for item in document["paths"].values() for stated in item.values()
            if isinstance(stated, dict) and "x-owner" not in stated]


def differences(old, new):
    was, now = (document["info"].get("x-region") for document in (old, new))
    return [] if was == now else [f"the region was {was}, and is {now}"]
'''
RULES_PROJECT = """[project]
name = "shop-rules"
version = "1.0.0"
requires-python = ">=3.11"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
"""


def _environment(**more: str) -> dict[str, str]:
    """This process's, without what a parent make or this checkout's own environment adds."""

    dropped = ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL", "PYTHONPATH", "VIRTUAL_ENV")
    return {**{name: value for name, value in os.environ.items() if name not in dropped}, **more}


@pytest.fixture(scope="module")
def packages(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder holding the wheel `make build` writes and one of a shop's own rules."""

    folder = tmp_path_factory.mktemp("packages")
    rules = tmp_path_factory.mktemp("rules")
    (rules / "pyproject.toml").write_text(RULES_PROJECT, encoding="utf-8")
    (rules / "src" / "shop_rules").mkdir(parents=True)
    (rules / "src" / "shop_rules" / "__init__.py").write_text(RULES, encoding="utf-8")
    subprocess.run(["make", "--no-print-directory", "build", f"DIST_DIR={folder}"], cwd=COMPONENT,
                   env=_environment(), check=True, capture_output=True)
    subprocess.run(["uv", "build", "--wheel", "--out-dir", str(folder)], cwd=rules,
                   env=_environment(), check=True, capture_output=True)
    return folder


@pytest.fixture(scope="module")
def unpacked(packages: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    (wheel,) = packages.glob("arkhai_openapi_build-*-py3-none-any.whl")
    folder = tmp_path_factory.mktemp("unpacked")
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(folder)
    return folder


def test_the_wheel_carries_every_file_of_the_source(unpacked: Path) -> None:
    source = COMPONENT / "src" / PACKAGE

    assert ([path.relative_to(unpacked / PACKAGE) for path in files(unpacked / PACKAGE)]
            == [path.relative_to(source) for path in files(source)])


def test_the_wheel_imports_and_declares_the_checks_library_alone(unpacked: Path) -> None:
    (metadata,) = unpacked.glob("*.dist-info/METADATA")
    declared = [line for line in metadata.read_text("utf-8").splitlines() if line.startswith("Requires-Dist: ")]

    assert third_party_imports(unpacked / PACKAGE) == {CHECK: ["openapi_spec_validator"]}
    assert [line.split()[1].split("<")[0].split(">")[0] for line in declared] == ["openapi-spec-validator"]


def test_the_wheel_names_no_market_concept(unpacked: Path) -> None:
    (metadata,) = unpacked.glob("*.dist-info/METADATA")

    assert market_terms(unpacked, [*files(unpacked / PACKAGE), metadata]) == {}


class Shop:
    """Another repository, whose environment holds the tool's wheel and the shop's rules."""

    def __init__(self, folder: Path, packages: Path, cache: Path) -> None:
        self.root = folder / "shop"
        orders_repository(self.root)
        settings = self.root / "openapi-build.toml"
        settings.write_text(settings.read_text("utf-8") + '[rules]\nmodule = "shop_rules"\n', encoding="utf-8")
        edit_specification(self.root, lambda document: [
            stated.update({"x-owner": "sales"}) for item in document["paths"].values() for stated in item.values()
            if isinstance(stated, dict)])
        repository(self.root)
        self.bin = folder / "environment" / "bin"
        subprocess.run(["uv", "venv", "-q", str(self.bin.parent)], check=True, env=_environment())
        subprocess.run(["uv", "pip", "install", "-q", "--python", str(self.bin / "python"),
                        *map(str, sorted(packages.glob("*.whl")))], check=True, env=_environment())
        uv_cache = subprocess.run(["uv", "cache", "dir"], check=True, capture_output=True, text=True).stdout.strip()
        self.environment: Mapping[str, str] = _environment(XDG_CACHE_HOME=str(cache), UV_CACHE_DIR=uv_cache)

    def run(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(self.bin / "openapi-build"), *arguments], cwd=self.root, env=self.environment,
                              capture_output=True, text=True)

    def succeeds(self, *arguments: str) -> str:
        """Run a command, and give what it wrote to standard error."""

        done = self.run(*arguments)
        assert done.returncode == 0, done.stderr
        assert done.stdout.startswith("OK: ") and done.stdout.count("\n") == 1, done.stdout
        return done.stderr

    def is_refused(self, *arguments: str) -> str:
        done = self.run(*arguments)
        assert (done.returncode, done.stdout) == (1, ""), done
        return done.stderr


@pytest.fixture(scope="module")
def cache(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A user's cache that holds the pinned programs already, and nothing generated."""

    need_openapi_generator()
    need_node()
    need_oasdiff(tmp_path_factory.mktemp("oasdiff"))
    need_typescript(tmp_path_factory.mktemp("typescript"))
    kept, cache = programs.cache_folder(), tmp_path_factory.mktemp("cache")
    (cache / "openapi-build").mkdir()
    for name in ("openapi-generator", "oasdiff", "typescript"):
        (cache / "openapi-build" / name).symlink_to(kept / name)
    return cache


@pytest.fixture(scope="module")
def shop(packages: Path, cache: Path, tmp_path_factory: pytest.TempPathFactory) -> Shop:
    return Shop(tmp_path_factory.mktemp("shop"), packages, cache)


def test_the_installed_wheel_runs_every_command_with_no_checkout(shop: Shop) -> None:
    where = subprocess.run([str(shop.bin / "python"), "-c", "import openapi_build; print(openapi_build.__file__)"],
                           cwd=shop.root, env=shop.environment, check=True, capture_output=True, text=True).stdout

    assert where.startswith(str(shop.bin.parent))
    assert shop.succeeds("check") == ""
    assert shop.succeeds("compare").splitlines() == [
        f"orders ({SPECIFICATION}): no release holds it, so there is none to compare with there",
        f"orders ({SPECIFICATION}): compared with main, which holds 0.3.0: 0 incompatible difference(s)"]
    assert shop.succeeds("install") == ""
    assert shop.succeeds("generate").splitlines() == [f"{folder} was generated" for folder in FOLDERS]
    assert shop.succeeds("generate") == ""
    assert shop.succeeds("compile-typescript") == ""
    assert git(shop.root, "status", "--porcelain") == ""


def test_the_shops_rules_are_reported_beside_the_tools_own(shop: Shop) -> None:
    specification = shop.root / SPECIFICATION
    before = specification.read_bytes()
    try:
        edit_specification(shop.root, lambda document: (
            document["info"].update({"x-region": "north"}), document["paths"]["/orders"]["get"].pop("x-owner"),
            document["paths"]["/orders"]["post"].update(operationId="placeOrder")))

        checked, compared = shop.is_refused("check"), shop.is_refused("compare")
    finally:
        specification.write_bytes(before)

    label = f"ERROR: orders ({SPECIFICATION}): "
    assert f"{label}operation list_orders: states no owner\n" in checked
    assert f"{label}operation placeOrder: operationId is not a method name in snake case\n" in checked
    assert f"{label}the region was None, and is north\n" in compared
    assert f"{label}operation place_order: removed" in compared


def test_code_is_generated_from_source_by_an_interpreter_with_nothing_installed(
        cache: Path, tmp_path: Path) -> None:
    settings = orders_repository(tmp_path)
    file = tmp_path / "openapi-build.toml"
    file.write_text(file.read_text("utf-8") + '[rules]\nmodule = "rules_nobody_installed"\n', encoding="utf-8")
    uv_cache = subprocess.run(["uv", "cache", "dir"], check=True, capture_output=True, text=True).stdout.strip()
    # `-I -S` leaves out every installed package, so only the standard library is there.
    program = ("import sys; sys.path.insert(0, sys.argv[1]); from openapi_build.cli import main; "
               "sys.exit(main(sys.argv[2:]))")

    for command in ("install", "generate"):
        done = subprocess.run([sys.executable, "-I", "-S", "-c", program, str(COMPONENT / "src"), command],
                              cwd=tmp_path, env=_environment(XDG_CACHE_HOME=str(cache), UV_CACHE_DIR=uv_cache),
                              capture_output=True, text=True)
        assert done.returncode == 0, done.stderr

    assert all((folder / "stamp.json").is_file() for folder in settings.generated_folders())


def test_a_rules_module_in_the_working_directory_is_not_the_environments(shop: Shop, tmp_path: Path) -> None:
    orders_repository(tmp_path)
    file = tmp_path / "openapi-build.toml"
    file.write_text(file.read_text("utf-8") + '[rules]\nmodule = "rules_beside"\n', encoding="utf-8")
    (tmp_path / "rules_beside.py").write_text(RULES, encoding="utf-8")

    done = subprocess.run([str(shop.bin / "python"), "-m", "openapi_build", "check"], cwd=tmp_path, env=shop.environment,
                          capture_output=True, text=True)

    assert done.returncode == 1
    assert "the rules module rules_beside cannot be imported" in done.stderr


def test_the_settings_reader_is_importable_by_itself(tmp_path: Path) -> None:
    """A repository's own checks read the settings through it, under a plain interpreter."""

    orders_repository(tmp_path)
    program = ("import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; "
               "from openapi_build.settings import load; print(len(load(Path(sys.argv[2])).generated_folders()), "
               "sorted(name for name in sys.modules if name.startswith('openapi_build')))")

    done = subprocess.run([sys.executable, "-I", "-S", "-c", program, str(COMPONENT / "src"),
                           str(tmp_path / "openapi-build.toml")], check=True, capture_output=True, text=True)

    assert done.stdout.strip() == "3 ['openapi_build', 'openapi_build.errors', 'openapi_build.settings']"
