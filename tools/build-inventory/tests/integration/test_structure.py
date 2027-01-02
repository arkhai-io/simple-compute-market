"""The component's boundary as a consumer meets it: the core run in an interpreter
where no process can start, and the wheel `make build` writes, carrying every
vector and read installed with no checkout. External-process integration with the
Python, `make` and `uv` every runner has: each case starts an interpreter or the
component's own build.
"""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from tests.fixtures.vectors import missing_from_wheel

COMPONENT_DIR = Path(__file__).resolve().parents[2]
PACKAGE = COMPONENT_DIR / "src" / "build_inventory"


# A fresh interpreter in which no process can start: importing `subprocess` fails,
# and an audit hook refuses every event that starts one. It imports the core from
# the source, reads every valid vector, and checks every packing report and
# argument list.
_NO_PROCESS = """
import sys

class NoSubprocess:
    def find_spec(self, name, path=None, target=None):
        if name == "subprocess" or name.startswith("subprocess."):
            raise ImportError("no process may start")
        return None

def refuse(event, args):
    if event.split(".")[0] == "subprocess" or event in (
            "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty"):
        raise RuntimeError(f"no process may start: {event}")

sys.meta_path.insert(0, NoSubprocess())
sys.addaudithook(refuse)
sys.path.insert(0, sys.argv[1])

import json
from importlib.resources import files

import build_inventory

layout_2 = files("build_inventory") / "vectors" / "layout-2"
manifest = json.loads((layout_2 / "manifest.json").read_text(encoding="utf-8"))
profile = build_inventory.Profile(**{**manifest["profile"],
                                     "platforms": tuple(manifest["profile"]["platforms"])})
read = [build_inventory.parse((layout_2 / case["file"]).read_bytes(), profile)
        for case in manifest["cases"] if "expect" in case]
packing = manifest["packing"]
build = build_inventory.PackingBuild.parse((layout_2 / packing["build"]).read_bytes())
for case in packing["reports"]:
    found = build_inventory.check_report(
        (layout_2 / case["file"]).read_text(encoding="utf-8"), build)
    assert sorted((r.code, r.where) for r in found) == sorted(
        (r["code"], r["where"]) for r in case["refusals"]), case["file"]
from pathlib import PurePosixPath
for case in packing["arguments"]:
    given = {**case["given"], "chart_dir": PurePosixPath(case["given"]["chart_dir"]),
             "out_dir": PurePosixPath(case["given"]["out_dir"])}
    try:
        argv = build_inventory.pack_arguments(**given)
    except build_inventory.PackingRefused as refused:
        assert sorted((r.code, r.where) for r in refused.refusals) == sorted(
            (r["code"], r["where"]) for r in case["refusals"]), case["name"]
    else:
        assert argv == case["argv"], case["name"]
assert "subprocess" not in sys.modules
print(len(read))
"""


def test_a_document_is_read_by_a_consumer_with_no_git_or_docker() -> None:
    result = subprocess.run([sys.executable, "-I", "-S", "-c", _NO_PROCESS,
                             str(COMPONENT_DIR / "src")], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    assert int(result.stdout) >= 4


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The one wheel `make build` writes, run as a developer runs it, outside any
    parent make."""
    dist_dir = tmp_path_factory.mktemp("dist")
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL")}
    subprocess.run(["make", "--no-print-directory", "build", f"DIST_DIR={dist_dir}"],
                   cwd=COMPONENT_DIR, env=environment, check=True, capture_output=True)
    (built,) = dist_dir.glob("arkhai_build_inventory-*-py3-none-any.whl")
    return built


def test_the_built_wheel_carries_every_vector(wheel: Path) -> None:
    source = [f"build_inventory/{path.relative_to(PACKAGE).as_posix()}"
              for path in sorted((PACKAGE / "vectors").rglob("*")) if path.is_file()]
    with zipfile.ZipFile(wheel) as archive:
        members = archive.namelist()

    assert any(path.endswith("/manifest.json") for path in source)
    assert missing_from_wheel(source, members) == []


_ADOPTER = """
import json
import sys
from importlib.resources import files

sys.path.insert(0, sys.argv[1])
import build_inventory

assert build_inventory.__file__.startswith(sys.argv[1]), build_inventory.__file__
layout_2 = files("build_inventory") / "vectors" / "layout-2"
manifest = json.loads((layout_2 / "manifest.json").read_text(encoding="utf-8"))
print(sum(len((layout_2 / case["file"]).read_bytes()) > 0 for case in manifest["cases"]),
      len(manifest["cases"]))
"""


def test_the_built_wheel_is_installed_with_no_checkout(wheel: Path, tmp_path: Path) -> None:
    site = tmp_path / "site"
    subprocess.run(["uv", "pip", "install", "--offline", "--no-deps", "--target", str(site),
                    str(wheel)], check=True, capture_output=True)
    # `-I -S` leaves out the environment's site-packages, where the component is
    # installed from this checkout, so only the installed wheel is on the path; the
    # interpreter starts outside the checkout.
    result = subprocess.run([sys.executable, "-I", "-S", "-c", _ADOPTER, str(site)],
                            cwd=tmp_path, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    read, cases = result.stdout.split()
    assert read == cases and int(cases) > 0
