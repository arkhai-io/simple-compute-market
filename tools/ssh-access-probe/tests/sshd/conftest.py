"""A real `sshd` on loopback, and the gate that fails when its tests skip.

Each test gets its own server: a fresh server key, one authorized user key, and a log
at a level that records every authentication step. Without `sshd` on the machine the
tests skip, so the default suite runs anywhere. `SSHD_GATE=1`, which `make test-sshd`
sets, makes a missing `sshd`, a skipped test, or no test at all a failure.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

GATE = os.environ.get("SSHD_GATE") == "1"
SSHD_CANDIDATES = ("/usr/sbin/sshd", "/usr/local/sbin/sshd", "/usr/bin/sshd")

_skipped = 0


def pytest_collectreport(report: pytest.CollectReport) -> None:
    global _skipped
    if report.skipped:
        _skipped += 1


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    global _skipped
    if report.skipped:
        _skipped += 1


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    # The gate proves the probe against a real server only by running one: a skip is a failure.
    if GATE and (_skipped or session.testscollected == 0) and exitstatus == 0:
        session.exitstatus = 1


def _find(name: str, candidates: tuple[str, ...]) -> str | None:
    return shutil.which(name) or next((path for path in candidates if os.access(path, os.X_OK)), None)


@dataclass
class Sshd:
    """A running server and what it holds."""

    port: int
    user: str
    server_key_line: str
    authorized_key_line: str
    log: Path
    directory: Path

    def log_text(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")


def _keygen(path: Path) -> str:
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)], check=True)
    return Path(f"{path}.pub").read_text(encoding="utf-8").strip()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def sshd(tmp_path: Path) -> Iterator[Sshd]:
    binary = _find("sshd", SSHD_CANDIDATES)
    if binary is None or shutil.which("ssh-keygen") is None:
        message = "sshd and ssh-keygen are not installed"
        if GATE:
            pytest.fail(message)
        pytest.skip(message)
    user = os.environ.get("USER") or subprocess.run(["id", "-un"], capture_output=True, text=True,
                                                    check=True).stdout.strip()
    server_key = _keygen(tmp_path / "server_key")
    authorized = _keygen(tmp_path / "authorized_key")
    (tmp_path / "authorized_keys").write_text(authorized + "\n", encoding="utf-8")
    port = _free_port()
    log = tmp_path / "sshd.log"
    config = tmp_path / "sshd_config"
    config.write_text(
        "\n".join([
            "ListenAddress 127.0.0.1",
            f"Port {port}",
            f"HostKey {tmp_path / 'server_key'}",
            f"AuthorizedKeysFile {tmp_path / 'authorized_keys'}",
            f"PidFile {tmp_path / 'sshd.pid'}",
            "StrictModes no",
            "UsePAM no",
            "PasswordAuthentication no",
            "KbdInteractiveAuthentication no",
            "PubkeyAuthentication yes",
            "LogLevel DEBUG2",
            "",
        ]),
        encoding="utf-8",
    )
    with log.open("wb") as sink:
        process = subprocess.Popen([binary, "-D", "-e", "-f", str(config)], stderr=sink, stdout=sink)
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                if process.poll() is not None:
                    pytest.fail(f"sshd exited: {log.read_text(errors='replace')}")
                time.sleep(0.05)
        else:
            pytest.fail("sshd did not listen within 10 seconds")
        yield Sshd(port, user, server_key, authorized, log, tmp_path)
    finally:
        process.terminate()
        process.wait(timeout=10)
