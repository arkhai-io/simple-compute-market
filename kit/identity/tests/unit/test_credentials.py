from __future__ import annotations

import importlib
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from market_identity import (
    CredentialProviderError,
    CredentialProviderKind,
    CredentialProviderRegistry,
    CredentialReference,
    Ed25519Signer,
    EnvironmentCredentialProvider,
    IdentityScheme,
    KeyringCredentialProvider,
    SecretFileCredentialProvider,
    create_signer,
    default_credential_registry,
)
from conftest import ED25519_SEED


def _encoded_seed() -> str:
    import base64

    return base64.urlsafe_b64encode(ED25519_SEED).rstrip(b"=").decode("ascii")


def _file_reference(path: Path) -> CredentialReference:
    return CredentialReference(
        provider=CredentialProviderKind.SECRET_FILE,
        locator=str(path.absolute()),
    )


def test_registry_dispatches_only_exact_selected_provider() -> None:
    calls: list[str] = []

    class Provider:
        kind = CredentialProviderKind.ENVIRONMENT

        def load(self, reference: CredentialReference) -> bytes:
            calls.append(reference.locator)
            return _encoded_seed().encode("ascii")

        def generate(self, reference: CredentialReference, *, scheme: IdentityScheme) -> None:
            raise AssertionError("not selected")

        def delete(self, reference: CredentialReference) -> None:
            raise AssertionError("not selected")

        def store(self, reference: CredentialReference, secret: bytes, *, replace: bool = False) -> None:
            raise AssertionError("not selected")

    reference = CredentialReference(
        provider=CredentialProviderKind.ENVIRONMENT,
        locator="EXACT_BUYER_SEED",
    )
    registry = CredentialProviderRegistry((Provider(),))
    assert registry.load(reference) == _encoded_seed().encode("ascii")
    assert calls == ["EXACT_BUYER_SEED"]
    missing = CredentialReference(
        provider=CredentialProviderKind.KEYRING,
        locator="arkhai/buyer",
    )
    with pytest.raises(CredentialProviderError, match="selected provider is unavailable"):
        registry.load(missing)
    assert calls == ["EXACT_BUYER_SEED"]


def test_default_registry_does_not_import_keyring_for_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imported: list[str] = []
    original = importlib.import_module

    def observing_import(name: str, package: str | None = None):
        imported.append(name)
        if name == "keyring":
            raise AssertionError("keyring must remain lazy")
        return original(name, package)

    monkeypatch.setattr(importlib, "import_module", observing_import)
    reference = CredentialReference(
        provider=CredentialProviderKind.ENVIRONMENT,
        locator="BUYER_SEED",
    )
    registry = default_credential_registry(environ={"BUYER_SEED": _encoded_seed()})
    assert registry.load(reference) == _encoded_seed().encode("ascii")
    assert "keyring" not in imported


def test_environment_provider_reads_one_exact_name_without_fallback() -> None:
    provider = EnvironmentCredentialProvider(
        {
            "BUYER_SEED": _encoded_seed(),
            "ARKHAI_IDENTITY_CREDENTIAL": "legacy-canary",
        }
    )
    reference = CredentialReference(
        provider=CredentialProviderKind.ENVIRONMENT,
        locator="BUYER_SEED",
    )
    secret = provider.load(reference)
    assert create_signer(IdentityScheme.ED25519, secret).identity == Ed25519Signer(
        ED25519_SEED
    ).identity
    missing = reference.model_copy(update={"locator": "MISSING_SEED"})
    with pytest.raises(CredentialProviderError) as error:
        provider.load(missing)
    assert "legacy-canary" not in str(error.value)
    with pytest.raises(CredentialProviderError, match="read-only"):
        provider.generate(reference, scheme=IdentityScheme.ED25519)
    with pytest.raises(CredentialProviderError, match="read-only"):
        provider.delete(reference)


@pytest.mark.parametrize(
    ("provider", "locator"),
    (
        (CredentialProviderKind.ENVIRONMENT, "contains-dash"),
        (CredentialProviderKind.SECRET_FILE, "relative/secret"),
        (CredentialProviderKind.KEYRING, "missing-separator"),
    ),
)
def test_reference_locator_is_strict(
    provider: CredentialProviderKind,
    locator: str,
) -> None:
    with pytest.raises(ValueError):
        CredentialReference(provider=provider, locator=locator)


def test_secret_file_exact_read_generate_delete_and_permissions(tmp_path: Path) -> None:
    directory = tmp_path / "secrets"
    directory.mkdir(mode=0o700)
    directory.chmod(0o700)
    reference = _file_reference(directory / "buyer.seed")
    provider = SecretFileCredentialProvider()
    provider.generate(reference, scheme=IdentityScheme.ED25519)
    assert oct(Path(reference.locator).stat().st_mode & 0o777) == "0o600"
    secret = provider.load(reference)
    assert create_signer(IdentityScheme.ED25519, secret).identity.scheme is (
        IdentityScheme.ED25519
    )
    provider.delete(reference)
    assert not Path(reference.locator).exists()
    with pytest.raises(CredentialProviderError, match="missing or unsafe"):
        provider.load(reference)


def test_secret_file_preserves_exact_bytes(tmp_path: Path) -> None:
    path = tmp_path / "seed"
    path.write_bytes(ED25519_SEED)
    path.chmod(0o600)
    provider = SecretFileCredentialProvider()
    assert provider.load(_file_reference(path)) == ED25519_SEED


@pytest.mark.parametrize("mode", (0o604, 0o640, 0o660, 0o666))
def test_secret_file_rejects_every_group_or_other_permission(
    tmp_path: Path,
    mode: int,
) -> None:
    path = tmp_path / "seed"
    path.write_text(_encoded_seed(), encoding="utf-8")
    path.chmod(mode)
    with pytest.raises(CredentialProviderError, match="owner-only"):
        SecretFileCredentialProvider().load(_file_reference(path))


def test_secret_file_rejects_symlink_and_non_regular_file(tmp_path: Path) -> None:
    target = tmp_path / "seed"
    target.write_text(_encoded_seed(), encoding="utf-8")
    target.chmod(0o600)
    link = tmp_path / "seed-link"
    link.symlink_to(target)
    provider = SecretFileCredentialProvider()
    with pytest.raises(CredentialProviderError, match="missing or unsafe"):
        provider.load(_file_reference(link))
    directory_reference = _file_reference(tmp_path)
    with pytest.raises(CredentialProviderError, match="regular"):
        provider.load(directory_reference)


def test_secret_file_revalidates_inode_before_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "seed"
    path.write_text(_encoded_seed(), encoding="utf-8")
    path.chmod(0o600)
    real_stat = Path.stat

    def changed_stat(self: Path, *args, **kwargs):
        status = real_stat(self, *args, **kwargs)
        if self == path and kwargs.get("follow_symlinks") is False:
            return SimpleNamespace(
                st_dev=status.st_dev,
                st_ino=status.st_ino + 1,
                st_mode=status.st_mode,
                st_uid=status.st_uid,
                st_size=status.st_size,
            )
        return status

    monkeypatch.setattr(Path, "stat", changed_stat)
    with pytest.raises(CredentialProviderError, match="changed before deletion"):
        SecretFileCredentialProvider().delete(_file_reference(path))
    assert path.exists()


def test_secret_file_rejects_non_current_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "seed"
    path.write_text(_encoded_seed(), encoding="utf-8")
    path.chmod(0o600)
    real_fstat = os.fstat

    def foreign_owner(fd: int):
        status = real_fstat(fd)
        return SimpleNamespace(
            st_mode=status.st_mode,
            st_uid=os.getuid() + 1,
            st_size=status.st_size,
        )

    monkeypatch.setattr(os, "fstat", foreign_owner)
    with pytest.raises(CredentialProviderError, match="owned by current user"):
        SecretFileCredentialProvider().load(_file_reference(path))


def test_generation_failure_cleans_partial_secret(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    directory = tmp_path / "secrets"
    directory.mkdir(mode=0o700)
    reference = _file_reference(directory / "seed")

    def fail_write(_fd: int, _payload: bytes) -> int:
        raise OSError("secret-canary backend detail")

    monkeypatch.setattr(os, "write", fail_write)
    with pytest.raises(OSError) as error:
        SecretFileCredentialProvider().generate(
            reference,
            scheme=IdentityScheme.ED25519,
        )
    assert "secret-canary backend detail" in str(error.value)
    assert not Path(reference.locator).exists()


@pytest.mark.parametrize("operation", ["generate", "store"])
def test_a_failed_directory_fsync_after_a_create_removes_the_created_secret(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    directory = tmp_path / "secrets"
    directory.mkdir(mode=0o700)
    reference = _file_reference(directory / "seed")
    real_fsync = os.fsync

    def fail_directory_fsync(fd: int) -> None:
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            raise OSError("directory fsync failed")
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_directory_fsync)
    provider = SecretFileCredentialProvider()
    with pytest.raises(OSError, match="directory fsync failed") as error:
        if operation == "generate":
            provider.generate(reference, scheme=IdentityScheme.ED25519)
        else:
            provider.store(reference, _encoded_seed().encode("ascii"))
    assert not isinstance(error.value, CredentialProviderError)
    assert not Path(reference.locator).exists()


def test_keyring_load_generate_delete_with_usable_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values: dict[tuple[str, str], str] = {}

    class Keyring:
        @staticmethod
        def get_keyring():
            return SimpleNamespace(priority=1)

        @staticmethod
        def get_password(service: str, entry: str) -> str | None:
            return values.get((service, entry))

        @staticmethod
        def set_password(service: str, entry: str, value: str) -> None:
            values[(service, entry)] = value

        @staticmethod
        def delete_password(service: str, entry: str) -> None:
            del values[(service, entry)]

    monkeypatch.setattr(importlib, "import_module", lambda name: Keyring)
    reference = CredentialReference(
        provider=CredentialProviderKind.KEYRING,
        locator="arkhai.market/buyer-profile",
    )
    provider = KeyringCredentialProvider()
    provider.generate(reference, scheme=IdentityScheme.ED25519)
    assert create_signer(IdentityScheme.ED25519, provider.load(reference)).identity.scheme is (
        IdentityScheme.ED25519
    )
    with pytest.raises(CredentialProviderError, match="already exists"):
        provider.generate(reference, scheme=IdentityScheme.ED25519)
    provider.delete(reference)
    with pytest.raises(CredentialProviderError, match="entry is missing"):
        provider.load(reference)


def test_keyring_unavailable_and_backend_exception_are_normalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reference = CredentialReference(
        provider=CredentialProviderKind.KEYRING,
        locator="arkhai.market/buyer-profile",
    )
    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name: SimpleNamespace(
            get_keyring=lambda: SimpleNamespace(priority=0),
        ),
    )
    with pytest.raises(CredentialProviderError, match="no usable OS keyring"):
        KeyringCredentialProvider().load(reference)

    canary = "PRIVATE-SEED-CANARY"

    class FailingKeyring:
        @staticmethod
        def get_keyring():
            return SimpleNamespace(priority=1)

        @staticmethod
        def get_password(_service: str, _entry: str) -> str:
            raise RuntimeError(canary)

    monkeypatch.setattr(importlib, "import_module", lambda name: FailingKeyring)
    with pytest.raises(CredentialProviderError) as error:
        KeyringCredentialProvider().load(reference)
    assert canary not in str(error.value)
    assert canary not in repr(error.value)


def test_reference_and_provider_errors_never_repr_secret_values() -> None:
    canary = "PRIVATE-SEED-CANARY"
    reference = CredentialReference(
        provider=CredentialProviderKind.ENVIRONMENT,
        locator="BUYER_SEED",
    )
    error = CredentialProviderError(reference, "load", "backend error")
    for value in (repr(reference), str(error), repr(error), repr(default_credential_registry())):
        assert canary not in value
        assert _encoded_seed() not in value


def _secrets_directory(tmp_path: Path) -> Path:
    directory = tmp_path / "secrets"
    directory.mkdir(mode=0o700)
    directory.chmod(0o700)
    return directory


def test_a_stored_secret_file_is_owner_only_and_loads_the_same_principal(tmp_path: Path) -> None:
    reference = _file_reference(_secrets_directory(tmp_path) / "account.key")
    provider = SecretFileCredentialProvider()

    provider.store(reference, _encoded_seed().encode("ascii"))

    assert oct(Path(reference.locator).stat().st_mode & 0o777) == "0o600"
    assert create_signer(IdentityScheme.ED25519, provider.load(reference)).identity == (
        Ed25519Signer(ED25519_SEED).identity
    )


def test_a_stored_secret_file_is_never_created_through_a_symlink(tmp_path: Path) -> None:
    directory = _secrets_directory(tmp_path)
    target = tmp_path / "elsewhere"
    link = directory / "account.key"
    link.symlink_to(target)
    provider = SecretFileCredentialProvider()

    for replace in (False, True):
        with pytest.raises(CredentialProviderError):
            provider.store(_file_reference(link), _encoded_seed().encode("ascii"), replace=replace)

    assert not target.exists()
    assert link.is_symlink()


def test_a_store_never_overwrites_a_secret_unless_asked_to_replace_it(tmp_path: Path) -> None:
    reference = _file_reference(_secrets_directory(tmp_path) / "session")
    provider = SecretFileCredentialProvider()
    provider.store(reference, b"refresh-token-one")

    with pytest.raises(CredentialProviderError, match="already exists"):
        provider.store(reference, b"refresh-token-two")
    assert provider.load(reference) == b"refresh-token-one"

    provider.store(reference, b"refresh-token-two", replace=True)
    assert provider.load(reference) == b"refresh-token-two"
    assert oct(Path(reference.locator).stat().st_mode & 0o777) == "0o600"
    assert [entry.name for entry in Path(reference.locator).parent.iterdir()] == ["session"]


def test_a_replacement_refuses_a_file_that_is_not_owner_only(tmp_path: Path) -> None:
    path = _secrets_directory(tmp_path) / "session"
    path.write_text("refresh-token-one", encoding="utf-8")
    path.chmod(0o644)

    with pytest.raises(CredentialProviderError, match="unsafe"):
        SecretFileCredentialProvider().store(_file_reference(path), b"refresh-token-two", replace=True)
    assert path.read_text(encoding="utf-8") == "refresh-token-one"


def test_a_store_into_a_group_writable_directory_is_refused(tmp_path: Path) -> None:
    directory = _secrets_directory(tmp_path)
    directory.chmod(0o770)

    with pytest.raises(CredentialProviderError, match="group/other"):
        SecretFileCredentialProvider().store(_file_reference(directory / "account.key"), b"secret")
    assert not (directory / "account.key").exists()


@pytest.mark.parametrize("secret", [b"", b"\xff\xfe", b"a" * (16 * 1024 + 1)])
def test_a_secret_no_provider_could_load_is_refused(tmp_path: Path, secret: bytes) -> None:
    reference = _file_reference(_secrets_directory(tmp_path) / "account.key")

    with pytest.raises(CredentialProviderError):
        SecretFileCredentialProvider().store(reference, secret)
    assert not Path(reference.locator).exists()


def test_a_keyring_store_round_trips_and_replaces_only_when_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    values: dict[tuple[str, str], str] = {}

    class Keyring:
        @staticmethod
        def get_keyring():
            return SimpleNamespace(priority=1)

        @staticmethod
        def get_password(service: str, entry: str) -> str | None:
            return values.get((service, entry))

        @staticmethod
        def set_password(service: str, entry: str, value: str) -> None:
            values[(service, entry)] = value

    monkeypatch.setattr(importlib, "import_module", lambda name: Keyring)
    key = CredentialReference(provider=CredentialProviderKind.KEYRING, locator="arkhai-market/profile:key")
    session = CredentialReference(provider=CredentialProviderKind.KEYRING, locator="arkhai-market/profile:session")
    provider = KeyringCredentialProvider()

    provider.store(key, _encoded_seed().encode("ascii"))
    provider.store(session, b"refresh-token-one")
    with pytest.raises(CredentialProviderError, match="already exists"):
        provider.store(session, b"refresh-token-two")
    provider.store(session, b"refresh-token-two", replace=True)

    assert create_signer(IdentityScheme.ED25519, provider.load(key)).identity == Ed25519Signer(ED25519_SEED).identity
    assert provider.load(session) == b"refresh-token-two"


class _BackendFault(Exception):
    """The exception a keyring backend raises in these tests."""


def _faulty_keyring(
    monkeypatch: pytest.MonkeyPatch, *, writes: bool, read_back: bool
) -> dict[tuple[str, str], str]:
    """A keyring whose ``set_password`` raises, after writing the entry when
    ``writes``; once it has raised, ``get_password`` raises unless ``read_back``."""

    values: dict[tuple[str, str], str] = {}
    raised = False

    class Keyring:
        @staticmethod
        def get_keyring():
            return SimpleNamespace(priority=1)

        @staticmethod
        def get_password(service: str, entry: str) -> str | None:
            if raised and not read_back:
                raise _BackendFault("read refused")
            return values.get((service, entry))

        @staticmethod
        def set_password(service: str, entry: str, value: str) -> None:
            nonlocal raised
            if writes:
                values[(service, entry)] = value
            raised = True
            raise _BackendFault("write reported failure")

    monkeypatch.setattr(importlib, "import_module", lambda name: Keyring)
    return values


_SESSION = CredentialReference(provider=CredentialProviderKind.KEYRING, locator="arkhai-market/profile:session")


def test_a_keyring_write_that_raises_after_writing_the_value_is_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values = _faulty_keyring(monkeypatch, writes=True, read_back=True)
    values[("arkhai-market", "profile:session")] = "refresh-token-one"

    KeyringCredentialProvider().store(_SESSION, b"refresh-token-two", replace=True)

    assert values[("arkhai-market", "profile:session")] == "refresh-token-two"


def test_a_keyring_write_that_raises_without_writing_is_a_provider_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values = _faulty_keyring(monkeypatch, writes=False, read_back=True)
    values[("arkhai-market", "profile:session")] = "refresh-token-one"

    with pytest.raises(CredentialProviderError, match="backend error") as raised:
        KeyringCredentialProvider().store(_SESSION, b"refresh-token-two", replace=True)

    assert isinstance(raised.value.__cause__, _BackendFault)
    assert values[("arkhai-market", "profile:session")] == "refresh-token-one"


def test_a_keyring_write_whose_outcome_cannot_be_read_back_raises_untyped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _faulty_keyring(monkeypatch, writes=True, read_back=False)

    with pytest.raises(_BackendFault, match="write reported failure") as raised:
        KeyringCredentialProvider().store(_SESSION, b"refresh-token-two", replace=True)

    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None


def test_the_environment_provider_refuses_to_store_and_writes_nothing() -> None:
    environ: dict[str, str] = {}
    reference = CredentialReference(provider=CredentialProviderKind.ENVIRONMENT, locator="BUYER_SEED")
    registry = default_credential_registry(environ=environ)

    with pytest.raises(CredentialProviderError, match="read-only"):
        registry.store(reference, _encoded_seed().encode("ascii"))
    assert environ == {}
