"""The buyer's owner-only cache for market certificates from login and refresh."""

from __future__ import annotations

import os
import uuid
from collections.abc import Mapping
from pathlib import Path

from market_identity import (
    CredentialProviderError,
    CredentialProviderKind,
    CredentialReference,
    SecretFileCredentialProvider,
)


def certificate_cache_path(
    profile_id: uuid.UUID, environ: Mapping[str, str] | None = None
) -> Path:
    """The path of a profile's cached market certificate, in the CLI's XDG state
    directory; logout deletes it with the session."""

    values = environ if environ is not None else os.environ
    state = values.get("XDG_STATE_HOME")
    base = Path(state) if state else Path.home() / ".local" / "state"
    return (base / "arkhai" / "buyer" / "certificates" / f"{profile_id}.jwt").absolute()


class CertificateCache:
    """One profile's cached market certificate: an owner-only file, written and read
    with the secret-file provider's owner, mode and no-follow checks."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._reference: CredentialReference | None
        try:
            self._reference = CredentialReference(
                provider=CredentialProviderKind.SECRET_FILE, locator=str(path)
            )
        except ValueError:
            self._reference = None
        self._files = SecretFileCredentialProvider()

    def load(self) -> str | None:
        """The cached certificate, or ``None`` where none is cached safely."""

        if self._reference is None:
            return None
        try:
            return self._files.load(self._reference).decode("ascii")
        except (CredentialProviderError, UnicodeDecodeError):
            return None

    def store(self, certificate: str) -> None:
        """Replace the cached certificate with ``certificate``, owner-only."""

        if self._reference is None:
            raise ValueError("the certificate cache needs a normalized absolute path")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._files.store(self._reference, certificate.encode("ascii"), replace=True)
