"""Custody of a connection's client key and device code, beside the overlay.

The client key is a fresh Ed25519 key per connection, generated exclusively as an
owner-only ``secret_file.v1`` credential through the identity kit's providers, so
an existing key is never replaced and only its public principal leaves this module.
The device code, the start's polling credential, is kept the same way in its own
owner-only file, created exclusively. Both are deleted once the connection is
verified or has ended. Neither is an issued credential: those live only in the
overlay.
"""

from __future__ import annotations

import os
from pathlib import Path

from market_identity import (
    CredentialProviderError,
    CredentialProviderKind,
    CredentialProviderRegistry,
    CredentialReference,
    Identity,
    IdentityScheme,
    Signer,
    create_signer,
    default_credential_registry,
)

CLIENT_KEY_SCHEME = IdentityScheme.ED25519
"""The scheme a connection's client key is generated in."""

CLIENT_KEY_SUFFIX = ".connection-client-key"
DEVICE_CODE_SUFFIX = ".connection-device-code"


class CustodyError(RuntimeError):
    """A client key or device code cannot be kept, read or deleted. Names the
    reference by its fingerprint, never a secret."""


def _reference_beside(overlay: Path, suffix: str) -> CredentialReference:
    locator = os.path.abspath(f"{overlay}{suffix}")
    return CredentialReference(provider=CredentialProviderKind.SECRET_FILE, locator=locator)


def client_key_reference(overlay: Path) -> CredentialReference:
    """Where a connection on ``overlay`` keeps its client key."""
    return _reference_beside(overlay, CLIENT_KEY_SUFFIX)


def device_code_reference(overlay: Path) -> CredentialReference:
    """Where a connection on ``overlay`` keeps its device code."""
    return _reference_beside(overlay, DEVICE_CODE_SUFFIX)


def _providers(registry: CredentialProviderRegistry | None) -> CredentialProviderRegistry:
    return registry or default_credential_registry()


def create_client_key(
    overlay: Path, *, registry: CredentialProviderRegistry | None = None
) -> Identity:
    """Generate the connection's client key exclusively; returns its principal."""
    providers = _providers(registry)
    reference = client_key_reference(overlay)
    try:
        providers.generate(reference, scheme=CLIENT_KEY_SCHEME)
    except CredentialProviderError as exc:
        raise CustodyError(f"the connection's client key cannot be created: {exc}") from None
    return client_key_signer(overlay, registry=providers).identity


def client_key_signer(
    overlay: Path, *, registry: CredentialProviderRegistry | None = None
) -> Signer:
    """The signer the connection's kept client key builds."""
    reference = client_key_reference(overlay)
    try:
        secret = _providers(registry).load(reference)
    except CredentialProviderError as exc:
        raise CustodyError(f"the connection's client key cannot be loaded: {exc}") from None
    # The scheme's own refusal is dropped: it is raised while decoding the
    # secret, and nothing raised there may reach a log.
    try:
        return create_signer(CLIENT_KEY_SCHEME, secret.strip())
    except (TypeError, ValueError):
        raise CustodyError(
            f"the connection's client key {reference.fingerprint} is not a valid "
            f"{CLIENT_KEY_SCHEME.value} key"
        ) from None


def keep_device_code(
    overlay: Path, device_code: str, *, registry: CredentialProviderRegistry | None = None
) -> None:
    """Keep the start's device code exclusively, owner-only."""
    reference = device_code_reference(overlay)
    try:
        _providers(registry).store(reference, device_code.encode("utf-8"))
    except CredentialProviderError as exc:
        raise CustodyError(f"the connection's device code cannot be kept: {exc}") from None


def load_device_code(
    overlay: Path, *, registry: CredentialProviderRegistry | None = None
) -> str:
    """The kept device code."""
    reference = device_code_reference(overlay)
    try:
        return _providers(registry).load(reference).decode("utf-8")
    except CredentialProviderError as exc:
        raise CustodyError(f"the connection's device code cannot be loaded: {exc}") from None


def discard_custody(
    overlay: Path, *, registry: CredentialProviderRegistry | None = None
) -> None:
    """Delete the client key and device code, each where it is kept."""
    providers = _providers(registry)
    for reference in (client_key_reference(overlay), device_code_reference(overlay)):
        path = Path(reference.locator)
        if not path.exists() and not path.is_symlink():
            continue
        try:
            providers.delete(reference)
        except CredentialProviderError as exc:
            raise CustodyError(f"a connection's kept secret cannot be deleted: {exc}") from None


__all__ = [
    "CLIENT_KEY_SCHEME",
    "CLIENT_KEY_SUFFIX",
    "DEVICE_CODE_SUFFIX",
    "CustodyError",
    "client_key_reference",
    "client_key_signer",
    "create_client_key",
    "device_code_reference",
    "discard_custody",
    "keep_device_code",
    "load_device_code",
]
