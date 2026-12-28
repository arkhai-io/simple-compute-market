"""The certificate source's refresh rule, the per-registry attachment decision,
and the explained refusal of a gated write, each with its collaborators doubled."""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from market_identity import (
    AccountBinding,
    CredentialProviderError,
    CredentialProviderKind,
    CredentialReference,
    ProfileStoreError,
)
from market_identity import RequestBinding, TrustedIdentitySet
from market_identity.fixtures.messages import (
    build_signed_response,
    development_authority,
    development_signer,
)
from registry_client import AdmissionRequiredError, NoCertificate, SyncRegistryClient

from core_buyer.account_certificates import (
    REFRESH_MARGIN_SECONDS,
    AccountCertificateSource,
    RegistryAttachment,
    certificate_expiry,
)
from core_buyer.account_login import (
    AccessToken,
    AccountLoginError,
    AccountServiceClient,
    AccountSettings,
)
from core_buyer.profile_service import BuyerProfileService, ProfileServiceError

_ISSUER = "https://accounts.example.net"
_NOW = 1_800_000_000
_SESSION = CredentialReference(
    provider=CredentialProviderKind.KEYRING, locator="arkhai-market/profile/session"
)


def _certificate(expires_at: int) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": expires_at}).encode()).rstrip(b"=")
    return f"header.{payload.decode()}.signature"


def _profile(session: CredentialReference | None = _SESSION) -> MagicMock:
    profile = MagicMock()
    profile.name = "account"
    profile.profile_id = "3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d"
    profile.account = AccountBinding(issuer=_ISSUER, subject="7f3c2b9e", session=session)
    return profile


class _Cache:
    """An in-memory stand-in for the certificate cache."""

    def __init__(self, value: str | None = None, *, fails: bool = False) -> None:
        self.value = value
        self.fails = fails

    def load(self) -> str | None:
        return self.value

    def store(self, certificate: str) -> None:
        if self.fails:
            raise OSError("the state directory is not writable")
        self.value = certificate


def _source(
    *,
    session: CredentialReference | None = _SESSION,
    issued: AccessToken | Exception | None = None,
    cached: str | None = None,
    cache_fails: bool = False,
) -> tuple[AccountCertificateSource, MagicMock, MagicMock, list[str], _Cache]:
    client = MagicMock(spec=AccountServiceClient)
    client.settings = AccountSettings(issuer=_ISSUER, client_id="cli", ca_bundle_path=None)
    if isinstance(issued, Exception):
        client.metadata.side_effect = issued
    else:
        client.access_token.return_value = issued or AccessToken(
            value=_certificate(_NOW + 1800), refresh_token=None
        )
    profiles = MagicMock(spec=BuyerProfileService)
    profiles.load_secret.return_value = b"refresh-token"
    warnings: list[str] = []
    profile = _profile(session)
    profiles.bound_profile.return_value = (profile, profile.account)
    profiles.session_lock.side_effect = lambda _profile_id: nullcontext()
    cache = _Cache(cached, fails=cache_fails)
    source = AccountCertificateSource(
        profile,
        profile.account,
        client=lambda: client,
        profiles=profiles,
        cache=cache,
        now=lambda: _NOW,
        warn=warnings.append,
    )
    return source, client, profiles, warnings, cache


@pytest.mark.parametrize("token", ("a.b", "a.!!!.c", "a.e30.c"))
def test_a_certificate_without_a_readable_expiry_has_none(token: str) -> None:
    assert certificate_expiry(token) is None


# --- refresh ------------------------------------------------------------------------


def test_the_margin_is_twice_the_request_skew() -> None:
    assert REFRESH_MARGIN_SECONDS == 600


def test_a_certificate_with_500_seconds_left_under_a_300_second_skew_is_refreshed() -> None:
    source, client, profiles, warnings, cache = _source(cached=_certificate(_NOW + 500))

    certificate = source.certificate()

    assert certificate == _certificate(_NOW + 1800)
    client.access_token.assert_called_once()
    assert client.access_token.call_args.args[1:] == ("refresh-token", "urn:arkhai:market")
    assert cache.load() == certificate
    assert warnings == []


def test_a_certificate_with_at_least_the_margin_left_is_sent_as_cached() -> None:
    cached = _certificate(_NOW + REFRESH_MARGIN_SECONDS)
    source, client, _profiles, _warnings, _cache = _source(cached=cached)

    assert source.certificate() == cached
    client.metadata.assert_not_called()


def test_a_certificate_obtained_while_waiting_for_the_lock_is_used() -> None:
    source, client, profiles, warnings, cache = _source(cached=_certificate(_NOW - 1))
    fresh = _certificate(_NOW + 1800)

    @contextmanager
    def session_lock(_profile_id: str) -> Iterator[None]:
        cache.store(fresh)
        yield

    profiles.session_lock.side_effect = session_lock

    assert source.certificate() == fresh
    profiles.bound_profile.assert_called_once_with(source.profile.profile_id)
    profiles.load_secret.assert_not_called()
    client.metadata.assert_not_called()
    assert warnings == []


def test_refresh_presents_the_token_in_the_session_read_under_the_lock() -> None:
    source, client, profiles, warnings, _cache = _source()
    updated = _profile(CredentialReference(
        provider=CredentialProviderKind.KEYRING, locator="arkhai-market/profile/updated-session"
    ))

    @contextmanager
    def session_lock(_profile_id: str) -> Iterator[None]:
        profiles.bound_profile.return_value = (updated, updated.account)
        profiles.load_secret.return_value = b"current-token"
        yield

    profiles.session_lock.side_effect = session_lock

    assert source.certificate() == _certificate(_NOW + 1800)
    profiles.load_secret.assert_called_once_with(updated.account.session)
    assert client.access_token.call_args.args[1:] == ("current-token", "urn:arkhai:market")
    assert warnings == []


def test_refresh_refuses_a_session_ended_while_waiting_for_the_lock() -> None:
    source, client, profiles, warnings, _cache = _source(cached=_certificate(_NOW - 1))
    ended = _profile(session=None)
    profiles.bound_profile.return_value = (ended, ended.account)

    refused = source.certificate()

    assert isinstance(refused, NoCertificate) and "no session" in refused.reason
    profiles.load_secret.assert_not_called()
    client.metadata.assert_not_called()
    assert len(warnings) == 1


def test_an_unreachable_issuer_gives_no_certificate_and_one_warning() -> None:
    source, client, _profiles, warnings, _cache = _source(
        issued=AccountLoginError(f"the account service {_ISSUER} could not be reached"),
        cached=_certificate(_NOW - 1),
    )

    first = source.certificate()
    second = source.certificate()

    assert isinstance(first, NoCertificate) and first is second
    assert _ISSUER in first.reason
    client.metadata.assert_called_once()
    (warning,) = warnings
    assert _ISSUER in warning and "market login" in warning


def test_a_profile_with_no_session_gives_no_certificate_and_asks_no_issuer() -> None:
    source, client, profiles, warnings, _cache = _source(session=None)
    refused = source.certificate()
    assert isinstance(refused, NoCertificate) and "no session" in refused.reason
    client.metadata.assert_not_called()
    profiles.load_secret.assert_not_called()
    assert "market login" in warnings[0] and _ISSUER in warnings[0]


def test_a_profile_with_no_session_does_not_send_a_certificate_still_cached() -> None:
    source, client, profiles, warnings, _cache = _source(
        session=None, cached=_certificate(_NOW + 1800)
    )

    first = source.certificate()
    second = source.certificate()

    assert isinstance(first, NoCertificate) and "no session" in first.reason
    assert first is second
    client.metadata.assert_not_called()
    profiles.load_secret.assert_not_called()
    (warning,) = warnings
    assert "market login" in warning and _ISSUER in warning


def test_the_warning_names_the_issuer_whatever_the_reason() -> None:
    source, _client, _profiles, warnings, _cache = _source(
        issued=AccountLoginError("[Account] issuer is not configured")
    )
    assert isinstance(source.certificate(), NoCertificate)
    (warning,) = warnings
    assert _ISSUER in warning and "[Account] issuer is not configured" in warning


def test_a_certificate_that_cannot_be_cached_is_still_sent() -> None:
    source, _client, _profiles, warnings, _cache = _source(cache_fails=True)
    assert source.certificate() == _certificate(_NOW + 1800)
    assert warnings == []


@pytest.mark.parametrize(
    "failure",
    [
        CredentialProviderError(_SESSION, "store", "backend unavailable"),
        ProfileServiceError("no live session"),
        ProfileStoreError("store unreadable"),
    ],
    ids=["credential-provider", "profile-service", "profile-store"],
)
def test_a_rotated_refresh_token_that_cannot_be_kept_warns_and_the_certificate_is_sent(
    failure: Exception,
) -> None:
    source, _client, profiles, warnings, _cache = _source(
        issued=AccessToken(value=_certificate(_NOW + 1800), refresh_token="rotated")
    )
    profiles.store_session_token.side_effect = failure
    assert source.certificate() == _certificate(_NOW + 1800)
    (warning,) = warnings
    assert f"the refreshed session for {_ISSUER} was not kept" in warning
    assert "`market login` is needed" in warning


def test_a_lock_that_cannot_be_acquired_prevents_refresh() -> None:
    source, client, profiles, warnings, _cache = _source()
    profiles.session_lock.side_effect = ProfileStoreError("could not acquire the profile lock")

    refused = source.certificate()

    assert isinstance(refused, NoCertificate) and "profile lock" in refused.reason
    profiles.load_secret.assert_not_called()
    client.metadata.assert_not_called()
    assert len(warnings) == 1


def test_a_rotated_refresh_token_replaces_the_session_s() -> None:
    source, _client, profiles, _warnings, _cache = _source(
        issued=AccessToken(value=_certificate(_NOW + 1800), refresh_token="rotated")
    )
    source.certificate()
    profiles.store_session_token.assert_called_once_with(
        "3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d", b"rotated"
    )


# --- attachment ---------------------------------------------------------------------


def _descriptor(*issuers: str) -> MagicMock:
    descriptor = MagicMock()
    descriptor.account_issuers = issuers
    return descriptor


def test_a_registry_listing_the_issuer_gets_the_source_and_one_descriptor_read() -> None:
    source = MagicMock(spec=AccountCertificateSource)
    source.account = AccountBinding(issuer=_ISSUER, subject="7f3c2b9e", session=_SESSION)
    attachment = RegistryAttachment(lambda: source)
    read = MagicMock(return_value=_descriptor(_ISSUER))

    assert attachment.certificates_for("https://registry.test/", read_descriptor=read) is source
    assert attachment.certificates_for("https://registry.test", read_descriptor=read) is source
    read.assert_called_once()


@pytest.mark.parametrize(
    "read",
    (lambda: _descriptor(), lambda: _descriptor("https://other.example.net")),
    ids=("no issuer", "another issuer"),
)
def test_a_registry_not_listing_the_issuer_gets_no_source(read) -> None:
    source = MagicMock(spec=AccountCertificateSource)
    source.account = AccountBinding(issuer=_ISSUER, subject="7f3c2b9e", session=_SESSION)
    assert RegistryAttachment(lambda: source).certificates_for(
        "https://registry.test", read_descriptor=read
    ) is None


def test_a_registry_whose_descriptor_cannot_be_read_gets_no_source() -> None:
    source = MagicMock(spec=AccountCertificateSource)
    source.account = AccountBinding(issuer=_ISSUER, subject="7f3c2b9e", session=_SESSION)
    read = MagicMock(side_effect=httpx.ConnectError("refused"))
    assert RegistryAttachment(lambda: source).certificates_for(
        "https://registry.test", read_descriptor=read
    ) is None


def test_a_command_with_no_account_bound_profile_reads_no_descriptor() -> None:
    read = MagicMock()
    assert RegistryAttachment(lambda: None).certificates_for(
        "https://registry.test", read_descriptor=read
    ) is None
    read.assert_not_called()


# --- the explained refusal ----------------------------------------------------------

_REGISTRY = development_authority("ed25519")


def test_a_gated_write_refused_for_want_of_a_grant_is_explained_with_the_remedy() -> None:
    def registry(request: httpx.Request) -> httpx.Response:
        binding = RequestBinding(
            method=request.method,
            operation=request.headers["Market-Operation"],
            request_id=request.headers["Market-Request-ID"],
        )
        signed = build_signed_response(
            signer=_REGISTRY, request=binding, status=403,
            body=b'{"code":"admission_required","accepts":["write_key","account"],"detail":"no"}',
            created=injected_time.now(),
        )
        return httpx.Response(signed.status, headers=signed.headers, content=signed.body)

    reason = f"the account service {_ISSUER} could not be reached"
    source = MagicMock(spec=AccountCertificateSource)
    source.account = AccountBinding(issuer=_ISSUER, subject="7f3c2b9e", session=_SESSION)
    source.certificate.return_value = NoCertificate(reason)
    client = SyncRegistryClient(
        "http://registry.test", signer=development_signer("ed25519"), caller_role="buyer",
        expected_registries=TrustedIdentitySet(identities=(_REGISTRY.identity,)),
        registry_authority="test-registry", transport=httpx.MockTransport(registry),
        certificates=source,
    )
    with pytest.raises(AdmissionRequiredError) as refused:
        client.get_filter_spec()

    explained = RegistryAttachment(lambda: source).explain(refused.value)
    assert reason in explained
    assert "market login" in explained and _ISSUER in explained
    assert "write_key or account" in explained


def test_a_refusal_naming_only_the_write_key_names_no_login() -> None:
    error = AdmissionRequiredError(
        "POST", "http://registry.test/listings", "{}",
        accepts=("write_key",), certificate_sent=True, no_certificate=None,
    )
    explained = RegistryAttachment(lambda: None).explain(error)
    assert "market login" not in explained and "write_key" in explained

