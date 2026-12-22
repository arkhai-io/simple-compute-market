"""Git and the root build context leave out the seller's secret overlay and
everything a command writing it keeps beside it, held with ``git check-ignore``
over each name such a command gives a file."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
OVERLAY = "storefront.secrets.toml"

#: What is written beside an overlay: the overlay, an operation's state record,
#: client key, device code and backup, the staged files of a write stopped part
#: way, and the holding directory of a removal stopped part way.
BESIDE = (
    f"{OVERLAY}.bak",
    f"{OVERLAY}.connection.json",
    f"{OVERLAY}.connection-client-key",
    f"{OVERLAY}.connection-device-code",
    f"{OVERLAY}.sc_01JF8Q2W7KEXAMPLE.bak",
    f".{OVERLAY}.k3j9x_2a.tmp",
    f".{OVERLAY}.connection.json.k3j9x_2a.tmp",
    f".{OVERLAY}.sc_01JF8Q2W7KEXAMPLE.bak.k3j9x_2a.tmp",
    f".{OVERLAY}.k3j9x_2a.removing/{OVERLAY}",
)


def _ignored(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", path], cwd=ROOT, check=False
    )
    assert result.returncode in (0, 1), path
    return result.returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        OVERLAY,
        f"seller-secrets/{OVERLAY}",
        "seller-secrets/anything-else",
        *(f"seller-secrets/{name}" for name in BESIDE),
        *(f"some/other/directory/{name}" for name in BESIDE),
    ],
)
def test_git_ignores_the_overlay_and_what_is_kept_beside_it(path: str) -> None:
    assert _ignored(path)


def test_the_committed_overlay_example_is_not_ignored() -> None:
    assert not _ignored("storefront.secrets.toml.example")


def test_the_root_build_context_leaves_out_the_overlay_and_its_directory() -> None:
    entries = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

    assert {
        "seller-secrets",
        "storefront.secrets.toml*",
        "!storefront.secrets.toml.example",
        ".storefront.secrets.toml.*",
    } <= set(entries)
