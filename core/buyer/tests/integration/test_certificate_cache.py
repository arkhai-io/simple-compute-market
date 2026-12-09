"""The owner-only certificate cache and concurrent refreshes through it."""

from __future__ import annotations

import fcntl
import stat
from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path
from threading import Barrier, Thread
from urllib.parse import parse_qs

import httpx
import pytest
from market_identity import (
    AccountIssuer,
    AccountView,
    ProfileRepository,
    ProfileStore,
    verify_account_certificate,
)

from account_double import FIXTURE, SUBJECT, AccountDouble, login_client, profile_service, state_environ
from core_buyer.account_certificates import AccountCertificateSource, CertificateCache
from core_buyer.account_login import MARKET_RESOURCE, AccountLogin, CredentialChoice, certificate_cache_path
from core_buyer.profile_service import BuyerProfileService


def test_the_cache_is_written_owner_only_in_an_owner_only_directory(tmp_path: Path) -> None:
    cache = CertificateCache(tmp_path / "state" / "certificates" / "profile.jwt")
    cache.store("a.b.c")
    cache.store("d.e.f")
    assert cache.load() == "d.e.f"
    assert stat.S_IMODE(cache.path.stat().st_mode) == 0o600
    assert stat.S_IMODE(cache.path.parent.stat().st_mode) == 0o700


def test_a_cache_others_can_read_or_a_link_is_not_read(tmp_path: Path) -> None:
    cache = CertificateCache(tmp_path / "profile.jwt")
    assert cache.load() is None
    cache.path.write_text("a.b.c")
    cache.path.chmod(0o644)
    assert cache.load() is None
    cache.path.unlink()
    target = tmp_path / "target"
    target.write_text("a.b.c")
    target.chmod(0o600)
    cache.path.symlink_to(target)
    assert cache.load() is None


def test_a_new_profile_is_published_with_its_session_locked(tmp_path: Path) -> None:
    class ObservedRepository(ProfileRepository):
        def replace(self, candidate: ProfileStore, *, expected_revision: int) -> ProfileStore:
            written = super().replace(candidate, expected_revision=expected_revision)
            published = ProfileRepository(self.path).load().selected()
            lock_path = self.path.with_name(f".{published.profile_id}.session.lock")
            with lock_path.open("rb") as lock, pytest.raises(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return written

    profiles = BuyerProfileService(
        repository=ObservedRepository(tmp_path / "data" / "profiles.json"),
        run_logs_directory=tmp_path / "runs",
    )
    login = AccountLogin(
        login_client(AccountDouble()), profiles, environ=state_environ(tmp_path)
    ).login(
        profile_name=None,
        device=False,
        credential=CredentialChoice.KEYRING,
        credential_file=tmp_path / "key",
        show=lambda _message: None,
    )
    assert login.created


class _RendezvousCache(CertificateCache):
    """Let both sources observe a cache miss before either begins to refresh."""

    def __init__(self, path: Path, rendezvous: Barrier) -> None:
        super().__init__(path)
        self._rendezvous = rendezvous
        self._first_load = True

    def load(self) -> str | None:
        value = super().load()
        if self._first_load:
            self._first_load = False
            self._rendezvous.wait(timeout=5)
        return value


def test_concurrent_refreshes_reuse_one_certificate_and_keep_the_rotated_session(
    tmp_path: Path,
) -> None:
    fixture = replace(FIXTURE, refresh_reuse_grace_seconds=0)
    double = AccountDouble(fixture)
    profiles = profile_service(tmp_path)
    environ = state_environ(tmp_path)
    login = AccountLogin(login_client(double), profiles, environ=environ).login(
        profile_name=None,
        device=False,
        credential=CredentialChoice.KEYRING,
        credential_file=tmp_path / "key",
        show=lambda _message: None,
    )
    profile = login.profile
    account = profile.account
    assert account is not None and account.session is not None
    first_token = profiles.load_secret(account.session).decode()
    cache_path = certificate_cache_path(profile.profile_id, environ)
    cache_path.unlink()
    rendezvous = Barrier(2)
    warnings: list[str] = []
    refreshes: list[tuple[str, dict]] = []

    def remember_refresh(response: httpx.Response) -> None:
        if response.request.url.path == "/token":
            params = parse_qs(response.request.content.decode())
            assert params["grant_type"] == ["refresh_token"]
            response.read()
            refreshes.append((params["refresh_token"][0], response.json()))

    double.http.event_hooks["response"].append(remember_refresh)

    def obtain_certificate() -> str:
        source = AccountCertificateSource(
            profile,
            account,
            client=lambda: login_client(double),
            profiles=profile_service(tmp_path),
            cache=_RendezvousCache(cache_path, rendezvous),
            now=double.time.now,
            warn=warnings.append,
        )
        result = source.certificate()
        assert isinstance(result, str), result
        return result

    def refresh(result: Future[str]) -> None:
        try:
            result.set_result(obtain_certificate())
        except BaseException as exc:
            result.set_exception(exc)

    results: tuple[Future[str], Future[str]] = (Future(), Future())
    for result in results:
        Thread(target=refresh, args=(result,), daemon=True).start()
    certificates = tuple(result.result(timeout=10) for result in results)

    assert len(refreshes) == 1, "both callers should share one issuer refresh"
    (presented, answer), = refreshes
    assert presented == first_token
    assert warnings == []
    issuer = AccountIssuer.model_validate({
        "issuer": fixture.issuer,
        "audience": MARKET_RESOURCE,
        "keys": [fixture.signing_key.as_dict(private=False)],
    })
    for certificate in certificates:
        assert certificate == answer["access_token"]
        view = verify_account_certificate(
            certificate, principal=profile.primary_principal, issuers=[issuer], now=double.time.now()
        )
        assert isinstance(view, AccountView)
        assert view.subject == SUBJECT

    current_token = profiles.load_secret(account.session).decode()
    assert current_token == answer["refresh_token"]
    assert current_token != first_token
    double.time.set(double.time.now() + 1)
    client = login_client(double)
    assert client.access_token(client.metadata(), current_token, MARKET_RESOURCE).value
