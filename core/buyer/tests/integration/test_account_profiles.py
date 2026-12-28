"""The profile service's account-bound profiles over a real store and real secret
files: creation leaving no secret when its store write fails, rotation refused,
deletion removing the session beside the key, and an ended session leaving no
cached certificate when its refresh token cannot be deleted."""

from __future__ import annotations

import base64
import fcntl
import os
import stat
import uuid
from pathlib import Path

import pytest

from core_buyer.account_certificates import CertificateCache
from core_buyer.profile_service import BuyerProfileService, ProfileServiceError
from market_identity import (
    AccountBinding,
    CredentialProviderError,
    CredentialProviderKind,
    CredentialReference,
    Ed25519Signer,
    ProfileRepository,
    default_credential_registry,
)

_ISSUER = "https://accounts.example.net"
_SUBJECT = "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"


def _seed(value: bytes) -> bytes:
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def _file(path: Path) -> CredentialReference:
    return CredentialReference(provider=CredentialProviderKind.SECRET_FILE, locator=str(path))


def _service(tmp_path: Path) -> BuyerProfileService:
    data = tmp_path / "data"
    data.mkdir(mode=0o700, exist_ok=True)
    return BuyerProfileService(
        ProfileRepository((data / "profiles.json").absolute()),
        default_credential_registry(environ={}),
        run_logs_directory=(tmp_path / "runs").absolute(),
    )


def _secrets(tmp_path: Path) -> Path:
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    return secrets


def _create(service: BuyerProfileService, key_file: Path, *, name: str = "account"):
    return service.create_account_profile(
        profile_id=uuid.uuid4(),
        name=name,
        principal=Ed25519Signer(b"k" * 32).identity,
        key_reference=_file(key_file),
        key_secret=_seed(b"k" * 32),
        account=AccountBinding(
            issuer=_ISSUER, subject=_SUBJECT, session=_file(Path(f"{key_file}.session"))
        ),
        refresh_token=b"refresh-token",
    )


def test_session_lock_is_owner_only_and_beside_the_store(tmp_path: Path) -> None:
    service = _service(tmp_path)
    profile_id = uuid.uuid4()
    path = service.repository.path.with_name(f".{profile_id}.session.lock")

    with service.session_lock(profile_id):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert path.stat().st_uid == tmp_path.stat().st_uid
        with path.open("rb") as lock:
            with pytest.raises(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with service.repository.lock_path.open("ab") as store_lock:
            fcntl.flock(store_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_session_lock_releases_after_an_exception(tmp_path: Path) -> None:
    service = _service(tmp_path)
    profile_id = uuid.uuid4()
    path = service.repository.path.with_name(f".{profile_id}.session.lock")

    with pytest.raises(RuntimeError, match="refresh failed"):
        with service.session_lock(profile_id):
            raise RuntimeError("refresh failed")

    with path.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_session_lock_refuses_a_symbolic_link_without_changing_its_target(tmp_path: Path) -> None:
    service = _service(tmp_path)
    profile_id = uuid.uuid4()
    target = tmp_path / "unrelated"
    target.write_text("untouched")
    target.chmod(0o640)
    (service.repository.path.with_name(f".{profile_id}.session.lock")).symlink_to(target)

    with pytest.raises(ProfileServiceError, match="could not acquire"), service.session_lock(profile_id):
        pytest.fail("the symbolic link must be refused")
    assert target.read_text() == "untouched"
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


def test_session_lock_refuses_a_directory_writable_by_other_users(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.repository.path.parent.chmod(0o770)
    with pytest.raises(ProfileServiceError, match="directory must be owner-controlled"):
        with service.session_lock(uuid.uuid4()):
            pytest.fail("the shared directory must be refused")


def test_an_account_bound_profile_refuses_rotation_before_generating_a_key(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    secrets = _secrets(tmp_path)
    _create(service, (secrets / "account.key").absolute())
    before = service.show("account")
    replacement = (secrets / "replacement").absolute()
    with pytest.raises(ProfileServiceError, match="bound to account .* cannot rotate"):
        service.rotate("account", replacement_reference=_file(replacement), generate=True)
    assert not replacement.exists()
    assert service.show("account") == before


def test_deleting_an_account_bound_profile_deletes_its_session_beside_its_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _service(tmp_path)
    key_file = (_secrets(tmp_path) / "account.key").absolute()
    created = _create(service, key_file).profile
    service.retire("account")
    delete_secret = service.providers.delete
    observed: list[CredentialReference] = []

    def checked_delete(reference: CredentialReference) -> None:
        path = service.repository.path.with_name(f".{created.profile_id}.session.lock")
        with path.open("ab") as lock, pytest.raises(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        observed.append(reference)
        delete_secret(reference)

    monkeypatch.setattr(service.providers, "delete", checked_delete)
    result = service.delete("account", confirm_history_release=True, delete_credentials=True)
    assert len(result.deleted_credential_references) == 2
    assert len(observed) == 2
    assert not key_file.exists()
    assert not Path(f"{key_file}.session").exists()


def test_a_second_profile_for_a_bound_account_is_refused(tmp_path: Path) -> None:
    service = _service(tmp_path)
    secrets = _secrets(tmp_path)
    _create(service, (secrets / "account.key").absolute())
    with pytest.raises(ProfileServiceError, match="already bound to profile 'account'"):
        _create(service, (secrets / "again.key").absolute(), name="again")
    assert sorted(path.name for path in secrets.iterdir()) == [
        "account.key", "account.key.session",
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="a directory's mode does not bind root")
def test_an_account_profile_whose_store_write_fails_leaves_no_secret(tmp_path: Path) -> None:
    service = _service(tmp_path)
    secrets = _secrets(tmp_path)
    # The store's lock file exists from earlier work; with the store's directory
    # closed to writes, the profile cannot be staged there.
    service.repository.lock_path.touch(mode=0o600)
    service.repository.path.parent.chmod(0o500)
    try:
        with pytest.raises(OSError):
            _create(service, (secrets / "account.key").absolute())
    finally:
        service.repository.path.parent.chmod(0o700)
    assert list(secrets.iterdir()) == []
    assert not service.repository.path.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="a directory's mode does not bind root")
def test_an_ended_session_whose_token_cannot_be_deleted_leaves_no_cached_certificate(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    secrets = _secrets(tmp_path)
    created = _create(service, (secrets / "account.key").absolute()).profile
    cache = CertificateCache((tmp_path / "state" / f"{created.profile_id}.jwt").absolute())
    cache.store("header.eyJleHAiOjk5OTk5OTk5OTl9.signature")
    # With the secrets' directory closed to writes, the refresh token cannot be
    # deleted once the session reference is nulled.
    secrets.chmod(0o500)
    try:
        with pytest.raises(CredentialProviderError):
            service.end_account_session(created.profile_id, certificate_cache=cache.path)
    finally:
        secrets.chmod(0o700)
    ended = service.repository.load().profile(created.profile_id)
    assert ended.account is not None and ended.account.session is None
    assert not cache.path.exists()
    assert (secrets / "account.key.session").exists()
