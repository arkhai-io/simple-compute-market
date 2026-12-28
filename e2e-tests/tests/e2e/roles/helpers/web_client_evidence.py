"""The hosted web client's signed request and the market authority's answer to it.

The web client signs a person's version 3 requests with the account's one key
through the account service's custody and carries no account certificate. The
live account login reads one such request, and the answer of the market authority
it addressed, from a file its topology hands the run (``ACCOUNT.WEB_CLIENT_EVIDENCE``):

    {"format": "arkhai.e2e.web-client-request.v1",
     "request": {"body_base64": "...", "record": {<a version 3 request record>}},
     "response": {"body_base64": "...", "record": {<a version 3 response record>}}}

each record kept beside its exact body, as the identity kit keeps one. Both are
verified offline (``market_identity.evidence``): the request under exactly the
CLI's written-back principal, with role ``buyer`` and no ``account``; the answer
under exactly the authority the run names, which must be among the request's
audience, with a 2xx status and the request's request ID, method and operation.
The answer is trusted under the run's setting, never under the request's own
audience, which the web client chose.

A version 3 response signs the answered request's method, operation, resource
and request ID, and nothing of its principal or proof, so that the answer is the
answer to this very request is the topology's attestation, not something the run
can check. A missing or unreadable file, or one of another ``format``, is the
topology's unmet requirement, a blocked skip naming it; any other disagreement
fails the observation, naming it.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from market_identity import (
    Identity,
    RequestEvidence,
    RequestRecord,
    ResponseEvidence,
    ResponseRecord,
    TrustedIdentitySet,
    principal_text,
    verify_request_evidence,
    verify_response_evidence,
)
from pydantic import ValidationError

FORMAT = "arkhai.e2e.web-client-request.v1"
SETTING = "ACCOUNT.WEB_CLIENT_EVIDENCE"
#: What a blocked skip names: the topology requirement it leaves unmet.
REQUIREMENT = (
    "the topology hands the run the hosted web client's signed request and the "
    f"authority's answer in the file {SETTING} names, as {FORMAT} "
    '(e2e-tests/README.md, "Live verification")'
)


@dataclass(frozen=True)
class WebClientObservation:
    """What the verified request and answer attest."""

    request: RequestEvidence
    response: ResponseEvidence


def read_web_client_evidence(path: Path | None) -> Mapping[str, Any]:
    """The evidence document at ``path``, or a blocked skip naming the requirement
    when the run names no file, the file cannot be read as JSON, or its ``format``
    is not this one."""

    if path is None:
        pytest.skip(f"blocked: the run states no {SETTING}, and {REQUIREMENT}")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        pytest.skip(f"blocked: {SETTING} {str(path)!r} cannot be read ({type(error).__name__}), "
                    f"and {REQUIREMENT}")
    found = document.get("format") if isinstance(document, Mapping) else None
    if found != FORMAT:
        pytest.skip(f"blocked: {SETTING} {str(path)!r} holds format {found!r}, and {REQUIREMENT}")
    return document


def verify_web_client_evidence(
    document: Mapping[str, Any], *, principal: Identity, authority: Identity,
) -> WebClientObservation:
    """The request and answer ``document`` keeps, each verified; any disagreement
    raises ``AssertionError`` naming it.

    ``principal`` is the CLI's written-back principal and ``authority`` the market
    authority the run names.
    """

    request_record, request_body = _kept(document, "request", RequestRecord)
    if request_record.account is not None:
        raise AssertionError(
            "the web client's request carries an account certificate, where the web "
            "client signs under its principal alone"
        )
    verified = verify_request_evidence(
        request_record, body=request_body, trusted=_exactly(principal), expected_role="buyer",
    )
    if verified.evidence is None:
        raise AssertionError(
            f"the web client's request does not verify under the CLI's principal "
            f"{principal_text(principal)} with role buyer: {verified.code.value}"
        )
    request = verified.evidence
    authority_text = principal_text(authority)
    if authority_text not in request_record.audience:
        raise AssertionError(
            f"the web client's request addresses {list(request_record.audience)}, not "
            f"the run's authority {authority_text}"
        )

    response_record, response_body = _kept(document, "response", ResponseRecord)
    answered = verify_response_evidence(
        response_record, body=response_body, trusted=_exactly(authority),
    )
    if answered.evidence is None:
        raise AssertionError(
            f"the authority's answer does not verify under {authority_text}: "
            f"{answered.code.value}"
        )
    response = answered.evidence
    if not 200 <= response.status < 300:
        raise AssertionError(f"the authority answered the web client's request {response.status}")
    for name, asked, answered_with in (
        ("request ID", request_record.request_id, response_record.request_id),
        ("method", request_record.method, response_record.method),
        ("operation", request_record.operation, response_record.operation),
    ):
        if asked != answered_with:
            raise AssertionError(
                f"the authority's answer names {name} {answered_with!r}, and the web "
                f"client's request {asked!r}"
            )
    return WebClientObservation(request=request, response=response)


def _kept(document: Mapping[str, Any], part: str, model: Any) -> tuple[Any, bytes]:
    """``document``'s ``part``: its version 3 record and its exact body."""

    kept = document.get(part)
    if not isinstance(kept, Mapping):
        raise AssertionError(f"the web client's evidence holds no {part}")
    try:
        body = base64.b64decode(str(kept.get("body_base64", "")), validate=True)
    except (binascii.Error, ValueError):
        raise AssertionError(f"the web client's {part} body is not base64") from None
    record = kept.get("record")
    try:
        parsed = model.model_validate(record)
    except ValidationError as error:
        fields = sorted({".".join(map(str, item["loc"])) or "record" for item in error.errors()})
        raise AssertionError(
            f"the web client's {part} record is no version 3 record: {', '.join(fields)}"
        ) from None
    return parsed, body


def _exactly(identity: Identity) -> TrustedIdentitySet:
    return TrustedIdentitySet(identities=(identity,))


__all__ = [
    "FORMAT",
    "REQUIREMENT",
    "SETTING",
    "WebClientObservation",
    "read_web_client_evidence",
    "verify_web_client_evidence",
]
