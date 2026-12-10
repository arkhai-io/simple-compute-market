"""The profile repository over a real store file: atomic, serialized and
owner-only replacement, and the one-time migration of a version 1 store."""

from __future__ import annotations

import json
import os
import uuid
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest

from market_identity import (
    PROFILE_ROTATION_AUTHORITY,
    AuthorityPayerBinding,
    CredentialProviderKind,
    CredentialReference,
    Ed25519Signer,
    ProfileRepository,
    ProfileRevisionConflict,
    ProfileStore,
    ProfileStoreError,
    RotationIntent,
    add_profile,
    new_profile,
    rename_profile,
    rotate_profile,
    select_profile,
    set_authority_binding,
    sign_rotation,
)


_NOW = datetime(2026, 8, 15, tzinfo=timezone.utc)


def _reference(name: str = "BUYER_SEED") -> CredentialReference:
    return CredentialReference(
        provider=CredentialProviderKind.ENVIRONMENT,
        locator=name,
    )


def _profile(name: str = "buyer", seed: bytes = b"a" * 32):
    signer = Ed25519Signer(seed)
    return new_profile(
        name=name,
        principal=signer.identity,
        credential_reference=_reference(),
        now=_NOW,
    )


def _repository(tmp_path: Path) -> ProfileRepository:
    directory = tmp_path / "data" / "arkhai" / "buyer"
    directory.mkdir(parents=True, mode=0o700)
    directory.chmod(0o700)
    return ProfileRepository((directory / "profiles.json").absolute())


def _rename_worker(path: str, profile_id: str, index: int) -> int:
    repository = ProfileRepository(Path(path))
    repository.update(
        lambda store: rename_profile(store, profile_id, f"buyer-{index}", now=_NOW)
    )
    return index


def test_fresh_store_uses_random_opaque_stable_profile_id(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    assert repository.load() == ProfileStore.empty()
    profile = _profile()
    assert isinstance(profile.profile_id, uuid.UUID)
    assert str(profile.profile_id) not in {
        profile.name,
        profile.primary_principal.identifier,
        profile.principal_history[0].credential_reference.locator,
    }
    written = repository.replace(
        add_profile(repository.load(), profile),
        expected_revision=0,
    )
    selected = select_profile(written, profile.profile_id)
    selected = rename_profile(selected, profile.profile_id, "renamed", now=_NOW)
    restarted = repository.replace(selected, expected_revision=1)
    assert repository.load().profile_named("renamed").profile_id == profile.profile_id
    assert restarted.selected_profile_id == profile.profile_id
    assert oct(repository.path.stat().st_mode & 0o777) == "0o600"


def test_revision_conflict_leaves_store_unchanged(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    initial = repository.replace(
        add_profile(ProfileStore.empty(), _profile()),
        expected_revision=0,
    )
    stale = rename_profile(initial, initial.selected().profile_id, "stale", now=_NOW)
    current = repository.update(
        lambda store: rename_profile(
            store,
            store.selected().profile_id,
            "current",
            now=_NOW,
        )
    )
    with pytest.raises(ProfileRevisionConflict):
        repository.replace(stale, expected_revision=1)
    assert repository.load() == current


@pytest.mark.parametrize(
    "payload",
    (
        "not-json",
        "[]",
        '{"schema_version":99,"revision":0,"selected_profile_id":null,"profiles":[]}',
        '{"schema_version":true,"revision":0,"selected_profile_id":null,"profiles":[]}',
        '{"schema_version":2,"revision":0,"profiles":[],"unknown":true}',
        '{"schema_version":2,"revision":0,"selected_profile_id":"broken","profiles":[]}',
        '{"schema_version":1,"revision":0,"profiles":[],"unknown":true}',
        '{"schema_version":1,"revision":0,"selected_profile_id":"broken","profiles":[]}',
    ),
)
def test_malformed_unknown_or_partial_store_is_rejected(
    tmp_path: Path,
    payload: str,
) -> None:
    repository = _repository(tmp_path)
    repository.path.write_text(payload, encoding="utf-8")
    repository.path.chmod(0o600)
    with pytest.raises(ProfileStoreError, match="malformed or unsupported"):
        repository.load()


def test_store_rejects_unsafe_permissions_and_symlink(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    repository.path.write_text(
        json.dumps(ProfileStore.empty().model_dump(mode="json")),
        encoding="utf-8",
    )
    repository.path.chmod(0o640)
    with pytest.raises(ProfileStoreError, match="owner-only"):
        repository.load()
    repository.path.unlink()
    target = repository.path.with_name("target.json")
    target.write_text("{}", encoding="utf-8")
    target.chmod(0o600)
    repository.path.symlink_to(target)
    with pytest.raises(ProfileStoreError, match="opened safely"):
        repository.load()


def test_interrupted_atomic_replace_preserves_previous_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository(tmp_path)
    previous = repository.replace(
        add_profile(ProfileStore.empty(), _profile()),
        expected_revision=0,
    )

    def fail_replace(_source: Path, _destination: Path) -> None:
        raise OSError("deterministic replacement interruption")

    monkeypatch.setattr("market_identity.profiles.os.replace", fail_replace)
    with pytest.raises(OSError):
        repository.replace(
            rename_profile(previous, previous.selected().profile_id, "next", now=_NOW),
            expected_revision=1,
        )
    assert repository.load() == previous
    assert not tuple(repository.path.parent.glob(".profiles.json.*.tmp"))


def _giving_one_principal_to_two_profiles(store: ProfileStore) -> ProfileStore:
    # Built unvalidated, as no store function would build it, so the repository's
    # own validation is what refuses it.
    return ProfileStore.model_construct(
        schema_version=store.schema_version,
        revision=store.revision + 1,
        selected_profile_id=store.selected_profile_id,
        profiles=(*store.profiles, _profile("second", b"a" * 32)),
    )


@pytest.mark.parametrize("mutation", ("replace", "update"))
def test_a_candidate_giving_one_principal_to_two_profiles_is_a_store_error(
    tmp_path: Path,
    mutation: str,
) -> None:
    repository = _repository(tmp_path)
    initial = repository.replace(
        add_profile(ProfileStore.empty(), _profile("first", b"a" * 32)),
        expected_revision=0,
    )
    before = repository.path.read_bytes()
    with pytest.raises(
        ProfileStoreError, match="an active principal may belong to only one profile"
    ):
        if mutation == "replace":
            repository.replace(
                _giving_one_principal_to_two_profiles(initial),
                expected_revision=initial.revision,
            )
        else:
            repository.update(_giving_one_principal_to_two_profiles)
    assert repository.path.read_bytes() == before


def test_multiprocess_updates_are_serialized(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    initial = repository.replace(
        add_profile(ProfileStore.empty(), _profile()),
        expected_revision=0,
    )
    with ProcessPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                _rename_worker,
                (str(repository.path), str(repository.path)),
                (str(initial.selected_profile_id), str(initial.selected_profile_id)),
                (1, 2),
            )
        )
    assert sorted(results) == [1, 2]
    assert repository.load().revision == 3


_ACCOUNT = {
    "issuer": "https://accounts.example.net",
    "subject": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
    "session": {"provider": "environment.v1", "locator": "BUYER_SESSION"},
}


def _write_document(repository: ProfileRepository, payload: bytes) -> bytes:
    repository.path.write_bytes(payload)
    repository.path.chmod(0o600)
    return payload


def _keyring(locator: str) -> CredentialReference:
    return CredentialReference(provider=CredentialProviderKind.KEYRING, locator=locator)


def test_a_profile_bound_to_no_account_is_written_with_no_account_member(
    tmp_path: Path,
) -> None:
    repository = _repository(tmp_path)
    repository.replace(add_profile(ProfileStore.empty(), _profile()), expected_revision=0)
    written = json.loads(repository.path.read_text(encoding="utf-8"))
    assert written["schema_version"] == 2
    assert "account" not in written["profiles"][0]


def test_a_store_whose_binding_lacks_its_session_is_refused_and_left(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    document = add_profile(ProfileStore.empty(), _profile()).model_dump(mode="json")
    document["profiles"][0]["account"] = {
        key: value for key, value in _ACCOUNT.items() if key != "session"
    }
    payload = _write_document(repository, json.dumps(document).encode("utf-8"))
    with pytest.raises(ProfileStoreError, match="malformed or unsupported"):
        repository.load()
    # A mutation reads the store first, so it is refused before writing anything.
    with pytest.raises(ProfileStoreError, match="malformed or unsupported"):
        repository.update(
            lambda store: rename_profile(store, store.selected().profile_id, "renamed")
        )
    assert repository.path.read_bytes() == payload
    assert not tuple(repository.path.parent.glob(".profiles.json.*.tmp"))


# A version 1 store as the version 1 writer wrote it: compact, keys sorted.
_PROFILE_ID = "3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d"
_VERSION_1_STORE = (
    b'{"profiles":[{"authority_payer_bindings":[],"created_at":"2026-08-15T00:00:00+00:00",'
    b'"name":"buyer","primary_principal":{"identifier":'
    b'"9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs","scheme":"ed25519"},'
    b'"principal_history":[{"added_at":"2026-08-15T00:00:00+00:00",'
    b'"credential_reference":{"locator":"BUYER_SEED","provider":"environment.v1"},'
    b'"overlap_until":null,"principal":{"identifier":'
    b'"9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs","scheme":"ed25519"},'
    b'"rotation_intent_hash":null,"rotation_nonce":null,"state":"primary"}],'
    b'"profile_id":"' + _PROFILE_ID.encode() + b'","state":"active",'
    b'"updated_at":"2026-08-15T00:00:00+00:00"}],"revision":1,'
    b'"schema_version":1,"selected_profile_id":"' + _PROFILE_ID.encode() + b'"}'
)


def test_a_version_1_store_as_written_is_migrated(tmp_path: Path) -> None:
    repository = _repository(tmp_path)
    _write_document(repository, _VERSION_1_STORE)
    migrated = repository.load()
    assert (migrated.schema_version, migrated.revision) == (2, 2)
    assert migrated.selected_profile_id == uuid.UUID(_PROFILE_ID)
    profile = migrated.selected()
    assert profile.account is None
    assert profile.primary_principal.identifier == "9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs"
    written = json.loads(repository.path.read_text(encoding="utf-8"))
    assert written["profiles"] == json.loads(_VERSION_1_STORE)["profiles"]


def _version_1_store(tmp_path: Path) -> tuple[ProfileRepository, ProfileStore, bytes]:
    """A version 1 store of two profiles, one rotated with a payer binding."""

    current = Ed25519Signer(b"a" * 32)
    replacement = Ed25519Signer(b"b" * 32)
    rotated = new_profile(
        name="rotated",
        principal=current.identity,
        credential_reference=_reference("OLD_SEED"),
        now=_NOW,
    )
    store = add_profile(ProfileStore.empty(), rotated)
    store = rotate_profile(
        store,
        rotated.profile_id,
        request=sign_rotation(
            current_signer=current,
            replacement_signer=replacement,
            intent=RotationIntent(
                current=current.identity,
                replacement=replacement.identity,
                subject=str(rotated.profile_id),
                authority=PROFILE_ROTATION_AUTHORITY,
                nonce="rotation-1",
                overlap_seconds=3600,
                expires_at=int(_NOW.timestamp()) + 60,
            ),
        ),
        replacement_credential=_reference("NEW_SEED"),
        now=_NOW,
    )
    store = set_authority_binding(
        store,
        rotated.profile_id,
        AuthorityPayerBinding(
            authority_id="hosted-authority",
            environment="test",
            binding_ref="opaque-binding-827af330",
            bound_principal=current.identity,
        ),
        now=_NOW,
    )
    store = add_profile(
        store,
        new_profile(
            name="second",
            principal=Ed25519Signer(b"c" * 32).identity,
            credential_reference=_keyring("arkhai-market/second"),
            now=_NOW,
        ),
    )
    # A profile bound to no account has the same members at both versions.
    document = store.model_dump(mode="json")
    document["schema_version"] = 1
    repository = _repository(tmp_path)
    payload = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return repository, store, _write_document(repository, payload)


def test_a_version_1_store_is_migrated_once_keeping_every_profile(tmp_path: Path) -> None:
    repository, original, payload = _version_1_store(tmp_path)
    migrated = repository.load()
    assert migrated.schema_version == 2
    assert migrated.revision == original.revision + 1
    assert migrated.selected_profile_id == original.selected_profile_id
    assert migrated.profiles == original.profiles
    assert all(profile.account is None for profile in migrated.profiles)
    written = json.loads(repository.path.read_text(encoding="utf-8"))
    assert written["schema_version"] == 2
    assert written["profiles"] == json.loads(payload)["profiles"]
    assert oct(repository.path.stat().st_mode & 0o777) == "0o600"
    # Once migrated, a load reads version 2 and writes nothing.
    after = repository.path.read_bytes()
    assert repository.load() == migrated
    assert repository.path.read_bytes() == after


def test_a_mutation_finding_a_version_1_store_migrates_it_first(tmp_path: Path) -> None:
    repository, original, _payload = _version_1_store(tmp_path)
    renamed = repository.update(
        lambda store: rename_profile(store, original.selected_profile_id, "renamed", now=_NOW)
    )
    assert renamed.schema_version == 2
    assert renamed.revision == original.revision + 2
    assert renamed.profile(original.selected_profile_id).name == "renamed"


def test_a_replacement_finding_a_version_1_store_migrates_it_and_judges_the_revision(
    tmp_path: Path,
) -> None:
    repository, original, _payload = _version_1_store(tmp_path)
    stale = rename_profile(original, original.selected_profile_id, "renamed", now=_NOW)
    # The migration advanced the revision the caller read.
    with pytest.raises(ProfileRevisionConflict):
        repository.replace(stale, expected_revision=original.revision)
    migrated = repository.load()
    assert migrated.schema_version == 2
    assert migrated.revision == original.revision + 1
    renamed = repository.replace(
        rename_profile(migrated, original.selected_profile_id, "renamed", now=_NOW),
        expected_revision=migrated.revision,
    )
    assert renamed.profile(original.selected_profile_id).name == "renamed"


@pytest.mark.parametrize(
    "encoding",
    ("account_member", "byte_order_mark", "utf_16"),
)
def test_a_version_1_store_its_reader_refused_is_not_migrated(
    tmp_path: Path, encoding: str
) -> None:
    repository, _original, payload = _version_1_store(tmp_path)
    if encoding == "account_member":
        document = json.loads(payload)
        document["profiles"][0]["account"] = _ACCOUNT
        payload = json.dumps(document).encode("utf-8")
    elif encoding == "byte_order_mark":
        payload = b"\xef\xbb\xbf" + payload
    else:
        payload = payload.decode("utf-8").encode("utf-16")
    _write_document(repository, payload)
    with pytest.raises(ProfileStoreError, match="malformed or unsupported"):
        repository.load()
    assert repository.path.read_bytes() == payload


@pytest.mark.skipif(os.geteuid() == 0, reason="a directory's mode does not bind root")
def test_an_interrupted_migration_leaves_version_1_and_refuses_buyer_work(
    tmp_path: Path,
) -> None:
    repository, original, payload = _version_1_store(tmp_path)
    directory = repository.path.parent
    # The store's lock file exists from earlier work; with the directory closed to
    # writes, the migration cannot stage its replacement there.
    repository.lock_path.touch(mode=0o600)
    directory.chmod(0o500)
    try:
        with pytest.raises(ProfileStoreError, match="version 1 store is unchanged"):
            repository.load()
        with pytest.raises(ProfileStoreError, match="version 1 store is unchanged"):
            repository.update(
                lambda store: rename_profile(
                    store, original.selected_profile_id, "renamed", now=_NOW
                )
            )
    finally:
        directory.chmod(0o700)
    assert repository.path.read_bytes() == payload
    assert not tuple(directory.glob(".profiles.json.*.tmp"))
    # The next command's migration succeeds.
    assert repository.load().schema_version == 2
