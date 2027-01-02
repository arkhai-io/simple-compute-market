"""A download is used only where its sha256 is the pinned one."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest

from openapi_build import compare, programs, typescript
from openapi_build.programs import Artifact, InstallError
from tests.fixtures.programs import archive

Unpack = Callable[..., Path]
PLATFORMS = {"linux_x64", "linux_arm64", "darwin_x64", "darwin_arm64"}


@pytest.mark.parametrize(("system", "machine", "name"), [
    ("Linux", "x86_64", "linux_x64"), ("Linux", "aarch64", "linux_arm64"),
    ("Darwin", "x86_64", "darwin_x64"), ("Darwin", "arm64", "darwin_arm64"),
])
def test_the_platform_is_named_as_the_pins_name_it(system: str, machine: str, name: str) -> None:
    assert programs.platform_name(system, machine) == name


def _unpack_oasdiff(into: Path, pin: Artifact, **more: object) -> Path:
    return compare.unpack_oasdiff(into, pins={"linux_x64": pin}, platform="linux_x64", **more)  # type: ignore[arg-type]


def _unpack_compiler(into: Path, pin: Artifact, **more: object) -> Path:
    return typescript.unpack_compiler(into, pin=pin, **more)  # type: ignore[arg-type]


@pytest.mark.parametrize(("unpack", "file"), [(_unpack_oasdiff, "oasdiff"), (_unpack_compiler, "package/lib/tsc.js")])
class TestAKeptArchive:
    @pytest.fixture
    def released(self, file: str) -> tuple[Artifact, bytes]:
        content = archive(file, b"program")
        return Artifact("https://example.invalid/program.tgz", hashlib.sha256(content).hexdigest()), content

    def test_one_download_serves_every_later_run_and_is_verified_each_time(
            self, tmp_path: Path, unpack: Unpack, file: str, released: tuple[Artifact, bytes]) -> None:
        pin, content = released
        fetched: list[str] = []

        def fetch(url: str) -> bytes:
            fetched.append(url)
            return content

        for name in ("first", "second"):
            program = unpack(tmp_path / name, pin, cache=tmp_path / "cache", fetch=fetch)
            assert program == tmp_path / name / file
            assert program.read_bytes() == b"program"
        assert fetched == [pin.url]

        (kept,) = (tmp_path / "cache").iterdir()
        kept.write_bytes(b"altered")
        with pytest.raises(InstallError):
            unpack(tmp_path / "third", pin, cache=tmp_path / "cache", fetch=fetch)

    def test_another_archive_is_refused_by_name_and_nothing_is_kept(
            self, tmp_path: Path, unpack: Unpack, file: str, released: tuple[Artifact, bytes]) -> None:
        pin, _ = released
        with pytest.raises(InstallError, match=f"{pin.url} has sha256 .* nothing was installed"):
            unpack(tmp_path / "into", pin, cache=tmp_path / "cache", fetch=lambda url: b"another program")

        assert list(tmp_path.iterdir()) == []


def test_a_platform_with_no_pin_is_refused_naming_it_and_those_that_have_one(tmp_path: Path) -> None:
    pins = {"linux_x64": Artifact("u", "0"), "darwin_arm64": Artifact("u", "0")}

    with pytest.raises(InstallError, match="no oasdiff is pinned for plan9_x64; one is for darwin_arm64, linux_x64"):
        compare.unpack_oasdiff(tmp_path, pins=pins, cache=tmp_path, platform="plan9_x64")


def test_every_archive_is_pinned_by_a_digest() -> None:
    oasdiff, compiler = compare.read_pins(), typescript.read_pin()

    assert set(oasdiff) == PLATFORMS
    assert all("/oasdiff/oasdiff/releases/download/v" in pin.url for pin in oasdiff.values())
    assert compiler.url.startswith("https://registry.npmjs.org/typescript/-/typescript-5.")
    assert all(len(pin.sha256) == 64 and int(pin.sha256, 16) for pin in (compiler, *oasdiff.values()))
