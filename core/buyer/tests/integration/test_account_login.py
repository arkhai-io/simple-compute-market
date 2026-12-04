"""`market login` and `market logout` against the account service's double, in process.

The double runs as `account_double` gives it, behind a recording test transport.
The browser step follows the double's authorization redirect to the CLI's own
loopback listener over real loopback HTTP, as a browser would. Profiles are written
to a real store under a temporary directory, with the key and refresh token in a
secret file or in the in-memory keyring backend.

The writeback answers the double never serves — a refused answer of the contract's
vectors, and a key the certificate does not bind — are substituted for the double's
answer at the transport.
"""

from __future__ import annotations

import base64
import fcntl
import json
import stat
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import injected_time
import pytest
from lane_double_controls import AccountPrivateKey, Rule
from market_config.config_loader import set_user_config_path
from typer.testing import CliRunner

import core_buyer.cli as cli
from account_double import (
    FIXTURE,
    SUBJECT,
    AccountDouble,
    MemoryKeyring,
    account_settings_of,
    login_client,
    profile_service,
    state_environ,
)
from core_buyer.account_certificates import AccountCertificateSource
from core_buyer.account_login import (
    MARKET_RESOURCE,
    AccountLogin,
    AccountLoginError,
    AccountServiceClient,
    CredentialChoice,
    RevocationFailed,
    certificate_cache_path,
)
from core_buyer.certificate_cache import CertificateCache
from market_identity import (
    BuyerProfile,
    CredentialProviderKind,
    CredentialReference,
    Ed25519Signer,
    IdentityScheme,
    account_thumbprint,
    create_signer,
)

runner = CliRunner()


def _grant_answers(double: AccountDouble) -> dict[str, dict]:
    answers: dict[str, dict] = {}

    def remember_grant(response: httpx.Response) -> None:
        request = response.request
        if request.url.path == "/token":
            grant_type, = parse_qs(request.content.decode())["grant_type"]
            response.read()
            answers[grant_type] = response.json()

    double.http.event_hooks["response"].append(remember_grant)
    return answers


def _login_service(double: AccountDouble, tmp_path: Path) -> AccountLogin:
    return AccountLogin(login_client(double), profile_service(tmp_path), environ=state_environ(tmp_path))


def _login(
    double: AccountDouble,
    tmp_path: Path,
    *,
    device: bool = False,
    profile_name: str | None = None,
    credential: CredentialChoice = CredentialChoice.KEYRING,
    credential_file: Path | None = None,
):
    shown: list[str] = []

    def show(message: str) -> None:
        shown.append(message)
        double.approve(message)

    result = _login_service(double, tmp_path).login(
        profile_name=profile_name,
        device=device,
        credential=credential,
        credential_file=credential_file,
        show=show,
    )
    return result, shown


def _store(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "data" / "profiles.json").read_text(encoding="utf-8"))


# --- the grants over verified TLS -----------------------------------------------


def test_a_browser_login_by_the_code_grant_creates_a_selected_account_profile(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    grants = _grant_answers(double)
    result, shown = _login(double, tmp_path)

    assert result.created and result.selected
    profile = result.profile
    assert profile.name == "account"
    assert profile.account is not None
    assert (profile.account.issuer, profile.account.subject) == (FIXTURE.issuer, SUBJECT)
    key_reference = profile.history_entry(profile.primary_principal).credential_reference
    assert key_reference.locator == f"arkhai-market/{profile.profile_id}/key"
    assert profile.account.session == CredentialReference(
        provider=CredentialProviderKind.KEYRING,
        locator=f"arkhai-market/{profile.profile_id}/session",
    )
    certificate = grants["authorization_code"]["access_token"]
    cache = certificate_cache_path(profile.profile_id, state_environ(tmp_path))
    assert cache.read_text(encoding="ascii") == certificate
    assert stat.S_IMODE(cache.stat().st_mode) == 0o600
    assert stat.S_IMODE(cache.parent.stat().st_mode) == 0o700
    assert certificate not in json.dumps(_store(tmp_path))
    # The keyring holds the written-back key, whose principal is the profile's, and
    # the refresh token, which the double accepts.
    seed = memory_keyring.entries[("arkhai-market", f"{profile.profile_id}/key")]
    assert create_signer(IdentityScheme.ED25519, seed.encode()).identity == profile.primary_principal
    refresh = memory_keyring.entries[("arkhai-market", f"{profile.profile_id}/session")]
    client = login_client(double)
    assert client.access_token(client.metadata(), refresh, MARKET_RESOURCE).value
    assert any("in your browser" in message for message in shown)
    paths = double.paths()
    assert paths[0] == "/.well-known/oauth-authorization-server"
    assert paths.index("/token") < paths.index("/writeback")
    assert refresh not in json.dumps(_store(tmp_path))
    assert seed not in json.dumps(_store(tmp_path))


def test_a_device_login_by_the_device_grant_creates_the_profile(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    grants = _grant_answers(double)
    result, shown = _login(double, tmp_path, device=True)

    assert result.created
    assert result.profile.account.subject == SUBJECT
    assert any("enter the code" in message for message in shown)
    assert "/device_authorization" in double.paths()
    assert "/authorize" not in double.paths()
    cache = certificate_cache_path(result.profile.profile_id, state_environ(tmp_path))
    assert cache.read_text(encoding="ascii") == grants[
        "urn:ietf:params:oauth:grant-type:device_code"
    ]["access_token"]


def test_login_stores_the_refresh_token_returned_by_the_writeback_grant(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    token_answers = _grant_answers(double)
    result, _ = _login(double, tmp_path)

    renewed = token_answers["refresh_token"].get("refresh_token")
    assert renewed, "the writeback grant did not return a rotated refresh token"
    assert renewed != token_answers["authorization_code"]["refresh_token"]
    assert memory_keyring.entries[("arkhai-market", f"{result.profile.profile_id}/session")] == renewed


@pytest.mark.parametrize(
    ("metadata", "named"),
    (
        ({"issuer": "https://elsewhere.example.net"}, "https://elsewhere.example.net"),
        ({"token_endpoint": "http://account-double:8443/token"},
         "http://account-double:8443/token"),
    ),
)
def test_metadata_naming_another_issuer_or_a_plain_http_endpoint_is_refused_before_sign_in(
    tmp_path: Path, memory_keyring: MemoryKeyring, metadata: dict[str, str], named: str
) -> None:
    double = AccountDouble()
    served = double.http.get("/.well-known/oauth-authorization-server").json()
    double.substitutes["/.well-known/oauth-authorization-server"] = lambda _request: (
        httpx.Response(200, json=served | metadata)
    )
    with pytest.raises(AccountLoginError, match=named.replace(".", r"\.")):
        _login(double, tmp_path)
    assert double.paths() == ["/.well-known/oauth-authorization-server"]
    assert not (tmp_path / "data" / "profiles.json").exists()


# --- writeback and its reconciliation --------------------------------------------


def _vectors() -> dict:
    return json.loads(
        files("market_identity.fixtures")
        .joinpath("account_service", "vectors.json")
        .read_text(encoding="utf-8")
    )


def test_a_refused_writeback_answer_stores_nothing(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    # One of the contract's refused answers, a body with an extra member; the unit
    # suite holds every one of them.
    answer = next(
        item
        for item in _vectors()["writeback"]["refused_answers"]
        if item["name"] == "extra_member"
    )
    double = AccountDouble()
    double.substitutes["/writeback"] = lambda _request: httpx.Response(
        200, json=answer["body"], headers={"Cache-Control": "no-store"}
    )
    with pytest.raises(AccountLoginError, match=answer["refused"].replace(".", r"\.")):
        _login(double, tmp_path)
    assert memory_keyring.entries == {}
    assert not (tmp_path / "data" / "profiles.json").exists()


def test_a_writeback_error_status_names_the_issuer_and_status(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    with double.controls() as controls:
        controls.install_rule(
            Rule.model_validate(
                {"rule_id": "writeback-refused", "match": {"route": "writeback"},
                 "refusal": {"status": 401, "code": "invalid_token"}}
            )
        )
    with pytest.raises(AccountLoginError, match=f"{FIXTURE.issuer}.*HTTP 401"):
        _login(double, tmp_path)
    assert memory_keyring.entries == {}


def test_a_written_back_key_the_certificate_does_not_bind_stores_nothing(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    other = Ed25519Signer(b"o" * 32)
    vectors = _vectors()["writeback"]["answer"]["body"]
    answer = vectors | {
        "sub": SUBJECT,
        "key": {"kty": "OKP", "crv": "Ed25519", "x": other.identity.identifier,
                "d": "b29vb29vb29vb29vb29vb29vb29vb29vb29vb29vb28"},
    }
    double.substitutes["/writeback"] = lambda _request: httpx.Response(200, json=answer)
    with pytest.raises(AccountLoginError, match=account_thumbprint(other.identity)):
        _login(double, tmp_path)
    assert memory_keyring.entries == {}
    assert not (tmp_path / "data" / "profiles.json").exists()
    assert not (tmp_path / "state" / "arkhai" / "buyer" / "certificates").exists()


def test_a_writeback_naming_another_account_stores_nothing(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()

    def another_account(request: httpx.Request) -> httpx.Response:
        answer = double.http.get("/writeback", headers=dict(request.headers))
        return httpx.Response(200, json=answer.json() | {"sub": "another-account"})

    double.substitutes["/writeback"] = another_account
    with pytest.raises(AccountLoginError, match=f"another-account.*{SUBJECT}"):
        _login(double, tmp_path)
    assert memory_keyring.entries == {}


# --- the account-bound profile ---------------------------------------------------


def test_a_first_login_into_a_secret_file_stores_owner_only_files(tmp_path: Path) -> None:
    secrets = tmp_path / "secrets"
    secrets.mkdir(mode=0o700)
    key_file = (secrets / "account.key").absolute()
    result, _shown = _login(AccountDouble(), tmp_path, credential_file=key_file)

    profile = result.profile
    assert profile.history_entry(profile.primary_principal).credential_reference.locator == str(
        key_file
    )
    assert profile.account.session.locator == f"{key_file}.session"
    for path in (key_file, Path(f"{key_file}.session")):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert create_signer(IdentityScheme.ED25519, key_file.read_bytes()).identity == profile.primary_principal


def test_a_repeated_login_replaces_the_session_token_and_cached_certificate(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    grants = _grant_answers(double)
    first, _ = _login(double, tmp_path)
    written = (tmp_path / "data" / "profiles.json").read_bytes()
    session = ("arkhai-market", f"{first.profile.profile_id}/session")
    first_token = memory_keyring.entries[session]
    cache = certificate_cache_path(first.profile.profile_id, state_environ(tmp_path))
    first_certificate = cache.read_text(encoding="ascii")
    observed = _observe_session_lock(double, tmp_path, first.profile.profile_id, "/token", "/writeback")

    second, _ = _login(double, tmp_path)

    assert observed == ["/token", "/writeback"]
    assert not second.created
    assert second.profile == first.profile
    assert (tmp_path / "data" / "profiles.json").read_bytes() == written
    assert memory_keyring.entries[session] != first_token
    assert cache.read_text(encoding="ascii") == grants["authorization_code"]["access_token"]
    assert cache.read_text(encoding="ascii") != first_certificate
    assert len(memory_keyring.entries) == 2


@pytest.mark.parametrize("state", ("blocked", "unnormalized"))
def test_login_keeps_the_session_when_the_certificate_cannot_be_cached(
    tmp_path: Path, memory_keyring: MemoryKeyring, state: str
) -> None:
    state_path = tmp_path / "state"
    if state == "blocked":
        state_path.write_text("occupied")
    else:
        state_path = state_path / ".."
    double = AccountDouble()
    grants = _grant_answers(double)
    profiles = profile_service(tmp_path)
    login = AccountLogin(
        login_client(double), profiles, environ={"XDG_STATE_HOME": str(state_path)}
    )
    result = login.login(
        profile_name=None,
        device=False,
        credential=CredentialChoice.KEYRING,
        credential_file=None,
        show=lambda _message: None,
    )

    profile, account = profiles.bound_profile(result.profile.profile_id)
    assert profile == result.profile
    assert account.session is not None
    first = grants["refresh_token"]["refresh_token"]
    assert profiles.load_secret(account.session).decode() == first
    cache = CertificateCache(certificate_cache_path(
        profile.profile_id, {"XDG_STATE_HOME": str(state_path)},
    ))
    assert cache.load() is None
    source = AccountCertificateSource(
        profile, account, client=lambda: login_client(double),
        profiles=profiles, cache=cache, now=double.time.now, warn=lambda _message: None,
    )
    assert source.certificate() == grants["refresh_token"]["access_token"]
    previous = profiles.load_secret(account.session).decode()
    assert previous == grants["refresh_token"]["refresh_token"] and previous != first
    assert cache.load() is None

    ended = login.logout(profile=None, local=False)
    assert ended.revoked and ended.profile.account.session is None
    assert ("arkhai-market", f"{profile.profile_id}/session") not in memory_keyring.entries


def test_login_renews_a_binding_established_during_first_writeback(
    tmp_path: Path, memory_keyring: MemoryKeyring,
) -> None:
    double = AccountDouble()
    concurrent = []

    def another_login(response: httpx.Response) -> None:
        if response.request.url.path == "/writeback":
            double.http.event_hooks["response"].remove(another_login)
            result, _ = _login(double, tmp_path)
            concurrent.append(result)

    double.http.event_hooks["response"].append(another_login)
    main, _ = _login(double, tmp_path)

    first, = concurrent
    assert first.created and not main.created
    assert first.profile == main.profile
    assert len(memory_keyring.entries) == 2


def _observe_session_lock(double, base: Path, profile_id, *endpoints: str) -> list[str]:
    observed: list[str] = []

    def observe(request: httpx.Request) -> None:
        if request.url.path == "/token":
            fields = parse_qs(request.content.decode())
            if fields.get("grant_type") != ["refresh_token"]:
                return
        if request.url.path in endpoints:
            lock_path = base / "data" / f".{profile_id}.session.lock"
            with lock_path.open("ab") as lock, pytest.raises(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            observed.append(request.url.path)

    double.http.event_hooks["request"].append(observe)
    return observed


def test_a_repeated_login_receiving_another_key_stores_nothing(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    first, _ = _login(double, tmp_path)
    entries = dict(memory_keyring.entries)
    store = _store(tmp_path)
    cache = certificate_cache_path(first.profile.profile_id, state_environ(tmp_path))
    certificate = cache.read_bytes()
    other = Ed25519Signer(b"r" * 32)
    with double.controls() as controls:
        controls.program_account(
            SUBJECT,
            key=AccountPrivateKey(
                kty="OKP", crv="Ed25519", x=other.identity.identifier, d=_seed_text(b"r" * 32)
            ),
        )

    with pytest.raises(AccountLoginError) as refused:
        _login(double, tmp_path)

    message = str(refused.value)
    assert other.identity.identifier in message
    assert first.profile.primary_principal.identifier in message
    assert memory_keyring.entries == entries
    assert _store(tmp_path) == store
    assert cache.read_bytes() == certificate


def test_login_naming_a_profile_holding_another_key_refuses(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    profiles = profile_service(tmp_path)
    local = Ed25519Signer(b"l" * 32)
    memory_keyring.entries[("arkhai-market", "local")] = _seed_text(b"l" * 32)
    profiles.create(
        name="local",
        credential_reference=CredentialReference(
            provider=CredentialProviderKind.KEYRING, locator="arkhai-market/local"
        ),
        generate=False,
    )
    store = _store(tmp_path)

    with pytest.raises(AccountLoginError) as refused:
        _login(AccountDouble(), tmp_path, profile_name="local")

    message = str(refused.value)
    assert local.identity.identifier in message and "--profile" in message
    assert AccountDouble().account.key.x in message
    assert _store(tmp_path) == store
    assert list(memory_keyring.entries) == [("arkhai-market", "local")]


def test_login_into_a_new_profile_leaves_another_selection_and_says_so(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    memory_keyring.entries[("arkhai-market", "local")] = _seed_text(b"l" * 32)
    profile_service(tmp_path).create(
        name="local",
        credential_reference=CredentialReference(
            provider=CredentialProviderKind.KEYRING, locator="arkhai-market/local"
        ),
        generate=False,
    )
    result, _ = _login(AccountDouble(), tmp_path)
    assert result.created and not result.selected
    assert _store(tmp_path)["selected_profile_id"] != str(result.profile.profile_id)


def test_the_environment_provider_is_refused_before_any_request(tmp_path: Path) -> None:
    double = AccountDouble()
    with pytest.raises(AccountLoginError, match="environment provider"):
        _login(double, tmp_path, credential=CredentialChoice.ENVIRONMENT)
    assert double.sent == []


def test_a_sign_in_the_person_refuses_is_refused_and_stores_nothing(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    client = AccountServiceClient(
        account_settings_of(),
        transport=double.transport(),
        open_browser=double.denying_browser,
        sleep=lambda _seconds: None,
        browser_timeout=5,
    )
    login = AccountLogin(client, profile_service(tmp_path), environ=state_environ(tmp_path))
    with pytest.raises(AccountLoginError, match="refused the sign-in"):
        login.login(profile_name=None, device=False, credential=CredentialChoice.KEYRING,
                    credential_file=None, show=lambda _message: None)
    assert "/token" not in double.paths()
    assert memory_keyring.entries == {}


def test_login_naming_another_profile_than_the_bound_one_refuses(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double = AccountDouble()
    _login(double, tmp_path)
    entries, written = dict(memory_keyring.entries), (tmp_path / "data" / "profiles.json").read_bytes()
    with pytest.raises(AccountLoginError, match="bound to profile 'account', not 'other'"):
        _login(double, tmp_path, profile_name="other")
    assert memory_keyring.entries == entries
    assert (tmp_path / "data" / "profiles.json").read_bytes() == written


def test_an_unusable_credential_file_is_refused_before_any_request(tmp_path: Path) -> None:
    double = AccountDouble()
    with pytest.raises(AccountLoginError, match="--credential-file"):
        _login(double, tmp_path, credential_file=Path("relative/account.key"))
    assert double.sent == []


# --- logout ----------------------------------------------------------------------


def _logged_in(tmp_path: Path) -> tuple[AccountDouble, BuyerProfile, Path]:
    double = AccountDouble()
    result, _ = _login(double, tmp_path)
    cache = certificate_cache_path(result.profile.profile_id, state_environ(tmp_path))
    assert cache.is_file()
    return double, result.profile, cache


def test_logout_revokes_then_deletes_the_session_keeping_the_profile(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double, profile, cache = _logged_in(tmp_path)
    observed = _observe_session_lock(double, tmp_path, profile.profile_id, "/revoke")

    result = _login_service(double, tmp_path).logout(profile=None, local=False)

    assert observed == ["/revoke"]
    assert result.revoked and result.ended
    assert result.profile.account.session is None
    assert result.profile.account.subject == SUBJECT
    assert result.profile.primary_principal == profile.primary_principal
    assert list(memory_keyring.entries) == [("arkhai-market", f"{profile.profile_id}/key")]
    assert not cache.exists()
    assert "/revoke" in double.paths()
    # The double holds no live refresh token for the account.
    with double.controls() as controls:
        assert controls.revoke_refresh_tokens(SUBJECT).ended == 0


@pytest.mark.parametrize("failure", ("unreachable", "refused"))
def test_logout_whose_revocation_fails_changes_nothing(
    tmp_path: Path, memory_keyring: MemoryKeyring, failure: str
) -> None:
    double, profile, cache = _logged_in(tmp_path)
    entries, store = dict(memory_keyring.entries), _store(tmp_path)
    if failure == "unreachable":
        def unreachable(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("connection refused", request=request)

        double.substitutes["/revoke"] = unreachable
        expected = "could not be reached"
    else:
        with double.controls() as controls:
            controls.install_rule(
                Rule.model_validate(
                    {"rule_id": "revocation-down", "match": {"route": "revocation"},
                     "refusal": {"status": 503, "code": "temporarily_unavailable"}}
                )
            )
        expected = "HTTP 503"

    with pytest.raises(RevocationFailed, match=expected):
        _login_service(double, tmp_path).logout(profile=None, local=False)

    assert memory_keyring.entries == entries
    assert _store(tmp_path) == store
    assert cache.exists()


def test_local_logout_ends_the_session_without_revoking(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double, profile, cache = _logged_in(tmp_path)
    double.sent.clear()

    result = _login_service(double, tmp_path).logout(profile="account", local=True)

    assert result.ended and not result.revoked
    assert result.profile.account.session is None
    assert list(memory_keyring.entries) == [("arkhai-market", f"{profile.profile_id}/key")]
    assert not cache.exists()
    assert double.sent == []
    # The issuer still holds the session: the writeback refresh's current token,
    # the one live token, since the sign-in token it superseded refreshes nothing.
    with double.controls() as controls:
        assert controls.revoke_refresh_tokens(SUBJECT).ended == 1


def test_login_after_logout_names_the_session_again(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    double, profile, _cache = _logged_in(tmp_path)
    _login_service(double, tmp_path).logout(profile=None, local=False)

    again, _ = _login(double, tmp_path)

    assert not again.created
    assert again.profile.account.session.locator == f"arkhai-market/{profile.profile_id}/session"
    assert ("arkhai-market", f"{profile.profile_id}/session") in memory_keyring.entries


# --- the commands -----------------------------------------------------------------


@pytest.fixture
def command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AccountDouble]:
    """The `market` app with its account client and profile service built over the
    double and a temporary store, through the command module's factories."""

    before = injected_time.installed()
    double = AccountDouble()
    monkeypatch.setattr(cli, "_profile_service", lambda: profile_service(tmp_path))
    monkeypatch.setattr(
        cli,
        "_account_service_client",
        lambda settings: AccountServiceClient(
            settings,
            transport=double.transport(),
            open_browser=double.browser,
            sleep=lambda _seconds: None,
            browser_timeout=5,
        ),
    )
    monkeypatch.setattr(cli, "_state_environment", lambda: state_environ(tmp_path))
    yield double
    injected_time.install(before)
    set_user_config_path(None)


def _config(tmp_path: Path, account: str) -> Path:
    path = tmp_path / "buyer.toml"
    path.write_text(account, encoding="utf-8")
    return path


def _output(result) -> str:
    try:
        return result.output + result.stderr
    except ValueError:
        return result.output


_ACCOUNT = f'[Account]\nissuer = "{FIXTURE.issuer}"\nclient_id = "{FIXTURE.client_id}"\n'


def test_market_login_and_logout(
    tmp_path: Path, memory_keyring: MemoryKeyring, command: AccountDouble
) -> None:
    config = _config(tmp_path, _ACCOUNT)
    grants = _grant_answers(command)
    logged_in = runner.invoke(cli.build_app(domains=[]), ["--config", str(config), "login", "--json"])
    assert logged_in.exit_code == 0, _output(logged_in)
    shown = json.loads(logged_in.stdout.strip().splitlines()[-1])
    assert shown["account"]["subject"] == SUBJECT and shown["selected"] is True
    assert grants["authorization_code"]["access_token"] not in _output(logged_in)

    logged_out = runner.invoke(cli.build_app(domains=[]), ["--config", str(config), "logout"])
    assert logged_out.exit_code == 0, _output(logged_out)
    assert _store(tmp_path)["profiles"][0]["account"]["session"] is None


def test_market_logout_whose_revocation_fails_names_the_issuer_and_both_remedies(
    tmp_path: Path, memory_keyring: MemoryKeyring, command: AccountDouble
) -> None:
    config = _config(tmp_path, _ACCOUNT)
    assert runner.invoke(cli.build_app(domains=[]), ["--config", str(config), "login"]).exit_code == 0
    with command.controls() as controls:
        controls.install_rule(
            Rule.model_validate(
                {"rule_id": "revocation-down", "match": {"route": "revocation"},
                 "refusal": {"status": 503, "code": "temporarily_unavailable"}}
            )
        )
    result = runner.invoke(cli.build_app(domains=[]), ["--config", str(config), "logout"])
    output = _output(result)
    assert result.exit_code == 1
    assert FIXTURE.issuer in output and "HTTP 503" in output
    assert "Run `market logout` again" in output and "`market logout --local`" in output


def test_market_logout_local_needs_no_account_service_and_warns(
    tmp_path: Path, memory_keyring: MemoryKeyring, command: AccountDouble
) -> None:
    config = _config(tmp_path, _ACCOUNT)
    assert runner.invoke(cli.build_app(domains=[]), ["--config", str(config), "login"]).exit_code == 0
    command.sent.clear()
    unconfigured = _config(tmp_path, "")
    result = runner.invoke(
        cli.build_app(domains=[]), ["--config", str(unconfigured), "logout", "--local"]
    )
    assert result.exit_code == 0, _output(result)
    assert "has not confirmed revocation" in _output(result)
    assert command.sent == []
    assert _store(tmp_path)["profiles"][0]["account"]["session"] is None


def test_market_login_beside_a_selected_profile_says_how_to_select_the_new_one(
    tmp_path: Path, memory_keyring: MemoryKeyring, command: AccountDouble
) -> None:
    memory_keyring.entries[("arkhai-market", "local")] = _seed_text(b"l" * 32)
    profile_service(tmp_path).create(
        name="local",
        credential_reference=CredentialReference(
            provider=CredentialProviderKind.KEYRING, locator="arkhai-market/local"
        ),
        generate=False,
    )
    config = _config(tmp_path, _ACCOUNT)
    result = runner.invoke(cli.build_app(domains=[]), ["--config", str(config), "login"])
    assert result.exit_code == 0, _output(result)
    assert "market profile select account" in _output(result)


@pytest.mark.parametrize(
    ("account", "named"),
    (
        ("", "[Account] issuer"),
        ('[Account]\nissuer = "http://accounts.example.net"\nclient_id = "c"\n', "'http'"),
    ),
)
def test_market_login_refuses_a_missing_or_plain_http_issuer_before_any_request(
    tmp_path: Path, command: AccountDouble, account: str, named: str
) -> None:
    command.sent.clear()
    config = _config(tmp_path, account)
    result = runner.invoke(cli.build_app(domains=[]), ["--config", str(config), "login"])
    assert result.exit_code == 2
    assert named in _output(result)
    assert command.sent == []


def _seed_text(seed: bytes) -> str:
    return base64.urlsafe_b64encode(seed).rstrip(b"=").decode("ascii")
