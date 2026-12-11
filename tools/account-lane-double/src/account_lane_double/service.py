"""The account service's contract, as the double serves it over fresh state.

The double holds each account's one Ed25519 key, the account a sign-in is answered
for, and every code, refresh token and access token it issued, each dated by the
double's clock. It answers the standard flows of a public client — the authorization
code grant with PKCE (RFC 7636) on a loopback redirect (RFC 8252), the device
authorization grant (RFC 8628), refresh, resource indicators (RFC 8707) and
revocation (RFC 7009) — and the one exchange no standard defines, key writeback.

An access token for the market is the account certificate: a JWT access token (RFC
9068) binding the account's key by its RFC 7638 thumbprint (``cnf.jkt``, RFC
7800). The double derives the thumbprint with the JOSE library itself, never
through the market's identity kit, so the published vectors are met by two
implementations. An access token for the writeback endpoint is an opaque bearer
token the double alone resolves.

Which account signs in, a device code's approval, and the end of a refresh token
are the scenario's to program (``lane_double_controls``); the double decides
nothing on its own and runs nothing in the background.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import re
import secrets
import threading
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode, urlsplit

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)
from joserfc import jwk, jwt
from joserfc.errors import SecurityWarning

from lane_double_controls.models import (
    AccountProgram,
    AccountPublicKey,
    AccountView,
    ControlError,
    DeviceApproved,
    RefreshTokensEnded,
)

from account_lane_double.fixture import ServiceFixture

# The JOSE library warns on every use of ``EdDSA`` that RFC 9864 deprecates it, for
# its curve polymorphism, which cannot arise: the double signs with one Ed25519 key,
# and the certificate's ``alg`` is fixed by its contract. The filter is installed
# once, for that one message, since scoping it to each call would swap the
# process's warning filters under requests signing at once.
warnings.filterwarnings("ignore", message="EdDSA is deprecated", category=SecurityWarning)

#: The market's resource indicator, the audience of every certificate.
MARKET_RESOURCE = "urn:arkhai:market"
#: The writeback answer's format, which versions its body.
WRITEBACK_FORMAT = "arkhai.account-key-writeback.v1"
#: The certificate's lifetime, which the contract fixes at 30 minutes.
CERTIFICATE_SECONDS = 1800
#: A writeback access token's lifetime: long enough for the one request it is for.
WRITEBACK_TOKEN_SECONDS = 300
#: An authorization code's and a device code's lifetime.
CODE_SECONDS = 600
#: The interval a device client polls at (RFC 8628 §3.2).
DEVICE_INTERVAL_SECONDS = 5
#: The lifetime of a session's refresh tokens; a control ends them sooner.
REFRESH_SECONDS = 30 * 86400
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
# RFC 7636 §4.1: a code verifier is 43 to 128 unreserved characters; an S256
# challenge is its SHA-256 as unpadded base64url, 43 characters.
_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
_S256_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43}$")
# RFC 8628 §6.1: user codes from consonants a person reads back without confusion.
_USER_CODE_ALPHABET = "BCDFGHJKLMNPQRSTVWXZ"


class OAuthError(Exception):
    """An answer an OAuth endpoint gives as ``{"error", "error_description"}``.

    ``redirect`` is the loopback URI an authorization request's error goes back to,
    when that request named a valid one; otherwise the error is answered directly.
    """

    def __init__(self, status: int, error: str, description: str, *,
                 redirect: str | None = None, state: str | None = None) -> None:
        super().__init__(f"{status} {error}: {description}")
        self.status = status
        self.error = error
        self.description = description
        self.redirect = redirect
        self.state = state

    def body(self) -> dict[str, str]:
        return {"error": self.error, "error_description": self.description}


class WritebackRefused(Exception):
    """A writeback request refused: a status, and the RFC 6750 error, if any, that
    its ``WWW-Authenticate`` challenge names."""

    def __init__(self, status: int, error: str | None, description: str) -> None:
        super().__init__(f"{status} {error}: {description}")
        self.status = status
        self.error = error
        self.description = description

    def challenge(self) -> str:
        return "Bearer" if self.error is None else f'Bearer error="{self.error}"'


@dataclass
class _Code:
    subject: str
    redirect_uri: str
    challenge: str
    resources: frozenset[str]
    expires_at: int
    used: bool = False
    #: The session the code was redeemed for, revoked if the code is reused.
    session: _Session | None = None


@dataclass
class _DeviceCode:
    user_code: str
    resources: frozenset[str]
    expires_at: int
    subject: str | None = None
    consumed: bool = False


@dataclass(eq=False)
class _Session:
    subject: str
    resources: frozenset[str]
    expires_at: int
    revoked: bool = False
    current_refresh: _RefreshToken | None = None
    access_tokens: list[str] = field(default_factory=list)


@dataclass
class _RefreshToken:
    session: _Session
    superseded_at: int | None = None


@dataclass
class _AccessToken:
    subject: str
    expires_at: int
    revoked: bool = False


def derived_account_key(subject: str) -> Ed25519PrivateKey:
    """The key the double gives an account programmed without one: derived from its
    subject and a public label, the same on every run, a development value."""

    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(
        f"arkhai.market account lane double account key {subject}".encode()).digest())


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_x(key: Ed25519PrivateKey) -> str:
    return _b64(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))


def _private_d(key: Ed25519PrivateKey) -> str:
    return _b64(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))


def is_loopback_redirect(uri: str) -> bool:
    """Whether ``uri`` is a loopback redirect a native app listens on (RFC 8252
    §7.3): plain ``http`` to an IP loopback literal, on any port, with no fragment."""

    parts = urlsplit(uri)
    if parts.scheme != "http" or parts.fragment or parts.hostname is None:
        return False
    try:
        return ipaddress.ip_address(parts.hostname).is_loopback
    except ValueError:
        return False


class AccountService:
    """The double's state and every exchange of the account service contract.

    ``clock`` gives the double's instant, Unix seconds. Every method is safe to call
    from several threads at once.
    """

    def __init__(self, fixture: ServiceFixture, *, clock: Callable[[], int]) -> None:
        self.fixture = fixture
        self._clock = clock
        self._lock = threading.Lock()
        self._accounts: dict[str, Ed25519PrivateKey] = {}
        self._signing_in: str | None = None
        self._codes: dict[str, _Code] = {}
        self._device_codes: dict[str, _DeviceCode] = {}
        self._refresh_tokens: dict[str, _RefreshToken] = {}
        self._access_tokens: dict[str, _AccessToken] = {}
        # Certificates are self-contained; the double keeps those it issued only to
        # tell one presented at the writeback endpoint from a token it never issued.
        self._certificates: set[str] = set()

    # --- the contract's surfaces ----------------------------------------------

    @property
    def writeback_endpoint(self) -> str:
        return f"{self.fixture.issuer}/writeback"

    @property
    def resources(self) -> frozenset[str]:
        """The resource indicators the double issues access tokens for."""
        return frozenset({MARKET_RESOURCE, self.writeback_endpoint})

    def metadata(self) -> dict[str, Any]:
        """The authorization server metadata (RFC 8414), every endpoint under the
        issuer, with the writeback endpoint as its extension parameter."""

        issuer = self.fixture.issuer
        return {
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}/authorize",
            "token_endpoint": f"{issuer}/token",
            "device_authorization_endpoint": f"{issuer}/device_authorization",
            "revocation_endpoint": f"{issuer}/revoke",
            "arkhai_key_writeback_endpoint": self.writeback_endpoint,
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token", DEVICE_GRANT],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "revocation_endpoint_auth_methods_supported": ["none"],
        }

    def authorize(self, params: Mapping[str, Sequence[str]]) -> str:
        """Answer an authorization request for the programmed account, with no
        browser: the URI the user agent is redirected to, carrying the code.

        A request naming no registered client or no loopback redirect is refused
        directly; any other error goes back to the redirect (RFC 6749 §4.1.2.1).
        """

        client_id = _single(params, "client_id")
        redirect_uri = _single(params, "redirect_uri")
        if client_id != self.fixture.client_id:
            raise OAuthError(400, "invalid_request", "the client is not registered")
        if redirect_uri is None or not is_loopback_redirect(redirect_uri):
            raise OAuthError(400, "invalid_request",
                             "the redirect URI is not a loopback http URI")
        state = _single(params, "state")

        def refuse(error: str, description: str) -> OAuthError:
            return OAuthError(302, error, description, redirect=redirect_uri, state=state)

        if _single(params, "response_type") != "code":
            raise refuse("unsupported_response_type", "only the code response type is served")
        challenge = _single(params, "code_challenge")
        if (challenge is None or not _S256_CHALLENGE.match(challenge)
                or _single(params, "code_challenge_method") != "S256"):
            raise refuse("invalid_request", "a code challenge by S256 is required")
        resources = self._resources(params, redirect=redirect_uri, state=state)
        with self._lock:
            subject = self._signing_in
            if subject is None:
                raise refuse("access_denied", "no account is programmed to sign in")
            code = secrets.token_urlsafe(32)
            self._codes[code] = _Code(subject=subject, redirect_uri=redirect_uri,
                                      challenge=challenge, resources=resources,
                                      expires_at=self._clock() + CODE_SECONDS)
        answer = {"code": code} | ({"state": state} if state is not None else {})
        return f"{redirect_uri}{'&' if '?' in redirect_uri else '?'}{urlencode(answer)}"

    def device_authorization(self, params: Mapping[str, Sequence[str]]) -> dict[str, Any]:
        """Start a device authorization (RFC 8628 §3.2), pending until a control
        approves its user code."""

        self._client(params)
        resources = self._resources(params)
        with self._lock:
            device_code = secrets.token_urlsafe(32)
            user_code = self._user_code()
            self._device_codes[device_code] = _DeviceCode(
                user_code=user_code, resources=resources,
                expires_at=self._clock() + CODE_SECONDS)
        verification = f"{self.fixture.issuer}/device"
        return {
            "device_code": device_code,
            "user_code": user_code,
            "verification_uri": verification,
            "verification_uri_complete": f"{verification}?{urlencode({'user_code': user_code})}",
            "expires_in": CODE_SECONDS,
            "interval": DEVICE_INTERVAL_SECONDS,
        }

    def token(self, params: Mapping[str, Sequence[str]]) -> dict[str, Any]:
        """Answer a token request: the code, device code or refresh token grant,
        each giving an access token for the one resource requested — the market's
        when none is — and a refresh token besides."""

        self._client(params)
        grant_type = _single(params, "grant_type")
        resource = self._requested_resource(params)
        with self._lock:
            now = self._clock()
            code: _Code | None = None
            if grant_type == "authorization_code":
                code = self._redeem_code(params, now)
                subject, resources = code.subject, code.resources
            elif grant_type == DEVICE_GRANT:
                subject, resources = self._redeem_device_code(params, now)
            elif grant_type == "refresh_token":
                return self._refresh(params, resource, now)
            else:
                raise OAuthError(400, "unsupported_grant_type",
                                 f"the grant type {grant_type!r} is not served")
            if resource not in resources:
                raise OAuthError(400, "invalid_target", "the grant does not cover the resource")
            session = _Session(subject=subject, resources=resources, expires_at=now + REFRESH_SECONDS)
            if code is not None:
                code.session = session
            return self._grant(session, resource, now)

    def writeback(self, authorization: str | None, *, query: bytes, body: bytes) -> dict[str, Any]:
        """The account's key, exactly as the contract's writeback answer carries it,
        for a bearer token whose resource is the writeback endpoint."""

        if query or body:
            raise WritebackRefused(400, "invalid_request",
                                   "a writeback request carries no query and no body")
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise WritebackRefused(401, None, "a bearer access token is required")
        with self._lock:
            if token in self._certificates:
                raise WritebackRefused(403, "insufficient_scope",
                                       "the access token is for another resource")
            access = self._access_tokens.get(token)
            if access is None or access.revoked or self._clock() >= access.expires_at:
                raise WritebackRefused(401, "invalid_token", "the access token is not valid")
            key = self._accounts[access.subject]
            return {"format": WRITEBACK_FORMAT, "sub": access.subject,
                    "key": {"kty": "OKP", "crv": "Ed25519", "x": _public_x(key),
                            "d": _private_d(key)}}

    def revoke(self, params: Mapping[str, Sequence[str]]) -> None:
        """Revoke a refresh session or a writeback access token (RFC 7009), and the
        session's writeback tokens with it; a token the double does not hold, a
        certificate among them, is answered alike, as already invalid."""

        self._client(params)
        token = _single(params, "token")
        if not token:
            raise OAuthError(400, "invalid_request", "the token to revoke is required")
        with self._lock:
            refresh = self._refresh_tokens.get(token)
            if refresh is not None:
                self._end(refresh.session, revoke=True)
            elif (access := self._access_tokens.get(token)) is not None:
                access.revoked = True

    # --- the controls ---------------------------------------------------------

    def program_account(self, program: AccountProgram) -> AccountView:
        """Hold ``program``'s account with its key, or the derived one, and sign it
        in from now on."""

        if program.key is None:
            key = derived_account_key(program.subject)
        else:
            key = Ed25519PrivateKey.from_private_bytes(_unb64(program.key.d))
            if _public_x(key) != program.key.x:
                raise ControlError(422, "invalid_request", "the key's x is not the public key of its d")
        with self._lock:
            self._accounts[program.subject] = key
            self._signing_in = program.subject
        return AccountView(subject=program.subject, key=AccountPublicKey(
            kty="OKP", crv="Ed25519", x=_public_x(key)))

    def approve_device(self, user_code: str) -> DeviceApproved:
        """Approve the pending device code ``user_code`` for the account signing in."""

        with self._lock:
            subject = self._signing_in
            if subject is None:
                raise ControlError(409, "no_account_programmed", "no account is programmed to sign in")
            for device in self._device_codes.values():
                if device.user_code == user_code:
                    break
            else:
                raise ControlError(404, "device_code_not_found", f"no device code {user_code} was issued")
            if device.subject is not None or self._clock() >= device.expires_at:
                raise ControlError(409, "device_code_not_pending",
                                   f"device code {user_code} is approved already or has expired")
            device.subject = subject
            return DeviceApproved(user_code=user_code, subject=subject)

    def end_refresh_tokens(self, subject: str, *, revoke: bool) -> RefreshTokensEnded:
        """Expire, or revoke, every live refresh token of ``subject``: each live
        session's current token, since a superseded token refreshes nothing and is
        never counted."""

        with self._lock:
            if subject not in self._accounts:
                raise ControlError(404, "account_not_found", f"no account {subject} is programmed")
            now = self._clock()
            live = [refresh.session for refresh in self._refresh_tokens.values()
                    if refresh.session.subject == subject and refresh.superseded_at is None
                    and not refresh.session.revoked and now < refresh.session.expires_at]
            for session in live:
                self._end(session, revoke=revoke)
            return RefreshTokensEnded(subject=subject, ended=len(live))

    # --- the grants ------------------------------------------------------------

    def _redeem_code(self, params: Mapping[str, Sequence[str]], now: int) -> _Code:
        code = self._codes.get(_single(params, "code") or "")
        verifier = _single(params, "code_verifier")
        if verifier is None or not _VERIFIER.match(verifier):
            raise OAuthError(400, "invalid_request", "a code verifier of RFC 7636's form is required")
        if code is not None and code.used and code.session is not None:
            # A code presented twice may have been intercepted, so what it was
            # redeemed for is revoked (RFC 6749 §4.1.2).
            self._end(code.session, revoke=True)
        if code is None or code.used or now >= code.expires_at:
            raise OAuthError(400, "invalid_grant", "the code is not valid")
        # A failed redemption spends the code too, so a verifier cannot be guessed.
        code.used = True
        if _single(params, "redirect_uri") != code.redirect_uri:
            raise OAuthError(400, "invalid_grant", "the redirect URI is not the code's")
        derived = _b64(hashlib.sha256(verifier.encode("ascii")).digest())
        if not hmac.compare_digest(derived, code.challenge):
            raise OAuthError(400, "invalid_grant", "the code verifier does not match the challenge")
        return code

    def _redeem_device_code(self, params: Mapping[str, Sequence[str]],
                            now: int) -> tuple[str, frozenset[str]]:
        device = self._device_codes.get(_single(params, "device_code") or "")
        if device is None or device.consumed:
            raise OAuthError(400, "invalid_grant", "the device code is not valid")
        if now >= device.expires_at:
            raise OAuthError(400, "expired_token", "the device code has expired")
        if device.subject is None:
            raise OAuthError(400, "authorization_pending", "the user code is not yet approved")
        device.consumed = True
        return device.subject, device.resources

    def _refresh(self, params: Mapping[str, Sequence[str]], resource: str,
                 now: int) -> dict[str, Any]:
        refresh = self._refresh_tokens.get(_single(params, "refresh_token") or "")
        if refresh is None or refresh.session.revoked:
            raise OAuthError(400, "invalid_grant", "the refresh token is not valid")
        session = refresh.session
        if refresh.superseded_at is not None:
            # A superseded token is refused at any time. Within the grace its reuse
            # is taken for a benign race and ends nothing, as the hosted account
            # service does; past it, the reuse may be a stolen token's, so the
            # session's refresh token and writeback tokens are revoked (RFC 9700
            # §4.14.2). A certificate already issued is checked offline and lasts
            # to its expiry.
            if now > refresh.superseded_at + self.fixture.refresh_reuse_grace_seconds:
                self._end(session, revoke=True)
            raise OAuthError(400, "invalid_grant", "the refresh token is not valid")
        if now >= session.expires_at:
            raise OAuthError(400, "invalid_grant", "the refresh token is not valid")
        if resource not in session.resources:
            raise OAuthError(400, "invalid_target", "the grant does not cover the resource")
        return self._grant(session, resource, now)

    def _grant(self, session: _Session, resource: str, now: int) -> dict[str, Any]:
        # Only the session's current token refreshes, so the token it replaces is
        # superseded once, here, and its grace runs from this refresh.
        if session.current_refresh is not None:
            session.current_refresh.superseded_at = now
        token = secrets.token_urlsafe(32)
        session.current_refresh = self._refresh_tokens[token] = _RefreshToken(session)
        return self._access(session, resource, now) | {"refresh_token": token}

    def _access(self, session: _Session, resource: str, now: int) -> dict[str, Any]:
        if resource == MARKET_RESOURCE:
            token, lifetime = self._certificate(session.subject, now), CERTIFICATE_SECONDS
            self._certificates.add(token)
        else:
            token, lifetime = secrets.token_urlsafe(32), WRITEBACK_TOKEN_SECONDS
            self._access_tokens[token] = _AccessToken(subject=session.subject,
                                                      expires_at=now + lifetime)
            session.access_tokens.append(token)
        return {"access_token": token, "token_type": "Bearer", "expires_in": lifetime}

    def _certificate(self, subject: str, now: int) -> str:
        key = self._accounts[subject]
        thumbprint = jwk.OKPKey.import_key(
            {"kty": "OKP", "crv": "Ed25519", "x": _public_x(key)}).thumbprint()
        signing = self.fixture.signing_key
        return jwt.encode(
            {"typ": "at+jwt", "alg": "EdDSA", "kid": signing.kid},
            {"iss": self.fixture.issuer, "sub": subject, "aud": MARKET_RESOURCE,
             "client_id": self.fixture.client_id, "iat": now, "exp": now + CERTIFICATE_SECONDS,
             "jti": secrets.token_urlsafe(16), "cnf": {"jkt": thumbprint}},
            signing, algorithms=["EdDSA"])

    def _end(self, session: _Session, *, revoke: bool) -> None:
        if revoke:
            session.revoked = True
            for token in session.access_tokens:
                self._access_tokens[token].revoked = True
        else:
            session.expires_at = self._clock()

    # --- request parts -----------------------------------------------------------

    def _client(self, params: Mapping[str, Sequence[str]]) -> None:
        if _single(params, "client_id") != self.fixture.client_id:
            raise OAuthError(401, "invalid_client", "the client is not registered")

    def _resources(self, params: Mapping[str, Sequence[str]], *, redirect: str | None = None,
                   state: str | None = None) -> frozenset[str]:
        """The resources a grant covers: those the request names, every resource
        the double serves when it names none."""

        named = frozenset(params.get("resource", ()))
        if not named <= self.resources:
            raise OAuthError(302 if redirect else 400, "invalid_target",
                             "a resource is not one the double serves",
                             redirect=redirect, state=state)
        return named or self.resources

    def _requested_resource(self, params: Mapping[str, Sequence[str]]) -> str:
        named = list(params.get("resource", ()))
        if len(named) > 1:
            raise OAuthError(400, "invalid_target", "a token request names one resource")
        resource = named[0] if named else MARKET_RESOURCE
        if resource not in self.resources:
            raise OAuthError(400, "invalid_target", "the resource is not one the double serves")
        return resource

    def _user_code(self) -> str:
        while True:
            letters = "".join(secrets.choice(_USER_CODE_ALPHABET) for _ in range(8))
            code = f"{letters[:4]}-{letters[4:]}"
            if all(device.user_code != code for device in self._device_codes.values()):
                return code


def _single(params: Mapping[str, Sequence[str]], name: str) -> str | None:
    """A parameter sent at most once (RFC 6749 §3.1), or ``None`` when absent."""

    values = params.get(name, ())
    if len(values) > 1:
        raise OAuthError(400, "invalid_request", f"{name} is repeated")
    return values[0] if values else None


__all__ = [
    "AccountService",
    "CERTIFICATE_SECONDS",
    "DEVICE_GRANT",
    "MARKET_RESOURCE",
    "OAuthError",
    "WRITEBACK_FORMAT",
    "WritebackRefused",
    "derived_account_key",
    "is_loopback_redirect",
]
