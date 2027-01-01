"""The registry write-key check against the composed registry.

Library integration: ``check_registry_write`` presents each key through the
production client ``seller_registry_clients`` builds, signed as the storefront,
to the registry's served application in process, over a SQLite database its
migration chain built, with its admission core bound as startup binds it and
its earlier binding restored after each case. The cases against the composed
registry run with it requiring write keys and with it not, since the check
judges the key either way: a write key granted; an unknown, a revoked and a read
key each refused definitively, by the code the registry states; and the
registry's admission refusing the request itself — a signature that does not
verify, a request that reaches the registry long after it was signed (401) and a
role the route does not admit (403) — each reported failed
and not definitive, saying nothing about the key. The check route not served,
as by a registry older than it, runs once, since that registry reads no
write-key mode: the same admission core over the listing validation route
alone, answering the admission core's signed 404, reported not run naming the
registry. The keys are minted and revoked through the registry's administrator
key routes. That the check writes nothing at the registry is the registry's own
suite's to show.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import injected_time
import pytest
from fastapi import FastAPI
from injected_time import InjectedTime
from market_authenticated_requests import Unauthenticated, install
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_identity import Ed25519Signer, TrustedIdentitySet
from registry_client import SyncRegistryClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.testclient import TestClient

from core_registry.api import admission
from core_registry.api.validate_routes import router as validate_router
from core_registry.config import settings as registry_settings
from core_registry.db.database import (
    close_issuance_database,
    get_db,
    open_issuance_database,
)
from core_registry.db.migrations import migrate_database
from core_registry.main import api, app
from core_storefront.connection.checks import (
    KEY_NOT_WRITE_SCOPED,
    KEY_REFUSED,
    OK,
    REFUSED,
    REGISTRY_CHECK_UNAVAILABLE,
)
from core_storefront.connection.registry_write import (
    check_registry_write,
    seller_registry_clients,
)
from core_storefront.multi_registry_client import RegistryAuthorityTrust

URL = "http://registry.test"
#: The administrator key the key routes take; a development fixture, never a
#: deployment's key.
ADMIN_KEY = "admin-token"
# Development fixtures; never used on a public network.
REGISTRY = Ed25519Signer(bytes(range(1, 33)))
STOREFRONT = Ed25519Signer(bytes(range(40, 72)))
TRUST = RegistryAuthorityTrust(
    authority="test-registry",
    principals=TrustedIdentitySet(identities=(REGISTRY.identity,)),
)


class _Served(httpx.BaseTransport):
    """The registry's served application, reached as the storefront's
    synchronous client reaches a registry."""

    def __init__(self, served=app) -> None:
        self.client = TestClient(served, base_url=URL)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        answer = self.client.request(
            request.method, str(request.url), headers=request.headers, content=request.read()
        )
        return httpx.Response(answer.status_code, headers=answer.headers, content=answer.content)


class _ForgedSignature(httpx.BaseTransport):
    """Forwards each request to ``served`` with one byte of its signature changed,
    every field it covers as signed."""

    def __init__(self, served: _Served) -> None:
        self.served = served

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        label, _, value = request.headers["Signature"].partition("=:")
        signature = bytearray(base64.b64decode(value.rstrip(":")))
        signature[0] ^= 0xFF
        request.headers["Signature"] = f"{label}=:{base64.b64encode(bytes(signature)).decode()}:"
        return self.served.handle_request(request)


class _Delayed(httpx.BaseTransport):
    """Delivers each request to ``served`` an hour after it was signed, by the
    one time source both read."""

    def __init__(self, served: _Served) -> None:
        self.served = served

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        injected_time.install(InjectedTime(start=injected_time.now() + 3600))
        return self.served.handle_request(request)


@pytest.fixture
def restored_time() -> Iterator[None]:
    before = injected_time.installed()
    yield
    injected_time.install(before)


@pytest.fixture
def bound_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The registry's database migrated and its admission core bound over it, as
    startup binds it; the earlier binding is restored after the case."""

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

    # The replay store's own engine on the registry's database, as startup binds it.
    replay_engine = create_engine(url)
    earlier = admission._bound
    before = (earlier.signer, earlier.store, earlier.account_issuers)
    admission.bind(
        signer=REGISTRY,
        store=sqlalchemy_replay_store(replay_engine),
        account_issuers=registry_settings.account_issuers,
    )
    monkeypatch.setattr(registry_settings, "registry_authority_id", "test-registry")
    monkeypatch.setattr(registry_settings, "admin_api_key", ADMIN_KEY)
    api.dependency_overrides[get_db] = served_session
    # The exact-key revoke runs on the issuance engine, which startup opens.
    open_issuance_database(url)
    yield
    close_issuance_database()
    api.dependency_overrides.pop(get_db, None)
    signer, store, account_issuers = before
    admission.bind(signer=signer, store=store, account_issuers=account_issuers)
    replay_engine.dispose()
    engine.dispose()


@pytest.fixture(params=[True, False], ids=["write-key-required", "write-key-not-required"])
def registry(request, bound_registry, monkeypatch: pytest.MonkeyPatch) -> _Served:
    """The registry composed as startup composes it, requiring write keys or not."""

    monkeypatch.setattr(registry_settings, "require_write_api_key", request.param)
    return _Served()


def _mint(registry: _Served, scope: str) -> tuple[str, int]:
    minted = registry.client.post(
        "/admin/api-keys",
        headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        json={"name": scope, "scope": scope},
    ).json()
    return minted["key"], minted["id"]


def _revoke(registry: _Served, key_id: int) -> None:
    registry.client.delete(f"/admin/api-keys/{key_id}", headers={"Authorization": f"Bearer {ADMIN_KEY}"})


def _check(registry: httpx.BaseTransport, key: str, *, client=None):
    return check_registry_write(
        {URL: key},
        {URL: TRUST},
        client=client or seller_registry_clients(STOREFRONT, transport=registry),
    )


def _registry_serving_no_check() -> _Served:
    older = FastAPI()
    older.include_router(validate_router)
    return _Served(install(older, admission.registry_core, unauthenticated=Unauthenticated.of()))


def test_a_write_key_is_granted_and_the_registrys_mode_reported(registry):
    key, _ = _mint(registry, "write")

    result = _check(registry, key)

    assert (result.status, result.code, result.definitive) == ("ok", OK, False)
    (entry,) = result.registries
    assert entry.registry == URL
    assert entry.write_key_required is registry_settings.require_write_api_key


@pytest.mark.parametrize(
    "kind, code",
    [("unknown", KEY_REFUSED), ("revoked", KEY_REFUSED), ("read", KEY_NOT_WRITE_SCOPED)],
)
def test_a_key_that_grants_no_write_is_refused_definitively(registry, kind, code):
    if kind == "unknown":
        key = "rk_never_issued_by_this_registry"
    else:
        key, key_id = _mint(registry, "write" if kind == "revoked" else "read")
        if kind == "revoked":
            _revoke(registry, key_id)

    result = _check(registry, key)

    assert (result.status, result.code, result.definitive) == ("failed", code, True)
    assert URL in result.action
    assert key not in json.dumps(result.to_json()) and key not in repr(result)


def test_a_request_whose_signature_does_not_verify_is_refused_saying_nothing_of_the_key(registry):
    key, _ = _mint(registry, "write")

    result = _check(_ForgedSignature(registry), key)

    assert (result.status, result.code, result.definitive) == ("failed", REFUSED, False)
    (entry,) = result.registries
    assert "HTTP 401" in entry.action and URL in entry.action and URL in result.action
    assert key not in json.dumps(result.to_json()) and key not in repr(result)


def test_a_request_outside_the_registrys_clock_window_is_refused_saying_nothing_of_the_key(
    registry, restored_time
):
    key, _ = _mint(registry, "write")

    result = _check(_Delayed(registry), key)

    assert (result.status, result.code, result.definitive) == ("failed", REFUSED, False)
    (entry,) = result.registries
    assert "HTTP 401" in entry.action and URL in entry.action
    assert key not in json.dumps(result.to_json()) and key not in repr(result)


def test_a_role_the_check_does_not_admit_is_refused_saying_nothing_of_the_key(registry):
    key, _ = _mint(registry, "write")

    def as_buyer(url: str, key: str, trust: RegistryAuthorityTrust) -> SyncRegistryClient:
        return SyncRegistryClient(
            url,
            signer=STOREFRONT,
            caller_role="buyer",
            expected_registries=trust.principals,
            registry_authority=trust.authority,
            transport=registry,
            api_key=key,
        )

    result = _check(registry, key, client=as_buyer)

    assert (result.status, result.code, result.definitive) == ("failed", REFUSED, False)
    (entry,) = result.registries
    assert "HTTP 403" in entry.action and URL in entry.action and URL in result.action
    assert key not in json.dumps(result.to_json()) and key not in repr(result)


def test_a_registry_serving_no_check_leaves_its_key_installed_naming_it(bound_registry):
    result = _check(_registry_serving_no_check(), "rk_presented_to_a_registry_serving_no_check")

    assert (result.status, result.code, result.definitive) == (
        "not_run", REGISTRY_CHECK_UNAVAILABLE, False,
    )
    assert URL in result.action and "installed" in result.action
