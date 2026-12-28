from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from market_identity import (
    PROFILE_ROTATION_AUTHORITY,
    PROFILE_STORE_VERSION,
    AccountBinding,
    AuthorityBindingState,
    AuthorityPayerBinding,
    BuyerProfile,
    CredentialProviderKind,
    CredentialReference,
    Ed25519Signer,
    PrincipalState,
    ProfileRetentionError,
    ProfileState,
    ProfileStore,
    ProfileStoreError,
    RotationIntent,
    add_profile,
    delete_profile,
    new_profile,
    principal_holder,
    profile_credential_references,
    retire_principal,
    retire_profile,
    rotate_profile,
    select_profile,
    set_account_session,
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


def test_random_profile_ids_are_not_deterministic() -> None:
    first = _profile()
    second = _profile()
    assert first.profile_id != second.profile_id


@pytest.mark.parametrize("conflict", ("id", "name", "principal"))
def test_duplicate_profile_metadata_is_rejected(conflict: str) -> None:
    first = _profile("first", b"a" * 32)
    second = _profile("second", b"b" * 32)
    if conflict == "id":
        second = second.model_copy(update={"profile_id": first.profile_id})
    elif conflict == "name":
        second = second.model_copy(update={"name": "FIRST"})
    else:
        second = second.model_copy(
            update={
                "primary_principal": first.primary_principal,
                "principal_history": first.principal_history,
            }
        )
    with pytest.raises(ValidationError):
        ProfileStore(revision=1, profiles=(first, second))


def test_invalid_history_and_binding_are_rejected() -> None:
    profile = _profile()
    duplicate = profile.principal_history[0]
    with pytest.raises(ValidationError):
        profile.model_copy(
            update={"principal_history": (duplicate, duplicate)}
        ).model_validate(
            profile.model_copy(
                update={"principal_history": (duplicate, duplicate)}
            ).model_dump(mode="python")
        )
    other = Ed25519Signer(b"z" * 32).identity
    with pytest.raises(ValidationError):
        AuthorityPayerBinding(
            authority_id="authority",
            environment="test",
            binding_ref="cus_provider_value",
            bound_principal=other,
        )
    binding = AuthorityPayerBinding(
        authority_id="authority",
        environment="test",
        binding_ref="opaque-profile-4f319726",
        bound_principal=other,
    )
    with pytest.raises(ValidationError):
        profile.model_copy(
            update={"authority_payer_bindings": (binding,)}
        ).model_validate(
            profile.model_copy(
                update={"authority_payer_bindings": (binding,)}
            ).model_dump(mode="python")
        )


def test_selection_requires_an_active_known_profile() -> None:
    store = add_profile(ProfileStore.empty(), _profile())
    profile = store.selected()
    retired = retire_profile(store, profile.profile_id)
    assert retired.selected_profile_id is None
    assert retired.profile(profile.profile_id).state is ProfileState.RETIRED
    with pytest.raises(ProfileStoreError, match="no active buyer profile"):
        retired.selected()
    with pytest.raises(ProfileStoreError, match="retired"):
        select_profile(retired, profile.profile_id)


def test_dual_proof_rotation_promotes_new_primary_and_retains_old() -> None:
    current = Ed25519Signer(b"a" * 32)
    replacement = Ed25519Signer(b"b" * 32)
    profile = new_profile(
        name="buyer",
        principal=current.identity,
        credential_reference=_reference("OLD_SEED"),
        now=_NOW,
    )
    store = add_profile(ProfileStore.empty(), profile)
    intent = RotationIntent(
        current=current.identity,
        replacement=replacement.identity,
        subject=str(profile.profile_id),
        authority=PROFILE_ROTATION_AUTHORITY,
        nonce="rotation-1",
        overlap_seconds=3600,
        expires_at=int(_NOW.timestamp()) + 60,
    )
    rotated = rotate_profile(
        store,
        profile.profile_id,
        request=sign_rotation(
            current_signer=current,
            replacement_signer=replacement,
            intent=intent,
        ),
        replacement_credential=_reference("NEW_SEED"),
        now=_NOW,
    )
    value = rotated.profile(profile.profile_id)
    assert value.primary_principal == replacement.identity
    assert value.history_entry(current.identity).state.value == "retained"
    assert value.history_entry(replacement.identity).state.value == "primary"
    assert value.history_entry(current.identity).rotation_intent_hash is not None


def _rotated_store(overlap_seconds: int = 3600):
    """A store whose one profile rotated from seed ``a`` to seed ``b``, retaining
    ``a``, beside an unrelated profile on seed ``c``."""

    current = Ed25519Signer(b"a" * 32)
    replacement = Ed25519Signer(b"b" * 32)
    profile = new_profile(
        name="buyer",
        principal=current.identity,
        credential_reference=_reference("OLD_SEED"),
        now=_NOW,
    )
    store = add_profile(
        add_profile(ProfileStore.empty(), profile), _profile("other", b"c" * 32)
    )
    intent = RotationIntent(
        current=current.identity,
        replacement=replacement.identity,
        subject=str(profile.profile_id),
        authority=PROFILE_ROTATION_AUTHORITY,
        nonce="rotation-1",
        overlap_seconds=overlap_seconds,
        expires_at=int(_NOW.timestamp()) + 60,
    )
    store = rotate_profile(
        store,
        profile.profile_id,
        request=sign_rotation(
            current_signer=current,
            replacement_signer=replacement,
            intent=intent,
        ),
        replacement_credential=_reference("NEW_SEED"),
        now=_NOW,
    )
    return store, profile.profile_id, current.identity, replacement.identity


def test_the_holder_of_a_primary_or_retained_principal_is_its_active_profile() -> None:
    store, profile_id, retained, primary = _rotated_store()
    assert principal_holder(store, primary).profile_id == profile_id
    assert principal_holder(store, retained).profile_id == profile_id
    assert principal_holder(store, Ed25519Signer(b"z" * 32).identity) is None


def test_a_retired_principal_or_a_retired_profile_holds_nothing() -> None:
    store, profile_id, retained, primary = _rotated_store(overlap_seconds=0)
    store = retire_principal(store, profile_id, retained, now=_NOW)
    assert principal_holder(store, retained) is None
    assert principal_holder(store, primary).profile_id == profile_id
    store = retire_profile(store, profile_id, now=_NOW)
    assert principal_holder(store, primary) is None


def test_a_retired_profile_holds_nothing_even_through_a_retained_principal() -> None:
    profile = _profile()
    entry = profile.principal_history[0]
    # The model admits a retired profile keeping a retained principal, though no
    # store function writes one; the profile's own state still decides.
    retired = BuyerProfile.model_validate(
        profile.model_dump(mode="python")
        | {
            "state": ProfileState.RETIRED,
            "principal_history": (
                entry.model_copy(update={"state": PrincipalState.RETAINED}),
            ),
        }
    )
    store = ProfileStore(revision=1, profiles=(retired,))
    assert principal_holder(store, entry.principal) is None


def test_rotation_refuses_a_replacement_another_profile_holds() -> None:
    store, _, _, primary = _rotated_store()
    current = Ed25519Signer(b"c" * 32)
    other = store.profile_named("other")
    taken = Ed25519Signer(b"b" * 32)
    intent = RotationIntent(
        current=current.identity,
        replacement=primary,
        subject=str(other.profile_id),
        authority=PROFILE_ROTATION_AUTHORITY,
        nonce="rotation-2",
        overlap_seconds=0,
        expires_at=int(_NOW.timestamp()) + 60,
    )
    with pytest.raises(ProfileStoreError, match="belongs to another profile"):
        rotate_profile(
            store,
            other.profile_id,
            request=sign_rotation(
                current_signer=current, replacement_signer=taken, intent=intent
            ),
            replacement_credential=_reference("TAKEN_SEED"),
            now=_NOW,
        )


def test_a_mutation_giving_an_active_principal_to_two_profiles_is_a_store_error() -> None:
    store = add_profile(ProfileStore.empty(), _profile("first", b"a" * 32))
    with pytest.raises(
        ProfileStoreError, match="an active principal may belong to only one profile"
    ) as error:
        add_profile(store, _profile("second", b"a" * 32))
    assert isinstance(error.value.__cause__, ValidationError)


def test_principal_retirement_reports_run_and_binding_blockers() -> None:
    current = Ed25519Signer(b"a" * 32)
    replacement = Ed25519Signer(b"b" * 32)
    profile = new_profile(
        name="buyer",
        principal=current.identity,
        credential_reference=_reference("OLD_SEED"),
        now=_NOW,
    )
    store = add_profile(ProfileStore.empty(), profile)
    intent = RotationIntent(
        current=current.identity,
        replacement=replacement.identity,
        subject=str(profile.profile_id),
        authority=PROFILE_ROTATION_AUTHORITY,
        nonce="rotation-1",
        overlap_seconds=0,
        expires_at=int(_NOW.timestamp()) + 60,
    )
    store = rotate_profile(
        store,
        profile.profile_id,
        request=sign_rotation(
            current_signer=current,
            replacement_signer=replacement,
            intent=intent,
        ),
        replacement_credential=_reference("NEW_SEED"),
        now=_NOW,
    )
    store = set_authority_binding(
        store,
        profile.profile_id,
        AuthorityPayerBinding(
            authority_id="hosted-authority",
            environment="test",
            binding_ref="opaque-binding-827af330",
            bound_principal=current.identity,
            state=AuthorityBindingState.ROTATION_PENDING,
        ),
        now=_NOW,
    )
    with pytest.raises(ProfileRetentionError) as error:
        retire_principal(
            store,
            profile.profile_id,
            current.identity,
            recoverable_run_ids=("run-1",),
            now=_NOW,
        )
    assert error.value.blockers == (
        "binding:hosted-authority/test",
        "run-1",
    )


def test_retirement_clears_one_profile_selection_and_deletion_is_confirmed() -> None:
    profile = _profile()
    store = add_profile(ProfileStore.empty(), profile)
    retired = retire_profile(store, profile.profile_id, now=_NOW)
    assert retired.selected_profile_id is None
    with pytest.raises(ProfileRetentionError, match="confirmation-required"):
        delete_profile(retired, profile.profile_id)
    deleted = delete_profile(
        retired,
        profile.profile_id,
        confirm_history_release=True,
    )
    assert deleted.profiles == ()


def test_profile_and_reference_reprs_are_redacted() -> None:
    canary = "CANARY_SECRET_VARIABLE"
    profile = new_profile(
        name="buyer",
        principal=Ed25519Signer(b"a" * 32).identity,
        credential_reference=_reference(canary),
        now=_NOW,
    )
    projection = profile.redacted(selected=True)
    encoded = json.dumps(projection)
    assert canary not in encoded
    assert canary not in repr(profile.principal_history[0].credential_reference)
    assert projection["selected"] is True
    assert projection["principal_history"][0]["credential_reference"]["provider"] == (
        "environment.v1"
    )


# A version 2 store holding one account-bound profile, every member stated.
_ACCOUNT_STORE_EXAMPLE = {
    "schema_version": 2,
    "revision": 4,
    "selected_profile_id": "3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d",
    "profiles": [
        {
            "profile_id": "3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d",
            "name": "account",
            "state": "active",
            "primary_principal": {
                "scheme": "ed25519",
                "identifier": "9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs",
            },
            "principal_history": [
                {
                    "principal": {
                        "scheme": "ed25519",
                        "identifier": "9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs",
                    },
                    "credential_reference": {
                        "provider": "keyring.v1",
                        "locator": "arkhai-market/3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d/key",
                    },
                    "state": "primary",
                    "added_at": "2026-12-01T10:00:00Z",
                }
            ],
            "authority_payer_bindings": [],
            "account": {
                "issuer": "https://accounts.example.net",
                "subject": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
                "session": {
                    "provider": "keyring.v1",
                    "locator": "arkhai-market/3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d/session",
                },
            },
            "created_at": "2026-12-01T10:00:00Z",
            "updated_at": "2026-12-01T10:00:00Z",
        }
    ],
}


def _account_example() -> dict:
    return json.loads(json.dumps(_ACCOUNT_STORE_EXAMPLE))


def _keyring(locator: str) -> CredentialReference:
    return CredentialReference(provider=CredentialProviderKind.KEYRING, locator=locator)


def _account_profile(session: CredentialReference | None) -> tuple:
    profile = new_profile(
        name="account",
        principal=Ed25519Signer(b"k" * 32).identity,
        credential_reference=_keyring("arkhai-market/profile/key"),
        account=AccountBinding(
            issuer="https://accounts.example.net",
            subject="7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
            session=session,
        ),
        now=_NOW,
    )
    return profile, add_profile(ProfileStore.empty(), profile)


def test_an_account_bound_store_validates() -> None:
    store = ProfileStore.model_validate_json(json.dumps(_ACCOUNT_STORE_EXAMPLE))
    assert store.schema_version == PROFILE_STORE_VERSION == 2
    profile = store.selected()
    assert profile.account == AccountBinding(
        issuer="https://accounts.example.net",
        subject="7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
        session=_keyring("arkhai-market/3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d/session"),
    )
    # The binding serializes as it was read.
    assert store.model_dump(mode="json")["profiles"][0]["account"] == (
        _ACCOUNT_STORE_EXAMPLE["profiles"][0]["account"]
    )
    redacted = json.dumps(profile.redacted())
    assert "session" in redacted
    assert "/session" not in redacted and "/key" not in redacted


def test_a_profile_bound_to_no_account_serializes_no_account_member() -> None:
    profile = _profile()
    assert profile.account is None
    assert "account" not in profile.model_dump(mode="json")
    assert "account" not in profile.model_dump(mode="python")
    assert "account" not in profile.redacted()


@pytest.mark.parametrize(
    "case",
    (
        "no_session",
        "null_account",
        "plain_http",
        "no_host",
        "other_provider",
        "key_reference",
        "extra",
    ),
)
def test_a_malformed_account_binding_is_refused(case: str) -> None:
    document = _account_example()
    profile = document["profiles"][0]
    if case == "no_session":
        del profile["account"]["session"]
    elif case == "null_account":
        profile["account"] = None
    elif case == "plain_http":
        profile["account"]["issuer"] = "http://accounts.example.net"
    elif case == "no_host":
        profile["account"]["issuer"] = "https://?"
    elif case == "other_provider":
        profile["account"]["session"] = {
            "provider": "secret_file.v1",
            "locator": "/var/lib/arkhai/session",
        }
    elif case == "key_reference":
        profile["account"]["session"] = profile["principal_history"][0]["credential_reference"]
    else:
        profile["account"]["roles"] = ["buyer"]
    with pytest.raises(ValidationError):
        ProfileStore.model_validate_json(json.dumps(document))


def test_an_account_binding_states_its_session_even_when_none_is_live() -> None:
    with pytest.raises(ValidationError, match="session"):
        AccountBinding.model_validate(
            {"issuer": "https://accounts.example.net", "subject": "7f3c2b9e"}
        )
    ended = AccountBinding.model_validate(
        {"issuer": "https://accounts.example.net", "subject": "7f3c2b9e", "session": None}
    )
    assert ended.model_dump(mode="json")["session"] is None


def test_the_session_is_set_and_ended_leaving_the_binding() -> None:
    session = _keyring("arkhai-market/profile/session")
    profile, store = _account_profile(None)
    started = set_account_session(store, profile.profile_id, session, now=_NOW)
    assert started.revision == store.revision + 1
    assert started.profile(profile.profile_id).account.session == session
    assert session in profile_credential_references(started)
    assert set_account_session(started, profile.profile_id, session, now=_NOW) is started
    ended = set_account_session(started, profile.profile_id, None, now=_NOW)
    account = ended.profile(profile.profile_id).account
    assert account.session is None
    assert (account.issuer, account.subject) == (
        "https://accounts.example.net",
        "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
    )
    assert ended.profile(profile.profile_id).primary_principal == profile.primary_principal
    assert session not in profile_credential_references(ended)
    unbound = add_profile(ProfileStore.empty(), _profile())
    with pytest.raises(ProfileStoreError, match="not bound to an account"):
        set_account_session(unbound, unbound.selected().profile_id, session)


@pytest.mark.parametrize(
    ("locator", "accepted"),
    (
        ("arkhai-market/3b0d6c3e/key", True),
        ("arkhai-market/entry", True),
        ("arkhai-market/3b0d6c3e:session", True),
        ("arkhai-market//key", False),
        ("arkhai-market/3b0d6c3e/", False),
        ("arkhai-market/", False),
        ("/key", False),
    ),
)
def test_a_keyring_entry_may_hold_segments(locator: str, accepted: bool) -> None:
    if accepted:
        assert _keyring(locator).locator == locator
    else:
        with pytest.raises(ValidationError):
            _keyring(locator)
