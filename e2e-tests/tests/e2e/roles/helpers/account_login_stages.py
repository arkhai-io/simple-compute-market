"""Exercise the account service through the buyer's normal login and session code.

The caller supplies its buyer home, trusted issuer and test clock. Only that
caller programs or approves any account at its topology. The shared stages
verify the certificate actually cached by each CLI grant, force the later
refreshes through the normal certificate source, prove that reusing a superseded
refresh token past the issuer's grace revokes its session, and prove logout's
revocation.
Evidence names account subjects, principals and token fingerprints. Access and
refresh tokens stay in the temporary buyer state and the stage's memory.
"""

from __future__ import annotations

import hashlib
import logging
import shlex
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from market_identity import (
    AccountBinding,
    AccountIssuer,
    BuyerProfile,
    Identity,
    IdentityScheme,
    ProfileRepository,
    create_signer,
    default_credential_registry,
)
from market_identity.records import principal_text

from core_buyer.account_certificates import AccountCertificateSource
from core_buyer.account_login import (
    MARKET_RESOURCE,
    AccountLoginError,
    AccountServiceClient,
    AccountSettings,
)
from core_buyer.certificate_cache import CertificateCache, certificate_cache_path
from core_buyer.profile_service import BuyerProfileService, profile_store_path

from tests.e2e.roles.buyer_cli import BuyerCli, MarketRun
from tests.e2e.roles.helpers.lane_time import LaneTime
from tests.e2e.roles.helpers.producer_assertions import assert_account_login

_LOG = logging.getLogger(__name__)
_PROFILE = "account"
_DEVICE_PROMPT = "and enter the code "
_PROMPT_SECONDS = 30
_LOGIN_SECONDS = 60


@dataclass(frozen=True)
class ObservedSession:
    profile: BuyerProfile
    issued_at: int
    refresh_token: str = field(repr=False)
    certificate: str = field(repr=False)


_REFUSED = "refused the refresh token: "


def grace_end(issued_at: int, grace_seconds: int, clock_bound_seconds: int) -> int:
    """The first whole second the issuer's clock has certainly passed the grace by.

    ``issued_at`` is the ``iat`` of the certificate the rotating refresh issued, in
    the answer that superseded the token, so it marks the supersession to within
    the grant's processing and its truncation to whole seconds, which the one
    second covers. The issuer decides the grace on its own clock, which may trail
    the runner's by up to ``clock_bound_seconds``; the runner waits that out.
    """

    return issued_at + grace_seconds + clock_bound_seconds + 1


def whole_seconds(name: str, value: object) -> int:
    """A setting's value as a whole number of seconds, at least 0.

    Raises ``ValueError`` naming the setting for a missing, negative or
    non-integer value.
    """

    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a whole number of seconds, at least 0; got {value!r}")
    return value


def log_refresh_token(stage: str, refresh_token: str) -> None:
    """Identify a refresh token in evidence without disclosing the credential."""

    fingerprint = hashlib.sha256(refresh_token.encode()).hexdigest()[:16]
    _LOG.info("%s refresh token fingerprint %s", stage, fingerprint)


class AccountLoginStages:
    """Shared observations made in a prepared, isolated buyer home.

    ``profiles`` and ``client`` default to the buyer home's profile service and the
    CLI's own account service client.
    """

    def __init__(
        self,
        buyer: BuyerCli,
        service: AccountSettings,
        *,
        issuer: AccountIssuer,
        subject: str,
        grace_seconds: int,
        clock_bound_seconds: int,
        clock: LaneTime,
        profiles: BuyerProfileService | None = None,
        client: Callable[[], AccountServiceClient] | None = None,
    ) -> None:
        self.buyer = buyer
        self.service = service
        self.issuer = issuer
        self.subject = subject
        self.grace_seconds = grace_seconds
        self.clock_bound_seconds = clock_bound_seconds
        self.clock = clock
        self._environment = buyer.environment()
        self.profiles = profiles if profiles is not None else BuyerProfileService(
            ProfileRepository(profile_store_path(self._environment)),
            default_credential_registry(environ=self._environment),
            run_logs_directory=buyer.run_dir,
        )
        self._client = client if client is not None else (lambda: AccountServiceClient(service))

    def _login_args(self) -> list[str]:
        secrets = self.buyer.home_dir / "secrets"
        secrets.mkdir(mode=0o700, exist_ok=True)
        return ["login", "--profile", _PROFILE, "--credential-file", str((secrets / "account.key").absolute())]

    def code_login(self) -> ObservedSession:
        browser = Path(sys.executable).parent / "arkhai-e2e-account-browser"
        if not browser.is_file():
            raise AssertionError("the installed harness has no account browser executable")
        command = [str(browser)]
        if self.service.ca_bundle_path is not None:
            command.extend(("--ca-bundle", str(self.service.ca_bundle_path)))
        run = self.buyer.run(
            self._login_args(), timeout=_LOGIN_SECONDS,
            extra_environment={"BROWSER": shlex.join([*command, "%s"])},
        )
        assert run.returncode == 0, f"market code-grant login exited {run.returncode}"
        return self.observe("code-grant login")

    def start_device_login(self, previous: ObservedSession) -> tuple[MarketRun, str]:
        # A cache the new login cannot replace must fail the observation
        # rather than allow the previous session's certificate through it.
        self.cache(previous.profile).path.unlink(missing_ok=True)
        run = self.buyer.run([*self._login_args(), "--device"], background=True)
        try:
            code = _device_code(run)
        except BaseException:
            run.terminate()
            raise
        _LOG.info("device-grant login user code %s", code)
        return run, code

    def finish_device_login(self, run: MarketRun) -> ObservedSession:
        try:
            result = run.wait(_LOGIN_SECONDS)
            assert result == 0, f"market device-grant login exited {result}"
        finally:
            if not run.exited:
                run.terminate()
        return self.observe("device-grant login")

    def cache(self, profile: BuyerProfile) -> CertificateCache:
        return CertificateCache(certificate_cache_path(profile.profile_id, self._environment))

    def observe(self, label: str) -> ObservedSession:
        profile, account = self.profiles.bound_profile(_PROFILE)
        certificate = self.cache(profile).load()
        if certificate is None:
            raise AssertionError(f"{label} left no owner-only account certificate")
        principal = self._written_back_principal(profile)
        issued_at = assert_account_login(
            profile.model_dump(mode="json"), certificate,
            principal=principal, issuer=self.issuer, subject=self.subject, now=self.clock.now(),
        )
        refresh_token = self._refresh_token(account)
        _LOG.info("%s subject %s principal %s", label, self.subject, principal_text(principal))
        log_refresh_token(label, refresh_token)
        return ObservedSession(profile, issued_at, refresh_token, certificate)

    def rotate(self, previous: ObservedSession) -> ObservedSession:
        profile, account = self.profiles.bound_profile(_PROFILE)
        cache = self.cache(profile)
        cache.path.unlink(missing_ok=True)
        source = AccountCertificateSource(
            profile, account, client=self._client,
            profiles=self.profiles, cache=cache, now=self.clock.now,
            warn=lambda _message: _LOG.warning("the account certificate source gave a refresh warning"),
        )
        result = source.certificate()
        if not isinstance(result, str):
            raise AssertionError("the account certificate source did not refresh")
        current = self.observe("rotating refresh")
        if current.refresh_token == previous.refresh_token:
            raise AssertionError("the stored refresh token did not rotate")
        if current.certificate != result:
            raise AssertionError("the source did not cache the certificate it returned from refresh")
        return current

    def prove_reuse_refused(self, superseded: ObservedSession, refresh: ObservedSession) -> None:
        """Past the grace ``refresh`` started, the superseded token is refused, and its
        reuse has revoked the session: the session's current token is refused too.

        The superseded token is presented first, since presenting the current token
        first would rotate it and leave the reuse nothing to revoke that the probe
        could observe.
        """

        self.clock.reach(
            grace_end(refresh.issued_at, self.grace_seconds, self.clock_bound_seconds),
            fixed_by_agreement=False, recorded_by_authority=True,
        )
        self._refuses_refresh(superseded.refresh_token, "superseded")
        _profile, account = self.profiles.bound_profile(_PROFILE)
        current = self._refresh_token(account)
        if current == superseded.refresh_token:
            # Its refusal would show nothing of the session's revocation.
            raise AssertionError(
                "the session still holds the superseded token, so nothing rotated it"
            )
        refusal = self._refresh_refusal(current, "current")
        if refusal is None:
            raise AssertionError(
                "the issuer did not revoke the session on the superseded token's reuse: "
                "it refreshed the session's current token"
            )
        if refusal != "invalid_grant":
            raise AssertionError(
                f"the issuer refused the session's current token with {refusal}, not invalid_grant"
            )

    def logout(self) -> None:
        before, account = self.profiles.bound_profile(_PROFILE)
        current = self._refresh_token(account)
        run = self.buyer.run(["logout", "--profile", _PROFILE])
        assert run.returncode == 0, f"market logout exited {run.returncode}"
        after, binding = self.profiles.bound_profile(_PROFILE)
        assert binding == account.model_copy(update={"session": None})
        # Ending the session updates the profile's modification time.
        assert after.model_copy(update={"account": account, "updated_at": before.updated_at}) == before
        principal = self._written_back_principal(after)
        assert principal == before.primary_principal
        assert not self.cache(after).path.exists(), "market logout left its certificate cache"
        _LOG.info("logout subject %s principal %s", binding.subject, principal_text(principal))
        self._refuses_refresh(current, "revoked")

    def _written_back_principal(self, profile: BuyerProfile) -> Identity:
        key = profile.history_entry(profile.primary_principal).credential_reference
        return create_signer(IdentityScheme.ED25519, self.profiles.load_secret(key)).identity

    def _refresh_token(self, account: AccountBinding) -> str:
        if account.session is None:
            raise AssertionError("the account profile has no session")
        return self.profiles.load_secret(account.session).decode("utf-8")

    def _refuses_refresh(self, refresh_token: str, label: str) -> None:
        if self._refresh_refusal(refresh_token, label) != "invalid_grant":
            raise AssertionError(f"the issuer did not refuse the {label} token with invalid_grant")

    def _refresh_refusal(self, refresh_token: str, label: str) -> str | None:
        """The OAuth error the issuer refuses ``refresh_token`` with, or ``None`` when
        it answers the refresh; any other failure fails the stage."""

        client = self._client()
        log_refresh_token(label, refresh_token)
        try:
            client.access_token(client.metadata(), refresh_token, MARKET_RESOURCE)
        except AccountLoginError as exc:
            message = str(exc)
            if _REFUSED in message:
                return message.rsplit(_REFUSED, 1)[1]
            # The client's message names the issuer's URL, which the stage's
            # evidence omits, whether the metadata read or the refresh failed.
            raise AssertionError(
                f"the {label} token's refresh failed without an OAuth refusal"
            ) from None
        return None


def _device_code(run: MarketRun) -> str:
    assert run.popen is not None and run.popen.stderr is not None
    code: list[str] = []
    found = threading.Event()

    def read() -> None:
        assert run.popen is not None and run.popen.stderr is not None
        for line in run.popen.stderr:
            if _DEVICE_PROMPT in line:
                value = line.split(_DEVICE_PROMPT, 1)[1].strip()
                if value:
                    code.append(value)
                    found.set()
                    return

    threading.Thread(target=read, daemon=True).start()
    assert found.wait(_PROMPT_SECONDS), "market device-grant login did not print a user code"
    return code[0]
