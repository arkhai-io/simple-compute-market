"""The principal authority's durable trust, rotation audit and rotation answers.

Library integration: the authority over a real SQLite database the service's
migration chain built (the integration suite's ``session_factory``), so its
audit columns, the rotation's recorded generation and the current principal's
end of overlap, are the chain's.

Identities are deterministic development fixtures, never used on a public
network.
"""

from datetime import datetime, timedelta, timezone

import injected_time
import pytest
from market_identity import (
    Ed25519Signer,
    RotationIntent,
    RotationRequest,
    sign_rotation,
)

from compute_provisioning_service.db.models import ProvisioningIdentityRotationAudit
from compute_provisioning_service.identity import ProvisioningIdentityContext
from compute_provisioning_service.services.principal_authority import (
    PrincipalRotationError,
    SqlAlchemyProvisioningPrincipalAuthority,
)


# Each intent's expiry: a fixed instant, so a test moves its clock past it.
_INTENT_EXPIRES_AT = 2_000_000_000


def _authority(factory):
    service = Ed25519Signer(b"\x11" * 32)
    seller = Ed25519Signer(b"\x12" * 32)
    admin = Ed25519Signer(b"\x13" * 32)
    context = ProvisioningIdentityContext(
        signer=service,
        storefront_principal=seller.identity,
        admin_principal=admin.identity,
        storefront_site_id="default",
    )
    return (
        SqlAlchemyProvisioningPrincipalAuthority(factory, context),
        factory,
        context,
        seller,
        admin,
    )


def _rotation(current, replacement, *, role="seller", nonce="rotation-1", overlap=60):
    intent = RotationIntent(
        current=current.identity,
        replacement=replacement.identity,
        subject=f"provisioning:{'storefront' if role == 'seller' else 'admin'}",
        authority="provisioning",
        nonce=nonce,
        overlap_seconds=overlap,
        expires_at=_INTENT_EXPIRES_AT,
    )
    return sign_rotation(
        current_signer=current,
        replacement_signer=replacement,
        intent=intent,
    )


def test_rotation_overlap_retirement_audit_and_restart_continuity(session_factory):
    authority, factory, context, seller, admin = _authority(session_factory)
    replacement = Ed25519Signer(b"\x14" * 32)
    request = _rotation(seller, replacement)

    applied = authority.rotate("seller", request, actor=admin.identity)

    active = authority.active_principals("seller")
    assert seller.identity in active
    assert replacement.identity in active
    restarted = SqlAlchemyProvisioningPrincipalAuthority(factory, context)
    assert restarted.active_principals("seller") == active
    retired = restarted.active_principals(
        "seller",
        now=datetime.now(timezone.utc) + timedelta(seconds=61),
    )
    assert replacement.identity in retired
    assert seller.identity not in retired
    assert restarted.rotate("seller", request, actor=admin.identity) == applied


def test_an_applied_rotation_s_answer_is_kept_in_its_audit(session_factory):
    authority, factory, _, seller, admin = _authority(session_factory)
    replacement = Ed25519Signer(b"\x14" * 32)

    applied = authority.rotate("seller", _rotation(seller, replacement), actor=admin.identity)

    with factory() as db:
        audit = db.get(ProvisioningIdentityRotationAudit, "rotation-1")
        valid_until = audit.current_valid_until
    if valid_until.tzinfo is None:
        valid_until = valid_until.replace(tzinfo=timezone.utc)
    assert (audit.generation, valid_until.isoformat()) == (
        applied["generation"],
        applied["current_valid_until"],
    )


@pytest.fixture
def injected_clock():
    """The process time source, injected before the intents' expiry and restored after."""

    before = injected_time.installed()
    clock = injected_time.InjectedTime(start=_INTENT_EXPIRES_AT - 600)
    injected_time.install(clock)
    try:
        yield clock
    finally:
        injected_time.install(before)


def test_a_repeat_after_the_intent_expired_and_the_overlap_ended_is_answered_as_applied(
    session_factory, injected_clock,
):
    authority, _, _, seller, admin = _authority(session_factory)
    replacement = Ed25519Signer(b"\x14" * 32)
    request = _rotation(seller, replacement)
    applied = authority.rotate("seller", request, actor=admin.identity)

    injected_clock.set(_INTENT_EXPIRES_AT + 1)

    assert seller.identity not in authority.active_principals("seller")
    assert authority.rotate("seller", request, actor=admin.identity) == applied
    assert authority.active_principals("seller").identities == (replacement.identity,)


def test_a_nonce_reused_for_another_intent_is_refused_and_changes_nothing(
    session_factory, injected_clock
):
    authority, _, _, seller, admin = _authority(session_factory)
    replacement = Ed25519Signer(b"\x14" * 32)
    other = Ed25519Signer(b"\x15" * 32)
    authority.rotate("seller", _rotation(seller, replacement), actor=admin.identity)
    active = authority.active_principals("seller")

    with pytest.raises(PrincipalRotationError, match="nonce was already used"):
        authority.rotate("seller", _rotation(seller, other), actor=admin.identity)

    assert authority.active_principals("seller") == active
    assert other.identity not in active


def test_rotation_rejects_one_proof_and_role_collapse(session_factory):
    authority, _, _, seller, admin = _authority(session_factory)
    replacement = Ed25519Signer(b"\x14" * 32)
    valid = _rotation(seller, replacement)
    one_proof = RotationRequest(
        intent=valid.intent,
        current_proof=valid.current_proof,
        replacement_proof=valid.current_proof,
    )
    with pytest.raises(PrincipalRotationError, match="both current and replacement"):
        authority.rotate("seller", one_proof, actor=admin.identity)

    wrong_subject = _rotation(
        seller,
        replacement,
        role="admin",
        nonce="rotation-2",
    )
    with pytest.raises(PrincipalRotationError, match="subject"):
        authority.rotate("seller", wrong_subject, actor=admin.identity)
