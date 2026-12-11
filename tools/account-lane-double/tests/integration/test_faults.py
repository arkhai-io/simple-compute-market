"""An unreachable account service, and a lost answer, as a client meets them over a real server.

The app runs under uvicorn on loopback, plain HTTP, since a transport fault is a
server closing its connection mid-response, which an in-process transport cannot
do. An *unavailable* rule makes every endpoint unreachable, revocation and
refresh among them, while the controls and the health route keep answering; a
*drop after commit* rule lets a revocation take effect and loses its answer.
"""

from __future__ import annotations

import httpx
import pytest
from authlib.integrations.base_client.errors import OAuthError as ClientOAuthError
from authlib.integrations.httpx_client import OAuth2Client

from lane_double_controls import ControlClient, Rule
from loopback import serving
from support import SUBJECT, Double


def _client() -> OAuth2Client:
    return OAuth2Client(client_id="arkhai-market-cli", token_endpoint_auth_method="none",
                        revocation_endpoint_auth_method="none")


def test_an_unavailable_double_answers_no_endpoint_while_its_controls_answer() -> None:
    double = Double()
    with serving(double.app) as origin, \
            ControlClient(origin, token=double.fixture.control_token) as controls, \
            _client() as client:
        controls.program_account(SUBJECT)
        controls.install_rule(Rule.model_validate(
            {"rule_id": "down", "match": {}, "unavailable": True}))

        with pytest.raises(httpx.RemoteProtocolError):
            client.revoke_token(f"{origin}/revoke", token="t")
        with pytest.raises(httpx.RemoteProtocolError):
            client.refresh_token(f"{origin}/token", refresh_token="t")
        # The health route is an orchestrator's probe, which no client under test calls.
        assert httpx.get(f"{origin}/health").json() == {"status": "ok"}
        assert [view.matched for view in controls.rules().rules] == [2]

        controls.delete_rule("down")
        assert client.revoke_token(f"{origin}/revoke", token="t").status_code == 200


def test_a_revocation_whose_answer_is_lost_has_still_revoked_the_token() -> None:
    double = Double()
    with serving(double.app) as origin, \
            ControlClient(origin, token=double.fixture.control_token) as controls, \
            _client() as client:
        controls.program_account(SUBJECT)
        refresh_token = double.sign_in()["refresh_token"]
        controls.install_rule(Rule.model_validate({
            "rule_id": "lost", "match": {"route": "revocation"},
            "drop_response_after_commit": True}))

        with pytest.raises(httpx.RemoteProtocolError):
            client.revoke_token(f"{origin}/revoke", token=refresh_token)
        with pytest.raises(ClientOAuthError) as refused:
            client.refresh_token(f"{origin}/token", refresh_token=refresh_token)
        assert refused.value.error == "invalid_grant"
        controls.delete_rule("lost")
        # Revoking again is safe: the token is already invalid.
        assert client.revoke_token(f"{origin}/revoke", token=refresh_token).status_code == 200
