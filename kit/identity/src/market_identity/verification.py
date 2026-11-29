"""Verifying an identity rotation's two proofs.

A signed request or response is verified under the version 3 profile
(:mod:`market_identity.http_profile`), and one retained as evidence, whichever
version signed it, through :mod:`market_identity.evidence`.
"""

from __future__ import annotations

from market_identity.canonical import canonical_rotation_bytes
from market_identity.models import ContractModel, RotationRequest
from market_identity.registry import get_identity_verifier


class RotationVerificationResult(ContractModel):
    """Independent verification outcome for both required rotation proofs."""

    current_valid: bool
    replacement_valid: bool
    expired: bool

    @property
    def verified(self) -> bool:
        return self.current_valid and self.replacement_valid and not self.expired


def verify_rotation(
    request: RotationRequest,
    *,
    now: int,
) -> RotationVerificationResult:
    """Verify current and replacement proofs over the same unmodified intent."""

    message = canonical_rotation_bytes(request.intent)
    current = get_identity_verifier(request.intent.current.scheme)
    replacement = get_identity_verifier(request.intent.replacement.scheme)
    return RotationVerificationResult(
        current_valid=current.verify_signature(
            request.intent.current,
            message,
            request.current_proof.to_bytes(),
        ),
        replacement_valid=replacement.verify_signature(
            request.intent.replacement,
            message,
            request.replacement_proof.to_bytes(),
        ),
        expired=now > request.intent.expires_at,
    )

