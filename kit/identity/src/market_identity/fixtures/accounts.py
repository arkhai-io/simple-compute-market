"""Contract fixtures for account certificates, and the vectors that pin them.

A consumer's test never signs a certificate itself: it draws one from here, signed
with the development issuer's key by the JOSE library the verifier checks it with,
and pinned by the certificate vectors published beside this module
(``account_certificates/vectors.json``), which the verifier and every account
service are held to; :func:`build_account_certificate_vectors` rebuilds them. The
boundary is a pair:

- ``build_account_certificate()`` -- a certificate bound to a principal, with
  defaults for every claim, so a test overrides only what it cares about;
- ``validate_account_certificate()`` -- asserts a certificate an account service
  issued keeps the certificate's shape.

Usage in a consumer test::

    from market_identity.fixtures.accounts import (
        build_account_certificate, development_account_issuer,
    )

    token = build_account_certificate(signer.identity, now=now)
    core = AdmissionCore(..., account_issuers=(development_account_issuer(),))

The development issuer's key derives from a fixed label and is a well-known
development value, never for a public network.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping
from importlib import resources
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from joserfc import jwk, jws

from market_identity.accounts import (
    ACCOUNT_AUDIENCE,
    CERTIFICATE_ALGORITHM,
    CERTIFICATE_TYPE,
    AccountIssuer,
    account_thumbprint,
)
from market_identity.fixtures.messages import development_signer
from market_identity.models import Identity
from market_identity.records import principal_text

#: The development issuer's URL. ``example.net`` is reserved, so it names no service.
DEVELOPMENT_ISSUER = "https://accounts.example.net"
#: The ``kid`` of the development issuer's key.
DEVELOPMENT_KID = "development-2026-12-a"
#: The account every fixture certificate names unless a test gives another.
DEVELOPMENT_SUBJECT = "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"
#: The client every fixture certificate was issued to.
DEVELOPMENT_CLIENT_ID = "arkhai-market-cli"
#: An account service's issuance lifetime, which every fixture certificate has.
ISSUANCE_SECONDS = 1800

_VECTORS = "account_certificates/vectors.json"


def development_issuer_key(label: str = DEVELOPMENT_KID) -> jwk.OKPKey:
    """A well-known development Ed25519 signing key, derived from ``label``, with
    ``label`` as its ``kid``. The default is the development issuer's key."""

    seed = hashlib.sha256(f"arkhai.market development account issuer key {label}".encode()).digest()
    private = Ed25519PrivateKey.from_private_bytes(seed)
    x = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return jwk.OKPKey.import_key(
        {"kty": "OKP", "crv": "Ed25519", "kid": label, "x": _b64(x), "d": _b64(seed)}
    )


def development_account_issuer(
    *, max_lifetime_seconds: int | None = None, labels: tuple[str, ...] = (DEVELOPMENT_KID,)
) -> AccountIssuer:
    """The development issuer as a verifier pins it: its URL, the market audience,
    the public keys of ``labels``, and the bound given or the default."""

    entry: dict[str, Any] = {
        "issuer": DEVELOPMENT_ISSUER,
        "audience": ACCOUNT_AUDIENCE,
        "keys": [_public(development_issuer_key(label)) for label in labels],
    }
    if max_lifetime_seconds is not None:
        entry["max_lifetime_seconds"] = max_lifetime_seconds
    return AccountIssuer.model_validate(entry)


def build_account_certificate(
    principal: Identity,
    *,
    now: int,
    subject: str = DEVELOPMENT_SUBJECT,
    issued_at: int | None = None,
    expires_at: int | None = None,
    claims: Mapping[str, Any] | None = None,
    header: Mapping[str, Any] | None = None,
    key: jwk.OKPKey | None = None,
    omit: tuple[str, ...] = (),
) -> str:
    """A compact certificate binding ``principal``'s key to ``subject``.

    Issued at ``now`` for :data:`ISSUANCE_SECONDS` by the development issuer unless
    ``issued_at`` or ``expires_at`` say otherwise. ``claims`` and ``header`` replace
    or add members, ``omit`` removes claims, and ``key`` signs in the development
    key's place, so a test builds any certificate a verifier refuses.
    """

    signing_key = key or development_issuer_key()
    issued = now if issued_at is None else issued_at
    payload: dict[str, Any] = {
        "iss": DEVELOPMENT_ISSUER,
        "sub": subject,
        "aud": ACCOUNT_AUDIENCE,
        "client_id": DEVELOPMENT_CLIENT_ID,
        "iat": issued,
        "exp": issued + ISSUANCE_SECONDS if expires_at is None else expires_at,
        "jti": hashlib.sha256(f"{subject} {issued}".encode()).hexdigest()[:26],
        "cnf": {"jkt": account_thumbprint(principal)},
        **(claims or {}),
    }
    for name in omit:
        payload.pop(name, None)
    protected = {
        "typ": CERTIFICATE_TYPE,
        "alg": CERTIFICATE_ALGORITHM,
        "kid": signing_key.kid,
        **(header or {}),
    }
    return sign_certificate(protected, payload, signing_key)


def sign_certificate(header: Mapping[str, Any], claims: Mapping[str, Any], key: jwk.OKPKey) -> str:
    """Sign ``claims`` as a compact JWS under ``header`` with an Ed25519 key, whatever
    ``alg`` the header states, so a test can frame a certificate with another one."""

    payload = json.dumps(dict(claims), separators=(",", ":")).encode("utf-8")
    signed = jws.serialize_compact(
        {**header, "alg": CERTIFICATE_ALGORITHM}, payload, key, algorithms=[CERTIFICATE_ALGORITHM]
    )
    if header.get("alg", CERTIFICATE_ALGORITHM) == CERTIFICATE_ALGORITHM:
        return signed
    # Another ``alg`` replaces the protected header after signing: a verifier refuses
    # such a certificate as malformed before it reads its signature.
    _, body, signature = signed.split(".")
    return ".".join((_b64(json.dumps(dict(header), separators=(",", ":")).encode()), body, signature))


def validate_account_certificate(token: str, *, principal: Identity, issuer: str) -> None:
    """Assert that a certificate an account service issued keeps the certificate's
    shape: its header, every claim the verifier reads, the issuance lifetime, and the
    binding to ``principal``."""

    compact = jws.extract_compact(token.encode("ascii"))
    header = compact.headers()
    claims = json.loads(compact.payload)
    assert header["typ"] == CERTIFICATE_TYPE and header["alg"] == CERTIFICATE_ALGORITHM
    assert isinstance(header.get("kid"), str) and header["kid"]
    assert claims["iss"] == issuer
    assert claims["aud"] == ACCOUNT_AUDIENCE
    assert isinstance(claims["sub"], str) and claims["sub"]
    assert isinstance(claims["iat"], int) and claims["exp"] - claims["iat"] == ISSUANCE_SECONDS
    assert claims["cnf"]["jkt"] == account_thumbprint(principal)


def load_account_certificate_vectors() -> dict[str, Any]:
    """The published certificate vectors: the development issuer, and each vector's
    certificate, principal, issuers, instant and expected result."""

    text = resources.files("market_identity.fixtures").joinpath(_VECTORS).read_text("utf-8")
    vectors: dict[str, Any] = json.loads(text)
    return vectors


#: The instant every published vector is verified at.
VECTOR_INSTANT = 1_795_000_000


def build_account_certificate_vectors() -> dict[str, Any]:
    """The published certificate vectors, rebuilt: each names its certificate, the
    principal presenting it, the issuers trusted, the instant, and the result the
    contract expects -- the verified view, or the first check that fails."""

    now = VECTOR_INSTANT
    bound = development_signer("ed25519").identity
    other = development_signer("ed25519", index=2).identity
    eip191 = development_signer("eip191").identity
    trusted = development_account_issuer().model_dump(mode="json")
    least_bound = development_account_issuer(max_lifetime_seconds=2100).model_dump(mode="json")
    valid = build_account_certificate(bound, now=now)
    claims = json.loads(base64.urlsafe_b64decode(valid.split(".")[1] + "=="))

    def view(expires_at: int) -> dict[str, Any]:
        return {
            "issuer": DEVELOPMENT_ISSUER,
            "subject": DEVELOPMENT_SUBJECT,
            "principal": principal_text(bound),
            "expires_at": expires_at,
        }

    def vector(name: str, description: str, token: str, expected: dict[str, Any], *,
               principal: Identity = bound, issuers: tuple[dict[str, Any], ...] = (trusted,)) -> dict[str, Any]:
        return {
            "name": name, "description": description, "token": token, "principal": principal_text(principal),
            "issuers": list(issuers), "now": now, "expected": expected,
        }

    def cert(**overrides: Any) -> str:
        return build_account_certificate(bound, now=now, **overrides)

    def check(name: str) -> dict[str, str]:
        return {"check": name}

    vectors = [
        vector("valid", "A certificate from the trusted issuer, unexpired and bound to the signing principal.",
               valid, {"view": view(now + ISSUANCE_SECONDS)}),
        vector("malformed_not_compact", "Not a compact JWS.", "not-a-certificate", check("malformed")),
        vector("malformed_type", "A JWT whose typ is JWT rather than at+jwt.",
               cert(header={"typ": "JWT"}), check("malformed")),
        vector("malformed_algorithm", "A JWT whose alg is ES256 rather than EdDSA.",
               cert(header={"alg": "ES256"}), check("malformed")),
        vector("malformed_missing_iat", "A certificate with no iat.", cert(omit=("iat",)), check("malformed")),
        vector("malformed_missing_cnf", "A certificate with no cnf.", cert(omit=("cnf",)), check("malformed")),
        vector("principal_scheme",
               "A valid certificate presented by an EIP-191 signer, from whose address no thumbprint derives.",
               valid, check("principal_scheme"), principal=eip191),
        vector("issuer_not_trusted", "A certificate from an issuer the verifier does not trust.",
               cert(claims={"iss": "https://accounts.example.org"}), check("issuer_not_trusted")),
        vector("issuer_not_trusted_no_issuers", "A valid certificate at a verifier trusting no issuer.",
               valid, check("issuer_not_trusted"), issuers=()),
        vector("signature_unlisted_kid",
               "A certificate signed by a key whose kid the trusted issuer's entry does not list.",
               cert(key=development_issuer_key("development-unlisted")), check("signature")),
        vector("signature_wrong_key", "A certificate naming the pinned kid but signed by another key.",
               sign_certificate({"typ": CERTIFICATE_TYPE, "alg": CERTIFICATE_ALGORITHM, "kid": DEVELOPMENT_KID},
                                claims, development_issuer_key("development-rogue")), check("signature")),
        vector("audience", "A certificate whose aud is not the issuer's configured audience.",
               cert(claims={"aud": "urn:example:other"}), check("audience")),
        vector("expired_at_now", "A certificate whose exp equals the verifier's instant.",
               cert(issued_at=now - ISSUANCE_SECONDS), check("expired")),
        vector("lifetime",
               "A certificate whose exp lies 7200 seconds after the verifier's instant, under a 3600-second bound.",
               cert(expires_at=now + 7200), check("lifetime")),
        vector("lifetime_future_iat",
               "A certificate whose iat lies a year after the verifier's instant and whose exp lies 30 minutes "
               "after that iat.",
               cert(issued_at=now + 365 * 86400), check("lifetime")),
        vector("issuer_clock_ahead",
               "A fresh certificate from an issuer whose clock runs 300 seconds ahead, accepted at the least "
               "bound of 2100 seconds.",
               cert(issued_at=now + 300), {"view": view(now + 300 + ISSUANCE_SECONDS)}, issuers=(least_bound,)),
        vector("unread_claim", "An otherwise valid certificate carrying a roles claim, which the verifier ignores.",
               cert(claims={"roles": ["admin"]}), {"view": view(now + ISSUANCE_SECONDS)}),
        vector("not_bound", "A certificate bound to another principal's key.",
               cert(claims={"cnf": {"jkt": account_thumbprint(other)}}), check("not_bound")),
    ]
    return {
        "description": (
            "Account certificate vectors. Each vector gives a compact certificate, the principal that presents "
            "it, the issuers the verifier trusts (as REGISTRY_ACCOUNT_ISSUERS entries), the verifier's instant, "
            "and the expected result: the verified view, or the first check that fails, in the order malformed, "
            "principal_scheme, issuer_not_trusted, signature, audience, expired, lifetime, not_bound."
        ),
        "development_issuer": {
            "note": "A well-known development key derived from the label below; never for a public network.",
            "label": f"arkhai.market development account issuer key {DEVELOPMENT_KID}",
            "issuer": DEVELOPMENT_ISSUER,
            "signing_key": development_issuer_key().as_dict(private=True),
        },
        "vectors": vectors,
    }


def _public(key: jwk.OKPKey) -> dict[str, str]:
    public = key.as_dict(private=False)
    return {"kty": "OKP", "crv": "Ed25519", "kid": public["kid"], "x": public["x"]}


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
