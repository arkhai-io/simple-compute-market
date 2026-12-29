"""The registry's served application in process, as two registries a storefront publishes to.

Each registry is the application ``core_registry.main`` serves, over a
disposable SQLite database and replay store of its own that the registry's
migration chain built. The storefront reaches it through its real
multi-registry client and an in-process transport, and a buyer reads it through
the registry client, which verifies the registry's signature on every answer.

The served application is one object per process, so the transport names, for
each request, the registry it was sent to, and the application's database
session and replay store follow that name. The registry's lifespan is not run:
the harness binds what startup binds.

A test can make either registry unreachable to the storefront, lose its answer
to a write it has applied, or hold a write at an event, before or after
applying it. A buyer's reads pass none of these.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import contextvars
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import injected_time
from core_storefront import multi_registry_client
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_identity import (
    Identity,
    Signer,
    TrustedIdentitySet,
    verify_request_evidence,
)
from registry_client import RegistryClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Importing the registry's application installs the registry's own time source;
# the process's source is put back, so the registry reads the time the
# storefront under test reads.
_process_time_source = injected_time.installed()
from core_registry.api import admission
from core_registry.api.filter_spec import get_loaded_spec
from core_registry.config import settings as registry_settings
from core_registry.db.database import get_db
from core_registry.db.migrations import migrate_database
from core_registry.main import api, app
from core_registry.registry_descriptor import build_registry_descriptor

injected_time.install(_process_time_source)

_AUTHORITY = "test-registry"
_DESCRIPTOR_PATH = "/.well-known/arkhai/registry-descriptor.json"
_WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: The registry the request being served was sent to.
_serving: contextvars.ContextVar["Registry"] = contextvars.ContextVar("serving_registry")


def signed_terms(listing: Any, publisher: Identity) -> dict[str, Any]:
    """What the seller signed for a listing as a registry serves it: its
    publication, each field a later signed update changed taken from that
    update. Every signature is verified against ``publisher``, the seller the
    reader expects."""

    def signed(evidence: dict[str, Any], operation: str) -> dict[str, Any]:
        body = base64.b64decode(evidence["body_base64"])
        verified = verify_request_evidence(
            evidence["request"],
            body=body,
            trusted=TrustedIdentitySet(identities=(publisher,)),
            expected_operation=operation,
        )
        assert verified.evidence is not None, verified.code
        return json.loads(body)

    terms = signed(listing.publication, "listing.publish")
    for field, evidence in listing.updates.items():
        terms[field] = signed(evidence, "listing.update")[field]
    return terms


class Hold:
    """One write held at a registry. ``arrived`` is set once the write reaches
    the hold, and it goes on once ``release`` is set."""

    def __init__(self, *, after_applying: bool) -> None:
        self.after_applying = after_applying
        self.arrived = asyncio.Event()
        self.release = asyncio.Event()

    async def wait(self) -> None:
        self.arrived.set()
        await self.release.wait()


class Registry:
    """One registry: its database, and what a test makes of the storefront's
    requests to it."""

    def __init__(self, url: str, directory: Path, signer: Signer) -> None:
        self.url = url
        database = f"sqlite:///{directory / (httpx.URL(url).host + '.db')}"
        migrate_database(database)
        self._engine = create_engine(database, connect_args={"check_same_thread": False})
        self._replay_engine = create_engine(database)
        self.sessions = sessionmaker(autocommit=False, autoflush=False, bind=self._engine)
        self.replay = sqlalchemy_replay_store(self._replay_engine)
        self.descriptor = build_registry_descriptor(
            base_url=url,
            display_name="Test Registry",
            operator_identity="test-operator",
            authority_name=_AUTHORITY,
            authority_principal=signer.identity,
            filter_spec=get_loaded_spec(),
            require_read_api_key=False,
            acquisition_pointer=None,
            account_issuers=(),
            require_write_api_key=False,
            rfqs_enabled=False,
            introduction_retention_seconds=registry_settings.introduction_retention_seconds,
        )
        #: Every request the storefront sends is refused a connection.
        self.down = False
        #: The registry applies each write and the storefront gets no answer.
        self.lose_answers = False
        #: ``(method, path, status)`` of each write of the storefront's this
        #: registry applied or refused, in order.
        self.writes: list[tuple[str, str, int]] = []
        self._hold: Hold | None = None

    def hold_next_write(self, *, after_applying: bool = False) -> Hold:
        self._hold = Hold(after_applying=after_applying)
        return self._hold

    def take_hold(self) -> Hold | None:
        hold, self._hold = self._hold, None
        return hold

    def close(self) -> None:
        self._engine.dispose()
        self._replay_engine.dispose()


class _ServedReplayStore:
    """The replay store of the registry the request was sent to."""

    def __getattr__(self, step: str) -> Any:
        return getattr(_serving.get().replay, step)


def _served_session():
    db = _serving.get().sessions()
    try:
        yield db
    finally:
        db.close()


class _Transport(httpx.AsyncBaseTransport):
    def __init__(self, registry: Registry, descriptor_lock: asyncio.Lock, *, faults: bool) -> None:
        self._registry = registry
        self._descriptor_lock = descriptor_lock
        self._faults = faults
        self._app = httpx.ASGITransport(app=app)

    async def _serve(self, request: httpx.Request) -> httpx.Response:
        token = _serving.set(self._registry)
        try:
            if request.url.path == _DESCRIPTOR_PATH:
                # The application holds one descriptor, so one is served at a time.
                async with self._descriptor_lock:
                    api.state.registry_descriptor = self._registry.descriptor
                    return await self._app.handle_async_request(request)
            return await self._app.handle_async_request(request)
        finally:
            _serving.reset(token)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not self._faults:
            return await self._serve(request)
        registry = self._registry
        if registry.down:
            raise httpx.ConnectError("connection refused", request=request)
        if request.method not in _WRITES:
            return await self._serve(request)
        hold = registry.take_hold()
        if hold is not None and not hold.after_applying:
            await hold.wait()
        response = await self._serve(request)
        registry.writes.append((request.method, request.url.path, response.status_code))
        if hold is not None and hold.after_applying:
            await hold.wait()
        if registry.lose_answers:
            raise httpx.ReadError("the answer was lost", request=request)
        return response


class Registries:
    """The registries, the storefront's way to them, and a buyer's."""

    def __init__(self, registries: list[Registry], signer: Signer, buyer: Signer) -> None:
        self._by_url = {registry.url: registry for registry in registries}
        self._signer = signer
        self._buyer = buyer
        self._descriptor_lock = asyncio.Lock()

    def __getitem__(self, url: str) -> Registry:
        return self._by_url[url]

    @property
    def urls(self) -> tuple[str, ...]:
        return tuple(self._by_url)

    def authorities(self) -> dict[str, dict[str, Any]]:
        """``[registry.authorities]`` pinning every registry."""
        principal = self._signer.identity.model_dump(mode="json")
        return {url: {"authority": _AUTHORITY, "principals": [principal]} for url in self.urls}

    def storefront_client(self, url: str, **configured: Any) -> RegistryClient:
        """One registry's client as the storefront's multi-registry client
        builds it, over the in-process transport."""
        transport = _Transport(self[url], self._descriptor_lock, faults=True)
        return RegistryClient(url, transport=transport, **configured)

    def multi_registry_client(self) -> Callable[..., Any]:
        """The storefront's real multi-registry client, reaching these registries."""
        real = multi_registry_client.MultiRegistryClient

        def build(urls, **configured):
            return real(urls, client_factory=self.storefront_client, **configured)

        return build

    def buyer(self, url: str) -> RegistryClient:
        return RegistryClient(
            url,
            signer=self._buyer,
            caller_role="buyer",
            expected_registries=TrustedIdentitySet(identities=(self._signer.identity,)),
            registry_authority=_AUTHORITY,
            transport=_Transport(self[url], self._descriptor_lock, faults=False),
        )

    async def listings(self, url: str, *, status: str = "open") -> dict[str, Any]:
        """The listings a buyer reads at ``url``, by listing ID."""
        async with self.buyer(url) as client:
            page = await client.list_listings(status=status, limit=200)
        return {str(listing.id): listing for listing in page.listings}


@contextlib.contextmanager
def served_registries(
    directory: Path, urls: tuple[str, ...], *, signer: Signer, buyer: Signer
) -> Iterator[Registries]:
    """Serve one registry at each of ``urls``, each over its own database under
    ``directory``, all signing as ``signer``.

    A second use over one directory reopens its databases, which is how a test
    restarts a storefront beside registries that stayed up.
    """
    home = directory / "registries"
    home.mkdir(exist_ok=True)
    registries = [Registry(url, home, signer) for url in urls]
    previous_settings = {
        name: getattr(registry_settings, name)
        for name in (
            "registry_authority_id",
            "require_read_api_key",
            "require_write_api_key",
            "account_issuers",
        )
    }
    registry_settings.registry_authority_id = _AUTHORITY
    registry_settings.require_read_api_key = False
    registry_settings.require_write_api_key = False
    registry_settings.account_issuers = ()
    previous_binding = dict(vars(admission._bound))
    previous_descriptor = getattr(api.state, "registry_descriptor", None)
    admission.bind(signer=signer, store=_ServedReplayStore(), account_issuers=())
    api.dependency_overrides[get_db] = _served_session
    try:
        yield Registries(registries, signer, buyer)
    finally:
        api.dependency_overrides.pop(get_db, None)
        vars(admission._bound).update(previous_binding)
        api.state.registry_descriptor = previous_descriptor
        for name, value in previous_settings.items():
            setattr(registry_settings, name, value)
        for registry in registries:
            registry.close()
