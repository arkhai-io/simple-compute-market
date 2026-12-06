"""The account service's request rules, on the service itself with its clock injected.

Each refusal the contract and the OAuth standards give an endpoint is held here
exhaustively; the application integration suite shows one of each over HTTP, with
its status, redirect and headers.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Sequence
from urllib.parse import parse_qs, urlsplit

import pytest
from injected_time import InjectedTime

from account_lane_double.fixture import load_fixture
from account_lane_double.service import (
    DEVICE_GRANT,
    derived_account_key,
    MARKET_RESOURCE,
    AccountService,
    OAuthError,
    WritebackRefused,
)
from conftest import FIXTURES
from lane_double_controls.models import AccountPrivateKey, AccountProgram, ControlError

T0 = 1_800_000_000
SUBJECT = "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"
CLIENT = "arkhai-market-cli"
REDIRECT = "http://127.0.0.1:53682/callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()

Params = dict[str, Sequence[str]]


class _World:
    def __init__(self, *, programmed: bool = True) -> None:
        self.time = InjectedTime(start=T0)
        self.service = AccountService(load_fixture(FIXTURES / "service.toml"),
                                      clock=self.time.now)
        if programmed:
            self.service.program_account(AccountProgram(subject=SUBJECT))

    @property
    def writeback(self) -> str:
        return self.service.writeback_endpoint

    def authorization(self, **overrides: str | list[str] | None) -> Params:
        params: dict[str, str | list[str] | None] = {
            "response_type": "code", "client_id": CLIENT, "redirect_uri": REDIRECT,
            "code_challenge": CHALLENGE, "code_challenge_method": "S256", "state": "s-1",
            **overrides}
        return {name: value if isinstance(value, list) else [value]
                for name, value in params.items() if value is not None}

    def code(self, **overrides: str | list[str] | None) -> str:
        return parse_qs(urlsplit(self.service.authorize(self.authorization(**overrides))).query)["code"][0]

    def exchange(self, code: str, **overrides: str | list[str]) -> dict[str, object]:
        fields: dict[str, str | list[str]] = {
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
            "client_id": CLIENT, "code_verifier": VERIFIER, **overrides}
        return self.service.token({name: value if isinstance(value, list) else [value]
                                   for name, value in fields.items()})

    def refresh(self, refresh_token: str, resource: str = MARKET_RESOURCE) -> dict[str, object]:
        return self.service.token({"grant_type": ["refresh_token"], "client_id": [CLIENT],
                                   "refresh_token": [refresh_token], "resource": [resource]})

    def writeback_token(self) -> tuple[str, str]:
        """A session's current refresh token, the one the writeback refresh rotated
        to, and that refresh's writeback access token."""

        answer = self.refresh(str(self.exchange(self.code())["refresh_token"]), self.writeback)
        return str(answer["refresh_token"]), str(answer["access_token"])


def _refused(call: object) -> OAuthError:
    with pytest.raises(OAuthError) as refused:
        call()  # type: ignore[operator]
    return refused.value


# --- the authorization endpoint --------------------------------------------------


@pytest.mark.parametrize("overrides", [
    {"client_id": "another-client"},
    {"client_id": None},
    {"redirect_uri": "https://attacker.example/callback"},
    {"redirect_uri": "http://localhost:53682/callback"},
    {"redirect_uri": None},
    {"client_id": [CLIENT, CLIENT]},
], ids=["client", "no-client", "remote", "hostname", "no-redirect", "repeated"])
def test_an_authorization_naming_no_registered_client_or_loopback_is_refused_in_place(
        overrides: dict[str, str | list[str] | None]) -> None:
    world = _World()

    refused = _refused(lambda: world.service.authorize(world.authorization(**overrides)))

    assert (refused.status, refused.error, refused.redirect) == (400, "invalid_request", None)


@pytest.mark.parametrize(("overrides", "error"), [
    ({"code_challenge_method": "plain"}, "invalid_request"),
    ({"code_challenge_method": None}, "invalid_request"),
    ({"code_challenge": None}, "invalid_request"),
    ({"code_challenge": "short"}, "invalid_request"),
    ({"response_type": "token"}, "unsupported_response_type"),
    ({"resource": "https://registry.example.net"}, "invalid_target"),
], ids=["plain", "no-method", "no-challenge", "malformed-challenge", "implicit", "resource"])
def test_any_other_authorization_error_goes_back_to_the_redirect_with_the_state(
        overrides: dict[str, str | None], error: str) -> None:
    world = _World()

    refused = _refused(lambda: world.service.authorize(world.authorization(**overrides)))

    assert (refused.status, refused.error, refused.redirect, refused.state) == (
        302, error, REDIRECT, "s-1")


def test_with_no_account_programmed_the_sign_in_is_denied() -> None:
    world = _World(programmed=False)

    assert _refused(lambda: world.code()).error == "access_denied"


def test_the_code_and_state_go_back_to_a_redirect_keeping_its_own_query() -> None:
    world = _World()

    location = urlsplit(world.service.authorize(world.authorization(
        redirect_uri="http://127.0.0.1:53682/callback?attempt=1")))

    assert parse_qs(location.query).keys() == {"attempt", "code", "state"}


# --- the code grant ----------------------------------------------------------------


@pytest.mark.parametrize(("overrides", "status", "error"), [
    ({"code_verifier": "w" * 64}, 400, "invalid_grant"),
    ({"code_verifier": "v" * 42}, 400, "invalid_request"),
    ({"code_verifier": "v" * 63 + "é"}, 400, "invalid_request"),
    ({"redirect_uri": "http://127.0.0.1:1/other"}, 400, "invalid_grant"),
    ({"client_id": "another-client"}, 401, "invalid_client"),
    ({"grant_type": "password"}, 400, "unsupported_grant_type"),
    ({"resource": "urn:example:other"}, 400, "invalid_target"),
    ({"resource": [MARKET_RESOURCE, MARKET_RESOURCE]}, 400, "invalid_target"),
], ids=["verifier", "short-verifier", "non-ascii-verifier", "redirect", "client", "grant",
        "resource", "two-resources"])
def test_a_code_exchange_the_grant_does_not_admit_is_refused(
        overrides: dict[str, str | list[str]], status: int, error: str) -> None:
    world = _World()
    code = world.code()

    refused = _refused(lambda: world.exchange(code, **overrides))

    assert (refused.status, refused.error) == (status, error)


def test_a_code_is_redeemed_once_and_its_reuse_revokes_what_it_was_redeemed_for() -> None:
    world = _World()
    code = world.code()
    refresh_token = str(world.exchange(code)["refresh_token"])
    rotated = world.refresh(refresh_token)

    assert _refused(lambda: world.exchange(code)).error == "invalid_grant"
    assert _refused(lambda: world.refresh(refresh_token)).error == "invalid_grant"
    assert _refused(lambda: world.refresh(str(rotated["refresh_token"]))).error == "invalid_grant"


def test_a_failed_redemption_spends_the_code() -> None:
    world = _World()
    code = world.code()

    assert _refused(lambda: world.exchange(code, code_verifier="w" * 64)).error == "invalid_grant"
    assert _refused(lambda: world.exchange(code)).error == "invalid_grant"


def test_a_code_expires_after_ten_minutes() -> None:
    world = _World()
    code = world.code()
    world.time.set(T0 + 600)

    assert _refused(lambda: world.exchange(code)).error == "invalid_grant"


def test_a_grant_covers_the_resources_its_authorization_named() -> None:
    world = _World()
    narrowed = world.code(resource=MARKET_RESOURCE)

    refused = _refused(lambda: world.exchange(narrowed, resource=world.writeback))

    assert refused.error == "invalid_target"


# --- refresh ---------------------------------------------------------------------


def test_a_refresh_answers_an_access_token_and_a_new_refresh_token() -> None:
    world = _World()
    refresh_token = str(world.exchange(world.code())["refresh_token"])

    answer = world.refresh(refresh_token)

    assert set(answer) == {"access_token", "token_type", "expires_in", "refresh_token"}
    assert answer["refresh_token"] != refresh_token
    assert world.refresh(str(answer["refresh_token"]))["access_token"]


@pytest.mark.parametrize("offset", [0, 1], ids=["at-once", "at-the-grace-end"])
def test_a_superseded_token_within_the_grace_is_refused_and_ends_nothing(offset: int) -> None:
    world = _World()
    original = str(world.exchange(world.code())["refresh_token"])
    rotated = world.refresh(original, world.writeback)
    grace = world.service.fixture.refresh_reuse_grace_seconds
    # At once, and at the grace's exact end, which is still within it.
    world.time.set(T0 + offset * grace)

    assert _refused(lambda: world.refresh(original)).error == "invalid_grant"
    assert _refused(lambda: world.refresh(original, world.writeback)).error == "invalid_grant"

    assert world.service.writeback(f"Bearer {rotated['access_token']}", query=b"", body=b"")
    assert world.refresh(str(rotated["refresh_token"]))["refresh_token"]


@pytest.mark.parametrize("expire_before_reuse", [False, True])
def test_a_superseded_token_past_the_grace_is_refused_and_revokes_the_session(
        expire_before_reuse: bool) -> None:
    world = _World()
    original = str(world.exchange(world.code())["refresh_token"])
    rotated = world.refresh(original, world.writeback)
    grace = world.service.fixture.refresh_reuse_grace_seconds
    world.time.set(T0 + grace + 1)
    if expire_before_reuse:
        # Expiring the session leaves its writeback token live until the reuse.
        assert world.service.end_refresh_tokens(SUBJECT, revoke=False).ended == 1
        assert world.service.writeback(f"Bearer {rotated['access_token']}", query=b"", body=b"")

    assert _refused(lambda: world.refresh(original)).error == "invalid_grant"

    assert _refused(lambda: world.refresh(str(rotated["refresh_token"]))).error == "invalid_grant"
    with pytest.raises(WritebackRefused) as refused:
        world.service.writeback(f"Bearer {rotated['access_token']}", query=b"", body=b"")
    assert refused.value.error == "invalid_token"


def test_a_refresh_outside_the_grant_or_after_thirty_days_is_refused() -> None:
    world = _World()
    refresh_token = str(world.exchange(world.code(resource=MARKET_RESOURCE))["refresh_token"])

    assert _refused(lambda: world.refresh(refresh_token, world.writeback)).error == "invalid_target"
    world.time.set(T0 + 30 * 86400)
    assert _refused(lambda: world.refresh(refresh_token)).error == "invalid_grant"


@pytest.mark.parametrize("revoke", [False, True])
def test_ending_refresh_tokens_ends_each_sessions_current_token_and_counts_only_those(
        revoke: bool) -> None:
    world = _World()
    original = str(world.exchange(world.code())["refresh_token"])
    answer = world.refresh(original, world.writeback)
    other_session = str(world.exchange(world.code())["refresh_token"])

    # Two sessions, each with one current token; the superseded token is not counted.
    assert world.service.end_refresh_tokens(SUBJECT, revoke=revoke).ended == 2
    for token in (original, str(answer["refresh_token"]), other_session):
        assert _refused(lambda: world.refresh(token)).error == "invalid_grant"
    assert world.service.end_refresh_tokens(SUBJECT, revoke=revoke).ended == 0


def test_revoking_a_superseded_token_ends_only_its_own_session() -> None:
    world = _World()
    original = str(world.exchange(world.code())["refresh_token"])
    answer = world.refresh(original, world.writeback)
    other_session = str(world.exchange(world.code())["refresh_token"])

    world.service.revoke({"client_id": [CLIENT], "token": [original]})

    assert _refused(lambda: world.refresh(str(answer["refresh_token"]))).error == "invalid_grant"
    with pytest.raises(WritebackRefused) as refused:
        world.service.writeback(f"Bearer {answer['access_token']}", query=b"", body=b"")
    assert refused.value.error == "invalid_token"
    assert world.refresh(other_session)["access_token"]


# --- the device grant ----------------------------------------------------------------


def _poll(world: _World, device_code: str) -> dict[str, object]:
    return world.service.token({"grant_type": [DEVICE_GRANT], "client_id": [CLIENT],
                                "device_code": [device_code]})


def test_a_device_code_expires_after_ten_minutes() -> None:
    world = _World()
    device = world.service.device_authorization({"client_id": [CLIENT]})
    world.time.set(T0 + 600)

    assert _refused(lambda: _poll(world, str(device["device_code"]))).error == "expired_token"


@pytest.mark.parametrize(("params", "status", "error"), [
    ({"client_id": ["another-client"]}, 401, "invalid_client"),
    ({"client_id": [CLIENT], "resource": ["urn:example:other"]}, 400, "invalid_target"),
], ids=["client", "resource"])
def test_a_device_authorization_outside_the_contract_is_refused(
        params: Params, status: int, error: str) -> None:
    world = _World()

    refused = _refused(lambda: world.service.device_authorization(params))

    assert (refused.status, refused.error) == (status, error)


# --- writeback -----------------------------------------------------------------------


@pytest.mark.parametrize(("parts", "status", "error"), [
    ({"query": b"account=" + SUBJECT.encode()}, 400, "invalid_request"),
    ({"body": b"{}"}, 400, "invalid_request"),
    ({"authorization": None}, 401, None),
    ({"authorization": "Basic dXNlcjpwYXNz"}, 401, None),
    ({"authorization": "Bearer not-issued"}, 401, "invalid_token"),
], ids=["query", "body", "no-token", "other-scheme", "unknown-token"])
def test_a_writeback_request_outside_the_contract_is_refused(
        parts: dict[str, bytes | str | None], status: int, error: str | None) -> None:
    world = _World()
    _, token = world.writeback_token()
    authorization = parts.get("authorization", f"Bearer {token}")

    with pytest.raises(WritebackRefused) as refused:
        world.service.writeback(authorization if isinstance(authorization, str) else None,
                                query=parts.get("query", b"") or b"",  # type: ignore[arg-type]
                                body=parts.get("body", b"") or b"")  # type: ignore[arg-type]

    assert (refused.value.status, refused.value.error) == (status, error)


def test_a_market_certificate_at_the_writeback_endpoint_is_insufficient_scope() -> None:
    world = _World()
    certificate = str(world.exchange(world.code())["access_token"])

    with pytest.raises(WritebackRefused) as refused:
        world.service.writeback(f"Bearer {certificate}", query=b"", body=b"")

    assert (refused.value.status, refused.value.error) == (403, "insufficient_scope")


def test_a_writeback_token_lasts_five_minutes_and_ends_with_its_revoked_grant() -> None:
    world = _World()
    refresh_token, token = world.writeback_token()
    world.service.revoke({"client_id": [CLIENT], "token": [refresh_token]})
    _, fresh = world.writeback_token()
    world.time.set(T0 + 300)

    for revoked_or_expired in (token, fresh):
        with pytest.raises(WritebackRefused) as refused:
            world.service.writeback(f"Bearer {revoked_or_expired}", query=b"", body=b"")
        assert refused.value.error == "invalid_token"


# --- revocation ------------------------------------------------------------------------


@pytest.mark.parametrize(("params", "status", "error"), [
    ({"client_id": [CLIENT]}, 400, "invalid_request"),
    ({"client_id": [CLIENT], "token": [""]}, 400, "invalid_request"),
    ({"client_id": ["another-client"], "token": ["t"]}, 401, "invalid_client"),
], ids=["no-token", "empty-token", "client"])
def test_a_revocation_outside_the_contract_is_refused(params: Params, status: int, error: str) -> None:
    refused = _refused(lambda: _World().service.revoke(params))

    assert (refused.status, refused.error) == (status, error)


def test_revoking_a_writeback_token_ends_it_alone() -> None:
    world = _World()
    refresh_token, token = world.writeback_token()

    world.service.revoke({"client_id": [CLIENT], "token": [token],
                          "token_type_hint": ["refresh_token"]})

    with pytest.raises(WritebackRefused):
        world.service.writeback(f"Bearer {token}", query=b"", body=b"")
    assert world.refresh(refresh_token)["access_token"]


# --- the controls ------------------------------------------------------------------------


def test_an_accounts_derived_key_is_its_own_and_the_same_on_every_run() -> None:
    first = derived_account_key(SUBJECT)

    assert first.private_bytes_raw() == derived_account_key(SUBJECT).private_bytes_raw()
    assert first.private_bytes_raw() != derived_account_key(
        "0b8e2c4a-6f1d-4e3b-8a7c-5d9f1e2a3b4c").private_bytes_raw()


def _control_refused(call: object) -> ControlError:
    with pytest.raises(ControlError) as refused:
        call()  # type: ignore[operator]
    return refused.value


def test_a_key_whose_x_is_not_of_its_d_is_refused() -> None:
    world = _World(programmed=False)
    key = AccountPrivateKey(kty="OKP", crv="Ed25519", x="A" * 43,
                            d=base64.urlsafe_b64encode(bytes(32)).rstrip(b"=").decode())

    refused = _control_refused(lambda: world.service.program_account(
        AccountProgram(subject=SUBJECT, key=key)))

    assert (refused.status, refused.code) == (422, "invalid_request")
    assert _refused(lambda: world.code()).error == "access_denied"


def test_a_device_approval_needs_an_account_and_a_pending_user_code() -> None:
    world = _World(programmed=False)
    device = world.service.device_authorization({"client_id": [CLIENT]})
    user_code = str(device["user_code"])

    assert _control_refused(lambda: world.service.approve_device(user_code)).code == (
        "no_account_programmed")
    world.service.program_account(AccountProgram(subject=SUBJECT))
    assert _control_refused(lambda: world.service.approve_device("BBBB-BBBB")).code == (
        "device_code_not_found")
    world.service.approve_device(user_code)
    assert _control_refused(lambda: world.service.approve_device(user_code)).code == (
        "device_code_not_pending")


def test_an_expired_device_code_is_no_longer_pending() -> None:
    world = _World()
    device = world.service.device_authorization({"client_id": [CLIENT]})
    world.time.set(T0 + 600)

    assert _control_refused(lambda: world.service.approve_device(
        str(device["user_code"]))).code == "device_code_not_pending"


def test_ending_the_refresh_tokens_of_an_account_never_programmed_is_refused() -> None:
    refused = _control_refused(lambda: _World(programmed=False).service.end_refresh_tokens(
        SUBJECT, revoke=False))

    assert (refused.status, refused.code) == (404, "account_not_found")
