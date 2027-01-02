"""The buyer's account certificate attached best effort, against the account
service's double and a registry's typed client.

A buyer logs in through the double in process. Its registry client is built as a
`market` command builds one, its certificate source decided by the command's
attachment from the registry's descriptor. The registry is a stand-in answering
over the client's transport, signing every answer as the registry does and
verifying a certificate a request carries as its admission core would — against
the double's pinned issuer, at the double's instant — and recording the account
it authenticated; the registry's own composition of that check is its suite's,
and the lane's scenario reaches the real registry.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import injected_time
import pytest
from market_identity import (
    AccountIssuer,
    AccountView,
    CredentialProviderKind,
    CredentialReference,
    RequestBinding,
    TrustedIdentitySet,
    verify_account_certificate,
    verify_market_request,
)
from market_identity.fixtures.messages import build_signed_response, development_authority
from market_config.config_loader import set_user_config_path
from registry_client import RegistryClient, signed_client
from registry_client.fixtures.filter_specifications import build_filter_specification
from typer.testing import CliRunner

from account_double import (
    FIXTURE,
    SUBJECT,
    T0,
    AccountDouble,
    MemoryKeyring,
    login_client,
    profile_service,
    state_environ,
)
import core_buyer.cli as cli
from core_buyer.account_certificates import (
    AccountCertificateSource,
    CertificateCache,
    RegistryAttachment,
    installed_registry_attachment,
)
from core_buyer.account_login import AccountLogin, CredentialChoice, certificate_cache_path

_REGISTRY = development_authority("ed25519")
_REGISTRY_URL = "http://registry.test"
_DESCRIPTOR_PATH = "/.well-known/arkhai/registry-descriptor.json"
_PINS = TrustedIdentitySet(identities=(_REGISTRY.identity,))
_DOUBLE_ISSUER = AccountIssuer.model_validate({
    "issuer": FIXTURE.issuer,
    "audience": "urn:arkhai:market",
    "keys": [{"kty": "OKP", "crv": "Ed25519",
              "kid": FIXTURE.signing_key.as_dict(private=False)["kid"],
              "x": FIXTURE.signing_key.as_dict(private=False)["x"]}],
})


class StandInRegistry:
    """A registry stating ``issuers`` in its descriptor, answering every read."""

    def __init__(self, double: AccountDouble, issuers: list[str]) -> None:
        self.double = double
        self.issuers = issuers
        self.signed: list[httpx.Request] = []
        self.accounts: list[AccountView] = []

    def transport(self) -> httpx.MockTransport:
        def answer(request: httpx.Request) -> httpx.Response:
            binding = RequestBinding(
                method=request.method,
                operation=request.headers["Market-Operation"],
                resource=request.headers.get("Market-Resource"),
                request_id=request.headers["Market-Request-ID"],
            )
            if request.url.path == _DESCRIPTOR_PATH:
                body = json.dumps(self._descriptor()).encode()
            else:
                self.signed.append(request)
                self._authenticate(request)
                body = build_filter_specification().to_json().encode()
            signed = build_signed_response(
                signer=_REGISTRY, request=binding, body=body, created=self.double.time.now()
            )
            return httpx.Response(signed.status, headers=signed.headers, content=signed.body)

        return httpx.MockTransport(answer)

    def _authenticate(self, request: httpx.Request) -> None:
        query = request.url.query.decode()
        verified = verify_market_request(
            method=request.method, headers=request.headers, body=request.content,
            query="?" + query if query else "",
        )
        assert verified.verified, verified.code
        if verified.request.account is not None:
            view = verify_account_certificate(
                verified.request.account,
                principal=verified.request.principal,
                issuers=[_DOUBLE_ISSUER],
                now=self.double.time.now(),
            )
            assert isinstance(view, AccountView), view
            self.accounts.append(view)

    def _descriptor(self) -> dict:
        return {
            "access": {"posture": "public"},
            "authority": {"name": "test-registry", "principals": [
                {"scheme": "ed25519", "identifier": _REGISTRY.identity.identifier}]},
            "baseUrl": _REGISTRY_URL,
            "displayName": "Stand-in registry",
            "operatorIdentity": "operator",
            "schema": {"id": "compute.market", "version": "1"},
            "accountIssuers": self.issuers,
            "writeAdmission": {"gated": False},
            "rfqs": {"offered": False},
        }


@pytest.fixture
def double() -> Iterator[AccountDouble]:
    """The double, its time installed as the process's, as a lane shares one time."""

    double = AccountDouble()
    before = injected_time.installed()
    injected_time.install(double.time)
    yield double
    injected_time.install(before)


def _logged_in(double: AccountDouble, tmp_path: Path) -> None:
    AccountLogin(login_client(double), profile_service(tmp_path), environ=state_environ(tmp_path)).login(
        profile_name=None, device=False, credential=CredentialChoice.KEYRING,
        credential_file=None, show=lambda _message: None,
    )


def _command(
    double: AccountDouble, registry: StandInRegistry, tmp_path: Path, warnings: list[str]
) -> RegistryClient:
    """The registry client one `market` command builds, with that command's
    attachment over the selected profile."""

    profiles = profile_service(tmp_path)
    profile, signer = profiles.resolve_fresh_signer()
    attachment = RegistryAttachment(lambda: AccountCertificateSource(
        profile,
        profile.account,
        client=lambda: login_client(double),
        profiles=profiles,
        cache=CertificateCache(certificate_cache_path(profile.profile_id, state_environ(tmp_path))),
        now=double.time.now,
        warn=warnings.append,
    ))

    def client(certificates=None) -> RegistryClient:
        return signed_client(
            _REGISTRY_URL, signer=signer, role="buyer", trusted=_PINS,
            transport=registry.transport(), certificates=certificates,
        )

    return client(attachment.certificates_for(
        _REGISTRY_URL, read_descriptor=lambda: client().read_descriptor_sync()
    ))


def test_a_read_at_a_registry_trusting_the_issuer_carries_the_certificate(
    tmp_path: Path, memory_keyring: MemoryKeyring, double: AccountDouble
) -> None:
    _logged_in(double, tmp_path)
    double.sent.clear()
    registry = StandInRegistry(double, [FIXTURE.issuer])
    warnings: list[str] = []

    _command(double, registry, tmp_path, warnings).get_filter_spec_sync()

    (request,) = registry.signed
    assert "Market-Account" in request.headers
    (account,) = registry.accounts
    assert (account.issuer, account.subject) == (FIXTURE.issuer, SUBJECT)
    assert double.paths() == []
    assert warnings == []


def test_a_read_with_the_issuer_unreachable_and_the_certificate_expired_is_sent_without_it(
    tmp_path: Path, memory_keyring: MemoryKeyring, double: AccountDouble
) -> None:
    _logged_in(double, tmp_path)
    registry = StandInRegistry(double, [FIXTURE.issuer])
    with double.controls() as controls:
        controls.set_time(T0 + 3600)

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    double.substitutes["/.well-known/oauth-authorization-server"] = unreachable
    warnings: list[str] = []

    _command(double, registry, tmp_path, warnings).get_filter_spec_sync()

    assert "Market-Account" not in registry.signed[-1].headers
    assert registry.accounts == []
    (warning,) = warnings
    assert FIXTURE.issuer in warning and "market login" in warning


@pytest.mark.parametrize("issuers", ([], ["https://other.example.net"]), ids=("none", "another"))
def test_a_registry_not_listing_the_issuer_receives_no_certificate(
    tmp_path: Path, memory_keyring: MemoryKeyring, double: AccountDouble, issuers: list[str]
) -> None:
    _logged_in(double, tmp_path)
    double.sent.clear()
    registry = StandInRegistry(double, issuers)
    warnings: list[str] = []

    _command(double, registry, tmp_path, warnings).get_filter_spec_sync()

    assert "Market-Account" not in registry.signed[0].headers
    assert double.paths() == []
    assert warnings == []


# --- the command's attachment ------------------------------------------------------


def test_a_command_installs_its_attachment_and_puts_back_the_one_it_replaced(
    tmp_path: Path, memory_keyring: MemoryKeyring, double: AccountDouble,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _logged_in(double, tmp_path)
    monkeypatch.setattr(cli, "_profile_service", lambda: profile_service(tmp_path))
    monkeypatch.setattr(cli, "_state_environment", lambda: state_environ(tmp_path))
    built: list[RegistryAttachment] = []
    factory = cli._registry_attachment

    def recorded() -> RegistryAttachment:
        built.append(factory())
        return built[-1]

    monkeypatch.setattr(cli, "_registry_attachment", recorded)
    before = installed_registry_attachment()
    config = tmp_path / "buyer.toml"
    config.write_text("")
    try:
        result = CliRunner().invoke(cli.build_app(domains=[]), ["--config", str(config), "plugins"])
    finally:
        set_user_config_path(None)
        injected_time.install(double.time)
    assert result.exit_code == 0, result.output
    assert installed_registry_attachment() is before
    (attachment,) = built
    source = attachment.source
    assert isinstance(source, AccountCertificateSource)
    assert (source.account.issuer, source.account.subject) == (FIXTURE.issuer, SUBJECT)


def test_a_command_whose_profile_is_bound_to_no_account_attaches_nothing(
    tmp_path: Path, memory_keyring: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed = base64.urlsafe_b64encode(b"l" * 32).rstrip(b"=").decode("ascii")
    memory_keyring.entries[("arkhai-market", "local")] = seed
    profile_service(tmp_path).create(
        name="local",
        credential_reference=CredentialReference(
            provider=CredentialProviderKind.KEYRING, locator="arkhai-market/local"
        ),
        generate=False,
    )
    monkeypatch.setattr(cli, "_profile_service", lambda: profile_service(tmp_path))
    read = []
    attachment = cli._registry_attachment()
    assert attachment.certificates_for(_REGISTRY_URL, read_descriptor=lambda: read.append(1)) is None
    assert read == []
