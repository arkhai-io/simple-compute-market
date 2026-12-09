"""Account certificates: a key-bound JWT stating that a key belongs to an Arkhai account.

An account service issues a certificate as an RFC 9068 JWT access token for the
market's resource, signed with ``EdDSA``: ``iss`` the issuing account service, ``sub``
the account's UUID, ``aud`` the market audience, ``iat`` and ``exp`` its issue and
expiry instants, and ``cnf.jkt`` (RFC 7800) the RFC 7638 thumbprint of the key it
binds. A signer carries it in ``Market-Account`` beside its own signature, so a
verifier learns the account of the principal that signed the request.

A verifier trusts an issuer because its own configuration pins the issuer's keys
(:class:`AccountIssuer`), never because of anything a certificate says, and checks
the certificate offline. Its expiry is bounded from the verifier's own instant,
with no leeway: ``now < exp <= now + max_lifetime_seconds``. ``iat`` must be present,
as RFC 9068 requires, but is not compared, since a bound on ``exp`` from the
verifier's instant needs no tolerance where a check of ``iat`` would refuse every
fresh certificate from an issuer whose clock runs ahead. Claims the verifier does
not read are ignored, so later claims are additions.

This module never reads a clock: the caller passes its process's instant.
"""

from __future__ import annotations

import json
import urllib.parse
import warnings
from collections.abc import Sequence
from enum import Enum
from typing import Any, Literal

from joserfc import jwk, jws
from joserfc.errors import JoseError, SecurityWarning
from pydantic import Field, field_validator, model_validator

from market_identity.models import ContractModel, Identity, IdentityScheme

#: The ``typ`` of an RFC 9068 JWT access token, the only one a certificate carries.
CERTIFICATE_TYPE = "at+jwt"
#: The only signature algorithm a certificate is signed with.
CERTIFICATE_ALGORITHM = "EdDSA"
#: The market's resource, the audience of every certificate an issuer signs for it.
ACCOUNT_AUDIENCE = "urn:arkhai:market"
#: The lifetime bound an issuer entry states when it states none.
DEFAULT_MAX_LIFETIME_SECONDS = 3600
#: The least lifetime bound an issuer entry may state: the 30-minute issuance plus
#: the market's default request skew of 300 seconds, for an issuer whose clock runs
#: ahead of the verifier's. A lower bound would refuse every fresh certificate.
MIN_MAX_LIFETIME_SECONDS = 2100

# The JOSE library warns on every use of ``EdDSA`` that RFC 9864 deprecates it. The
# deprecation is of ``EdDSA``'s curve polymorphism, which cannot arise here: every key
# a certificate is signed or verified with is pinned as an Ed25519 JWK, and the
# certificate's ``alg`` is fixed by its contract. The filter is installed once, for
# that one message, since scoping it to each call would swap the process's warning
# filters under threads verifying at once.
warnings.filterwarnings("ignore", message="EdDSA is deprecated", category=SecurityWarning)


class AccountCheck(str, Enum):
    """The checks a certificate passes, in the order a verifier makes them; a
    refusal names the first that failed."""

    #: Not a compact JWS, another ``typ`` or ``alg``, or a required claim missing.
    MALFORMED = "malformed"
    #: The signing principal is not Ed25519, from which alone a thumbprint derives.
    PRINCIPAL_SCHEME = "principal_scheme"
    #: The issuer is not among the verifier's, which a verifier trusting none
    #: answers to every certificate.
    ISSUER_NOT_TRUSTED = "issuer_not_trusted"
    #: No pinned key of the issuer verifies it, an unknown ``kid`` included.
    SIGNATURE = "signature"
    #: ``aud`` is not the issuer's configured audience.
    AUDIENCE = "audience"
    #: ``exp`` is at or before the verifier's instant.
    EXPIRED = "expired"
    #: ``exp`` is later than the verifier's instant plus the issuer's bound.
    LIFETIME = "lifetime"
    #: ``cnf.jkt`` is not the thumbprint of the signing principal.
    NOT_BOUND = "not_bound"


def require_https_issuer(value: str) -> str:
    """``value`` when it is an ``https`` URL naming a host, the one form an account
    issuer takes wherever the market names one."""

    parts = urllib.parse.urlsplit(value)
    if parts.scheme != "https" or not parts.netloc:
        raise ValueError("issuer must be an https URL")
    return value


class AccountIssuerKey(ContractModel):
    """One pinned Ed25519 public key of an issuer, as an RFC 8037 JWK with its ``kid``."""

    kty: Literal["OKP"]
    crv: Literal["Ed25519"]
    kid: str = Field(min_length=1, max_length=128)
    x: str

    @field_validator("x")
    @classmethod
    def validate_public_key(cls, value: str) -> str:
        # An Ed25519 principal's identifier is the public key's canonical unpadded
        # base64url, which is exactly an OKP JWK's ``x``.
        Identity(scheme=IdentityScheme.ED25519, identifier=value)
        return value


class AccountIssuer(ContractModel):
    """An account service a verifier trusts: its ``https`` issuer URL, the audience its
    certificates carry, its pinned keys, and the verifier's bound on how far after
    the verifier's instant a certificate's ``exp`` may lie."""

    issuer: str = Field(min_length=1, max_length=2048)
    audience: str = Field(min_length=1, max_length=2048)
    keys: tuple[AccountIssuerKey, ...] = Field(min_length=1)
    max_lifetime_seconds: int = Field(
        default=DEFAULT_MAX_LIFETIME_SECONDS, ge=MIN_MAX_LIFETIME_SECONDS
    )

    @field_validator("keys", mode="before")
    @classmethod
    def accept_json_key_array(cls, value: object) -> object:
        # An issuer entry decoded from JSON holds its keys as a list.
        return tuple(value) if isinstance(value, list) else value

    @field_validator("issuer")
    @classmethod
    def validate_issuer(cls, value: str) -> str:
        return require_https_issuer(value)

    @model_validator(mode="after")
    def validate_distinct_kids(self) -> AccountIssuer:
        kids = [key.kid for key in self.keys]
        if len(set(kids)) != len(kids):
            raise ValueError("a kid names one key of its issuer")
        return self

    def key(self, kid: object) -> AccountIssuerKey | None:
        """The pinned key ``kid`` names, or ``None``."""

        return next((key for key in self.keys if key.kid == kid), None)


class AccountView(ContractModel):
    """What a verified certificate states: the account ``subject`` that ``issuer``
    binds to ``principal`` until ``expires_at``."""

    issuer: str
    subject: str
    principal: Identity
    expires_at: int


def account_thumbprint(principal: Identity) -> str:
    """The RFC 7638 thumbprint of an Ed25519 principal's JWK,
    ``{"crv":"Ed25519","kty":"OKP","x":<identifier>}``, which a certificate binding
    the principal's key carries as ``cnf.jkt``.

    An EIP-191 principal is an address, from which no key thumbprint derives, so it
    is refused.
    """

    if principal.scheme is not IdentityScheme.ED25519:
        raise ValueError("only an Ed25519 principal has a key thumbprint")
    key = jwk.OKPKey.import_key({"kty": "OKP", "crv": "Ed25519", "x": principal.identifier})
    return key.thumbprint()


def verify_account_certificate(
    token: str,
    *,
    principal: Identity,
    issuers: Sequence[AccountIssuer],
    now: int,
) -> AccountView | AccountCheck:
    """Verify a compact certificate presented by ``principal`` at instant ``now``.

    Answers the certificate's view, or the first check it failed in
    :class:`AccountCheck`'s order. ``issuers`` are the issuers the verifier trusts;
    a verifier trusting none refuses every certificate as ``issuer_not_trusted``.
    """

    parsed = _parse(token)
    if parsed is None:
        return AccountCheck.MALFORMED
    header, claims = parsed
    if principal.scheme is not IdentityScheme.ED25519:
        return AccountCheck.PRINCIPAL_SCHEME
    issuer = next((entry for entry in issuers if entry.issuer == claims["iss"]), None)
    if issuer is None:
        return AccountCheck.ISSUER_NOT_TRUSTED
    key = issuer.key(header.get("kid"))
    if key is None or not _signed_by(token, key):
        return AccountCheck.SIGNATURE
    audience = claims["aud"]
    if issuer.audience not in (audience if isinstance(audience, list) else [audience]):
        return AccountCheck.AUDIENCE
    expires_at = claims["exp"]
    if expires_at <= now:
        return AccountCheck.EXPIRED
    if expires_at > now + issuer.max_lifetime_seconds:
        return AccountCheck.LIFETIME
    if claims["cnf"]["jkt"] != account_thumbprint(principal):
        return AccountCheck.NOT_BOUND
    return AccountView(
        issuer=issuer.issuer, subject=claims["sub"], principal=principal, expires_at=expires_at
    )


def _parse(token: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The certificate's header and claims, unverified, or ``None`` where it is not
    a compact JWS with the certificate's ``typ``, ``alg`` and every claim read."""

    try:
        compact = jws.extract_compact(token.encode("ascii"))
        header = compact.headers()
        claims = json.loads(compact.payload)
    except (JoseError, ValueError, TypeError):
        return None
    if header.get("typ") != CERTIFICATE_TYPE or header.get("alg") != CERTIFICATE_ALGORITHM:
        return None
    if not isinstance(claims, dict) or not _claims_readable(claims):
        return None
    return header, claims


def _claims_readable(claims: dict[str, Any]) -> bool:
    """Whether every claim a verifier reads is present, in the type it reads."""

    audience = claims.get("aud")
    confirmation = claims.get("cnf")
    return (
        all(_text(claims.get(name)) for name in ("iss", "sub"))
        and all(_instant(claims.get(name)) for name in ("iat", "exp"))
        and (_text(audience) or (isinstance(audience, list) and bool(audience) and all(_text(a) for a in audience)))
        and isinstance(confirmation, dict)
        and _text(confirmation.get("jkt"))
    )


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _instant(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _signed_by(token: str, key: AccountIssuerKey) -> bool:
    public = jwk.OKPKey.import_key(key.model_dump(mode="json"))
    try:
        jws.deserialize_compact(token, public, algorithms=[CERTIFICATE_ALGORITHM])
    except (JoseError, ValueError):
        return False
    return True


__all__ = [
    "AccountCheck",
    "AccountIssuer",
    "AccountIssuerKey",
    "AccountView",
    "CERTIFICATE_ALGORITHM",
    "CERTIFICATE_TYPE",
    "DEFAULT_MAX_LIFETIME_SECONDS",
    "ACCOUNT_AUDIENCE",
    "MIN_MAX_LIFETIME_SECONDS",
    "account_thumbprint",
    "verify_account_certificate",
]
