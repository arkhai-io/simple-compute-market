"""The generator and its Java runtime install only from artifacts matching their pinned
sha256s, and an install that is present and unaltered is left alone."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from openapi_build import openapi_generator
from openapi_build.openapi_generator import Installed, Pins, Runtime
from openapi_build.programs import Artifact, InstallError
from tests.fixtures.programs import archive

JAR = b"the generator"
JAVA = "jre/bin/java"
JAR_URL, RUNTIME_URL = "https://example.invalid/generator.jar", "https://example.invalid/jre.tar.gz"


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class Release:
    """A release's pins and artifacts, counting what is fetched."""

    def __init__(self, java: str = JAVA) -> None:
        self.files = {JAR_URL: JAR, RUNTIME_URL: archive(java, b"java")}
        self.pins = Pins("7.0.0", Artifact(JAR_URL, _sha256(JAR)), "21",
                         {"linux_x64": Runtime(RUNTIME_URL, _sha256(self.files[RUNTIME_URL]), JAVA)})
        self.fetched: list[str] = []

    def fetch(self, url: str) -> bytes:
        self.fetched.append(url)
        return self.files[url]

    def install(self, cache: Path, platform: str = "linux_x64") -> tuple[Installed, bool]:
        return openapi_generator.ensure_installed(pins=self.pins, cache=cache, fetch=self.fetch, platform=platform)

    def installed(self, cache: Path) -> Installed:
        return openapi_generator.installed(pins=self.pins, cache=cache, platform="linux_x64")


def _held(cache: Path) -> list[str]:
    """What the cache holds beside its lock."""

    return [path.name for path in cache.iterdir() if path.name != "lock"]


def test_a_runtime_is_pinned_for_each_common_platform() -> None:
    pins = openapi_generator.read_pins()

    assert pins.generator_version == "7.29.0"
    assert pins.generator.url.endswith("/openapi-generator-cli-7.29.0.jar")
    assert set(pins.runtimes) == {"linux_x64", "linux_arm64", "darwin_x64", "darwin_arm64"}
    digests = [pins.generator.sha256, *(runtime.sha256 for runtime in pins.runtimes.values())]
    assert all(len(digest) == 64 and int(digest, 16) for digest in digests)
    assert len(set(digests)) == len(digests)


def test_matching_artifacts_install_the_jar_and_an_executable_runtime_once(tmp_path: Path) -> None:
    release = Release()

    found, made = release.install(tmp_path)

    assert made
    assert found.jar.read_bytes() == JAR
    assert os.access(found.java, os.X_OK)
    assert _held(tmp_path) == [found.jar.parent.name]
    assert release.installed(tmp_path) == found
    assert release.install(tmp_path) == (found, False)
    assert release.fetched == [JAR_URL, RUNTIME_URL]


@pytest.mark.parametrize("url", [JAR_URL, RUNTIME_URL])
def test_an_artifact_with_another_digest_is_refused_and_nothing_installed(tmp_path: Path, url: str) -> None:
    release = Release()
    release.files[url] = b"another artifact"

    with pytest.raises(InstallError, match=f"{url} has sha256 .* not the pinned"):
        release.install(tmp_path)

    assert _held(tmp_path) == []


def test_a_platform_with_no_pinned_runtime_is_refused_before_any_download(tmp_path: Path) -> None:
    release = Release()

    with pytest.raises(InstallError, match="no Java runtime is pinned for windows_x64; one is for linux_x64"):
        release.install(tmp_path, platform="windows_x64")

    assert release.fetched == []


def test_an_archive_without_the_runtime_leaves_nothing_behind(tmp_path: Path) -> None:
    with pytest.raises(InstallError, match="holds no jre/bin/java"):
        Release("other").install(tmp_path)

    assert _held(tmp_path) == []


def test_an_absent_install_names_the_command_that_installs_it(tmp_path: Path) -> None:
    with pytest.raises(InstallError, match="is not installed; run `openapi-build install`"):
        Release().installed(tmp_path)


@pytest.mark.parametrize("part", ["jar", "java"])
def test_an_altered_install_is_refused_and_a_new_one_replaces_it(tmp_path: Path, part: str) -> None:
    release = Release()
    found, _ = release.install(tmp_path)
    altered: Path = getattr(found, part)
    altered.write_bytes(b"altered")

    with pytest.raises(InstallError, match="is not what was installed there"):
        release.installed(tmp_path)

    assert release.install(tmp_path) == (found, True)
    assert altered.read_bytes() != b"altered"
