"""Marketplace identity mapping for the gate's outbound calls.

The authority authenticates every route but health and the version probe
under ``kit/identity``'s version 3 request profile, and signs every answer naming
a request, refusals included. A gated application calls it in the ``service``
role: it may spend and check credits, but not mint grants or revoke keys.

Why this module exists here rather than being imported:

``core/storefront-client`` already owns an equivalent mapping, and
``kit/site-client`` and ``compute_provisioning`` each own another. This package
cannot use any of them. It is a *published* library embedded in third-party
seller applications, so it must not acquire a dependency on a marketplace
storefront client to make an HTTP call. ``market_identity`` is a different
matter: it is the identity contract itself, is transport neutral, and is the
smallest thing that can produce a signature the authority will accept.

``market_identity`` is an optional dependency
(``arkhai-api-gate[signed]``). Unsigned deployments keep the
light dependency set, httpx and the standard-library time component, so the
import is deferred to the point of use and a missing install is reported as
configuration rather than as an ``ImportError`` from inside a request.

Every instant this module signs and every freshness check it makes reads the
process time source its host installs (``injected_time``); the gate has
no time control of its own.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import injected_time

#: The role the gate presents. Narrower than the storefront's
#: ``seller`` on purpose: a compromised gated app must not be able to mint
#: grants or revoke keys, which one shared admin secret could not express.
GATED_APP_ROLE = "service"

DEFAULT_MAX_RESPONSE_SKEW = 300

#: How many signed requests a signing remembers for their exact retries, the
#: oldest forgotten first.
REMEMBERED_REQUESTS = 1024

_INSTALL_HINT = (
    "signed authentication to the authority requires the 'signed' "
    "extra: pip install 'arkhai-api-gate[signed]'"
)


class SigningConfigurationError(RuntimeError):
    """The signing configuration cannot be used as given."""


class ResponseAuthenticationError(RuntimeError):
    """The authority's answer did not verify under the identity contract.

    Raised rather than returned because the gate's callers already treat an
    unusable answer as a denial. Letting this surface as a distinct type
    keeps "the authority refused us" separable from "something answered for
    the authority" in an operator's logs.
    """


def _identity_module() -> Any:
    try:
        # A deliberate lazy load: the identity kit is the optional `signed` extra.
        import market_identity
    except ImportError as exc:  # pragma: no cover - exercised by config tests
        raise SigningConfigurationError(_INSTALL_HINT) from exc
    return market_identity


@dataclass(frozen=True)
class SignedCall:
    """One signed request: its headers, the exact bytes to send, and the request
    binding its answer is verified against."""

    binding: Any
    headers: dict[str, str]
    content: bytes | None


class AuthoritySigning:
    """Signs requests to one authority and verifies its answers.

    Constructed from already-resolved values rather than from environment
    or settings, so the same object serves a deployment reading a mounted
    credential and a test passing a generated one. ``authority_label``
    names the authority in a verification failure's message.

    A request signed without a request ID gets a fresh one. An exact retry
    names the ID of the request it repeats and is signed again with that
    request's origin; reusing an ID for other content raises ``ValueError``.
    The last :data:`REMEMBERED_REQUESTS` signed requests are remembered.
    """

    def __init__(
        self,
        *,
        signer: Any,
        expected_authorities: Any,
        authority_label: str,
        max_response_skew: int = DEFAULT_MAX_RESPONSE_SKEW,
    ) -> None:
        identity = _identity_module()
        if not isinstance(signer, identity.Signer):
            raise SigningConfigurationError(
                "signer must implement market_identity.Signer"
            )
        if not isinstance(expected_authorities, identity.TrustedIdentitySet):
            raise SigningConfigurationError(
                "expected_authorities must be a market_identity.TrustedIdentitySet"
            )
        if max_response_skew < 0:
            raise SigningConfigurationError(
                "max_response_skew must not be negative"
            )
        self._identity = identity
        self._signer = signer
        self._expected_authorities = expected_authorities
        self._max_response_skew = max_response_skew
        self._authority_label = authority_label
        # Each remembered request ID's content digest and origin.
        self._signed_requests: OrderedDict[str, tuple[str, int]] = OrderedDict()

    @property
    def principal_identifier(self) -> str:
        """The public identifier the gate signs as, for logging."""
        return str(self._signer.identity.identifier)

    def sign(
        self,
        *,
        method: str,
        operation: str,
        resource: str | None,
        body: Any = None,
        request_id: str | None = None,
    ) -> SignedCall:
        """Build the signed headers and the exact bytes to send.

        ``resource`` names the key the operation acts on, or ``None`` for an
        operation with no target. The signature's digest covers the bytes
        sent, so the body is serialized once here and sent as ``content=``;
        the request names the authorities whose answer it accepts as its
        audience. ``request_id`` names the request an exact retry repeats.
        """
        identity = self._identity
        content = None if body is None else identity.canonical_json(body)
        now = injected_time.now()
        resolved_request_id = request_id or uuid.uuid4().hex
        digest = hashlib.sha256(
            identity.canonical_json([method.upper(), operation, resource]) + b"\n" + (content or b"")
        ).hexdigest()
        request = identity.MarketRequest(
            method=method,
            role=GATED_APP_ROLE,
            operation=operation,
            resource=resource,
            request_id=resolved_request_id,
            origin=self._origin(resolved_request_id, digest, now),
        )
        signed = identity.sign_market_request(
            signer=self._signer,
            request=request,
            body=content or b"",
            created=now,
            audience=self._expected_authorities,
        )
        headers = {"Accept": "application/json", **signed.headers}
        if content is not None:
            headers["Content-Type"] = "application/json"
        return SignedCall(binding=request.binding, headers=headers, content=content)

    def _origin(self, request_id: str, digest: str, now: int) -> int:
        """The origin a request under ``request_id`` is signed with: the first
        signing's for an exact retry, else ``now``."""
        recorded = self._signed_requests.get(request_id)
        if recorded is not None:
            if recorded[0] != digest:
                raise ValueError("request_id was reused with changed request content")
            self._signed_requests.move_to_end(request_id)
            return recorded[1]
        self._signed_requests[request_id] = (digest, now)
        if len(self._signed_requests) > REMEMBERED_REQUESTS:
            self._signed_requests.popitem(last=False)
        return now

    def verify(
        self,
        call: SignedCall,
        *,
        headers: Mapping[str, str],
        status: int,
        body: bytes,
    ) -> None:
        """Verify one answer came from a trusted authority, or raise.

        Applies to refusals as much as to successes. A 402 for an exhausted
        key is an authority decision the gate acts on, so it has to be
        established as the authority's before it is acted on -- otherwise
        anything on the path can deny service, or grant it.
        """
        identity = self._identity
        result = identity.verify_market_response(
            status=status,
            headers=headers,
            body=body,
            request=call.binding,
            expected_principals=self._expected_authorities,
            now=injected_time.now(),
            max_skew=self._max_response_skew,
        )
        if result.code != identity.VerificationCode.VERIFIED:
            raise ResponseAuthenticationError(
                f"HTTP {status}: {self._authority_label} response authentication "
                f"failed: {result.code.value}"
            )


def build_signer(credential: str, scheme: str = "ed25519") -> Any:
    """Build a signer from one credential secret.

    ``create_signer`` requires canonical unpadded base64url for ed25519, so
    the credential is stripped: a file mounted from elsewhere may be
    newline terminated even though the identities committed to this
    repository deliberately are not.
    """
    identity = _identity_module()
    text = (credential or "").strip()
    if not text:
        raise SigningConfigurationError("identity credential is empty")
    try:
        return identity.create_signer(scheme, text)
    except (TypeError, ValueError) as exc:
        raise SigningConfigurationError(
            f"identity credential is not a usable {scheme} secret: {exc}"
        ) from exc


def build_trusted_authorities(raw: str | list[dict[str, Any]]) -> Any:
    """Build the authority trust set from JSON, or from an already-parsed list.

    ``TrustedIdentitySet`` cannot be empty and admits at most two
    identities -- enough for a rotation and no more -- so an empty
    configuration is refused here rather than becoming a set that trusts
    nothing and fails every response with a less obvious message.
    """
    identity = _identity_module()
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise SigningConfigurationError(
                "authority principals are required when signing is enabled"
            )
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise SigningConfigurationError(
                "authority principals must be JSON"
            ) from exc
    else:
        parsed = raw
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list) or not parsed:
        raise SigningConfigurationError(
            "authority principals must be a non-empty JSON list of "
            '{"scheme": ..., "identifier": ...} objects'
        )
    try:
        return identity.TrustedIdentitySet(
            identities=tuple(
                identity.Identity.model_validate(value) for value in parsed
            ),
        )
    except (TypeError, ValueError) as exc:
        raise SigningConfigurationError(
            f"authority principals are not a usable trust set: {exc}"
        ) from exc
