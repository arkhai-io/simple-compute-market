"""The storefront's signing credential as its deployment supplies it: a file whose
path ``[identity] credential_file`` names.

Every seed a test passes is a deterministic development value, never used on any
network.
"""

from __future__ import annotations

import base64
from pathlib import Path


def credential_file(directory: Path, seed: bytes) -> str:
    """Write the Ed25519 credential of ``seed`` under ``directory``, with the
    trailing newline an editor leaves, and return the path to configure."""
    path = Path(directory) / "storefront.credential"
    path.write_text(base64.urlsafe_b64encode(seed).rstrip(b"=").decode() + "\n", encoding="utf-8")
    return str(path)
