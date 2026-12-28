"""The kit's built wheel, installed with its declared dependencies alone, carries the
storefront-connection vectors and replays them."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parents[2]
#: The one internal dependency the kit declares, built beside it so that it resolves.
INJECTED_TIME = KIT.parents[1] / "tools" / "injected-time"

#: The replay the unit tests use, which needs nothing but the kit.
REPLAY_MODULE = KIT / "tests" / "unit" / "connection_vector_replay.py"
VECTORS = (
    KIT / "src/market_identity/fixtures/storefront_connection_consent/vectors.json"
)
REPLAY = """
import sys
sys.path.insert(0, sys.argv[1])
import connection_vector_replay as replay
from market_identity.fixtures.storefront_connection_consent import load_vectors

assert "site-packages" in replay.wire.__file__
print(replay.replay(load_vectors()))
"""


def signed_vectors() -> int:
    vectors = json.loads(VECTORS.read_text())
    return (
        len(vectors["messages"])
        + len(vectors["refused_messages"])
        + len(vectors["consent_records"])
        + sum(
            "message" in step
            for sequence in vectors["sequences"] + vectors["grant_sequences"]
            for step in sequence["steps"]
        )
    )


def run(*command: str, cwd: Path) -> str:
    environment = {name: value for name, value in os.environ.items()
                   if name not in ("PYTHONPATH", "VIRTUAL_ENV")}
    result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_the_installed_wheel_replays_its_vectors(tmp_path: Path) -> None:
    uv = shutil.which("uv")
    if uv is None:
        pytest.fail("uv builds and installs the wheel")
    wheels = tmp_path / "wheels"
    for project in (INJECTED_TIME, KIT):
        run(uv, "build", "--wheel", "--out-dir", str(wheels), str(project), cwd=tmp_path)
    (identity_wheel,) = wheels.glob("arkhai_kit_identity-*.whl")
    environment = tmp_path / "environment"
    run(uv, "venv", str(environment), cwd=tmp_path)
    python = str(environment / "bin" / "python")
    # Refreshed, so that a wheel of the same version cached from an earlier build is
    # never installed in place of the one built above.
    run(uv, "pip", "install", "--refresh", "--python", python, "--find-links", str(wheels),
        str(identity_wheel), cwd=tmp_path)

    # Isolated and outside the checkout, so the kit and its vectors come from the
    # installed wheel; only the replay itself is copied in.
    replay = tmp_path / "replay"
    replay.mkdir()
    shutil.copy(REPLAY_MODULE, replay)
    count = run(python, "-I", "-c", REPLAY, str(replay), cwd=tmp_path)
    assert int(count) == signed_vectors()
