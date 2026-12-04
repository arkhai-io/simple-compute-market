"""The account service's standard flows, as a public client meets them over the double's HTTP API.

The code grant with PKCE on a loopback redirect, refresh and revocation run
through Authlib's client. The device grant's requests and the writeback request,
and the metadata read, which Authlib does not make, are sent as raw HTTP: debt
under "No raw calls" (integration-tests.md) until the buyer's login client exists
to drive them. The
refusals here are rejection-path tests, one of each kind over HTTP, of requests a
standard client will not build; each asserts the OAuth or bearer error code with
the status, since the code is what the standards give a client to branch on, and
the service's unit suite holds every refusal. A certificate is verified by the
market's own verifier, at the double's time.
"""

from __future__ import annotations

import base64
from typing import Any

import pytest
from authlib.integrations.base_client.errors import OAuthError as ClientOAuthError

from account_lane_double.service import CERTIFICATE_SECONDS, DEVICE_GRANT, MARKET_RESOURCE
from market_identity import AccountIssuer, AccountView, Ed25519Signer, verify_account_certificate
from market_identity.fixtures.accounts import validate_account_certificate
from support import REDIRECT, SUBJECT, T0, VERIFIER, Double, challenge, claims_of, redirect_query


@pytest.fixture
def double() -> Double:
    double = Double()
    with double.controls() as controls:
        controls.program_account(SUBJECT)
    return double


def _issuer(double: Double) -> AccountIssuer:
    public = double.fixture.signing_key.as_dict(private=False)
    return AccountIssuer.model_validate({
        "issuer": double.fixture.issuer, "audience": MARKET_RESOURCE,
        "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": public["kid"], "x": public["x"]}]})


def _written_back(double: Double, refresh_token: str) -> dict[str, Any]:
    token = double.access_token(refresh_token, double.writeback_endpoint)
    answer = double.http.get("/writeback", headers={"Authorization": f"Bearer {token}"})
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def _signer(key: dict[str, str]) -> Ed25519Signer:
    return Ed25519Signer(base64.urlsafe_b64decode(key["d"] + "="))


def _authorize(double: Double, **overrides: str | None) -> Any:
    params = {"response_type": "code", "client_id": double.fixture.client_id,
              "redirect_uri": REDIRECT, "code_challenge": challenge(),
              "code_challenge_method": "S256", "state": "s-1"} | overrides
    return double.http.get("/authorize", params={k: v for k, v in params.items() if v is not None},
                           follow_redirects=False)


def _code(double: Double, **overrides: str | None) -> str:
    return redirect_query(_authorize(double, **overrides))["code"][0]


# --- the code grant ------------------------------------------------------------


def test_the_code_grant_yields_a_refresh_token_and_a_market_certificate_binding_the_key(
        double: Double) -> None:
    token = double.sign_in()

    key = _written_back(double, token["refresh_token"])["key"]
    signer = _signer(key)
    view = verify_account_certificate(token["access_token"], principal=signer.identity,
                                      issuers=[_issuer(double)], now=T0)
    assert isinstance(view, AccountView)
    assert (view.subject, view.expires_at) == (SUBJECT, T0 + CERTIFICATE_SECONDS)
    validate_account_certificate(token["access_token"], principal=signer.identity,
                                 issuer=double.fixture.issuer)
    assert (token["token_type"], token["expires_in"]) == ("Bearer", CERTIFICATE_SECONDS)


def test_the_browser_step_redirects_to_the_loopback_listener_with_the_code_and_state(
        double: Double) -> None:
    answer = _authorize(double)

    query = redirect_query(answer)
    assert answer.status_code == 302 and query["state"] == ["s-1"] and query["code"][0]


def test_an_authorization_naming_no_loopback_redirect_is_refused_in_place(double: Double) -> None:
    answer = _authorize(double, redirect_uri="https://attacker.example/callback")

    assert answer.status_code == 400 and "location" not in answer.headers
    assert answer.json()["error"] == "invalid_request"


def test_any_other_authorization_error_goes_back_to_the_redirect_with_the_state(
        double: Double) -> None:
    answer = _authorize(double, code_challenge_method="plain")

    query = redirect_query(answer)
    assert answer.status_code == 302
    assert (query["error"], query["state"]) == (["invalid_request"], ["s-1"]) and "code" not in query


def _exchange(double: Double, code: str, **overrides: str) -> Any:
    fields = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
              "client_id": double.fixture.client_id, "code_verifier": VERIFIER} | overrides
    return double.form("/token", **fields)


def test_a_code_exchange_with_another_verifier_is_refused_with_no_store(double: Double) -> None:
    answer = _exchange(double, _code(double), code_verifier="b" * 43)

    assert (answer.status_code, answer.json()["error"]) == (400, "invalid_grant")
    assert answer.headers["cache-control"] == "no-store"


# --- refresh and resource indicators ---------------------------------------------


def test_a_refresh_gives_an_access_token_for_each_resource(double: Double) -> None:
    refresh_token = double.sign_in()["refresh_token"]

    with double.oauth() as client:
        market = client.refresh_token(double.url("/token"), refresh_token=refresh_token,
                                      resource=MARKET_RESOURCE)
    writeback = _written_back(double, market["refresh_token"])
    assert claims_of(market["access_token"])["sub"] == writeback["sub"] == SUBJECT


def _refused_refresh(double: Double, refresh_token: str) -> str:
    with double.oauth() as client, pytest.raises(ClientOAuthError) as refused:
        client.refresh_token(double.url("/token"), refresh_token=refresh_token)
    return str(refused.value.error)


def test_a_refresh_rotates_and_a_superseded_token_within_the_grace_ends_nothing(
        double: Double) -> None:
    original = double.sign_in()["refresh_token"]
    endpoint = double.url("/token")
    with double.oauth() as client:
        first = client.refresh_token(endpoint, refresh_token=original)
    assert first["refresh_token"] != original

    assert _refused_refresh(double, original) == "invalid_grant"

    with double.controls() as controls:
        controls.set_time(T0 + double.fixture.refresh_reuse_grace_seconds + 1)
    with double.oauth() as client:
        second = client.refresh_token(endpoint, refresh_token=first["refresh_token"])
    assert claims_of(second["access_token"])["sub"] == SUBJECT


def test_a_superseded_token_past_the_grace_is_refused_and_revokes_the_session(
        double: Double) -> None:
    original = double.sign_in()["refresh_token"]
    with double.oauth() as client:
        current = client.refresh_token(double.url("/token"), refresh_token=original)

    with double.controls() as controls:
        controls.set_time(T0 + double.fixture.refresh_reuse_grace_seconds + 1)
    assert _refused_refresh(double, original) == "invalid_grant"
    assert _refused_refresh(double, current["refresh_token"]) == "invalid_grant"


def test_a_certificate_is_dated_by_the_doubles_time(double: Double) -> None:
    refresh_token = double.sign_in()["refresh_token"]
    with double.controls() as controls:
        controls.set_time(T0 + 7200)

    claims = claims_of(double.access_token(refresh_token))
    assert (claims["iat"], claims["exp"]) == (T0 + 7200, T0 + 7200 + CERTIFICATE_SECONDS)


def test_a_refresh_with_a_token_the_double_never_issued_is_refused(double: Double) -> None:
    with double.oauth() as client, pytest.raises(ClientOAuthError) as refused:
        client.refresh_token(double.url("/token"), refresh_token="not-issued")

    assert refused.value.error == "invalid_grant"


# --- the device grant ----------------------------------------------------------


def _device(double: Double) -> dict[str, Any]:
    answer = double.form("/device_authorization", client_id=double.fixture.client_id)
    assert answer.status_code == 200, answer.text
    body: dict[str, Any] = answer.json()
    return body


def _poll(double: Double, device_code: str) -> Any:
    return double.form("/token", grant_type=DEVICE_GRANT, device_code=device_code,
                       client_id=double.fixture.client_id)


def test_the_device_grant_is_pending_until_approved_then_yields_the_tokens(double: Double) -> None:
    device = _device(double)
    assert device["verification_uri"] == double.url("/device")
    assert (device["expires_in"], device["interval"]) == (600, 5)

    assert _poll(double, device["device_code"]).json()["error"] == "authorization_pending"
    with double.controls() as controls:
        assert controls.approve_device(device["user_code"]).subject == SUBJECT
    token = _poll(double, device["device_code"]).json()

    assert claims_of(token["access_token"])["sub"] == SUBJECT and token["refresh_token"]
    assert _poll(double, device["device_code"]).json()["error"] == "invalid_grant"


# --- writeback -------------------------------------------------------------------


def test_writeback_answers_the_accounts_key_with_no_store(double: Double) -> None:
    refresh_token = double.sign_in()["refresh_token"]
    token = double.access_token(refresh_token, double.writeback_endpoint)

    answer = double.http.get("/writeback", headers={"Authorization": f"Bearer {token}"})

    assert answer.headers["content-type"] == "application/json"
    assert answer.headers["cache-control"] == "no-store"
    body = answer.json()
    assert set(body) == {"format", "sub", "key"} and set(body["key"]) == {"kty", "crv", "x", "d"}
    assert _signer(body["key"]).identity.identifier == body["key"]["x"]


def test_a_writeback_request_with_no_token_is_challenged_naming_no_error(double: Double) -> None:
    answer = double.http.get("/writeback")

    assert answer.status_code == 401
    assert answer.headers["www-authenticate"] == "Bearer"
    assert "error" not in answer.json()


def test_a_market_certificate_at_the_writeback_endpoint_is_insufficient_scope(double: Double) -> None:
    certificate = double.sign_in()["access_token"]

    answer = double.http.get("/writeback", headers={"Authorization": f"Bearer {certificate}"})

    assert answer.status_code == 403
    assert answer.headers["www-authenticate"] == 'Bearer error="insufficient_scope"'


# --- revocation ------------------------------------------------------------------


def test_revoking_a_refresh_token_ends_it_and_its_writeback_tokens(double: Double) -> None:
    refresh_token = double.sign_in()["refresh_token"]
    writeback = double.access_token(refresh_token, double.writeback_endpoint)

    with double.oauth() as client:
        assert client.revoke_token(double.url("/revoke"), token=refresh_token,
                                   token_type_hint="refresh_token").status_code == 200
        with pytest.raises(ClientOAuthError):
            client.refresh_token(double.url("/token"), refresh_token=refresh_token)
    assert double.http.get("/writeback",
                           headers={"Authorization": f"Bearer {writeback}"}).status_code == 401


def test_revoking_a_token_already_invalid_answers_200(double: Double) -> None:
    with double.oauth() as client:
        answer = client.revoke_token(double.url("/revoke"), token="never-issued")

    assert (answer.status_code, answer.content) == (200, b"")


def test_a_revocation_from_another_client_is_refused(double: Double) -> None:
    answer = double.form("/revoke", token="t", client_id="another-client")

    assert (answer.status_code, answer.json()["error"]) == (401, "invalid_client")


def test_a_form_body_that_is_not_utf_8_is_refused(double: Double) -> None:
    answer = double.http.post("/revoke", content=b"token=\xff",
                              headers={"Content-Type": "application/x-www-form-urlencoded"})

    assert (answer.status_code, answer.json()["error"]) == (400, "invalid_request")


def test_a_form_endpoint_refuses_a_body_that_is_not_form_encoded(double: Double) -> None:
    answer = double.http.post("/token", json={"grant_type": "refresh_token"})

    assert (answer.status_code, answer.json()["error"]) == (400, "invalid_request")
