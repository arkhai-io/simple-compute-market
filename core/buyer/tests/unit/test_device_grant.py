"""The device grant's polling (RFC 8628 §3.5) by the login client, against a
transport answering as an account service would, in fake time: the client's
injected wait advances the injected clock that bounds the polling."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from core_buyer.account_login import (
    AccountLoginError,
    AccountServiceClient,
    AccountSettings,
    IssuerMetadata,
)

_ISSUER = "https://accounts.example.net"
_METADATA = IssuerMetadata(
    issuer=_ISSUER,
    authorization_endpoint=f"{_ISSUER}/authorize",
    token_endpoint=f"{_ISSUER}/token",
    device_authorization_endpoint=f"{_ISSUER}/device_authorization",
    revocation_endpoint=f"{_ISSUER}/revoke",
    writeback_endpoint=f"{_ISSUER}/writeback",
)
_TOKEN = {"access_token": "certificate", "refresh_token": "refresh", "token_type": "Bearer"}


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.waits: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds

    def monotonic(self) -> float:
        return self.now


def _client(answers: list[httpx.Response], clock: FakeTime) -> tuple[AccountServiceClient, list]:
    polls: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/device_authorization":
            return httpx.Response(200, json={
                "device_code": "device", "user_code": "WDJB-MJHT",
                "verification_uri": f"{_ISSUER}/device", "interval": 2, "expires_in": 20,
            })
        polls.append(request)
        return answers.pop(0)

    client = AccountServiceClient(
        AccountSettings(issuer=_ISSUER, client_id="arkhai-market-cli", ca_bundle_path=None),
        transport=httpx.MockTransport(answer),
        open_browser=lambda _url: None,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )
    return client, polls


def _error(code: str) -> httpx.Response:
    return httpx.Response(400, json={"error": code})


def test_pending_and_slow_down_are_polled_through_to_the_token() -> None:
    clock = FakeTime()
    shown: list[str] = []
    client, polls = _client(
        [_error("authorization_pending"), _error("slow_down"), httpx.Response(200, json=_TOKEN)],
        clock,
    )
    signed_in = client.sign_in(_METADATA, device=True, show=shown.append)
    assert (signed_in.refresh_token, signed_in.certificate) == ("refresh", "certificate")
    # The server's interval, then five seconds more after slow_down.
    assert clock.waits == [2, 2, 7]
    assert shown == [f"To sign in to {_ISSUER}, visit {_ISSUER}/device and enter the code WDJB-MJHT"]
    assert all(
        dict(httpx.QueryParams(poll.content.decode()))["grant_type"]
        == "urn:ietf:params:oauth:grant-type:device_code"
        for poll in polls
    )


@pytest.mark.parametrize("code", ("access_denied", "expired_token"))
def test_a_refused_device_sign_in_is_refused_naming_the_error(code: str) -> None:
    client, _polls = _client([_error(code)], FakeTime())
    with pytest.raises(AccountLoginError, match=code):
        client.sign_in(_METADATA, device=True, show=lambda _message: None)


def test_polling_stops_when_the_device_code_expires() -> None:
    clock = FakeTime()
    client, polls = _client([_error("authorization_pending")] * 20, clock)
    with pytest.raises(AccountLoginError, match="not approved before its code expired"):
        client.sign_in(_METADATA, device=True, show=lambda _message: None)
    # Twenty seconds at a two-second interval.
    assert len(polls) == 10 and clock.now == 20


def test_an_unloadable_bundle_is_refused_as_the_client_is_built(tmp_path) -> None:
    with pytest.raises(AccountLoginError, match="ca_bundle_path"):
        AccountServiceClient(
            AccountSettings(
                issuer=_ISSUER,
                client_id="arkhai-market-cli",
                ca_bundle_path=tmp_path / "missing.pem",
            )
        )
