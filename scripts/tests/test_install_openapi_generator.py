"""The pinned generator and its Java runtime install only from artifacts matching their
pinned sha256s, and an install that is present and unaltered is left alone."""

from __future__ import annotations

import hashlib
import io
import os
import tarfile
from pathlib import Path

import pytest

import install_openapi_generator as installer

JAR = b"the generator"
JAVA = "jre/bin/java"
JAR_URL, RUNTIME_URL = "https://example.invalid/generator.jar", "https://example.invalid/jre.tar.gz"


def _archive(name: str = JAVA) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.size, info.mode = 4, 0o755
        tar.addfile(info, io.BytesIO(b"java"))
    return buffer.getvalue()


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class _Release:
    """A release's pins and artifacts, counting what is fetched."""

    def __init__(self, archive: bytes | None = None) -> None:
        self.files = {JAR_URL: JAR, RUNTIME_URL: archive or _archive()}
        self.pins = installer.Pins(
            "7.0.0", installer.Artifact(JAR_URL, _sha256(JAR)), "21",
            {"linux_x64": installer.Runtime(RUNTIME_URL, _sha256(self.files[RUNTIME_URL]), JAVA)})
        self.fetched: list[str] = []

    def fetch(self, url: str) -> bytes:
        self.fetched.append(url)
        return self.files[url]

    def install(self, cache: Path, platform: str = "linux_x64") -> installer.Installed:
        return installer.install(pins=self.pins, cache=cache, fetch=self.fetch, platform_=platform)

    def installed(self, cache: Path) -> installer.Installed:
        return installer.installed(pins=self.pins, cache=cache, platform_="linux_x64")


def test_the_repository_pins_a_runtime_for_each_common_platform() -> None:
    pins = installer.read_pins()

    assert pins.generator_version == "7.29.0"
    assert pins.generator.url.endswith("/openapi-generator-cli-7.29.0.jar")
    assert set(pins.runtimes) == {"linux_x64", "linux_arm64", "darwin_x64", "darwin_arm64"}
    digests = [pins.generator.sha256, *(runtime.sha256 for runtime in pins.runtimes.values())]
    assert all(len(digest) == 64 and int(digest, 16) >= 0 for digest in digests)
    assert len(set(digests)) == len(digests)


@pytest.mark.parametrize(("system", "machine", "name"), [
    ("Linux", "x86_64", "linux_x64"), ("Linux", "aarch64", "linux_arm64"),
    ("Darwin", "x86_64", "darwin_x64"), ("Darwin", "arm64", "darwin_arm64"),
])
def test_the_platform_is_named_as_the_pins_name_it(system: str, machine: str, name: str) -> None:
    assert installer.platform_name(system, machine) == name


def test_matching_artifacts_install_the_jar_and_an_executable_runtime(tmp_path: Path) -> None:
    release = _Release()

    found = release.install(tmp_path)

    assert found.jar.read_bytes() == JAR
    assert os.access(found.java, os.X_OK)
    assert release.installed(tmp_path) == found
    assert [path.name for path in tmp_path.iterdir()] == [found.jar.parent.name]


@pytest.mark.parametrize("url", [JAR_URL, RUNTIME_URL])
def test_an_artifact_with_another_digest_is_refused_and_nothing_installed(tmp_path: Path, url: str) -> None:
    release = _Release()
    release.files[url] = b"another artifact"

    with pytest.raises(installer.InstallError, match=f"{url} has sha256 .* not the pinned"):
        release.install(tmp_path / "cache")

    assert not (tmp_path / "cache").exists()


def test_a_platform_with_no_pinned_runtime_is_refused_before_any_download(tmp_path: Path) -> None:
    release = _Release()

    with pytest.raises(installer.InstallError, match="pins no Java runtime for windows_x64"):
        release.install(tmp_path, platform="windows_x64")

    assert release.fetched == []


def test_an_archive_without_the_runtime_leaves_nothing_behind(tmp_path: Path) -> None:
    with pytest.raises(installer.InstallError, match="holds no jre/bin/java"):
        _Release(_archive("other")).install(tmp_path)

    assert list(tmp_path.iterdir()) == []


def test_an_absent_install_names_the_command_that_installs_it(tmp_path: Path) -> None:
    with pytest.raises(installer.InstallError, match="is not installed; run `make install-openapi-generator`"):
        _Release().installed(tmp_path)


@pytest.mark.parametrize("part", ["jar", "java"])
def test_an_altered_install_is_refused_and_a_new_one_replaces_it(tmp_path: Path, part: str) -> None:
    release = _Release()
    altered = getattr(release.install(tmp_path), part)
    altered.write_bytes(b"altered")

    with pytest.raises(installer.InstallError, match="is not what was installed there"):
        release.installed(tmp_path)

    release.install(tmp_path)
    assert altered.read_bytes() != b"altered"
    release.installed(tmp_path)


def test_the_command_installs_once(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    release = _Release()
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(installer, "read_pins", lambda: release.pins)
    monkeypatch.setattr(installer, "platform_name", lambda: "linux_x64")

    assert installer.main([], fetch=release.fetch) == 0
    assert release.fetched == [JAR_URL, RUNTIME_URL]
    assert installer.main([], fetch=release.fetch) == 0
    assert release.fetched == [JAR_URL, RUNTIME_URL]
    assert "already installed" in capsys.readouterr().out


def test_the_command_reports_a_refused_artifact_and_fails(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    release = _Release()
    release.files[JAR_URL] = b"another artifact"
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(installer, "read_pins", lambda: release.pins)
    monkeypatch.setattr(installer, "platform_name", lambda: "linux_x64")

    assert installer.main([], fetch=release.fetch) == 1
    assert "not the pinned" in capsys.readouterr().err
