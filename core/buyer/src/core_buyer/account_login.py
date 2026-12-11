"""The buyer CLI's login to its configured account service, and its logout.

``market login`` is an OAuth 2.0 public client of the one account service the
buyer's configuration names in ``[Account]``: it reads the issuer's RFC 8414
metadata and signs in by the authorization code grant with PKCE on an RFC 8252
loopback redirect or by the RFC 8628 device grant, naming both resources (RFC
8707). The sign-in's token exchange asks for the market's resource, so its access
token is the account certificate; with the refresh token it yields, login then
requests an access token for the key writeback endpoint, with which it fetches the
account's key. Authlib's client runs the code grant, refresh and revocation; the
device grant's two standard requests sit beside it.

Every exchange is over verified TLS: the issuer and every endpoint its metadata
names must be ``https``, the metadata must name the configured issuer exactly, and
each connection is verified against the system's default roots or, instead of
them, ``[Account] ca_bundle_path``, which only this client trusts. Login refuses before sending its
sign-in when any of these fails, since it receives a refresh token and a private
key. The loopback redirect is the CLI's own listener and is the one plain-HTTP
address. The CLI never takes an issuer from a registry: a hostile registry could
otherwise choose where a buyer signs in and which key it then signs with.

The written-back key is refused unless its answer is exactly the writeback
format, and is reconciled with the market certificate before any profile state is
written: the certificate's ``sub`` must be the answer's, and its ``cnf.jkt`` the
key's thumbprint.
"""

from __future__ import annotations

import base64
import binascii
import json
import shlex
import ssl
import threading
import time
import uuid
import webbrowser
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from authlib.common.errors import AuthlibBaseError
from authlib.common.security import generate_token
from authlib.oauth2.rfc6749.parameters import parse_authorization_code_response
from market_config.config_loader import get_dotted

from market_identity import (
    AccountBinding,
    BuyerProfile,
    CredentialProviderError,
    CredentialProviderKind,
    CredentialReference,
    Ed25519Signer,
    Identity,
    ProfileState,
    ProfileStoreError,
    account_thumbprint,
    require_https_issuer,
)

from core_buyer.certificate_cache import CertificateCache, certificate_cache_path
from core_buyer.profile_service import BuyerProfileService, ProfileServiceError

#: The resource indicator of the market's access token, the account certificate.
MARKET_RESOURCE = "urn:arkhai:market"
#: The metadata parameter naming the account service's key writeback endpoint.
WRITEBACK_ENDPOINT_PARAMETER = "arkhai_key_writeback_endpoint"
#: The writeback answer's format tag, which versions its body.
WRITEBACK_FORMAT = "arkhai.account-key-writeback.v1"
#: The name a first login gives the profile it creates, unless told another.
DEFAULT_PROFILE_NAME = "account"
#: The keyring service under which login stores an account profile's secrets.
KEYRING_SERVICE = "arkhai-market"

_DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
_METADATA_PATH = "/.well-known/oauth-authorization-server"
# How long the browser sign-in may take before the loopback listener gives up,
# measured on the monotonic clock: a duration of the CLI's own wait.
_BROWSER_SIGN_IN_SECONDS = 300.0
_HTTP_TIMEOUT_SECONDS = 30.0


class AccountLoginError(RuntimeError):
    """Login or logout refused, with a message naming what to change."""


class RevocationFailed(AccountLoginError):
    """The issuer did not confirm revoking the refresh token; nothing changed."""


class RefreshAnswerRefused(AccountLoginError):
    """The issuer answered a refresh but its answer holds no usable access token.

    ``rotated_refresh_token`` is the refresh token the answer carried, if any: an
    issuer that rotates refresh tokens has superseded the one sent, so a caller
    holding the session keeps this one. It never enters the message.
    """

    def __init__(self, message: str, *, rotated_refresh_token: str | None) -> None:
        super().__init__(message)
        self.rotated_refresh_token = rotated_refresh_token


#: The failures the account commands report as refusals rather than tracebacks.
ACCOUNT_FAILURES = (
    AccountLoginError,
    ProfileServiceError,
    ProfileStoreError,
    CredentialProviderError,
)


class _LoginRefusal(AccountLoginError):
    """A refusal login composes, stated around what became of its session.

    ``session`` is filled in once the session has been revoked or failed to be,
    so the message says so between what was refused and the remedy.
    """

    def __init__(self, refused: str, *, remedy: str | None = None) -> None:
        self.refused = refused
        self.remedy = remedy
        self.session: str | None = None
        super().__init__(refused)

    def __str__(self) -> str:
        stored = (
            "nothing was stored"
            if self.session is None
            else f"nothing was stored, and {self.session}"
        )
        message = f"{self.refused}; {stored}."
        return message if self.remedy is None else f"{message}\n{self.remedy}"


@dataclass(frozen=True, slots=True)
class AccountSettings:
    """The ``[Account]`` table of the buyer configuration."""

    issuer: str
    client_id: str
    ca_bundle_path: Path | None


def account_settings(config: Mapping[str, Any]) -> AccountSettings:
    """Read ``[Account]``, refusing a missing or plain-HTTP issuer before any request."""

    issuer = get_dotted(config, "Account.issuer")
    if not isinstance(issuer, str) or not issuer:
        raise AccountLoginError(
            "[Account] issuer is not configured: name the account service to log in to"
        )
    try:
        require_https_issuer(issuer)
    except ValueError:
        scheme = urlsplit(issuer).scheme or "none"
        raise AccountLoginError(
            f"[Account] issuer {issuer!r} must be an https URL; its scheme is {scheme!r}"
        ) from None
    client_id = get_dotted(config, "Account.client_id")
    if not isinstance(client_id, str) or not client_id:
        raise AccountLoginError("[Account] client_id is not configured")
    bundle = get_dotted(config, "Account.ca_bundle_path")
    ca_bundle_path: Path | None = None
    if bundle not in (None, ""):
        ca_bundle_path = Path(str(bundle))
        if not ca_bundle_path.is_absolute():
            raise AccountLoginError("[Account] ca_bundle_path must be an absolute path")
    return AccountSettings(issuer=issuer, client_id=client_id, ca_bundle_path=ca_bundle_path)


@dataclass(frozen=True, slots=True)
class IssuerMetadata:
    """The endpoints of the configured issuer's RFC 8414 metadata, each ``https``."""

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    device_authorization_endpoint: str
    revocation_endpoint: str
    writeback_endpoint: str


_ENDPOINTS = {
    "authorization_endpoint": "authorization_endpoint",
    "token_endpoint": "token_endpoint",
    "device_authorization_endpoint": "device_authorization_endpoint",
    "revocation_endpoint": "revocation_endpoint",
    WRITEBACK_ENDPOINT_PARAMETER: "writeback_endpoint",
}


def check_metadata(document: object, *, issuer: str) -> IssuerMetadata:
    """The metadata's endpoints, refusing a document that names another issuer or
    any endpoint not ``https`` (RFC 8414 §3.3)."""

    if not isinstance(document, dict):
        raise AccountLoginError(f"the account service {issuer} published no metadata object")
    stated = document.get("issuer")
    if stated != issuer:
        raise AccountLoginError(
            f"the metadata of {issuer} names the issuer {stated!r}, not the configured "
            f"{issuer!r}"
        )
    endpoints: dict[str, str] = {}
    for parameter, field in _ENDPOINTS.items():
        value = document.get(parameter)
        if not isinstance(value, str) or not value:
            raise AccountLoginError(f"the metadata of {issuer} names no {parameter}")
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.netloc:
            raise AccountLoginError(
                f"the metadata of {issuer} names {parameter} {value!r}, which is not https"
            )
        endpoints[field] = value
    return IssuerMetadata(issuer=issuer, **endpoints)


@dataclass(frozen=True, slots=True)
class WrittenBackKey:
    """The account's key as writeback delivered it: the account it names, the
    principal, and the private key in the providers' stored form."""

    subject: str
    principal: Identity
    secret: bytes

    def __repr__(self) -> str:
        return f"WrittenBackKey(subject={self.subject!r}, principal={self.principal!r})"


_WRITEBACK_MEMBERS = frozenset({"format", "sub", "key"})
_KEY_MEMBERS = frozenset({"kty", "crv", "x", "d"})


def parse_writeback(body: object) -> WrittenBackKey:
    """The key a writeback answer delivers, refusing any answer that is not exactly
    ``{"format", "sub", "key"}`` with an Ed25519 private JWK whose ``x`` is ``d``'s."""

    if not isinstance(body, dict):
        raise AccountLoginError("the writeback answer is refused: it is not a JSON object")
    _exact_members(body, _WRITEBACK_MEMBERS, "")
    if body["format"] != WRITEBACK_FORMAT:
        raise AccountLoginError(
            f"the writeback answer is refused: format {body['format']!r} is not "
            f"{WRITEBACK_FORMAT!r}"
        )
    subject = body["sub"]
    if not isinstance(subject, str) or not subject:
        raise AccountLoginError("the writeback answer is refused: sub is not an account")
    key = body["key"]
    if not isinstance(key, dict):
        raise AccountLoginError("the writeback answer is refused: key is not a JWK object")
    _exact_members(key, _KEY_MEMBERS, "key.")
    if key["kty"] != "OKP":
        raise AccountLoginError(
            f"the writeback answer is refused: key.kty {key['kty']!r} is not 'OKP'"
        )
    if key["crv"] != "Ed25519":
        raise AccountLoginError(
            f"the writeback answer is refused: key.crv {key['crv']!r} is not 'Ed25519'"
        )
    seed = _unpadded_base64url(key["d"], "key.d", 32)
    _unpadded_base64url(key["x"], "key.x", 32)
    # An Ed25519 principal's identifier is its public key's unpadded base64url.
    signer = Ed25519Signer(seed)
    if signer.identity.identifier != key["x"]:
        raise AccountLoginError(
            "the writeback answer is refused: key.x is not the public key of key.d"
        )
    return WrittenBackKey(
        subject=subject,
        principal=signer.identity,
        secret=key["d"].encode("ascii"),
    )


def _exact_members(value: dict[str, Any], expected: frozenset[str], prefix: str) -> None:
    missing = sorted(expected - set(value))
    if missing:
        raise AccountLoginError(
            f"the writeback answer is refused: member {prefix}{missing[0]} is missing"
        )
    extra = sorted(set(value) - expected)
    if extra:
        raise AccountLoginError(
            f"the writeback answer is refused: member {prefix}{extra[0]} is not admitted"
        )


def _unpadded_base64url(value: object, name: str, length: int) -> bytes:
    if not isinstance(value, str) or "=" in value:
        raise AccountLoginError(f"the writeback answer is refused: {name} is not base64url")
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (binascii.Error, ValueError):
        raise AccountLoginError(
            f"the writeback answer is refused: {name} is not base64url"
        ) from None
    if len(raw) != length or base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != value:
        raise AccountLoginError(
            f"the writeback answer is refused: {name} is not an Ed25519 key"
        )
    return raw


@dataclass(frozen=True, slots=True)
class CertificateClaims:
    """The claims of the market certificate login reconciles the key with."""

    subject: str
    key_thumbprint: str


def certificate_claims(certificate: str) -> CertificateClaims:
    """Read the ``sub`` and ``cnf.jkt`` of a certificate obtained over the verified
    channel from the configured issuer. Its signature is the authorities' to check,
    against the keys they pin; login only reconciles the key it was handed."""

    parts = certificate.split(".")
    try:
        if len(parts) != 3:
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        subject = payload["sub"]
        thumbprint = payload["cnf"]["jkt"]
        if not isinstance(subject, str) or not isinstance(thumbprint, str):
            raise ValueError
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise AccountLoginError(
            "the market certificate is malformed: it carries no sub and cnf.jkt"
        ) from None
    return CertificateClaims(subject=subject, key_thumbprint=thumbprint)


def reconcile(
    key: WrittenBackKey,
    claims: CertificateClaims,
    *,
    bound_primary: Identity | None = None,
) -> None:
    """Refuse a written-back key the market certificate does not bind, or, on a
    repeat login, that is not the bound profile's primary, naming both values."""

    if key.subject != claims.subject:
        raise AccountLoginError(
            f"login refused: the writeback names account {key.subject!r} but the "
            f"certificate names {claims.subject!r}; nothing was stored"
        )
    thumbprint = account_thumbprint(key.principal)
    if thumbprint != claims.key_thumbprint:
        raise AccountLoginError(
            f"login refused: the written-back key's thumbprint {thumbprint!r} is not the "
            f"certificate's cnf.jkt {claims.key_thumbprint!r}; nothing was stored"
        )
    if bound_primary is not None and bound_primary != key.principal:
        raise AccountLoginError(
            "login refused: the account service wrote back "
            f"{_principal(key.principal)}, but the profile bound to this account holds "
            f"{_principal(bound_primary)}; nothing was stored"
        )


def _principal(identity: Identity) -> str:
    return f"{identity.scheme.value}:{identity.identifier}"


def _delete_command(name: str) -> str:
    return f"market profile delete {shlex.quote(name)} --confirm-history-release"


def _refuse_retired(bound: BuyerProfile, issuer: str) -> None:
    """Refuse renewing a retired profile bound to the account: no command can use
    a retired profile, and retirement is final, so deleting it is the way back."""

    if bound.state is ProfileState.RETIRED:
        raise _LoginRefusal(
            f"login refused: profile {bound.name!r}, bound to this account at {issuer}, "
            "is retired",
            remedy=(
                f"To log in again, delete it (`{_delete_command(bound.name)}`), then run "
                "`market login`."
            ),
        )


def _held_key_refusal(
    key: WrittenBackKey, holder: BuyerProfile, name: str, *, issuer: str
) -> _LoginRefusal:
    """The refusal of a key another profile holds, naming that profile's binding,
    and the remedy of retiring it, which frees the key; a profile's account binding
    is fixed once bound, so it is never rebound to this issuer."""

    account = holder.account
    if account is None:
        binding = "bound to no account"
    elif account.subject == key.subject:
        binding = f"bound to this account at {account.issuer}"
    else:
        binding = f"bound to account {account.subject} at {account.issuer}"
    quoted = shlex.quote(holder.name)
    retire = (
        f"To keep the key in a profile bound at {issuer}, retire {holder.name!r} "
        f"(`market profile retire {quoted}`), then run"
    )
    if name.casefold() == holder.name.casefold():
        remedy = (
            f"{retire} `market login --profile <another name>`, or delete the retired "
            f"profile (`{_delete_command(holder.name)}`) to reuse its name."
        )
    else:
        remedy = f"{retire} `market login` again."
    return _LoginRefusal(
        f"login refused: the account's key {_principal(key.principal)} is held by "
        f"profile {holder.name!r}, {binding}",
        remedy=remedy,
    )


@dataclass(frozen=True, slots=True)
class DevicePrompt:
    """What the buyer is shown to approve a device sign-in."""

    verification_uri: str
    user_code: str
    verification_uri_complete: str | None


@dataclass(frozen=True, slots=True)
class SignedIn:
    """The refresh token and market certificate a sign-in yields."""

    refresh_token: str
    certificate: str

    def __repr__(self) -> str:
        return "SignedIn(<redacted>)"


@dataclass(frozen=True, slots=True)
class AccessToken:
    """An access token a refresh yielded, and the refresh token replacing the one
    presented when the issuer rotates refresh tokens."""

    value: str
    refresh_token: str | None

    def __repr__(self) -> str:
        return "AccessToken(<redacted>)"


class LoopbackRedirect:
    """The CLI's own RFC 8252 loopback listener for the authorization response.

    It listens on an ephemeral port of ``127.0.0.1`` until one request reaches its
    callback path, answers it, and hands its query to :meth:`wait`.
    """

    def __init__(self) -> None:
        received = threading.Event()
        captured: list[str] = []

        class _Callback(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - the standard library's name
                parts = urlsplit(self.path)
                if parts.path != "/callback" or received.is_set():
                    self.send_error(404)
                    return
                captured.append(parts.query)
                received.set()
                body = b"Sign-in received; you can close this window.\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self._received = received
        self._captured = captured
        self._server = HTTPServer(("127.0.0.1", 0), _Callback)
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )

    @property
    def redirect_uri(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/callback"

    def __enter__(self) -> LoopbackRedirect:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()

    def wait(self, timeout: float) -> str:
        """The authorization response's query, once the browser delivers it."""

        if not self._received.wait(timeout):
            raise AccountLoginError(
                f"no sign-in reached {self.redirect_uri} within {int(timeout)} seconds"
            )
        return self._captured[0]


class AccountServiceClient:
    """The OAuth public client of one configured account service.

    ``transport`` replaces the network for in-process tests; in production every
    connection verifies TLS against the system's default roots or the configured
    bundle. ``open_browser`` is the browser step, and ``sleep`` and ``monotonic``
    the device grant's polling wait and the clock bounding it, each injected so a
    test drives them.
    """

    def __init__(
        self,
        settings: AccountSettings,
        *,
        transport: httpx.BaseTransport | None = None,
        open_browser: Callable[[str], object] = webbrowser.open,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        browser_timeout: float = _BROWSER_SIGN_IN_SECONDS,
    ) -> None:
        self.settings = settings
        self._transport = transport
        self._open_browser = open_browser
        self._sleep = sleep
        self._monotonic = monotonic
        self._browser_timeout = browser_timeout
        # Loaded as the client is built, so a bundle that cannot be loaded refuses
        # the command before any request.
        self._tls = None if transport is not None else _tls_context(settings)

    def _http_options(self) -> dict[str, Any]:
        options: dict[str, Any] = {"timeout": _HTTP_TIMEOUT_SECONDS, "follow_redirects": False}
        if self._transport is not None:
            options["transport"] = self._transport
        else:
            options["verify"] = self._tls
        return options

    def _oauth(self, *, redirect_uri: str | None = None) -> Any:
        # Authlib's httpx integration warns on import that it is deprecated, so it is
        # imported only when a command talks to the account service, and no other
        # `market` command prints that warning.
        from authlib.integrations.httpx_client import OAuth2Client

        return OAuth2Client(
            client_id=self.settings.client_id,
            token_endpoint_auth_method="none",
            revocation_endpoint_auth_method="none",
            redirect_uri=redirect_uri,
            code_challenge_method="S256",
            **self._http_options(),
        )

    def metadata(self) -> IssuerMetadata:
        issuer = self.settings.issuer
        parts = urlsplit(issuer)
        url = f"https://{parts.netloc}{_METADATA_PATH}{parts.path.rstrip('/')}"
        try:
            with httpx.Client(**self._http_options()) as http:
                answer = http.get(url)
        except httpx.HTTPError as exc:
            raise AccountLoginError(
                f"the account service {issuer} could not be reached: {exc}"
            ) from exc
        if answer.status_code != 200:
            raise AccountLoginError(
                f"the account service {issuer} answered its metadata with HTTP "
                f"{answer.status_code}"
            )
        try:
            document = answer.json()
        except ValueError:
            document = None
        return check_metadata(document, issuer=issuer)

    def sign_in(
        self,
        metadata: IssuerMetadata,
        *,
        device: bool,
        show: Callable[[str], None],
    ) -> SignedIn:
        resources = [MARKET_RESOURCE, metadata.writeback_endpoint]
        try:
            if device:
                token = self._device_grant(metadata, resources, show)
            else:
                token = self._code_grant(metadata, resources, show)
        except AuthlibBaseError as exc:
            # The token endpoint's refusal, and an authorization response carrying
            # an error or another state, which Authlib raises as it parses it.
            raise AccountLoginError(
                f"the account service {metadata.issuer} refused the sign-in: {exc.error}"
            ) from exc
        except httpx.HTTPError as exc:
            raise AccountLoginError(
                f"the account service {metadata.issuer} could not be reached: {exc}"
            ) from exc
        refresh_token = token.get("refresh_token")
        certificate = token.get("access_token")
        if not isinstance(refresh_token, str) or not isinstance(certificate, str):
            raise AccountLoginError(
                f"the account service {metadata.issuer} answered the sign-in with no "
                "refresh token or certificate"
            )
        return SignedIn(refresh_token=refresh_token, certificate=certificate)

    def _code_grant(
        self,
        metadata: IssuerMetadata,
        resources: list[str],
        show: Callable[[str], None],
    ) -> dict[str, Any]:
        verifier = generate_token(64)
        with LoopbackRedirect() as loopback, self._oauth(
            redirect_uri=loopback.redirect_uri
        ) as client:
            url, state = client.create_authorization_url(
                metadata.authorization_endpoint, code_verifier=verifier, resource=resources
            )
            show(f"Sign in to {metadata.issuer} in your browser: {url}")
            self._open_browser(url)
            query = loopback.wait(self._browser_timeout)
            # An authorization response is judged before any token request: one
            # carrying an error, or no code, or another state, ends the sign-in.
            refused = parse_qs(query).get("error")
            if refused:
                raise AccountLoginError(
                    f"the account service {metadata.issuer} refused the sign-in: {refused[0]}"
                )
            response = parse_authorization_code_response(
                f"{loopback.redirect_uri}?{query}", state=state
            )
            token: dict[str, Any] = client.fetch_token(
                metadata.token_endpoint,
                code=response["code"],
                code_verifier=verifier,
                resource=MARKET_RESOURCE,
            )
            return token

    def _device_grant(
        self,
        metadata: IssuerMetadata,
        resources: list[str],
        show: Callable[[str], None],
    ) -> dict[str, Any]:
        with httpx.Client(**self._http_options()) as http:
            started = http.post(
                metadata.device_authorization_endpoint,
                data={"client_id": self.settings.client_id, "resource": resources},
            )
            authorization = _json_object(started, metadata.issuer, "device authorization")
            device_code = authorization.get("device_code")
            user_code = authorization.get("user_code")
            verification_uri = authorization.get("verification_uri")
            if not all(
                isinstance(value, str) and value
                for value in (device_code, user_code, verification_uri)
            ):
                raise AccountLoginError(
                    f"the account service {metadata.issuer} answered the device "
                    "authorization without its codes"
                )
            complete = authorization.get("verification_uri_complete")
            prompt = DevicePrompt(
                verification_uri=str(verification_uri),
                user_code=str(user_code),
                verification_uri_complete=complete if isinstance(complete, str) else None,
            )
            show(
                f"To sign in to {metadata.issuer}, visit {prompt.verification_uri} and "
                f"enter the code {prompt.user_code}"
            )
            interval = _positive_int(authorization.get("interval"), default=5)
            # The device code's lifetime bounds the polling; it is a duration of
            # this process's own wait, measured on the monotonic clock.
            expires_in = _positive_int(authorization.get("expires_in"), default=600)
            deadline = self._monotonic() + expires_in
            while self._monotonic() < deadline:
                self._sleep(interval)
                polled = http.post(
                    metadata.token_endpoint,
                    data={
                        "grant_type": _DEVICE_GRANT,
                        "device_code": device_code,
                        "client_id": self.settings.client_id,
                        "resource": MARKET_RESOURCE,
                    },
                )
                if polled.status_code == 200:
                    return _json_object(polled, metadata.issuer, "device token")
                error = _oauth_error(polled)
                if error == "authorization_pending":
                    continue
                if error == "slow_down":
                    interval += 5
                    continue
                raise AccountLoginError(
                    f"the account service {metadata.issuer} refused the device sign-in: "
                    f"{error or f'HTTP {polled.status_code}'}"
                )
        raise AccountLoginError(
            f"the device sign-in at {metadata.issuer} was not approved before its code "
            "expired"
        )

    def access_token(
        self, metadata: IssuerMetadata, refresh_token: str, resource: str
    ) -> AccessToken:
        """An access token for ``resource``, obtained with the session's refresh
        token, and the refresh token that replaces it where the issuer rotates it.

        An answer with no usable access token raises :class:`RefreshAnswerRefused`,
        carrying any refresh token the answer rotated.
        """

        try:
            with self._oauth() as client:
                token = client.refresh_token(
                    metadata.token_endpoint, refresh_token=refresh_token, resource=resource
                )
        except AuthlibBaseError as exc:
            raise AccountLoginError(
                f"the account service {metadata.issuer} refused the refresh token: "
                f"{exc.error}"
            ) from exc
        except httpx.HTTPError as exc:
            raise AccountLoginError(
                f"the account service {metadata.issuer} could not be reached: {exc}"
            ) from exc
        rotated = token.get("refresh_token")
        rotated = rotated if isinstance(rotated, str) and rotated else None
        value = token.get("access_token")
        if not isinstance(value, str) or not value:
            raise RefreshAnswerRefused(
                f"the account service {metadata.issuer} answered the refresh with no "
                "access token",
                rotated_refresh_token=rotated,
            )
        return AccessToken(value=value, refresh_token=rotated)

    def write_back(self, metadata: IssuerMetadata, token: str) -> WrittenBackKey:
        """Fetch the account's key by the writeback exchange."""

        try:
            with httpx.Client(**self._http_options()) as http:
                answer = http.get(
                    metadata.writeback_endpoint, headers={"Authorization": f"Bearer {token}"}
                )
        except httpx.HTTPError as exc:
            raise AccountLoginError(
                f"the account service {metadata.issuer} could not be reached: {exc}"
            ) from exc
        if answer.status_code != 200:
            raise AccountLoginError(
                f"the account service {metadata.issuer} refused key writeback with HTTP "
                f"{answer.status_code}"
            )
        try:
            body = answer.json()
        except ValueError:
            raise AccountLoginError(
                "the writeback answer is refused: it is not a JSON object"
            ) from None
        return parse_writeback(body)

    def revoke(self, metadata: IssuerMetadata, refresh_token: str) -> None:
        """Revoke the refresh token (RFC 7009), or raise :class:`RevocationFailed`."""

        try:
            with self._oauth() as client:
                answer = client.revoke_token(
                    metadata.revocation_endpoint,
                    token=refresh_token,
                    token_type_hint="refresh_token",
                )
        except httpx.HTTPError as exc:
            raise RevocationFailed(
                f"{metadata.issuer} could not be reached to revoke the session ({exc})"
            ) from exc
        if answer.status_code != 200:
            raise RevocationFailed(
                f"{metadata.issuer} answered the revocation with HTTP {answer.status_code}"
            )


def _tls_context(settings: AccountSettings) -> ssl.SSLContext:
    """The roots the login client verifies against: the system's defaults, or the
    configured bundle in their place."""

    bundle = settings.ca_bundle_path
    try:
        if bundle is None:
            return ssl.create_default_context()
        return ssl.create_default_context(cafile=str(bundle))
    except (OSError, ssl.SSLError) as exc:
        raise AccountLoginError(
            f"[Account] ca_bundle_path {bundle} cannot be loaded: {exc}"
        ) from exc


def _json_object(answer: httpx.Response, issuer: str, what: str) -> dict[str, Any]:
    if answer.status_code != 200:
        error = _oauth_error(answer)
        raise AccountLoginError(
            f"the account service {issuer} refused the {what}: "
            f"{error or f'HTTP {answer.status_code}'}"
        )
    try:
        value = answer.json()
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise AccountLoginError(f"the account service {issuer} answered the {what} with no object")
    return value


def _oauth_error(answer: httpx.Response) -> str | None:
    try:
        body = answer.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, str) else None


def _positive_int(value: object, *, default: int) -> int:
    return value if type(value) is int and value > 0 else default


class CredentialChoice(str, Enum):
    """Where login stores a new account profile's key and refresh token."""

    KEYRING = "keyring"
    ENVIRONMENT = "environment"


def account_references(
    profile_id: uuid.UUID,
    *,
    credential: CredentialChoice,
    credential_file: Path | None,
) -> tuple[CredentialReference, CredentialReference]:
    """The key and session references of a new account profile: two entries of the
    keyring, or the given secret file and the session file beside it."""

    if credential_file is not None:
        return (
            CredentialReference(
                provider=CredentialProviderKind.SECRET_FILE, locator=str(credential_file)
            ),
            CredentialReference(
                provider=CredentialProviderKind.SECRET_FILE,
                locator=f"{credential_file}.session",
            ),
        )
    if credential is CredentialChoice.ENVIRONMENT:
        raise AccountLoginError(
            "login cannot store through the environment provider, which is read-only; "
            "use --credential keyring or --credential-file PATH"
        )
    return (
        CredentialReference(
            provider=CredentialProviderKind.KEYRING,
            locator=f"{KEYRING_SERVICE}/{profile_id}/key",
        ),
        CredentialReference(
            provider=CredentialProviderKind.KEYRING,
            locator=f"{KEYRING_SERVICE}/{profile_id}/session",
        ),
    )


@dataclass(slots=True)
class _HeldSession:
    """The newest refresh token a login holds: the sign-in's, until the writeback
    refresh rotates it."""

    refresh_token: str

    def __repr__(self) -> str:
        return "_HeldSession(<redacted>)"


@dataclass(frozen=True, slots=True)
class LoginResult:
    profile: BuyerProfile
    created: bool
    selected: bool


@dataclass(frozen=True, slots=True)
class LogoutResult:
    profile: BuyerProfile
    revoked: bool
    ended: bool


class AccountLogin:
    """``market login`` and ``market logout`` over one configured account service."""

    def __init__(
        self,
        client: AccountServiceClient | None,
        profiles: BuyerProfileService,
        *,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        # ``None`` only for a local logout, which sends nothing.
        self.client = client
        self.profiles = profiles
        self._environ = environ

    def login(
        self,
        *,
        profile_name: str | None,
        device: bool,
        credential: CredentialChoice,
        credential_file: Path | None,
        show: Callable[[str], None],
    ) -> LoginResult:
        client = self._client()
        # Refused before any request: the environment provider, which cannot store,
        # and a secret-file path the provider would refuse.
        try:
            account_references(uuid.uuid4(), credential=credential, credential_file=credential_file)
        except ValueError:
            raise AccountLoginError(
                f"--credential-file {credential_file} must be an absolute, normalized path"
            ) from None
        metadata = client.metadata()
        signed_in = client.sign_in(metadata, device=device, show=show)
        held = _HeldSession(signed_in.refresh_token)
        # From here the account service holds a session for this login. Each of the
        # refusals is raised before the write it refuses takes effect, so a refused
        # login has kept no session, and leaving it live would leave a token that
        # fetches the account's key by writeback. A failure after a write took
        # effect is not one of them and revokes nothing, nor does an interrupt.
        try:
            return self._keep(
                metadata, signed_in, held, profile_name,
                credential=credential, credential_file=credential_file,
            )
        except ACCOUNT_FAILURES as refusal:
            self._revoke_refused(metadata, held, refusal)
            raise

    def _keep(
        self,
        metadata: IssuerMetadata,
        signed_in: SignedIn,
        held: _HeldSession,
        profile_name: str | None,
        *,
        credential: CredentialChoice,
        credential_file: Path | None,
    ) -> LoginResult:
        claims = certificate_claims(signed_in.certificate)
        bound = self.profiles.account_profile(metadata.issuer, claims.subject)
        if bound is not None:
            with self.profiles.session_lock(bound.profile_id):
                bound, _ = self.profiles.bound_profile(bound.profile_id)
                _refuse_retired(bound, metadata.issuer)
                key = self._writeback(metadata, held)
                return self._renew(
                    bound, key, claims, held, profile_name,
                    issuer=metadata.issuer, certificate=signed_in.certificate,
                )
        key = self._writeback(metadata, held)
        reconcile(key, claims)
        # Another first login may establish the binding while writeback runs.
        bound = self.profiles.account_profile(metadata.issuer, key.subject)
        if bound is not None:
            with self.profiles.session_lock(bound.profile_id):
                bound, _ = self.profiles.bound_profile(bound.profile_id)
                _refuse_retired(bound, metadata.issuer)
                return self._renew(
                    bound, key, claims, held, profile_name,
                    issuer=metadata.issuer, certificate=signed_in.certificate,
                )
        name = profile_name or DEFAULT_PROFILE_NAME
        # Before the name check: a profile holding the key under the name the new
        # profile would take holds no other key, and the store refuses giving one
        # active principal to two profiles whatever the names.
        holder = self.profiles.profile_holding(key.principal)
        if holder is not None:
            raise _held_key_refusal(key, holder, name, issuer=metadata.issuer)
        existing = self.profiles.profile_named(name)
        if existing is not None:
            if existing.state is ProfileState.RETIRED:
                raise _LoginRefusal(
                    f"login refused: profile {existing.name!r} is retired",
                    remedy=(
                        "Choose another name with --profile, or delete it "
                        f"(`{_delete_command(existing.name)}`) to reuse its name."
                    ),
                )
            raise AccountLoginError(
                f"login refused: profile {name!r} holds {_principal(existing.primary_principal)}"
                f", not the account's key {_principal(key.principal)}; choose another "
                "profile name with --profile"
            )
        account = AccountBinding(issuer=metadata.issuer, subject=key.subject, session=None)
        profile_id = uuid.uuid4()
        key_reference, session_reference = account_references(
            profile_id, credential=credential, credential_file=credential_file
        )
        # Hold the lock before publishing the profile so its first reader cannot
        # refresh the session and cache a newer certificate before login caches its own.
        with self.profiles.session_lock(profile_id):
            result = self.profiles.create_account_profile(
                profile_id=profile_id,
                name=name,
                principal=key.principal,
                key_reference=key_reference,
                key_secret=key.secret,
                account=account.model_copy(update={"session": session_reference}),
                refresh_token=held.refresh_token.encode("utf-8"),
            )
            self._cache_certificate(profile_id, signed_in.certificate)
        return LoginResult(profile=result.profile, created=True, selected=result.selected)

    def _revoke_refused(
        self, metadata: IssuerMetadata, held: _HeldSession, refusal: Exception
    ) -> None:
        """Revoke the session a refused login obtained, best effort, and say in the
        refusal what became of it; the refusal stays the one raised."""

        try:
            self._client().revoke(metadata, held.refresh_token)
        except RevocationFailed as failure:
            session = (
                f"the session this login obtained was not revoked: {failure}; it is not "
                "kept on this machine, and lapses at the account service"
            )
        else:
            session = "the session this login obtained was revoked"
        if isinstance(refusal, _LoginRefusal):
            refusal.session = session
        else:
            # The refusal keeps its type and attributes; only its message grows.
            refusal.args = (f"{refusal}. {session[0].upper()}{session[1:]}.",)

    def _renew(
        self,
        bound: BuyerProfile,
        key: WrittenBackKey,
        claims: CertificateClaims,
        held: _HeldSession,
        name: str | None,
        *,
        issuer: str,
        certificate: str,
    ) -> LoginResult:
        reconcile(key, claims, bound_primary=bound.primary_principal)
        if name is not None and name.casefold() != bound.name.casefold():
            raise AccountLoginError(
                f"login refused: account {key.subject} at {issuer} is bound "
                f"to profile {bound.name!r}, not {name!r}"
            )
        result = self.profiles.renew_account_session(
            bound.profile_id, refresh_token=held.refresh_token.encode("utf-8")
        )
        self._cache_certificate(bound.profile_id, certificate)
        return LoginResult(profile=result.profile, created=False, selected=result.selected)

    def _cache_certificate(self, profile_id: uuid.UUID, certificate: str) -> None:
        try:
            CertificateCache(certificate_cache_path(profile_id, self._environ)).store(certificate)
        except (OSError, CredentialProviderError, ValueError):
            # A later command can obtain a certificate from the stored session.
            pass

    def _writeback(self, metadata: IssuerMetadata, held: _HeldSession) -> WrittenBackKey:
        """Fetch the account's key, holding the refresh's rotated token as soon as
        the refresh answers: a service that rotates refresh tokens may answer the
        revocation of the superseded one ``200`` without ending the session."""

        client = self._client()
        try:
            writeback = client.access_token(
                metadata, held.refresh_token, metadata.writeback_endpoint
            )
        except RefreshAnswerRefused as refused:
            if refused.rotated_refresh_token is not None:
                held.refresh_token = refused.rotated_refresh_token
            raise
        if writeback.refresh_token is not None:
            held.refresh_token = writeback.refresh_token
        return client.write_back(metadata, writeback.value)

    def logout(self, *, profile: str | None, local: bool) -> LogoutResult:
        bound, _ = self.profiles.bound_profile(profile)
        # Revoke the current token and remove its local session before another
        # operation can refresh it or replace it with a new login.
        with self.profiles.session_lock(bound.profile_id):
            bound, account = self.profiles.bound_profile(bound.profile_id)
            if account.session is None:
                return LogoutResult(profile=bound, revoked=False, ended=False)
            if not local:
                client = self._client()
                if account.issuer != client.settings.issuer:
                    raise AccountLoginError(
                        f"profile {bound.name!r} is bound to {account.issuer}, but [Account] "
                        f"issuer is {client.settings.issuer}; configure that issuer to "
                        "log out, or run `market logout --local`"
                    )
                try:
                    metadata = client.metadata()
                except AccountLoginError as exc:
                    raise RevocationFailed(str(exc)) from exc
                refresh_token = self.profiles.load_secret(account.session).decode("utf-8")
                client.revoke(metadata, refresh_token)
            ended = self.profiles.end_account_session(
                bound.profile_id,
                certificate_cache=certificate_cache_path(bound.profile_id, self._environ),
            )
        return LogoutResult(profile=ended, revoked=not local, ended=True)

    def _client(self) -> AccountServiceClient:
        if self.client is None:
            raise AccountLoginError("no account service is configured for this command")
        return self.client


__all__ = [
    "ACCOUNT_FAILURES",
    "AccessToken",
    "AccountLogin",
    "AccountLoginError",
    "AccountServiceClient",
    "AccountSettings",
    "CertificateClaims",
    "CredentialChoice",
    "DEFAULT_PROFILE_NAME",
    "DevicePrompt",
    "IssuerMetadata",
    "LoginResult",
    "LogoutResult",
    "LoopbackRedirect",
    "MARKET_RESOURCE",
    "RefreshAnswerRefused",
    "RevocationFailed",
    "SignedIn",
    "WRITEBACK_FORMAT",
    "WrittenBackKey",
    "account_references",
    "account_settings",
    "certificate_cache_path",
    "certificate_claims",
    "check_metadata",
    "parse_writeback",
    "reconcile",
]
