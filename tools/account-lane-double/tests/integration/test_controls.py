"""The account double's controls, through the typed control client, and what each does to the API."""

from __future__ import annotations

import base64

import httpx
import pytest
from authlib.integrations.base_client.errors import OAuthError as ClientOAuthError
from fastapi.testclient import TestClient
from injected_time import WallTime

from account_lane_double.app import create_app
from account_lane_double.service import derived_account_key
from lane_double_controls import ControlClient, ControlError, Rule
from lane_double_controls.models import AccountPrivateKey
from market_identity import Ed25519Signer
from support import (
    REDIRECT,
    SUBJECT,
    T0,
    Double,
    challenge,
    claims_of,
    committed_fixture,
    redirect_query,
)

OTHER = "0b8e2c4a-6f1d-4e3b-8a7c-5d9f1e2a3b4c"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _private_key(seed: bytes) -> AccountPrivateKey:
    signer = Ed25519Signer(seed)
    return AccountPrivateKey(kty="OKP", crv="Ed25519", x=signer.identity.identifier, d=_b64(seed))


def _written_back_x(double: Double, refresh_token: str) -> str:
    token = double.access_token(refresh_token, double.writeback_endpoint)
    answer = double.http.get("/writeback", headers={"Authorization": f"Bearer {token}"})
    return str(answer.json()["key"]["x"])


def test_an_account_programmed_without_a_key_is_signed_in_with_its_derived_key() -> None:
    double = Double()
    with double.controls() as controls:
        view = controls.program_account(SUBJECT)

    derived = derived_account_key(SUBJECT).public_key().public_bytes_raw()
    assert view.key.x == _b64(derived)
    assert _written_back_x(double, double.sign_in()["refresh_token"]) == view.key.x


def test_the_last_programmed_account_signs_in_and_an_earlier_one_keeps_its_key() -> None:
    double = Double()
    with double.controls() as controls:
        controls.program_account(SUBJECT)
        first = double.sign_in()
        controls.program_account(OTHER)
    second = double.sign_in()

    assert claims_of(second["access_token"])["sub"] == OTHER
    assert claims_of(double.access_token(first["refresh_token"]))["sub"] == SUBJECT


def test_reprogramming_an_account_with_another_key_writes_back_and_binds_that_key() -> None:
    """The one way a scenario has an account's key written back differ from the
    one written back before: an account service never rotates an account's key."""

    double = Double()
    replacement = _private_key(bytes([7]) * 32)
    with double.controls() as controls:
        controls.program_account(SUBJECT)
        before = double.sign_in()
        controls.program_account(SUBJECT, replacement)
    after = double.sign_in()

    assert _written_back_x(double, after["refresh_token"]) == replacement.x
    assert claims_of(after["access_token"])["cnf"] != claims_of(before["access_token"])["cnf"]


def test_a_key_whose_x_is_not_of_its_d_is_refused_and_nothing_is_programmed() -> None:
    double = Double()
    mismatched = _private_key(bytes([7]) * 32).model_copy(
        update={"x": _private_key(bytes([8]) * 32).x})

    with double.controls() as controls, pytest.raises(ControlError) as refused:
        controls.program_account(SUBJECT, mismatched)

    assert (refused.value.status, refused.value.code) == (422, "invalid_request")
    assert redirect_query(double.http.get("/authorize", params={
        "response_type": "code", "client_id": "arkhai-market-cli", "redirect_uri": REDIRECT,
        "code_challenge": challenge(), "code_challenge_method": "S256"},
        follow_redirects=False))["error"] == ["access_denied"]


def test_a_device_approval_needs_a_programmed_account_and_a_pending_user_code() -> None:
    double = Double()
    device = double.form("/device_authorization", client_id="arkhai-market-cli").json()

    with double.controls() as controls:
        with pytest.raises(ControlError) as no_account:
            controls.approve_device(device["user_code"])
        controls.program_account(SUBJECT)
        with pytest.raises(ControlError) as unknown:
            controls.approve_device("BBBB-BBBB")
        controls.approve_device(device["user_code"])
        with pytest.raises(ControlError) as twice:
            controls.approve_device(device["user_code"])
        late = double.form("/device_authorization", client_id="arkhai-market-cli").json()
        double.time.set(T0 + 600)
        with pytest.raises(ControlError) as expired:
            controls.approve_device(late["user_code"])

    assert (no_account.value.status, no_account.value.code) == (409, "no_account_programmed")
    assert (unknown.value.status, unknown.value.code) == (404, "device_code_not_found")
    assert (twice.value.code, expired.value.code) == ("device_code_not_pending",) * 2


@pytest.mark.parametrize("revoke", [False, True], ids=["expire", "revoke"])
def test_ending_an_accounts_refresh_tokens_refuses_their_next_refresh(revoke: bool) -> None:
    double = Double()
    with double.controls() as controls:
        controls.program_account(SUBJECT)
        with double.oauth() as client:
            rotated = client.refresh_token(double.url("/token"),
                                           refresh_token=double.sign_in()["refresh_token"],
                                           resource=double.writeback_endpoint)
        refresh_token, writeback = rotated["refresh_token"], rotated["access_token"]
        end = controls.revoke_refresh_tokens if revoke else controls.expire_refresh_tokens
        # The session's current token alone: the one the refresh superseded is not live.
        assert end(SUBJECT).ended == 1
        assert end(SUBJECT).ended == 0

    with double.oauth() as client, pytest.raises(ClientOAuthError) as refused:
        client.refresh_token(double.url("/token"), refresh_token=refresh_token)
    assert refused.value.error == "invalid_grant"
    # Revoking ends the access tokens issued under the grant; expiry leaves them
    # to their own lifetime.
    status = double.http.get("/writeback", headers={"Authorization": f"Bearer {writeback}"})
    assert status.status_code == (401 if revoke else 200)


def test_ending_the_refresh_tokens_of_an_account_never_programmed_is_refused() -> None:
    with Double().controls() as controls, pytest.raises(ControlError) as refused:
        controls.expire_refresh_tokens(SUBJECT)

    assert (refused.value.status, refused.value.code) == (404, "account_not_found")


def test_a_programmed_refusal_answers_the_endpoint_and_changes_nothing() -> None:
    """The account service answering its revocation 503 temporarily_unavailable."""

    double = Double()
    with double.controls() as controls:
        controls.program_account(SUBJECT)
        refresh_token = double.sign_in()["refresh_token"]
        controls.install_rule(Rule.model_validate({
            "rule_id": "revocation-down", "match": {"route": "revocation"},
            "refusal": {"status": 503, "code": "temporarily_unavailable"}}))

        with double.oauth() as client:
            answer = client.revoke_token(double.url("/revoke"), token=refresh_token)
        assert (answer.status_code, answer.json()["error"]) == (503, "temporarily_unavailable")
        assert [view.matched for view in controls.rules().rules] == [1]
        controls.delete_rule("revocation-down")

    assert claims_of(double.access_token(refresh_token))["sub"] == SUBJECT


def test_a_programmed_writeback_refusal_carries_its_bearer_challenge() -> None:
    double = Double()
    with double.controls() as controls:
        controls.install_rule(Rule.model_validate({
            "rule_id": "scope", "match": {"route": "writeback"},
            "refusal": {"status": 403, "code": "insufficient_scope"}}))

    answer = double.http.get("/writeback", headers={"Authorization": "Bearer t"})

    assert answer.status_code == 403
    assert answer.headers["www-authenticate"] == 'Bearer error="insufficient_scope"'


def test_the_status_reports_the_doubles_injected_time_and_no_contract_resource() -> None:
    double = Double()
    with double.controls() as controls:
        controls.set_time(T0 + 60)
        status = controls.status()

    assert (status.time.source, status.time.now, status.contracts) == ("injected", T0 + 60, {})
    assert double.form("/device_authorization", client_id="arkhai-market-cli").status_code == 200


def test_a_control_call_without_the_control_token_is_refused() -> None:
    with Double().controls(token="wrong") as controls, pytest.raises(ControlError) as refused:
        controls.program_account(SUBJECT)

    assert (refused.value.status, refused.value.code) == (401, "authentication_required")


def test_a_wall_time_double_serves_no_time_route() -> None:
    fixture = committed_fixture()
    http = TestClient(create_app(fixture, source=WallTime()), base_url=fixture.issuer)

    def forward(request: httpx.Request) -> httpx.Response:
        answer = http.request(request.method, str(request.url), headers=request.headers,
                              content=request.content)
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)

    with ControlClient(fixture.issuer, token=fixture.control_token,
                       transport=httpx.MockTransport(forward)) as controls, \
            pytest.raises(ControlError) as refused:
        controls.set_time(T0)

    assert (refused.value.status, refused.value.code) == (404, "invalid_request")
