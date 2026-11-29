"""Exact signed messages delivered synchronously before commitment can proceed.

A party that keeps its counterparty's signed message as evidence captures it at
the signed transport boundary, where it was verified: the sink runs before the
caller goes on, so a failed durable write keeps the caller from reaching
commitment. A message is captured as its version 3 record and exact body, which
are everything verification needs.
"""

from collections.abc import Callable
from dataclasses import dataclass

from market_identity.codes import VerificationCode
from market_identity.evidence import verify_request_evidence, verify_response_evidence
from market_identity.models import TrustedIdentitySet
from market_identity.records import RequestRecord, ResponseRecord

CapturedMessage = RequestRecord | ResponseRecord


@dataclass(frozen=True)
class CapturedEnvelope:
    """One verified signed message's record, its exact body, and the principals it
    was verified against."""

    envelope: CapturedMessage
    body: bytes
    verified_at: int
    expected_principals: TrustedIdentitySet


EnvelopeCapture = Callable[[CapturedEnvelope], None]


def capture_envelope(
    sink: EnvelopeCapture | None,
    *,
    envelope: CapturedMessage,
    raw_body: bytes | None,
    verified_at: int,
    expected_principals: TrustedIdentitySet,
) -> None:
    """Hand a verified message's record and its exact body to ``sink``, if there is
    one.

    The body must be the one signed: the record is verified with it against
    ``expected_principals`` before the sink runs.
    """

    if sink is None:
        return
    if raw_body is None:
        raise ValueError("envelope capture requires the original transport body")
    verification = (
        verify_request_evidence(envelope, body=raw_body, trusted=expected_principals)
        if isinstance(envelope, RequestRecord)
        else verify_response_evidence(envelope, body=raw_body, trusted=expected_principals)
    )
    if verification.code != VerificationCode.VERIFIED:
        raise ValueError(f"captured body or record differs from what was signed: {verification.code.value}")
    # A failed durable write must prevent the caller from reaching commitment.
    sink(CapturedEnvelope(envelope, raw_body, verified_at, expected_principals))
