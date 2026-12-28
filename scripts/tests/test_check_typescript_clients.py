"""Each specification's TypeScript client compiles, or the specification is named."""

from __future__ import annotations

import hashlib
import io
import tarfile
from collections.abc import Sequence
from pathlib import Path

import pytest

from api_service_fixtures import SHELF, need_node, need_openapi_generator, shelf_tree
from check_typescript_clients import COMPILER_OPTIONS, main, problems, read_pin, unpack_compiler
from generate_api_code import GenerationError
from install_openapi_generator import Artifact, Installed
from pinned_artifacts import InstallError


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    return shelf_tree(tmp_path / "tree")


def test_the_pinned_compiler_accepts_a_client_of_the_pinned_generator(
        tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    need_openapi_generator()
    need_node()
    assert main(root=tree, services=(SHELF,)) == 0, capsys.readouterr().out


def test_a_client_that_does_not_compile_names_its_specification(tree: Path, tmp_path: Path) -> None:
    def failing(command: Sequence[str], directory: Path) -> str:
        if command[0] != "node":
            (directory / "output").mkdir()
            return ""
        assert Path(command[command.index("--project") + 1]).is_file()
        raise GenerationError("node failed with exit 2:\napis/DefaultApi.ts(1,1): error TS2304")

    (problem,) = problems(tree, SHELF, tmp_path / "tsc.js", failing, lambda: Installed(Path("java"), Path("generator.jar")))

    assert problem.startswith(f"{SHELF.specification}: its TypeScript client does not compile")
    assert "error TS2304" in problem


def test_what_the_pinned_compiler_refuses_is_a_problem(tree: Path, tmp_path: Path) -> None:
    need_openapi_generator()
    need_node()
    without_the_dom = {**COMPILER_OPTIONS, "lib": ["es2022"]}

    (problem,) = problems(tree, SHELF, unpack_compiler(tmp_path / "compiler"), options=without_the_dom)

    assert problem.startswith(SHELF.specification)


def _release(program: bytes = b"compile") -> tuple[Artifact, bytes]:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo("package/lib/tsc.js")
        info.size = len(program)
        tar.addfile(info, io.BytesIO(program))
    content = buffer.getvalue()
    return Artifact("https://example.invalid/typescript.tgz", hashlib.sha256(content).hexdigest()), content


def test_a_compiler_that_is_not_the_pinned_one_is_refused(tmp_path: Path) -> None:
    pin, _ = _release()
    with pytest.raises(InstallError, match="nothing was installed"):
        unpack_compiler(tmp_path / "into", pin=pin, cache=tmp_path / "cache", fetch=lambda url: b"another compiler")
    assert not (tmp_path / "cache").exists()


def test_one_download_serves_every_later_run_and_is_verified_each_time(tmp_path: Path) -> None:
    pin, content = _release()
    fetched: list[str] = []

    def fetch(url: str) -> bytes:
        fetched.append(url)
        return content

    for name in ("first", "second"):
        program = unpack_compiler(tmp_path / name, pin=pin, cache=tmp_path / "cache", fetch=fetch)
        assert program.read_bytes() == b"compile"
    assert fetched == [pin.url]

    (kept,) = (tmp_path / "cache").iterdir()
    kept.write_bytes(b"altered")
    with pytest.raises(InstallError):
        unpack_compiler(tmp_path / "third", pin=pin, cache=tmp_path / "cache", fetch=fetch)


def test_the_repository_pins_one_release_by_its_digest() -> None:
    pin = read_pin()

    assert pin.url.startswith("https://registry.npmjs.org/typescript/-/typescript-5.")
    assert len(pin.sha256) == 64 and int(pin.sha256, 16) > 0
