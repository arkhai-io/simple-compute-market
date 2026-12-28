"""Explicit buyer credential providers with no fallback or raw-value provider.

A provider generates, loads and deletes the secret an exact reference names. The
keyring and secret-file providers also store a secret handed to them, for exactly
what the configured account service delivers at login -- the account key and the
login's refresh token -- under the same checks as generation; the environment
provider is read-only.
"""

from __future__ import annotations

import base64
import importlib
import os
import secrets
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol, runtime_checkable

from market_identity.models import IdentityScheme
from market_identity.profiles import CredentialProviderKind, CredentialReference
from market_identity.registry import SecretMaterial

_MAX_SECRET_BYTES = 16 * 1024


class CredentialProviderError(RuntimeError):
    """A normalized provider failure that never includes secret material."""

    def __init__(
        self,
        reference: CredentialReference,
        operation: str,
        reason: str,
    ) -> None:
        self.provider = reference.provider
        self.reference_fingerprint = reference.fingerprint
        self.operation = operation
        self.reason = reason
        super().__init__(
            f"credential provider {reference.provider.value} could not {operation} "
            f"reference {reference.fingerprint}: {reason}"
        )


@runtime_checkable
class CredentialProvider(Protocol):
    """One exact credential backend selected by a tagged reference."""

    kind: CredentialProviderKind

    def load(self, reference: CredentialReference) -> bytes:
        """Load the exact referenced secret bytes without fallback or normalization."""

    def generate(
        self,
        reference: CredentialReference,
        *,
        scheme: IdentityScheme,
    ) -> None:
        """Generate a new secret exclusively at the exact reference."""

    def delete(self, reference: CredentialReference) -> None:
        """Delete the exact reference after provider-specific revalidation."""

    def store(self, reference: CredentialReference, secret: bytes, *, replace: bool = False) -> None:
        """Store ``secret`` at the exact reference: exclusively, as generation does,
        unless ``replace`` allows an existing secret there to be replaced."""


class CredentialProviderRegistry:
    """Closed exact dispatch for approved credential providers."""

    def __init__(self, providers: tuple[CredentialProvider, ...] = ()) -> None:
        self._providers: dict[CredentialProviderKind, CredentialProvider] = {}
        for provider in providers:
            self.register(provider)

    def register(self, provider: CredentialProvider) -> None:
        if not isinstance(provider.kind, CredentialProviderKind):
            raise TypeError("credential provider kind is not approved")
        if provider.kind in self._providers:
            raise ValueError(f"credential provider {provider.kind.value} is already registered")
        self._providers[provider.kind] = provider

    def provider(self, reference: CredentialReference) -> CredentialProvider:
        try:
            return self._providers[reference.provider]
        except KeyError as exc:
            raise CredentialProviderError(
                reference,
                "resolve",
                "selected provider is unavailable",
            ) from exc

    def load(self, reference: CredentialReference) -> bytes:
        return self.provider(reference).load(reference)

    def generate(
        self,
        reference: CredentialReference,
        *,
        scheme: IdentityScheme,
    ) -> None:
        self.provider(reference).generate(reference, scheme=scheme)

    def delete(self, reference: CredentialReference) -> None:
        self.provider(reference).delete(reference)

    def store(self, reference: CredentialReference, secret: bytes, *, replace: bool = False) -> None:
        self.provider(reference).store(reference, secret, replace=replace)

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(sorted(kind.value for kind in self._providers))


class KeyringCredentialProvider:
    """OS keyring adapter imported lazily only when this provider is selected."""

    kind = CredentialProviderKind.KEYRING

    def load(self, reference: CredentialReference) -> bytes:
        service, entry = _keyring_parts(reference)
        keyring = self._backend(reference, "load")
        try:
            value = keyring.get_password(service, entry)
        except BaseException as exc:
            raise CredentialProviderError(reference, "load", "backend error") from exc
        if not value:
            raise CredentialProviderError(reference, "load", "entry is missing")
        return value.encode("utf-8")

    def generate(
        self,
        reference: CredentialReference,
        *,
        scheme: IdentityScheme,
    ) -> None:
        if scheme is not IdentityScheme.ED25519:
            raise CredentialProviderError(
                reference,
                "generate",
                "only Ed25519 generation is supported",
            )
        service, entry = _keyring_parts(reference)
        keyring = self._backend(reference, "generate")
        try:
            if keyring.get_password(service, entry) is not None:
                raise CredentialProviderError(
                    reference,
                    "generate",
                    "entry already exists",
                )
            value = _new_ed25519_seed()
            keyring.set_password(service, entry, value)
        except CredentialProviderError:
            raise
        except BaseException as exc:
            raise CredentialProviderError(reference, "generate", "backend error") from exc

    def store(self, reference: CredentialReference, secret: bytes, *, replace: bool = False) -> None:
        """Store ``secret`` as :meth:`CredentialProvider.store` does.

        A backend may write the entry and then raise, so when the write raises the
        entry is read back: holding the value written, the write took effect and the
        store returns; holding anything else, nothing was replaced and the failure is
        a :class:`CredentialProviderError`. When the read-back fails too, whether the
        entry was replaced is unknown, and the backend's exception propagates
        unchanged, untyped, so no caller takes it for a write that did not happen.
        """

        value = _storable(reference, secret).decode("utf-8")
        service, entry = _keyring_parts(reference)
        keyring = self._backend(reference, "store")
        try:
            if not replace and keyring.get_password(service, entry) is not None:
                raise CredentialProviderError(reference, "store", "entry already exists")
        except CredentialProviderError:
            raise
        except BaseException as exc:
            raise CredentialProviderError(reference, "store", "backend error") from exc
        try:
            keyring.set_password(service, entry, value)
        except Exception as exc:
            unknown = False
            try:
                held = keyring.get_password(service, entry)
            except Exception:
                unknown = True
            if unknown:
                raise
            if held == value:
                return
            raise CredentialProviderError(reference, "store", "backend error") from exc
        except BaseException as exc:
            raise CredentialProviderError(reference, "store", "backend error") from exc

    def delete(self, reference: CredentialReference) -> None:
        service, entry = _keyring_parts(reference)
        keyring = self._backend(reference, "delete")
        try:
            if keyring.get_password(service, entry) is None:
                raise CredentialProviderError(reference, "delete", "entry is missing")
            keyring.delete_password(service, entry)
        except CredentialProviderError:
            raise
        except BaseException as exc:
            raise CredentialProviderError(reference, "delete", "backend error") from exc

    @staticmethod
    def _backend(reference: CredentialReference, operation: str):
        try:
            keyring = importlib.import_module("keyring")
            backend = keyring.get_keyring()
            priority = getattr(backend, "priority", 0)
            if callable(priority):
                priority = priority()
            if not isinstance(priority, (int, float)) or priority <= 0:
                raise RuntimeError("unusable backend")
            return keyring
        except BaseException as exc:
            raise CredentialProviderError(
                reference,
                operation,
                "no usable OS keyring backend",
            ) from exc


class SecretFileCredentialProvider:
    """No-follow, owner-only regular-file credential storage."""

    kind = CredentialProviderKind.SECRET_FILE

    def load(self, reference: CredentialReference) -> bytes:
        fd = _open_secret_file(reference, operation="load")
        try:
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(fd, 4096)
                if not chunk:
                    break
                total += len(chunk)
                if total > _MAX_SECRET_BYTES:
                    raise CredentialProviderError(
                        reference,
                        "load",
                        "secret exceeds bounded size",
                    )
                chunks.append(chunk)
            payload = b"".join(chunks)
            if not payload:
                raise CredentialProviderError(reference, "load", "secret is empty")
            return payload
        finally:
            os.close(fd)

    def generate(
        self,
        reference: CredentialReference,
        *,
        scheme: IdentityScheme,
    ) -> None:
        if scheme is not IdentityScheme.ED25519:
            raise CredentialProviderError(
                reference,
                "generate",
                "only Ed25519 generation is supported",
            )
        path = Path(reference.locator)
        _validate_parent(path, reference, "generate")
        _create_exclusive(path, _new_ed25519_seed().encode("ascii"), reference, "generate")

    def store(self, reference: CredentialReference, secret: bytes, *, replace: bool = False) -> None:
        payload = _storable(reference, secret)
        if reference.provider is not CredentialProviderKind.SECRET_FILE:
            raise CredentialProviderError(reference, "store", "provider kind mismatch")
        path = Path(reference.locator)
        _validate_parent(path, reference, "store")
        if not replace:
            _create_exclusive(path, payload, reference, "store")
            return
        # A replacement is written beside the secret and renamed over it, so a reader
        # sees the old secret or the new one, never a partial file. Renaming replaces
        # the name itself and never follows a symlink there, but a name that is not
        # an owner-only regular file is refused rather than replaced.
        _require_replaceable(path, reference)
        staged = path.with_name(f".{path.name}.{secrets.token_hex(8)}.staged")
        _write_exclusive(staged, payload, reference, "store")
        try:
            os.replace(staged, path)
        except OSError as exc:
            staged.unlink(missing_ok=True)
            raise CredentialProviderError(
                reference,
                "store",
                "secret file cannot be replaced safely",
            ) from exc
        _fsync_directory(path.parent)

    def delete(self, reference: CredentialReference) -> None:
        path = Path(reference.locator)
        fd = _open_secret_file(reference, operation="delete")
        try:
            opened = os.fstat(fd)
            try:
                current = path.stat(follow_symlinks=False)
            except OSError as exc:
                raise CredentialProviderError(
                    reference,
                    "delete",
                    "secret file changed before deletion",
                ) from exc
            if (opened.st_dev, opened.st_ino) != (current.st_dev, current.st_ino):
                raise CredentialProviderError(
                    reference,
                    "delete",
                    "secret file changed before deletion",
                )
            try:
                path.unlink()
            except OSError as exc:
                raise CredentialProviderError(
                    reference,
                    "delete",
                    "secret file cannot be deleted safely",
                ) from exc
        finally:
            os.close(fd)
        _fsync_directory(path.parent)


class EnvironmentCredentialProvider:
    """Read-only exact environment-name credential injection."""

    kind = CredentialProviderKind.ENVIRONMENT

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self._environ = environ if environ is not None else os.environ

    def load(self, reference: CredentialReference) -> bytes:
        value = self._environ.get(reference.locator)
        if not value:
            raise CredentialProviderError(
                reference,
                "load",
                "exact environment variable is missing",
            )
        return value.encode("utf-8")

    def generate(
        self,
        reference: CredentialReference,
        *,
        scheme: IdentityScheme,
    ) -> None:
        raise CredentialProviderError(
            reference,
            "generate",
            "environment provider is read-only",
        )

    def delete(self, reference: CredentialReference) -> None:
        raise CredentialProviderError(
            reference,
            "delete",
            "environment provider is read-only",
        )

    def store(self, reference: CredentialReference, secret: bytes, *, replace: bool = False) -> None:
        raise CredentialProviderError(
            reference,
            "store",
            "environment provider is read-only",
        )


def default_credential_registry(
    *,
    environ: Mapping[str, str] | None = None,
) -> CredentialProviderRegistry:
    """Return all approved providers without initializing any external backend."""

    return CredentialProviderRegistry(
        (
            KeyringCredentialProvider(),
            SecretFileCredentialProvider(),
            EnvironmentCredentialProvider(environ),
        )
    )


def _keyring_parts(reference: CredentialReference) -> tuple[str, str]:
    if reference.provider is not CredentialProviderKind.KEYRING:
        raise CredentialProviderError(reference, "resolve", "provider kind mismatch")
    service, entry = reference.locator.split("/", 1)
    return service, entry


def _open_secret_file(reference: CredentialReference, *, operation: str) -> int:
    if reference.provider is not CredentialProviderKind.SECRET_FILE:
        raise CredentialProviderError(reference, operation, "provider kind mismatch")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        raise CredentialProviderError(
            reference,
            operation,
            "platform lacks no-follow file support",
        )
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | nofollow
    try:
        fd = os.open(reference.locator, flags)
    except OSError as exc:
        raise CredentialProviderError(
            reference,
            operation,
            "secret file is missing or unsafe",
        ) from exc
    try:
        status = os.fstat(fd)
        if not stat.S_ISREG(status.st_mode):
            raise CredentialProviderError(
                reference,
                operation,
                "secret file must be regular",
            )
        if status.st_uid != os.getuid():
            raise CredentialProviderError(
                reference,
                operation,
                "secret file must be owned by current user",
            )
        if stat.S_IMODE(status.st_mode) & 0o077:
            raise CredentialProviderError(
                reference,
                operation,
                "secret file must have owner-only permissions",
            )
        if status.st_size > _MAX_SECRET_BYTES:
            raise CredentialProviderError(
                reference,
                operation,
                "secret exceeds bounded size",
            )
        return fd
    except BaseException:
        os.close(fd)
        raise


def _storable(reference: CredentialReference, secret: bytes) -> bytes:
    """``secret`` as a provider stores it: non-empty UTF-8 text within the bound a
    load accepts, since a keyring holds text and a load refuses anything longer."""

    if not isinstance(secret, bytes) or not secret:
        raise CredentialProviderError(reference, "store", "secret is empty")
    if len(secret) > _MAX_SECRET_BYTES:
        raise CredentialProviderError(reference, "store", "secret exceeds bounded size")
    try:
        secret.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CredentialProviderError(reference, "store", "secret is not text") from exc
    return secret


def _create_exclusive(path: Path, payload: bytes, reference: CredentialReference, operation: str) -> None:
    """Create ``path`` as :func:`_write_exclusive` does and fsync its directory.

    When the directory fsync fails, removing the file just created is attempted
    before the failure propagates unchanged. A removal that fails too leaves the
    file in place, unreported: an orphan secret at a reference no profile names.
    """

    _write_exclusive(path, payload, reference, operation)
    try:
        _fsync_directory(path.parent)
    except BaseException:
        try:
            path.unlink()
        except OSError:
            pass
        raise


def _write_exclusive(path: Path, payload: bytes, reference: CredentialReference, operation: str) -> None:
    """Create ``path`` owner-only, never through a symlink or over an existing file,
    holding ``payload``, fsynced; a failed write leaves no partial file."""

    nofollow = getattr(os, "O_NOFOLLOW", 0)
    if not nofollow:
        raise CredentialProviderError(
            reference,
            operation,
            "platform lacks no-follow file support",
        )
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC", 0) | nofollow
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError as exc:
        raise CredentialProviderError(
            reference,
            operation,
            "secret file already exists",
        ) from exc
    except OSError as exc:
        raise CredentialProviderError(
            reference,
            operation,
            "secret file cannot be created safely",
        ) from exc
    try:
        os.fchmod(fd, 0o600)
        written = 0
        while written < len(payload):
            written += os.write(fd, payload[written:])
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            path.unlink()
        except OSError:
            pass
        raise
    else:
        os.close(fd)


def _require_replaceable(path: Path, reference: CredentialReference) -> None:
    """Refuse to replace anything at ``path`` but an owner-only regular file, or
    nothing at all."""

    try:
        status = path.stat(follow_symlinks=False)
    except FileNotFoundError:
        return
    except OSError as exc:
        raise CredentialProviderError(reference, "store", "secret file is unsafe") from exc
    if (
        not stat.S_ISREG(status.st_mode)
        or status.st_uid != os.getuid()
        or stat.S_IMODE(status.st_mode) & 0o077
    ):
        raise CredentialProviderError(reference, "store", "secret file is unsafe")


def _validate_parent(
    path: Path,
    reference: CredentialReference,
    operation: str,
) -> None:
    try:
        status = path.parent.stat()
    except OSError as exc:
        raise CredentialProviderError(
            reference,
            operation,
            "secret directory is missing",
        ) from exc
    if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.getuid():
        raise CredentialProviderError(
            reference,
            operation,
            "secret directory must be current-user owned",
        )
    if stat.S_IMODE(status.st_mode) & 0o022:
        raise CredentialProviderError(
            reference,
            operation,
            "secret directory must deny group/other writes",
        )


def _new_ed25519_seed() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


def _fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
