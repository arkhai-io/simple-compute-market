"""The storefront's signed-outcome dispatch and its buyer trust."""

from __future__ import annotations

import pytest
from market_authenticated_requests import SignedOutcome
from market_identity import Ed25519Signer, RequestRecord, ResponseRecord

from core_storefront.admission import (
    AnyVerifiedPrincipal,
    SignedOutcomeCaptures,
    authenticated_requests_settings,
)

# Development keys, never used on a public network.
CALLER = Ed25519Signer(b"\x31" * 32)
STOREFRONT = Ed25519Signer(b"\x32" * 32)


def _outcome(operation: str, status: int = 200) -> SignedOutcome:
    principal = f"{CALLER.identity.scheme.value}:{CALLER.identity.identifier}"
    authority = f"{STOREFRONT.identity.scheme.value}:{STOREFRONT.identity.identifier}"
    return SignedOutcome(
        request=RequestRecord.model_construct(
            principal=principal, role="buyer", method="POST", query="?",
            operation=operation, resource=None, request_id="r-1", timestamp=1,
            origin=1, audience=(authority,), proof="p",
        ),
        request_body=b"{}",
        response=ResponseRecord.model_construct(
            principal=authority, status=status, timestamp=1, proof="p",
            method="POST", operation=operation, resource=None, request_id="r-1",
        ),
        response_body=b"{}",
    )


def test_an_outcome_reaches_the_capture_registered_for_its_operation() -> None:
    captures = SignedOutcomeCaptures()
    seen: list[tuple[str, str]] = []
    captures.register(["negotiate_new", "negotiate_continue"], lambda o: seen.append(("n", o.request.operation)))
    captures.register(["lifecycle_peer"], lambda o: seen.append(("l", o.request.operation)))

    captures(_outcome("negotiate_continue"))
    captures(_outcome("lifecycle_peer", status=403))

    assert seen == [("n", "negotiate_continue"), ("l", "lifecycle_peer")]


def test_an_outcome_of_an_unregistered_operation_is_not_captured() -> None:
    captures = SignedOutcomeCaptures()
    seen: list[SignedOutcome] = []
    captures.register(["negotiate_new"], seen.append)

    captures(_outcome("admin_pause"))

    assert seen == []


def test_an_operation_takes_one_capture() -> None:
    captures = SignedOutcomeCaptures()
    captures.register(["negotiate_new"], lambda o: None)

    with pytest.raises(ValueError, match="negotiate_new"):
        captures.register(["settle", "negotiate_new"], lambda o: None)


def test_the_buyer_trust_admits_any_verified_principal() -> None:
    trust = AnyVerifiedPrincipal()

    assert trust.allows(CALLER.identity)
    assert trust.allows(STOREFRONT.identity)


def test_an_absent_section_takes_both_defaults() -> None:
    settings = authenticated_requests_settings(None)

    assert settings.recorded_outcome_retention_seconds == 86_400
    assert settings.replay_prune_interval_seconds == 86_400


def test_the_section_is_read_in_any_letter_case() -> None:
    settings = authenticated_requests_settings(
        {"Recorded_Outcome_Retention_Seconds": 600, "replay_prune_interval_seconds": 3_600}
    )

    assert settings.recorded_outcome_retention_seconds == 600
    assert settings.replay_prune_interval_seconds == 3_600


@pytest.mark.parametrize(
    ("raw", "named"),
    [
        ({"recorded_outcome_retention_seconds": 0}, "recorded_outcome_retention_seconds"),
        ({"replay_prune_interval_seconds": -1}, "replay_prune_interval_seconds"),
        ({"recorded_outcome_retention_seconds": "a-day"}, "recorded_outcome_retention_seconds"),
        ({"retention": 60}, "retention"),
        ({"retention": 60, "RETENTION": 60}, "two spellings"),
        ([60], "must be a table"),
    ],
)
def test_a_bad_setting_is_refused_naming_it(raw: object, named: str) -> None:
    with pytest.raises(ValueError, match=named):
        authenticated_requests_settings(raw)
