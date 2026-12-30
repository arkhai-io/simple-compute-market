"""The registry's descriptor, a public operation answered signed, and the trust
bootstrap that reads it.

Application integration: the running registry, in process, through its client,
its startup run where a test shows what startup derives; the public operation's
refusals through raw requests carrying a public request's identity, which the
client never sends to a wrong path or method nor with signature fields; a
replayed answer through a transport that returns it.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import injected_time
import pytest
from market_authenticated_requests import REPLAY_TABLE
from market_core import RegistryDescriptor
from market_identity import (
    Ed25519Signer,
    RequestBinding,
    TrustedIdentitySet,
    VerificationCode,
    build_public_request,
    verify_market_response,
)
from market_deal_lifecycle.configuration import authorities_by_registry, dispute_config
from market_identity.fixtures.accounts import build_account_certificate, development_account_issuer
from sqlalchemy import text

from market_signed_http.fixtures.answer_check import rejection_test
from registry_client import (
    CertificateSource,
    RefusalError,
    Unverified,
    bootstrap_descriptor,
    bootstrap_descriptor_sync,
)
from core_registry.main import app, lifespan
from tests.integration.conftest import (
    DESCRIPTOR_OPERATION,
    DESCRIPTOR_PATH,
    answered,
    client_of,
    configure_startup,
    new_keyset_text,
    served,
)

# Reserved example identity, never production trust.
_RECOMMENDATION = {
    "interface": "example.dispute.v1",
    "origin": "https://dispute.example",
    "account": "acct_example",
    "record_key": "example-public-key",
    "params": {},
    "advertisement": {
        "mechanisms": ["example.payment.v1"],
        "minimum_dispute_window_seconds": 60,
        "minimum_case_hold_seconds": None,
    },
}


async def test_the_client_reads_authority_authenticated_descriptor(
    registry_client,
    registry_authority,
) -> None:
    descriptor = await registry_client.read_descriptor()

    assert isinstance(descriptor, RegistryDescriptor)
    assert descriptor.base_url == "http://test"
    assert descriptor.schema_identity.id == "compute.market"
    assert descriptor.authority.name == "test-registry"
    assert descriptor.authority.principals[0].identifier == (
        registry_authority.identity.identifier
    )
    assert "recommendedDisputeAuthorities" not in descriptor.to_wire()
    app.state.registry_descriptor = RegistryDescriptor.model_validate(
        descriptor.to_wire() | {"recommendedDisputeAuthorities": [_RECOMMENDATION]}
    )
    recommended = await registry_client.read_descriptor()
    assert recommended.recommended_dispute_authorities == [_RECOMMENDATION]
    reports = []
    recommendations = {"http://test": recommended.recommended_dispute_authorities}
    opted_in = authorities_by_registry(
        dispute_config({"use_registry_dispute_authorities": True}, role="buyer"),
        recommendations, role="buyer", report=reports.append,
    )
    assert opted_in["http://test"][0].authority.account == "acct_example"
    assert reports == []
    refused = authorities_by_registry(
        dispute_config({}, role="buyer"), recommendations,
        role="buyer", report=reports.append,
    )
    assert refused["http://test"] == ()
    assert "[[Dispute]]" in reports[-1]
    assert "use_registry_dispute_authorities = true" in reports[-1]
    seller = authorities_by_registry(
        dispute_config({}, role="seller"), {"http://test": []},
        role="seller", report=reports.append,
    )
    assert seller["http://test"] == ()
    assert "No dispute authority is available" in reports[-1]


async def test_startup_serves_each_recommendation_with_the_optional_keys_it_states(
    tmp_path, monkeypatch, registry_database, registry_authority
) -> None:
    stating = _RECOMMENDATION | {
        "account": "acct_other", "rule_system": "mechanical-only",
        "dispute_window_seconds": 1_296_000, "case_hold_max_seconds": 86_400,
    }
    configure_startup(
        tmp_path, monkeypatch, registry_database, registry_authority,
        registry_descriptor_recommended_dispute_authorities=[_RECOMMENDATION, stating],
    )

    async with lifespan(app):
        descriptor = await _bootstrapped()

    assert descriptor.recommended_dispute_authorities == [_RECOMMENDATION, stating]


async def test_startup_refuses_a_recommendation_a_role_s_configuration_would_refuse(
    tmp_path, monkeypatch, registry_database, registry_authority
) -> None:
    configure_startup(
        tmp_path, monkeypatch, registry_database, registry_authority,
        registry_descriptor_recommended_dispute_authorities=[_RECOMMENDATION | {"rule_system": "Mechanical Only"}],
    )

    with pytest.raises(ValueError, match="rule_system"):
        async with lifespan(app):
            pass


async def _bootstrapped() -> RegistryDescriptor:
    return await bootstrap_descriptor("http://test", allow_insecure_http=True, transport=served())


async def _read_with_a_certificate(authority: Ed25519Signer) -> int:
    """A seller's listing read carrying a certificate bound to its key; the status
    the registry answered, once verified."""

    caller = Ed25519Signer(bytes(range(32)))
    source = MagicMock(spec=CertificateSource)
    source.certificate.return_value = build_account_certificate(caller.identity, now=injected_time.now())
    async with client_of(caller, authority, certificates=source) as client:
        status, answer = await answered(client.list_listings_with_http_info())
    if status != 200:
        assert answer == {"code": "account_certificate_refused", "check": "issuer_not_trusted"}
    return status


# Each case's suite binding is the opposite of what it configures — the suite's
# registry bound with the issuer where startup is configured with none, and with
# none and an ungated descriptor where it is configured with the issuer and the
# gate — so only startup's own binding and descriptor can pass it.
@pytest.mark.parametrize(
    ("issuers", "gated", "account_issuers"),
    [((development_account_issuer(),), True, ()), ((), False, (development_account_issuer(),))],
    ids=["gated-trusting-an-issuer", "open-trusting-none"],
)
async def test_startup_binds_the_configured_issuers_and_states_them_and_the_gate(
    tmp_path, monkeypatch, registry_database, registry_authority, issuers, gated
) -> None:
    before = app.state.registry_descriptor.to_wire()
    assert before["accountIssuers"] != [entry.issuer for entry in issuers] or before["writeAdmission"]["gated"] != gated
    configure_startup(
        tmp_path, monkeypatch, registry_database, registry_authority, account_issuers=issuers, require_write_api_key=gated
    )

    async with lifespan(app):
        descriptor = await _bootstrapped()
        read = await _read_with_a_certificate(registry_authority)

    assert descriptor.to_wire()["accountIssuers"] == [entry.issuer for entry in issuers]
    assert descriptor.to_wire()["writeAdmission"] == {"gated": gated}
    assert read == (200 if issuers else 401)


@pytest.mark.parametrize(
    ("offered", "rfqs"),
    [
        (False, {"offered": False}),
        (
            True,
            {
                "offered": True,
                "retention": {"window_seconds": 2_592_000, "basis": "current_policy", "scope": "introduction_record"},
            },
        ),
    ],
    ids=["rfqs-off", "rfqs-on"],
)
async def test_startup_states_whether_the_registry_offers_rfqs(
    tmp_path, monkeypatch, registry_database, registry_authority, offered, rfqs
) -> None:
    # The introduction retention is left as configured by default: thirty days.
    configure_startup(
        tmp_path,
        monkeypatch,
        registry_database,
        registry_authority,
        rfqs_enabled=offered,
        introduction_custody_keyset=new_keyset_text(),
    )

    async with lifespan(app):
        descriptor = await _bootstrapped()

    assert descriptor.to_wire()["rfqs"] == rfqs
    assert descriptor.rfqs.offered is offered


def _descriptor(signer, *, base_url: str = "http://test", **fields) -> RegistryDescriptor:
    return RegistryDescriptor.model_validate(
        {
            "access": {"posture": "public"},
            "authority": {"name": "test-registry", "principals": [signer.identity.model_dump(mode="json")]},
            "baseUrl": base_url,
            "displayName": "Test Registry",
            "operatorIdentity": "test-operator",
            "schema": {"id": "compute.market", "version": "1"},
            "accountIssuers": [],
            "writeAdmission": {"gated": False},
            "rfqs": {"offered": False},
            **fields,
        }
    )


def _signed_by(response: httpx.Response, binding: RequestBinding, signer) -> bool:
    return verify_market_response(
        status=response.status_code,
        headers=response.headers,
        body=response.content,
        request=binding,
        expected_principals=TrustedIdentitySet(identities=(signer.identity,)),
        now=injected_time.now(),
        max_skew=300,
    ).verified


async def test_a_client_bootstraps_trust_from_the_descriptor_s_possession_proof() -> None:
    descriptor = await _bootstrapped()

    assert descriptor.authority.name == "test-registry"


def test_the_sync_form_bootstraps_the_same_descriptor(registry_authority) -> None:
    descriptor = bootstrap_descriptor_sync("http://test", allow_insecure_http=True, transport=served())

    assert descriptor.authority.principals[0].identifier == registry_authority.identity.identifier


async def test_a_bootstrap_refuses_an_answer_signed_outside_the_descriptor() -> None:
    app.state.registry_descriptor = _descriptor(Ed25519Signer(bytes(range(2, 34))), displayName="Impersonated")

    with pytest.raises(RefusalError, match=VerificationCode.WRONG_PRINCIPAL.value) as refused:
        await _bootstrapped()

    assert refused.value.unverified is Unverified.PROOF_FAILED


async def test_a_bootstrap_refuses_a_descriptor_claiming_another_base_url(registry_authority) -> None:
    app.state.registry_descriptor = _descriptor(registry_authority, base_url="https://registry.example")

    with pytest.raises(ValueError, match="names base URL https://registry.example, not http://test"):
        await _bootstrapped()


async def test_a_bootstrap_refuses_another_request_s_signed_answer() -> None:
    """A transport replaying a descriptor answered to an earlier request: its
    signature verifies, but binds another request ID than the bootstrap's."""

    class _Recording(httpx.AsyncBaseTransport):
        """Passes a request on, keeping its answer."""

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            self.recorded = await served().handle_async_request(request)
            return self.recorded

    class _Replaying(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            recorded = earlier.recorded
            return httpx.Response(recorded.status_code, headers=recorded.headers, content=recorded.content)

    earlier = _Recording()
    await bootstrap_descriptor("http://test", allow_insecure_http=True, transport=earlier)

    with pytest.raises(RefusalError, match=VerificationCode.INVALID_PROOF.value) as refused:
        await bootstrap_descriptor("http://test", allow_insecure_http=True, transport=_Replaying())

    assert refused.value.unverified is Unverified.PROOF_FAILED


async def test_the_descriptor_is_readable_without_the_read_key_a_gated_registry_requires(
    registry_client, registry_authority, monkeypatch
) -> None:
    monkeypatch.setattr("core_registry.config.settings.require_read_api_key", True)
    app.state.registry_descriptor = _descriptor(
        registry_authority,
        access={"posture": "key-gated", "acquisitionPointer": "https://registry.example/access"},
    )

    descriptor = await registry_client.read_descriptor()
    with pytest.raises(RefusalError) as gated:
        await registry_client.get_filter_spec()

    assert descriptor.access.posture == "key-gated"
    assert descriptor.access.acquisition_pointer == "https://registry.example/access"
    assert gated.value.status == 401


async def test_a_key_less_public_read_is_answered_signed_and_reserves_nothing(
    registry_client, db_session
) -> None:
    """A client carrying no key reads the descriptor twice, and verifies each
    answer against the registry's principal, bound to its request."""
    first = await registry_client.read_descriptor()
    again = await registry_client.read_descriptor()

    assert first == again
    assert db_session.execute(text(f"SELECT COUNT(*) FROM {REPLAY_TABLE}")).scalar() == 0


async def test_a_signed_request_to_the_public_read_is_refused_as_malformed(raw, registry_authority) -> None:
    """Rejection path: the client sends the descriptor read as its public
    operation, so this request is built by hand, its signature fields included;
    the refusal is signed over the identity it states."""

    public = build_public_request(method="GET", operation=DESCRIPTOR_OPERATION)
    headers = {**public.headers, "Signature-Input": 'market=();created=1', "Signature": "market=:AA==:"}
    response = await raw.request("GET", DESCRIPTOR_PATH, headers=headers, extensions=rejection_test(400))

    assert _signed_by(response, public.binding, registry_authority)


@pytest.mark.parametrize(
    ("method", "path", "status", "allow"),
    [
        ("GET", "/.well-known/arkhai/registry-descriptor.jsn", 404, None),
        ("POST", DESCRIPTOR_PATH, 405, "GET"),
    ],
)
async def test_a_public_request_no_route_serves_is_answered_signed(
    raw, registry_authority, method: str, path: str, status: int, allow: str | None
) -> None:
    """Rejection path: a public request to a mistyped path or with another method."""

    public = build_public_request(method=method, operation=DESCRIPTOR_OPERATION)
    response = await raw.request(
        method, path, headers=public.headers, extensions=rejection_test(status, "operation_not_served")
    )

    assert response.headers.get("allow") == allow
    assert _signed_by(response, public.binding, registry_authority)
