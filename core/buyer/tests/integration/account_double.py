"""The account service's double in process, and what the buyer's login tests
reach it through.

The double's real application runs at its committed issuer behind a test transport
that forwards each request the login client sends and records it, so a test can
say what was sent; a test may substitute an answer the double never gives. Its
controls program the account that signs in, approve a device code, and make an
endpoint fail. Keyring entries go to an in-memory backend installed through
keyring's own configuration.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import keyring
import keyring.backend
import keyring.errors
from account_lane_double.app import create_app
from account_lane_double.fixture import ServiceFixture, load_fixture
from injected_time import InjectedTime
from lane_double_controls import ControlClient
from starlette.testclient import TestClient

from core_buyer.account_login import AccountServiceClient, AccountSettings
from core_buyer.profile_service import BuyerProfileService
from market_identity import ProfileRepository, default_credential_registry

REPOSITORY = Path(__file__).resolve().parents[4]
FIXTURE = load_fixture(REPOSITORY / "tools" / "account-lane-double" / "fixtures" / "service.toml")
SUBJECT = "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"
T0 = 1_800_000_000


class MemoryKeyring(keyring.backend.KeyringBackend):
    """An in-memory keyring backend, installed as keyring's backend for a test."""

    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.entries[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.entries:
            raise keyring.errors.PasswordDeleteError("no such entry")
        del self.entries[(service, username)]


class AccountDouble:
    """The account service's double in process, and the transport the login
    client reaches it through."""

    def __init__(self, fixture: ServiceFixture = FIXTURE) -> None:
        self.fixture = fixture
        self.time = InjectedTime(start=T0)
        self.http = TestClient(create_app(fixture, source=self.time), base_url=fixture.issuer)
        self.sent: list[httpx.Request] = []
        self.substitutes: dict[str, Callable[[httpx.Request], httpx.Response]] = {}
        with self.controls() as controls:
            self.account = controls.program_account(SUBJECT)
        self.sent.clear()

    def transport(self) -> httpx.MockTransport:
        def forward(request: httpx.Request) -> httpx.Response:
            self.sent.append(request)
            substitute = self.substitutes.get(request.url.path)
            if substitute is not None:
                return substitute(request)
            answer = self.http.request(
                request.method,
                str(request.url),
                headers=request.headers,
                content=request.content,
                follow_redirects=False,
            )
            return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)

        return httpx.MockTransport(forward)

    def controls(self) -> ControlClient:
        return ControlClient(self.fixture.issuer, token=self.fixture.control_token, transport=self.transport())

    def denying_browser(self, url: str) -> None:
        """A browser step the person refuses: the authorization response carries
        ``access_denied`` to the loopback listener."""

        state = dict(httpx.URL(url).params)["state"]
        redirect = dict(httpx.URL(url).params)["redirect_uri"]
        httpx.get(redirect, params={"error": "access_denied", "state": state}, timeout=5)

    def browser(self, url: str) -> None:
        """The browser step: the double answers the signed-in account at once with a
        redirect, which the browser follows to the CLI's loopback listener."""

        redirected = self.http.get(url, follow_redirects=False)
        assert redirected.status_code == 302, redirected.text
        httpx.get(redirected.headers["location"], timeout=5)

    def approve(self, message: str) -> None:
        """The device step: approve the user code the CLI shows."""

        if "enter the code" in message:
            with self.controls() as controls:
                controls.approve_device(message.rsplit(" ", 1)[1])

    def paths(self) -> list[str]:
        """The paths of the account service's API the login client called, the
        test's own control calls left out."""

        return [
            request.url.path for request in self.sent if not request.url.path.startswith("/test/")
        ]


def account_settings_of(issuer: str = FIXTURE.issuer) -> AccountSettings:
    return AccountSettings(issuer=issuer, client_id=FIXTURE.client_id, ca_bundle_path=None)


def login_client(double: AccountDouble, settings: AccountSettings | None = None) -> AccountServiceClient:
    return AccountServiceClient(
        settings or account_settings_of(),
        transport=double.transport(),
        open_browser=double.browser,
        sleep=lambda _seconds: None,
        browser_timeout=5,
    )


def profile_service(tmp_path: Path) -> BuyerProfileService:
    return BuyerProfileService(
        ProfileRepository((tmp_path / "data" / "profiles.json").absolute()),
        default_credential_registry(environ={}),
        run_logs_directory=(tmp_path / "runs").absolute(),
    )


def state_environ(tmp_path: Path) -> dict[str, str]:
    return {"XDG_STATE_HOME": str(tmp_path / "state")}
