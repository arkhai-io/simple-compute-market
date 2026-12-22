"""The seller stack's image, and the gate that fails when its tests skip.

These tests start ``compose/seller.yml``'s storefront container, so they run only
where Docker and the image they are given are present. ``SELLER_STACK_IMAGE``
names that image's tag, a build of this checkout's storefront; nothing defaults it,
so a run never reads a stale local ``arkhai:storefront``. Without it, or without
Docker or the image it names, every test here skips. ``SELLER_STACK_REQUIRED=1``,
which ``make test-seller-stack`` sets, makes each of those a failure, and fails a
run in which any test skipped or none ran.
"""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

GATE = os.environ.get("SELLER_STACK_REQUIRED") == "1"

_skipped = 0
_ran = 0


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    global _skipped, _ran
    if report.skipped:
        _skipped += 1
    elif report.when == "call":
        _ran += 1


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if GATE and (_skipped or not _ran):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def _unavailable(reason: str) -> None:
    if GATE:
        pytest.fail(f"{reason}, and SELLER_STACK_REQUIRED=1 refuses to skip")
    pytest.skip(reason)


@pytest.fixture
def seller_stack_image() -> str:
    """The storefront image the stack runs, present locally."""
    image = os.environ.get("SELLER_STACK_IMAGE", "")
    if not image:
        _unavailable("SELLER_STACK_IMAGE names no storefront image to run")
    if shutil.which("docker") is None:
        _unavailable("Docker is required to start compose/seller.yml's storefront")
    found = subprocess.run(["docker", "image", "inspect", image], capture_output=True, text=True)
    if found.returncode != 0:
        _unavailable(f"the image {image} is absent; `make build-storefront` builds it")
    return image
