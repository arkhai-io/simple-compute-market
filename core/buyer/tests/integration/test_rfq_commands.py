"""The ``market rfq`` commands against the registry: a create refused by a gated
registry, and explained; and an RFQ answered, selected and its introduction read
by both of its pair.

Application integration: the registry's served application in process, over a
database its migration chain built, with its RFQ routes served as a registry
with RFQs on serves them. For the refusal, its write gate is on and the account
double's issuer pinned, and the buyer logs in through the account double; for
the introduction, the gate is open and introduction custody is composed over the
committed development keyset. The ``market`` command runs as the console script
runs it, its registry client built by the RFQ command module's factory over a
transport to that application, signing as the owner under ``buyer`` or as the
respondent under ``seller``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import injected_time
import pytest
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_config.config_loader import set_user_config_path
from market_core import (
    MARKET_DOMAIN_CONTRACT_VERSION,
    DomainCapability,
    DomainIdentity,
    ImmutableBuyerCapability,
    ImmutableCodecCapability,
    MarketDomainContract,
    RegistryDescriptor,
)
from market_identity import AccountIssuer, Ed25519Signer, TrustedIdentitySet
from registry_client import SyncRegistryClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.testclient import TestClient
from typer.testing import CliRunner

from account_double import (
    FIXTURE,
    T0,
    AccountDouble,
    MemoryKeyring,
    login_client,
    profile_service,
    state_environ,
)
import core_buyer.cli as cli
import core_buyer.rfq_cli as rfq_cli
from core_buyer.account_certificates import registry_certificates
from core_buyer.account_login import AccountLogin, CredentialChoice
from core_registry.api import admission
from core_registry.api.rfq_routes import router as rfq_router
from core_registry.config import load_settings
from core_registry.config import settings as registry_settings
from core_registry.custody import open_registry_custody
from core_registry.db.database import get_db
from core_registry.db.migrations import migrate_database
from core_registry.db.models import Rfq
from core_registry.main import api, app

_URL = "http://registry.test"
#: The secret profile carrying the registry's public development keyset, never
#: for a public network.
_KEYSET_PROFILE = Path(__file__).resolve().parents[4] / "dev-env" / "registry" / "config-introduction-custody.env"
_OWNER = Ed25519Signer(bytes(range(40, 72)))
_RESPONDENT = Ed25519Signer(bytes(range(120, 152)))
_RETENTION = {"window_seconds": 2_592_000, "basis": "reveal", "scope": "contacts"}
_REGISTRY = Ed25519Signer(bytes(range(1, 33)))
_DOUBLE_ISSUER = AccountIssuer.model_validate({
    "issuer": FIXTURE.issuer,
    "audience": "urn:arkhai:market",
    "keys": [{"kty": "OKP", "crv": "Ed25519",
              "kid": FIXTURE.signing_key.as_dict(private=False)["kid"],
              "x": FIXTURE.signing_key.as_dict(private=False)["x"]}],
})


class _Served(httpx.BaseTransport):
    """The registry's served application, reached as a buyer's synchronous
    client reaches a registry."""

    def __init__(self) -> None:
        self._client = TestClient(app, base_url=_URL)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        answer = self._client.request(
            request.method, str(request.url), headers=request.headers, content=request.read()
        )
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)


@pytest.fixture
def double() -> Iterator[AccountDouble]:
    """The double, its time installed as the process's, which the registry reads
    too, as a lane shares one time."""

    double = AccountDouble()
    before = injected_time.installed()
    injected_time.install(double.time)
    yield double
    injected_time.install(before)


@pytest.fixture
def gated_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sessionmaker]:
    """The registry composed as startup composes it with RFQs on, its write gate
    on and the double's issuer pinned; answers a session factory on its database."""

    url = f"sqlite:///{tmp_path / 'registry.db'}"
    migrate_database(url)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def served_session():
        session = sessions()
        try:
            yield session
        finally:
            session.close()

    admission.bind(signer=_REGISTRY, store=sqlalchemy_replay_store(engine), account_issuers=(_DOUBLE_ISSUER,))
    monkeypatch.setattr(registry_settings, "require_write_api_key", True)
    monkeypatch.setattr(registry_settings, "registry_authority_id", "test-registry")
    api.dependency_overrides[get_db] = served_session
    served_routes = list(api.router.routes)
    api.include_router(rfq_router)
    api.state.registry_descriptor = RegistryDescriptor.model_validate({
        "access": {"posture": "public"},
        "authority": {"name": "test-registry", "principals": [_REGISTRY.identity.model_dump(mode="json")]},
        "baseUrl": _URL,
        "displayName": "Gated registry",
        "operatorIdentity": "test-operator",
        "schema": {"id": "compute.market", "version": "10"},
        "accountIssuers": [FIXTURE.issuer],
        "writeAdmission": {"gated": True},
        "rfqs": {"offered": True, "retention": {"window_seconds": 2_592_000, "basis": "reveal", "scope": "contacts"}},
    })
    yield sessions
    del api.state.registry_descriptor
    api.router.routes[:] = served_routes
    api.dependency_overrides.pop(get_db, None)
    engine.dispose()


def _development_keyset(monkeypatch: pytest.MonkeyPatch):
    """The registry's development keyset, as a registry offering RFQs loads it
    from the committed secret profile its stacks layer."""
    monkeypatch.setenv("REGISTRY_RFQS_ENABLED", "true")
    return load_settings(
        {"CONFIG_DIRECTORY": str(_KEYSET_PROFILE.parent), "ACTIVE_PROFILES": "introduction-custody"}
    ).custody_keyset()


@pytest.fixture
def open_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The registry composed with RFQs on and introduction custody over the
    development keyset, its write gate open."""

    url = f"sqlite:///{tmp_path / 'registry.db'}"
    migrate_database(url)
    engine = create_engine(url, connect_args={"check_same_thread": False})
    sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def served_session():
        session = sessions()
        try:
            yield session
        finally:
            session.close()

    admission.bind(signer=_REGISTRY, store=sqlalchemy_replay_store(engine), account_issuers=())
    monkeypatch.setattr(registry_settings, "require_write_api_key", False)
    monkeypatch.setattr(registry_settings, "registry_authority_id", "test-registry")
    api.dependency_overrides[get_db] = served_session
    served_routes = list(api.router.routes)
    api.include_router(rfq_router)
    custody = api.state.registry_custody = open_registry_custody(
        url,
        keyset=_development_keyset(monkeypatch),
        retention_seconds=_RETENTION["window_seconds"],
        deadline_interval_seconds=300,
        rfq_retention_seconds=7_776_000,
    )
    api.state.registry_descriptor = RegistryDescriptor.model_validate({
        "access": {"posture": "public"},
        "authority": {"name": "test-registry", "principals": [_REGISTRY.identity.model_dump(mode="json")]},
        "baseUrl": _URL,
        "displayName": "Open registry",
        "operatorIdentity": "test-operator",
        "schema": {"id": "compute.market", "version": "10"},
        "accountIssuers": [],
        "writeAdmission": {"gated": False},
        "rfqs": {"offered": True, "retention": _RETENTION},
    })
    yield
    del api.state.registry_descriptor
    del api.state.registry_custody
    custody.engine.dispose()
    api.router.routes[:] = served_routes
    api.dependency_overrides.pop(get_db, None)
    engine.dispose()


def _compute_domain() -> MarketDomainContract:
    def normalize(value):
        return value

    return MarketDomainContract(
        identity=DomainIdentity("compute.example"),
        contract_version=MARKET_DOMAIN_CONTRACT_VERSION,
        codecs=ImmutableCodecCapability(
            normalize_listing=normalize, normalize_message=normalize, normalize_terms=normalize,
            normalize_materialization=normalize, normalize_receipt=normalize, normalize_result=normalize,
        ),
        declared_capabilities=frozenset({DomainCapability.BUYER}),
        buyer=ImmutableBuyerCapability(
            identity_injection_contract="core.resolved-buyer-identity.v1",
            register_commands=lambda app: None,
            build_provision_terms=lambda **kwargs: kwargs,
            select_policy=lambda: object(),
            decode_result=normalize,
            listing_schema_ids=frozenset({"compute.market"}),
        ),
    )


def test_a_create_refused_for_want_of_a_grant_is_explained_naming_the_issuer_and_market_login(
    tmp_path: Path,
    memory_keyring: MemoryKeyring,
    double: AccountDouble,
    gated_registry: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    AccountLogin(login_client(double), profile_service(tmp_path), environ=state_environ(tmp_path)).login(
        profile_name=None, device=False, credential=CredentialChoice.KEYRING,
        credential_file=None, show=lambda _message: None,
    )
    # An hour on, the certificate the login cached has expired, and the issuer
    # cannot be reached for another: the profile's account has no certificate.
    with double.controls() as controls:
        controls.set_time(T0 + 3600)

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    double.substitutes["/.well-known/oauth-authorization-server"] = unreachable
    monkeypatch.setattr(cli, "_profile_service", lambda: profile_service(tmp_path))
    monkeypatch.setattr(cli, "_state_environment", lambda: state_environ(tmp_path))
    monkeypatch.setattr(cli, "_account_service_client", lambda _settings: login_client(double))
    _, signer = profile_service(tmp_path).resolve_fresh_signer()

    def client(certificates=None) -> SyncRegistryClient:
        return SyncRegistryClient(
            _URL, signer=signer, caller_role="buyer",
            expected_registries=TrustedIdentitySet(identities=(_REGISTRY.identity,)),
            registry_authority="test-registry", transport=_Served(), certificates=certificates,
        )

    monkeypatch.setattr(rfq_cli, "registry_urls", lambda: [_URL])
    monkeypatch.setattr(
        rfq_cli,
        "registry_client",
        lambda url, role="buyer": client(
            registry_certificates(url, read_descriptor=lambda: client().get_registry_descriptor())
        ),
    )
    config = tmp_path / "buyer.toml"
    config.write_text("", encoding="utf-8")

    try:
        result = CliRunner().invoke(
            cli.build_app(domains=[_compute_domain()]),
            ["--config", str(config), "rfq", "create", "--node-count", "4"],
        )
    finally:
        set_user_config_path(None)
        injected_time.install(double.time)

    assert result.exit_code == 1, result.output
    assert "write_key or account" in result.output
    assert FIXTURE.issuer in result.output and "market login" in result.output
    with gated_registry() as session:
        assert session.query(Rfq).count() == 0


def test_an_rfq_is_answered_selected_and_its_introduction_read_by_both_of_its_pair(
    tmp_path: Path, open_registry: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def client(url: str, role: str = "buyer") -> SyncRegistryClient:
        return SyncRegistryClient(
            url, signer=_OWNER if role == "buyer" else _RESPONDENT, caller_role=role,
            expected_registries=TrustedIdentitySet(identities=(_REGISTRY.identity,)),
            registry_authority="test-registry", transport=_Served(),
        )

    monkeypatch.setattr(rfq_cli, "registry_urls", lambda: [_URL])
    monkeypatch.setattr(rfq_cli, "registry_client", client)
    config = tmp_path / "buyer.toml"
    config.write_text("", encoding="utf-8")
    buyer_contact, seller_contact = tmp_path / "buyer-contact.json", tmp_path / "seller-contact.json"
    buyer_contact.write_text('{"email": "buyer@buyer.example.test"}', encoding="utf-8")
    seller_contact.write_text('{"email": "capacity@seller.example.test"}', encoding="utf-8")
    app = cli.build_app(domains=[_compute_domain()])

    def market(*arguments: str) -> dict:
        result = CliRunner().invoke(app, ["--config", str(config), "rfq", *arguments])
        assert result.exit_code == 0, result.output
        return json.loads(result.stdout)

    try:
        created = market("create", "--node-count", "4")
        responded = market(
            "respond", created["rfq_id"], "--node-count", "2", "--counterparty", created["buyer_reference"],
            "--contact-file", str(seller_contact), "--consent", "--json",
        )
        selected = market(
            "select", created["rfq_id"], "--counterparty", responded["respondent_reference"],
            "--contact-file", str(buyer_contact), "--consent", "--json",
        )
        by_respondent = market("introduction", "show", selected["introduction_id"], "--role", "seller", "--json")
        by_owner = market("introduction", "show", selected["introduction_id"], "--json")
    finally:
        set_user_config_path(None)

    assert (responded["state"], responded["node_count"]) == ("pending", 2)
    assert selected["state"] == "selected"
    assert by_respondent["counterparty_contact"] == {"email": "buyer@buyer.example.test"}
    assert by_owner["counterparty_contact"] == {"email": "capacity@seller.example.test"}
    assert by_owner["retention"] == _RETENTION
