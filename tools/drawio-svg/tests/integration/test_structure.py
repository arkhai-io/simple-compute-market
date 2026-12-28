"""The component as a consumer meets it: its commands run as processes, and the wheel
`make build` writes, carrying every vector and run installed with no checkout.
External-process integration with the Python, `make` and `uv` every runner has: each
case starts an interpreter or the component's own build.
"""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from tests.fixtures.vectors import manifest, missing_from_wheel

COMPONENT_DIR = Path(__file__).resolve().parents[2]
PACKAGE = COMPONENT_DIR / "src" / "drawio_svg"


def _run(site: Path, *arguments: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """`python -m drawio_svg` with only `site` on the path: `-I -S` leaves out the
    environment's site-packages, where the component is installed from this checkout."""
    program = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
               "from drawio_svg.cli import main; sys.exit(main(sys.argv[1:]))")
    return subprocess.run([sys.executable, "-I", "-S", "-c", program, str(site), *arguments],
                          cwd=cwd, capture_output=True, text=True)


def _copied(case: dict[str, str], directory: Path) -> Path:
    source = directory / Path(case["source"]).name
    source.write_bytes((PACKAGE / "vectors" / case["source"]).read_bytes())
    return source


def test_the_commands_render_and_check_a_source_as_processes(tmp_path: Path) -> None:
    case = manifest()["rendered"][0]
    source = _copied(case, tmp_path)

    rendered = _run(COMPONENT_DIR / "src", "render", source.name, cwd=tmp_path)
    checked = _run(COMPONENT_DIR / "src", "check", source.name, cwd=tmp_path)

    assert (rendered.returncode, rendered.stderr) == (0, "")
    assert rendered.stdout == "OK: rendered 1 export(s) beside their sources\n"
    assert source.with_suffix(".svg").read_bytes() == (
        PACKAGE / "vectors" / case["export"]).read_bytes()
    assert (checked.returncode, checked.stdout) == (
        0, "OK: 1 export(s) are what their sources draw\n")


def test_a_refused_source_exits_unsuccessfully_and_writes_nothing(tmp_path: Path) -> None:
    case = next(case for case in manifest()["refused"] if case["name"] == "another-shape")
    source = _copied(case, tmp_path)

    result = _run(COMPONENT_DIR / "src", "render", source.name, cwd=tmp_path)

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == (
        f"REFUSED: {source.name}: cell 2: kind: `rhombus` is not a shape it draws\n")
    assert [path.name for path in tmp_path.iterdir()] == [source.name]


@pytest.fixture(scope="module")
def wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The one wheel `make build` writes, run as a developer runs it, outside any
    parent make."""
    dist_dir = tmp_path_factory.mktemp("dist")
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES", "MAKELEVEL")}
    subprocess.run(["make", "--no-print-directory", "build", f"DIST_DIR={dist_dir}"],
                   cwd=COMPONENT_DIR, env=environment, check=True, capture_output=True)
    (built,) = dist_dir.glob("arkhai_drawio_svg-*-py3-none-any.whl")
    return built


def test_the_built_wheel_carries_every_vector(wheel: Path) -> None:
    source = [f"drawio_svg/{path.relative_to(PACKAGE).as_posix()}"
              for path in sorted((PACKAGE / "vectors").rglob("*")) if path.is_file()]
    with zipfile.ZipFile(wheel) as archive:
        members = archive.namelist()

    assert any(path.endswith("/manifest.json") for path in source)
    assert missing_from_wheel(source, members) == []


def test_a_vector_the_wheel_lacks_is_found() -> None:
    assert missing_from_wheel(["drawio_svg/vectors/manifest.json", "drawio_svg/vectors/a.drawio"],
                              ["drawio_svg/vectors/manifest.json"]) == [
        "drawio_svg/vectors/a.drawio"]


def test_the_built_wheel_checks_its_own_vectors_with_no_checkout(
        wheel: Path, tmp_path: Path) -> None:
    site = tmp_path / "site"
    subprocess.run(["uv", "pip", "install", "--offline", "--no-deps", "--target", str(site),
                    str(wheel)], check=True, capture_output=True)
    sources = [str(Path("drawio_svg") / "vectors" / case["source"])
               for case in manifest()["rendered"]]

    result = _run(site, "check", *sources, cwd=site)

    assert result.returncode == 0, result.stderr
    assert result.stdout == f"OK: {len(sources)} export(s) are what their sources draw\n"
