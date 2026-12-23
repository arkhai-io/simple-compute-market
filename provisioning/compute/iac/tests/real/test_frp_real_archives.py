"""The packaged pins against the archives the frp release publishes.

Needs the network, so the default suite and the native gate leave it out, and an
archive that cannot be fetched is an error, never a skip. Each archive is verified
against its digest before anything is read from it, and nothing it holds is run or
written to disk.
"""

from __future__ import annotations

import hashlib
import io
import struct
import tarfile
import unittest
import urllib.request
from pathlib import Path, PurePosixPath

import yaml

PINS = Path(__file__).resolve().parents[2] / "ansible/roles/frp-binary/files/frp-pins.yml"
DOWNLOAD_TIMEOUT_SECONDS = 120
# The ELF header's `e_machine` value for each platform's architecture.
ELF_MACHINES = {"linux_amd64": 62, "linux_arm64": 183}


def fetch(url: str, sha256: str) -> bytes:
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response:
        content = response.read()
    digest = hashlib.sha256(content).hexdigest()
    if digest != sha256:
        raise AssertionError(f"{url} has SHA-256 {digest}, not its pin {sha256}")
    return content


def members(archive: bytes, names: set[str]) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as opened:
        for member in opened.getmembers():
            name = PurePosixPath(member.name).name
            if member.isfile() and name in names:
                assert name not in found, f"the archive holds {name} twice"
                found[name] = opened.extractfile(member).read()
    return found


class PinnedArchiveTests(unittest.TestCase):
    def test_each_pinned_archive_holds_its_pinned_binaries_for_its_platform(self):
        archives = yaml.safe_load(PINS.read_text(encoding="utf-8"))["archives"]
        self.assertEqual(sorted(ELF_MACHINES), sorted(archives))

        for platform, archive in archives.items():
            with self.subTest(platform=platform):
                binaries = members(
                    fetch(archive["url"], archive["sha256"]), set(archive["binaries"])
                )
                self.assertEqual(sorted(archive["binaries"]), sorted(binaries))
                for name, content in binaries.items():
                    self.assertEqual(
                        archive["binaries"][name], hashlib.sha256(content).hexdigest(), name
                    )
                    # A little-endian ELF file: `e_machine` is the halfword at 18.
                    self.assertEqual((b"\x7fELF", 1), (content[:4], content[5]), name)
                    self.assertEqual(
                        ELF_MACHINES[platform], struct.unpack_from("<H", content, 18)[0], name
                    )
                print(f"{platform}: {archive['url']} and {sorted(binaries)} verified")


if __name__ == "__main__":
    unittest.main()
