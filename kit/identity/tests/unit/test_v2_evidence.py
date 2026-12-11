"""Version 2 signed responses retained as evidence verify through the readers alone.

The vectors were captured from version 2 signing, so these tests import no signing
function: they hold the evidence readers to bytes already on record.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from market_identity import TrustedIdentitySet, VerificationCode, canonical_json, verify_response_evidence

VECTORS = json.loads((Path(__file__).parent / "vectors" / "market_response_v2.json").read_text())
EVIDENCE_BODY = {"accepted": True}


def _verify(captured: dict, **changes):
    return verify_response_evidence(
        {**captured, **changes},
        body=canonical_json(EVIDENCE_BODY),
        trusted=TrustedIdentitySet.model_validate({"identities": [captured["principal"]]}),
        expected_operation=captured["operation"],
        expected_resource=captured["resource"],
    )


@pytest.mark.parametrize("scheme", sorted(VECTORS))
def test_a_captured_version_2_response_verifies_as_evidence(scheme: str) -> None:
    assert _verify(VECTORS[scheme]).code == VerificationCode.VERIFIED


@pytest.mark.parametrize("scheme", sorted(VECTORS))
def test_a_changed_version_2_response_does_not(scheme: str) -> None:
    assert _verify(VECTORS[scheme], status=201).code == VerificationCode.INVALID_PROOF
