"""In-process registry integration fixtures with canonical marketplace signers.

Each test runs the registry's served application over its own database, built by
the registry's migration chain, with the admission core's replay store bound to
it through an engine of its own, as startup binds it.

Every test runs on SQLite and on PostgreSQL. The PostgreSQL variant carries the
``postgresql`` mark and runs against the server ``ARKHAI_TEST_POSTGRES_URL``
names. On either, a test's database is its own copy of one the chain migrated once
in the test process, and a PostgreSQL copy is dropped after the test. With the URL unset the variant is
skipped, and under ``POSTGRES_REQUIRED=1`` it fails instead, so the gate running
it (``make test-registry-postgres``) cannot pass on a skip. A test that reads
what only SQLite has -- its file, its pragmas, the v0.3.0 release's SQLite
fixture -- is marked ``sqlite_only`` with its reason, and has no PostgreSQL
variant.
"""

from __future__ import annotations

import base64
import os
import shutil
import uuid
from collections.abc import AsyncIterator, Awaitable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import injected_time
import pytest
import pytest_asyncio
from market_authenticated_requests import REPLAY_TABLE
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_introduction_custody import RetentionPolicy, load_keyset, retention_disclosure
from market_core import RegistryDescriptor
from market_identity import (
    AccountIssuer,
    Ed25519Signer,
    Eip191Signer,
    MarketRequest,
    TrustedIdentitySet,
    Signer,
    build_public_request,
    derive_resource,
    principal_text,
    sign_market_request,
)
from sqlalchemy import Engine, create_engine, inspect, make_url, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker
from tink import aead, json_proto_keyset_format, secret_key_access
from tink.testing import keyset_builder

from market_authenticated_requests import load_specification
from market_signed_http.fixtures.answer_check import AnswerCheck
from market_signed_http.operations import Operations, UnknownOperation
from registry_client import RefusalError, RegistryClient, bootstrap_descriptor, signed_client
from core_registry.api import admission
from core_registry.config import INTRODUCTION_CUSTODY_KEYSET_SETTING, settings
from core_registry.custody import open_registry_custody
from core_registry.db.database import close_issuance_database, get_db, open_issuance_database
from core_registry.db.migrations import migrate_database
from core_registry.main import app, create_application

MAKER_SECRET = bytes.fromhex(
    "5de4111afa1a4b94908f83103eb1f1706367c2e68ca870fc3fb9a804cdab365a"
)
TAKER_SECRET = bytes.fromhex(
    "7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6"
)
ED25519_SECRET = bytes(range(32))
MAKER_ADDRESS = "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc"
TAKER_ADDRESS = "0x90f79bf6eb2c4f870365e785982e1f101e93b906"
DESCRIPTOR_PATH = "/.well-known/arkhai/registry-descriptor.json"
SPECIFICATION = load_specification("core_registry")
DESCRIPTOR_OPERATION = next(
    operation.signed_operation for operation in SPECIFICATION.operations if operation.path == DESCRIPTOR_PATH
)
_OPERATIONS = Operations(SPECIFICATION.document, "http://test")

#: The registry serving every operation of its specification, as one offering RFQs under
#: injected time does. The suite's process starts with neither, so ``app``, the
#: application the registry's own composition root built, serves the rest alone. The two
#: share their state and their dependency overrides, so a fixture sets both.
full_app = create_application({"rfqs": True, "injected-time": True})
full_app.wrapped.state = app.state
full_app.wrapped.dependency_overrides = app.dependency_overrides


def served(application: Any = app) -> AnswerCheck:
    """The suite's connection to a served registry, which holds every answer to the
    registry's specification."""

    return AnswerCheck(httpx.ASGITransport(app=application), SPECIFICATION.document)


def new_keyset_text() -> str:
    """A fresh introduction custody keyset, one AES-256-GCM key, as the
    cleartext JSON its setting holds, built with Tink's own keyset builder as an
    operator builds one with Tinkey: a test never writes key material by hand."""

    builder = keyset_builder.new_keyset_builder()
    builder.set_primary_key(builder.add_new_key(aead.aead_key_templates.AES256_GCM))
    return json_proto_keyset_format.serialize(builder.keyset_handle(), secret_key_access.TOKEN)


def configure_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, registry_database: str, registry_authority, **overrides) -> None:
    """The registry's own startup configuration over the suite's migrated
    database, with its signer's credential in a file as a deployment mounts it."""

    credential = tmp_path / "credential"
    credential.write_text(base64.urlsafe_b64encode(bytes(range(1, 33))).rstrip(b"=").decode())
    for name, value in {
        "database_url": registry_database,
        "registry_authority_id": "test-registry",
        "registry_authority_scheme": "ed25519",
        "registry_authority_identifier": registry_authority.identity.identifier,
        "registry_authority_credential_file": str(credential),
        "registry_descriptor_base_url": "http://test",
        "registry_descriptor_display_name": "Test Registry",
        "registry_descriptor_operator_identity": "test-operator",
        "registry_descriptor_access_acquisition_pointer": None,
        "require_read_api_key": False,
        "bootstrap_api_key": None,
        "account_issuers": (),
        "require_write_api_key": False,
        "rfqs_enabled": False,
        "introduction_custody_keyset": None,
        **overrides,
    }.items():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def maker_signer() -> Eip191Signer:
    return Eip191Signer(MAKER_SECRET)


@pytest.fixture
def taker_signer() -> Eip191Signer:
    return Eip191Signer(TAKER_SECRET)


@pytest.fixture
def ed25519_signer() -> Ed25519Signer:
    return Ed25519Signer(ED25519_SECRET)


POSTGRES_URL = "ARKHAI_TEST_POSTGRES_URL"
POSTGRES_REQUIRED = "POSTGRES_REQUIRED"


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    """Run every test reaching a database on each dialect it can run on."""

    if "dialect" not in metafunc.fixturenames:
        return
    sqlite_only = metafunc.definition.get_closest_marker("sqlite_only")
    if sqlite_only is not None and not sqlite_only.kwargs.get("reason"):
        raise pytest.UsageError(f"{metafunc.definition.nodeid}: sqlite_only(reason=...) names why")
    dialects = [pytest.param("sqlite")]
    if sqlite_only is None:
        dialects.append(pytest.param("postgresql", marks=pytest.mark.postgresql))
    metafunc.parametrize("dialect", dialects, indirect=True)


@pytest.fixture
def dialect(request: pytest.FixtureRequest) -> str:
    """The database the test runs on: ``sqlite`` or ``postgresql``."""

    return request.param


class PostgresServer:
    """The PostgreSQL server the gate names, making a database per test."""

    def __init__(self, url: URL) -> None:
        self.url = url
        self.admin = create_engine(url, isolation_level="AUTOCOMMIT")
        self._template: str | None = None

    def _run(self, statement: str) -> None:
        with self.admin.connect() as connection:
            connection.exec_driver_sql(statement)

    def _render(self, name: str) -> str:
        return self.url.set(database=name).render_as_string(hide_password=False)

    def _migrated_template(self) -> str:
        if self._template is None:
            name = f"registry_template_{uuid.uuid4().hex}"
            self._run(f'CREATE DATABASE "{name}"')
            self._template = name
            migrate_database(self._render(name))
        return self._template

    @contextmanager
    def database(self, *, migrated: bool) -> Iterator[str]:
        """A database of the test's own, empty or copied from the migrated
        template, dropped once the test ends."""

        name = f"registry_{uuid.uuid4().hex}"
        template = f' TEMPLATE "{self._migrated_template()}"' if migrated else ""
        self._run(f'CREATE DATABASE "{name}"{template}')
        try:
            yield self._render(name)
        finally:
            self._run(f'DROP DATABASE "{name}" WITH (FORCE)')

    def close(self) -> None:
        if self._template is not None:
            self._run(f'DROP DATABASE "{self._template}" WITH (FORCE)')
        self.admin.dispose()


@pytest.fixture(scope="session")
def postgres_server() -> Iterator[PostgresServer]:
    server = os.environ.get(POSTGRES_URL)
    if not server:
        if os.environ.get(POSTGRES_REQUIRED) == "1":
            pytest.fail(f"{POSTGRES_URL} is unset, and {POSTGRES_REQUIRED}=1 refuses to skip the PostgreSQL variant")
        pytest.skip(f"{POSTGRES_URL} is unset")
    # The driver is the one the registry declares, named since SQLAlchemy's
    # default for a bare ``postgresql`` URL differs between its releases.
    made = PostgresServer(make_url(server).set(drivername="postgresql+psycopg2"))
    yield made
    made.close()


@pytest.fixture
def empty_database(dialect: str, tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[str]:
    """The URL of an empty database in the test's dialect, which nothing migrated."""

    if dialect == "sqlite":
        yield f"sqlite:///{tmp_path / 'empty-registry.db'}"
        return
    with request.getfixturevalue("postgres_server").database(migrated=False) as url:
        yield url


@pytest.fixture(scope="session")
def migrated_sqlite(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The SQLite file the migration chain built once, which tests copy and none opens."""

    path = tmp_path_factory.mktemp("registry-template") / "registry.db"
    migrate_database(f"sqlite:///{path}")
    assert [entry.name for entry in path.parent.iterdir()] == [path.name], (
        "the migrated database is not one file, so copying it would lose what the others hold"
    )
    return path


@pytest.fixture
def registry_database(dialect: str, tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[str]:
    """The URL of a database the registry's migration chain built."""

    if dialect == "sqlite":
        copy = shutil.copyfile(request.getfixturevalue("migrated_sqlite"), tmp_path / "served-registry.db")
        yield f"sqlite:///{copy}"
        return
    with request.getfixturevalue("postgres_server").database(migrated=True) as url:
        yield url


def database_snapshot(url: str):
    """A reader of every table's rows but the replay store's, each table's in a
    fixed order, read through SQLAlchemy so a snapshot is the same on either
    database: what a re-run route's exact retry must leave unchanged."""

    def snapshot() -> object:
        engine = create_engine(url)
        try:
            with engine.connect() as connection:
                names = sorted(set(inspect(connection).get_table_names()) - {REPLAY_TABLE})
                return {
                    name: sorted(
                        (tuple(row) for row in connection.execute(text(f'SELECT * FROM "{name}"'))), key=repr
                    )
                    for name in names
                }
        finally:
            engine.dispose()

    return snapshot


def database_engine(url: str) -> Engine:
    """An engine over ``url`` that sessions on several threads may share, as the
    served application's engine is."""

    if make_url(url).get_backend_name() == "sqlite":
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url)


@pytest.fixture
def db_engine(registry_database: str):
    engine = database_engine(registry_database)
    yield engine
    engine.dispose()


@pytest.fixture
def db_sessions(db_engine):
    return sessionmaker(autocommit=False, autoflush=False, bind=db_engine)


@pytest.fixture
def db_session(db_sessions):
    """A session for a test's own setup and inspection; each request the
    application serves opens and closes its own, as in production."""

    session = db_sessions()
    yield session
    session.close()


@pytest.fixture
def account_issuers() -> tuple[AccountIssuer, ...]:
    """The account issuers the registry is bound with: none, unless a test
    parametrizes or overrides this fixture, as startup binds the configured ones."""

    return ()


@pytest.fixture(autouse=True)
def registry_authority(monkeypatch, registry_database: str, account_issuers):
    signer = Ed25519Signer(bytes(range(1, 33)))
    replay_engine = create_engine(registry_database)
    admission.bind(signer=signer, store=sqlalchemy_replay_store(replay_engine), account_issuers=account_issuers)
    app.state.registry_descriptor = RegistryDescriptor.model_validate(
        {
            "access": {"posture": "public"},
            "authority": {
                "name": "test-registry",
                "principals": [signer.identity.model_dump(mode="json")],
            },
            "baseUrl": "http://test",
            "displayName": "Test Registry",
            "operatorIdentity": "test-operator",
            "schema": {"id": "compute.market", "version": "1"},
            "accountIssuers": [entry.issuer for entry in account_issuers],
            "writeAdmission": {"gated": False},
            "rfqs": {"offered": False},
        }
    )
    monkeypatch.setattr(
        "core_registry.config.settings.registry_authority_id",
        "test-registry",
    )
    yield signer
    del app.state.registry_descriptor
    replay_engine.dispose()


@pytest.fixture
def rfqs_offered(registry_authority, registry_database, tmp_path):
    """Compose introduction custody on the suite's database under a keyset of the
    test's own, and state the offer in the descriptor, as a registry started with
    ``REGISTRY_RFQS_ENABLED`` on does; ``full_app`` serves the RFQ operations. Custody
    is removed again after the test, and its loops are composed but not run on their
    timers: a test steps one through its lifecycle controls."""

    composed = app.state.registry_custody = open_registry_custody(
        registry_database,
        keyset=load_keyset(new_keyset_text(), setting=INTRODUCTION_CUSTODY_KEYSET_SETTING),
        retention_seconds=settings.introduction_retention_seconds,
        deadline_interval_seconds=settings.rfq_deadline_interval_seconds,
        rfq_retention_seconds=settings.rfq_retention_seconds,
    )
    app.state.registry_descriptor = RegistryDescriptor.model_validate(
        app.state.registry_descriptor.to_wire()
        | {
            "rfqs": {
                "offered": True,
                "retention": retention_disclosure(RetentionPolicy(window_seconds=settings.introduction_retention_seconds)),
            }
        }
    )
    yield composed
    composed.engine.dispose()
    # A test that starts the registry's own lifespan meanwhile replaces this
    # custody with the lifespan's, which removes its own when it stops.
    if getattr(app.state, "registry_custody", None) is composed:
        del app.state.registry_custody


def serve_requests_from(sessions: sessionmaker) -> None:
    """Give each request the application serves a session of ``sessions``, closed after it."""

    def override_get_db():
        session = sessions()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def serve_requests_from_the_test_database(db_sessions):
    serve_requests_from(db_sessions)
    yield
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture(autouse=True)
def serve_issuances_from_the_test_database(registry_database: str):
    """Open the engine of the key issuance routes and the exact-key revoke over
    the test's database, as startup opens it over the registry's, so those
    routes run on the served wiring: on SQLite a connection of each session's
    own to the database file, never the per-session connections the suite gives
    the other routes. Yields the engine opened."""

    yield open_issuance_database(registry_database)
    close_issuance_database()


#: The arguments of ``httpx.AsyncClient.request`` that its ``send`` takes.
_SENT_WITH = ("auth", "follow_redirects")


class RawClient(httpx.AsyncClient):
    """Sends a test's own request to a served registry, signed as a seller would sign it.

    For what the registry's client cannot build: ``unsigned`` sends the request as it is,
    and so is one whose headers already state a request identity. A public operation's
    request is sent as its client sends it, stating an identity and signing nothing.
    """

    def __init__(self, authority: Signer, application: Any = app) -> None:
        super().__init__(transport=served(application), base_url="http://test")
        self._audience = TrustedIdentitySet(identities=(authority.identity,))

    async def unsigned(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        return await super().request(method, url, **kwargs)

    async def request(self, method: str, url: Any, **kwargs: Any) -> httpx.Response:
        extensions = kwargs.pop("extensions", None) or {}
        given = self.build_request(
            method, url, **{name: value for name, value in kwargs.items() if name not in _SENT_WITH}
        )
        try:
            operation, path_values = _OPERATIONS.of(given)
        except UnknownOperation:
            operation = None
        body = given.read()
        query = given.url.query.decode()
        if operation is None or operation.signed_operation is None or "Market-Request-ID" in given.headers:
            identity = {}
        elif not operation.signs_request:
            identity = build_public_request(method=method, operation=operation.signed_operation).headers
        else:
            now = injected_time.now()
            identity = sign_market_request(
                signer=Ed25519Signer(ED25519_SECRET),
                request=MarketRequest(
                    method=operation.method,
                    role="seller",
                    operation=operation.signed_operation,
                    resource=operation.resource
                    and derive_resource(operation.resource, path_params=path_values, query=query, body=body),
                    request_id=uuid.uuid4().hex,
                    origin=now,
                ),
                body=body,
                created=now,
                query=f"?{query}" if query else "",
                audience=self._audience,
            ).headers
        given.headers.update(identity)
        given.extensions |= extensions
        return await self.send(given, **{name: value for name, value in kwargs.items() if name in _SENT_WITH})


@pytest_asyncio.fixture
async def raw(registry_authority) -> AsyncIterator[RawClient]:
    async with RawClient(registry_authority) as client:
        yield client


def client_of(
    signer: Signer, authority: Signer, *, role: str = "seller", application: Any = app, **options: Any
) -> RegistryClient:
    """The served registry's client, signing with ``signer`` in ``role`` and accepting the
    answers of ``authority``. ``options`` are the client's own."""

    return signed_client(
        "http://test",
        transport=served(application),
        signer=signer,
        role=role,
        trusted=TrustedIdentitySet(identities=(authority.identity,)),
        **options,
    )


def publication(
    listing_id: str,
    *,
    listing_resource: dict[str, Any],
    accepted_escrows: list[dict[str, Any]] | None = None,
    settlement_options: list[dict[str, Any]] | None = None,
    demands: list[dict[str, Any]] | None = None,
    max_duration_seconds: int | None = None,
    storefront_url: str = "",
    **terms: Any,
) -> dict[str, Any]:
    """The document a seller publishes a listing with. ``terms`` are its domain's own."""

    return {
        "listing_id": listing_id,
        "listing_resource": listing_resource,
        "accepted_escrows": accepted_escrows or [],
        "settlement_options": settlement_options or [],
        "demands": demands or [],
        "max_duration_seconds": max_duration_seconds,
        "storefront_url": storefront_url,
        **terms,
    }


async def read_listing(client: RegistryClient, listing_id: str) -> dict[str, Any]:
    """The listing as the registry serves it: its own fields beside the published ones."""

    return (await client.get_listing(listing_id)).listing.to_dict()


async def search_listings(client: RegistryClient, **search: Any) -> list[dict[str, Any]]:
    """The listings one page of a search returns, each as :func:`read_listing` gives it."""

    return [listing.to_dict() for listing in (await client.list_listings(**search)).items]


async def answered(call: Awaitable[Any]) -> tuple[int, Any]:
    """The status and body ``call`` was answered with, a refusal's included, where
    ``call`` is a client's ``_with_http_info`` form."""

    try:
        answer = await call
    except RefusalError as refusal:
        assert refusal.unverified is None, refusal
        return refusal.status, refusal.body
    return answer.status_code, None if answer.data is None else answer.data.to_dict()


@pytest_asyncio.fixture
async def registry_client(maker_signer, registry_authority) -> RegistryClient:
    async with client_of(maker_signer, registry_authority) as client:
        yield client


@pytest_asyncio.fixture
async def full_registry_client(maker_signer, registry_authority) -> RegistryClient:
    """The typed client of ``full_app``, the registry serving every operation."""

    async with client_of(maker_signer, registry_authority, application=full_app) as client:
        yield client


class Registry:
    """One served registry: its signer, which its descriptor names, and its
    database."""

    def __init__(self, signer: Ed25519Signer, database: str) -> None:
        self.signer = signer
        self.database = database
        self.authority = principal_text(signer.identity)

    def rows(self) -> dict[str, list[tuple]]:
        engine = create_engine(self.database)
        try:
            with engine.connect() as connection:
                return {
                    table: [
                        tuple(row)
                        for row in connection.execute(
                            text(f"SELECT * FROM {table} ORDER BY 1")
                        )
                    ]
                    for table in ("api_keys", "api_key_issuances")
                }
        finally:
            engine.dispose()


@pytest.fixture
def other_database(dialect: str, tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[str]:
    """A second registry's database, built by the chain."""
    if dialect == "sqlite":
        copy = shutil.copyfile(request.getfixturevalue("migrated_sqlite"), tmp_path / "other-registry.db")
        yield f"sqlite:///{copy}"
        return
    with request.getfixturevalue("postgres_server").database(migrated=True) as url:
        yield url


@pytest.fixture
def registry_pair(registry_authority, registry_database, other_database):
    """The suite's registry and a second of another authority, with a context
    manager under which the application serves one of them: its signer bound,
    its requests' sessions and its issuance engine opened over its own database,
    as its startup binds them, and its descriptor naming its principal. The
    suite's registry is served again once the test ends."""
    registries = (
        Registry(registry_authority, registry_database),
        Registry(Ed25519Signer(bytes(range(2, 34))), other_database),
    )
    descriptor = app.state.registry_descriptor
    engines = []

    @contextmanager
    def serving(registry: Registry):
        store_engine = create_engine(registry.database)
        request_engine = database_engine(registry.database)
        engines.extend((store_engine, request_engine))
        admission.bind(
            signer=registry.signer,
            store=sqlalchemy_replay_store(store_engine),
            account_issuers=(),
        )
        serve_requests_from(sessionmaker(autocommit=False, autoflush=False, bind=request_engine))
        open_issuance_database(registry.database)
        app.state.registry_descriptor = RegistryDescriptor.model_validate(
            descriptor.to_wire()
            | {
                "authority": {
                    "name": "test-registry",
                    "principals": [registry.signer.identity.model_dump(mode="json")],
                }
            }
        )
        yield

    yield registries, serving
    with serving(registries[0]):
        pass
    for engine in engines:
        engine.dispose()


async def signed_descriptor_principal() -> str:
    """The authority principal the served registry's descriptor names, read
    and verified as a caller reads it: signed by a key the descriptor names."""
    descriptor = await bootstrap_descriptor(
        "http://test", allow_insecure_http=True, transport=served()
    )
    (principal,) = descriptor.authority.principals
    named = principal.model_dump(mode="json")
    return f"{named['scheme']}:{named['identifier']}"


def _make_publisher(db_session, signer, storefront_url: str):
    from core_registry.db.models import Publisher, PublisherIdentity

    publisher = Publisher(storefront_url=storefront_url)
    publisher.identities.append(
        PublisherIdentity(
            scheme=signer.identity.scheme.value,
            identifier=signer.identity.identifier,
            status="primary",
        )
    )
    db_session.add(publisher)
    db_session.commit()
    db_session.refresh(publisher)
    return publisher


@pytest.fixture
def maker_publisher(db_session, maker_signer):
    return _make_publisher(db_session, maker_signer, "http://localhost:8001/")


@pytest.fixture
def taker_publisher(db_session, taker_signer):
    return _make_publisher(db_session, taker_signer, "http://localhost:8003/")


@pytest.fixture
def open_order(db_session, maker_publisher):
    from core_registry.db.models import Listing, OrderStatusEnum

    order = Listing(
        listing_id="integ-open-order-1",
        publisher_id=maker_publisher.publisher_id,
        listing_resource={
            "gpu_model": "A100",
            "region": "us-west",
            "quantity": 1,
            "sla": 99.0,
        },
        accepted_escrows=[
            {
                "chain_name": "anvil",
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "USDC"},
            }
        ],
        max_duration_seconds=3600,
        status=OrderStatusEnum.open,
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    return order


@pytest.fixture
def authenticated_open_order(db_session, maker_publisher):
    from core_registry.db.models import Listing, OrderStatusEnum

    order = Listing(
        listing_id="integ-auth-order-1",
        publisher_id=maker_publisher.publisher_id,
        listing_resource={
            "gpu_model": "A100",
            "region": "us-west",
            "quantity": 1,
            "sla": 99.0,
        },
        accepted_escrows=[
            {
                "chain_name": "anvil",
                "escrow_address": "0x" + "11" * 20,
                "literal_fields": {"token": "USDC"},
            }
        ],
        max_duration_seconds=3600,
        status=OrderStatusEnum.open,
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    return order
