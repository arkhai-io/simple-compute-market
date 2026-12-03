"""The buyer CLI's account certificate: cached, refreshed, and attached best effort.

A command whose selected profile is bound to an account carries the account's
market certificate in ``Market-Account`` on every request to a registry whose
signed descriptor lists the profile's issuer, and on no other. Each registry's
descriptor is read once per command, before its first signed request there, and
nothing of it outlives the command: a copy of the registry's statement decides
nothing, so the next command reads it again.

The certificate is cached owner-only in the CLI's XDG state directory and
refreshed through the profile's session when less than twice the request skew
remains before its ``exp``, so a request signed late in the window still arrives
before the certificate expires. When no fresh certificate can be had — the issuer
unreachable, the refresh token expired or revoked, or no session — the request is
sent without one and the command warns once, naming the issuer and ``market
login``: the account service's silence grants and refuses nothing, and work that
needs no account does not wait on it.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable
from pathlib import Path

from market_identity import (
    AccountBinding,
    BuyerProfile,
    CredentialProviderError,
    CredentialProviderKind,
    CredentialReference,
    ProfileStoreError,
    SecretFileCredentialProvider,
)
from registry_client import AdmissionRequiredError, CertificateSource, NoCertificate

from core_buyer.account_login import (
    MARKET_RESOURCE,
    AccountLoginError,
    AccountServiceClient,
)
from core_buyer.profile_service import BuyerProfileService, ProfileServiceError

#: The request skew an authority applies by default, the market's: a request's
#: signing instant may lie this far from the authority's.
REQUEST_SKEW_SECONDS = 300
#: How much of a certificate's life must remain for it to be sent unrefreshed:
#: twice the request skew, so a request signed late in that window still arrives
#: before the certificate expires.
REFRESH_MARGIN_SECONDS = 2 * REQUEST_SKEW_SECONDS


class CertificateCache:
    """One profile's cached market certificate: an owner-only file, written and read
    with the secret-file provider's owner, mode and no-follow checks."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._reference = CredentialReference(
            provider=CredentialProviderKind.SECRET_FILE, locator=str(path)
        )
        self._files = SecretFileCredentialProvider()

    def load(self) -> str | None:
        """The cached certificate, or ``None`` where none is cached safely."""

        try:
            return self._files.load(self._reference).decode("ascii")
        except (CredentialProviderError, UnicodeDecodeError):
            return None

    def store(self, certificate: str) -> None:
        """Replace the cached certificate with ``certificate``, owner-only."""

        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._files.store(self._reference, certificate.encode("ascii"), replace=True)


def certificate_expiry(certificate: str) -> int | None:
    """The certificate's ``exp``, read without verifying it: the CLI decides only
    when to refresh, and the authority checks the certificate itself."""

    parts = certificate.split(".")
    if len(parts) != 3:
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
    except (ValueError, binascii.Error):
        return None
    expiry = payload.get("exp") if isinstance(payload, dict) else None
    return expiry if type(expiry) is int else None


class AccountCertificateSource:
    """The certificate source of one account-bound profile for one command.

    Asked before each signed request, it answers the cached certificate while at
    least :data:`REFRESH_MARGIN_SECONDS` of it remain, or refreshes it through the
    profile's session, or says why it has none. A failed refresh is not retried
    within the command, so one unreachable issuer costs the command one attempt and
    one warning. Keeping what a refresh yields is best effort too: a certificate it
    cannot cache is still sent.
    """

    def __init__(
        self,
        profile: BuyerProfile,
        account: AccountBinding,
        *,
        client: Callable[[], AccountServiceClient],
        profiles: BuyerProfileService,
        cache: CertificateCache,
        now: Callable[[], int],
        warn: Callable[[str], None],
    ) -> None:
        self.profile = profile
        self.account = account
        self._client = client
        self._profiles = profiles
        self._cache = cache
        self._now = now
        self._warn = warn
        self._refused: NoCertificate | None = None

    def certificate(self) -> str | NoCertificate:
        # The session decides whether the profile presents as its account: with none,
        # a certificate still cached is not sent.
        cached = self._fresh_cached() if self.account.session is not None else None
        if cached is not None:
            return cached
        if self._refused is None:
            refreshed = self._refresh()
            if isinstance(refreshed, str):
                return refreshed
            self._refused = refreshed
            self._warn(
                f"sending without the account certificate of {self.account.issuer}: "
                f"{refreshed.reason}; run `market login` to authenticate as your account "
                "again"
            )
        return self._refused

    def _fresh_cached(self) -> str | None:
        cached = self._cache.load()
        if cached is not None:
            expiry = certificate_expiry(cached)
            if expiry is not None and expiry - self._now() >= REFRESH_MARGIN_SECONDS:
                return cached
        return None

    def _refresh(self) -> str | NoCertificate:
        try:
            with self._profiles.session_lock(self.profile.profile_id):
                profile, account = self._profiles.bound_profile(self.profile.profile_id)
                if account.session is None:
                    return NoCertificate(
                        f"profile {profile.name!r} has no session at {account.issuer}"
                    )
                cached = self._fresh_cached()
                if cached is not None:
                    return cached
                return self._refresh_session(account.session)
        except (ProfileServiceError, ProfileStoreError) as exc:
            return NoCertificate(str(exc))

    def _refresh_session(self, session: CredentialReference) -> str | NoCertificate:
        issuer = self.account.issuer
        try:
            refresh_token = self._profiles.load_secret(session).decode("utf-8")
        except (CredentialProviderError, UnicodeDecodeError):
            return NoCertificate(f"the session for {issuer} cannot be read")
        try:
            client = self._client()
            if client.settings.issuer != issuer:
                return NoCertificate(
                    f"[Account] issuer is not {issuer}, the issuer of profile "
                    f"{self.profile.name!r}"
                )
            metadata = client.metadata()
            token = client.access_token(metadata, refresh_token, MARKET_RESOURCE)
        except AccountLoginError as exc:
            return NoCertificate(str(exc))
        if token.refresh_token is not None:
            try:
                self._profiles.store_session_token(
                    self.profile.profile_id, token.refresh_token.encode("utf-8")
                )
            except (CredentialProviderError, ProfileServiceError, ProfileStoreError) as exc:
                self._warn(
                    f"the refreshed session for {issuer} could not be kept ({exc}); run "
                    "`market login` if later commands send no account certificate"
                )
        try:
            self._cache.store(token.value)
        except (OSError, CredentialProviderError):
            # Not cached, the certificate is still this command's to send; the next
            # command refreshes again.
            pass
        return token.value


class RegistryAttachment:
    """Decides, for one command, which registries receive the account certificate.

    A registry's descriptor is read once, before the command's first signed
    request there; the profile's certificate source is given to that registry's
    client only where the descriptor lists the profile's issuer. A descriptor that
    cannot be read lists nothing, so the request is sent without a certificate.
    """

    def __init__(self, source: Callable[[], AccountCertificateSource | None]) -> None:
        # The source is resolved at the command's first registry client, so a
        # command that reaches no registry reads no profile for it.
        self._resolve = source
        self._source: AccountCertificateSource | None = None
        self._resolved = False
        self._decided: dict[str, bool] = {}

    @property
    def source(self) -> AccountCertificateSource | None:
        if not self._resolved:
            self._source = self._resolve()
            self._resolved = True
        return self._source

    def certificates_for(
        self,
        url: str,
        *,
        read_descriptor: Callable[[], object],
    ) -> CertificateSource | None:
        if self.source is None:
            return None
        key = url.rstrip("/")
        if key not in self._decided:
            try:
                descriptor = read_descriptor()
                issuers = getattr(descriptor, "account_issuers", ())
            except Exception:
                issuers = ()
            self._decided[key] = self.source.account.issuer in issuers
        return self.source if self._decided[key] else None

    def explain(self, error: AdmissionRequiredError) -> str:
        """The refusal of a gated write, worded with what the command can say of its
        certificate and the remedy; a buyer command writing to a registry reports
        ``admission_required`` through it."""

        accepts = " or ".join(error.accepts) or "a grant"
        issuer = self.source.account.issuer if self.source is not None else None
        if error.no_certificate is not None and issuer is not None:
            return (
                f"the registry refused the write without a grant it accepts ({accepts}): "
                f"the account certificate could not be obtained ({error.no_certificate.reason}); "
                f"run `market login` to authenticate at {issuer}, then retry"
            )
        if "account" in error.accepts and not error.certificate_sent:
            return (
                f"the registry refused the write without a grant it accepts ({accepts}); "
                "log in with `market login` to authenticate as an account, or use a write key"
            )
        return f"the registry refused the write without a grant it accepts ({accepts})"


_attachment = RegistryAttachment(lambda: None)


def install_registry_attachment(attachment: RegistryAttachment) -> RegistryAttachment:
    """Make ``attachment`` the process's, returning the one it replaces.

    The ``market`` command installs one per command before any command body runs,
    as it installs the time source; every buyer registry client the command builds
    asks it for its certificate source.
    """

    global _attachment
    previous, _attachment = _attachment, attachment
    return previous


def registry_certificates(
    url: str, *, read_descriptor: Callable[[], object]
) -> CertificateSource | None:
    """The certificate source a buyer's client of the registry at ``url`` carries,
    or ``None`` where the registry does not list the profile's issuer."""

    return _attachment.certificates_for(url, read_descriptor=read_descriptor)


def installed_registry_attachment() -> RegistryAttachment:
    return _attachment
