"""The double's app in process, and the clients a test drives it through.

Every client reaches the app over an in-process transport that forwards to
Starlette's test client, so the requests are exactly those a client sends:
``ControlClient`` for the controls, and Authlib's OAuth 2.0 client, a standard
public client, for the code grant, refresh and revocation. The device grant's
requests and the writeback request, which Authlib does not make, are sent as
raw HTTP. One injected time is the double's.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient
from injected_time import InjectedTime

from authlib.integrations.httpx_client import OAuth2Client

from account_lane_double.app import create_app
from account_lane_double.fixture import ServiceFixture, load_fixture
from account_lane_double.service import MARKET_RESOURCE
from conftest import FIXTURES
from lane_double_controls import ControlClient

T0 = 1_800_000_000
SUBJECT = "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"
REDIRECT = "http://127.0.0.1:53682/callback"
VERIFIER = "a" * 43 + "-verifier-of-the-tests"


def committed_fixture() -> ServiceFixture:
    return load_fixture(FIXTURES / "service.toml")


def claims_of(token: str) -> dict[str, Any]:
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))  # type: ignore[no-any-return]


class Double:
    """The double over fresh state, at ``now`` on its injected time."""

    def __init__(self, fixture: ServiceFixture | None = None, *, now: int = T0) -> None:
        self.fixture = fixture or committed_fixture()
        self.time = InjectedTime(start=now)
        self.app = create_app(self.fixture, source=self.time)
        self.http = TestClient(self.app, base_url=self.fixture.issuer)

    @property
    def writeback_endpoint(self) -> str:
        return f"{self.fixture.issuer}/writeback"

    def transport(self) -> httpx.MockTransport:
        def forward(request: httpx.Request) -> httpx.Response:
            answer = self.http.request(request.method, str(request.url),
                                       headers=request.headers, content=request.content,
                                       follow_redirects=False)
            return httpx.Response(answer.status_code, headers=answer.headers,
                                  content=answer.content)
        return httpx.MockTransport(forward)

    def controls(self, token: str | None = None) -> ControlClient:
        return ControlClient(self.fixture.issuer, token=token or self.fixture.control_token,
                             transport=self.transport())

    def oauth(self) -> OAuth2Client:
        return OAuth2Client(client_id=self.fixture.client_id,
                            token_endpoint_auth_method="none",
                            revocation_endpoint_auth_method="none",
                            redirect_uri=REDIRECT, code_challenge_method="S256",
                            transport=self.transport())

    def url(self, endpoint: str) -> str:
        return f"{self.fixture.issuer}{endpoint}"

    def sign_in(self, *, resources: tuple[str, ...] = ()) -> dict[str, Any]:
        """The code grant with PKCE, as a native app runs it: the token response,
        its refresh token, and an access token for the market."""

        with self.oauth() as client:
            url, state = client.create_authorization_url(
                self.url("/authorize"), code_verifier=VERIFIER,
                **({"resource": list(resources)} if resources else {}))
            redirected = self.http.get(url, follow_redirects=False)
            assert redirected.status_code == 302, redirected.text
            token: dict[str, Any] = client.fetch_token(
                self.url("/token"), authorization_response=redirected.headers["location"],
                code_verifier=VERIFIER, state=state)
            return token

    def access_token(self, refresh_token: str, resource: str = MARKET_RESOURCE) -> str:
        with self.oauth() as client:
            answer = client.refresh_token(self.url("/token"), refresh_token=refresh_token,
                                          resource=resource)
            return str(answer["access_token"])

    def form(self, endpoint: str, **fields: str | list[str]) -> httpx.Response:
        return self.http.post(endpoint, data=fields)


def redirect_query(response: httpx.Response) -> dict[str, list[str]]:
    location = urlsplit(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT
    return parse_qs(location.query)


def challenge(verifier: str = VERIFIER) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
