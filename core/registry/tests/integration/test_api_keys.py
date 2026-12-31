"""Integration tests for the admin /api-keys flow + the bearer-token
gate it protects.

Every request is the registry client's, carrying the administrator's key or a
minted one, against the served application on SQLite and on PostgreSQL. Uses
``monkeypatch`` to flip ``settings.admin_api_key`` and the
``settings.require_read_api_key`` / ``require_write_api_key`` toggles per test
so each gate's on-vs-off branches are exercised. A revoke and its repeat keep
the first revocation time, and a revoke stating another registry's authority is
refused, revoking nothing.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Any

import injected_time
import pytest
import pytest_asyncio
from injected_time import InjectedTime
from market_identity import principal_text
from registry_client import RefusalError, RegistryClient
from registry_client.generated.models.api_key_create import ApiKeyCreate
from registry_client.generated.models.api_key_issuance_receipt import ApiKeyIssuanceReceipt
from registry_client.generated.models.api_key_issuance_request import ApiKeyIssuanceRequest
from registry_client.generated.models.issued_api_key import IssuedApiKey

from core_registry.config import settings
from tests.integration.conftest import answered, client_of, publication

ADMIN_KEY = "admin-token"

#: Makes the client of a caller holding the keys given.
Clients = Callable[..., RegistryClient]


@pytest.fixture
def client_with(maker_signer, registry_authority) -> Clients:
    return partial(client_of, maker_signer, registry_authority)


@pytest_asyncio.fixture
async def admin(client_with):
    async with client_with(admin_key=ADMIN_KEY) as made:
        yield made


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------


class TestAdminGate:
    async def test_returns_401_when_admin_key_unset(self, registry_client, monkeypatch):
        """If REGISTRY_ADMIN_API_KEY isn't configured on the server,
        the admin endpoints refuse every request — there's no
        bypass."""
        monkeypatch.setattr(settings, "admin_api_key", None)
        with pytest.raises(RefusalError) as refused:
            await registry_client.list_api_keys()
        assert refused.value.status == 401
        assert "disabled" in refused.value.body["detail"].lower()

    async def test_returns_401_with_wrong_admin_token(self, client_with, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", "correct-admin")
        async with client_with(admin_key="wrong") as client:
            with pytest.raises(RefusalError) as refused:
                await client.list_api_keys()
        assert refused.value.status == 401

    async def test_returns_200_with_correct_admin_token(self, client_with, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", "correct-admin")
        async with client_with(admin_key="correct-admin") as client:
            assert await client.list_api_keys() == []


class TestApiKeyLifecycle:
    @pytest.fixture(autouse=True)
    def _admin(self, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)

    async def test_create_returns_raw_key_once(self, admin):
        """The mint response carries the raw bearer token — operators
        capture it now or never. The DB stores only its hash."""
        created = await admin.create_api_key(ApiKeyCreate(name="alice"))
        assert created.name == "alice"
        assert created.key
        assert created.scope == "read"  # least-privilege default

        # Subsequent GET must NOT return the raw key — only metadata.
        (row,) = await admin.list_api_keys()
        assert "key" not in row.to_dict()
        assert (row.id, row.name, row.revoked_at) == (created.id, "alice", None)

    async def test_a_key_created_with_no_scope_reads_alone(self, admin):
        unscoped = ApiKeyCreate(name="unscoped", scope=None)
        assert "scope" not in unscoped.to_dict()

        assert (await admin.create_api_key(unscoped)).scope == "read"

    async def test_revoke_marks_key_inactive(self, admin):
        created = await admin.create_api_key(ApiKeyCreate(name="bob"))

        await admin.revoke_api_key(created.id)

        (row,) = await admin.list_api_keys()
        assert row.revoked_at is not None

    async def test_revoke_unknown_id_returns_404(self, admin):
        with pytest.raises(RefusalError) as refused:
            await admin.revoke_api_key(9999)
        assert refused.value.status == 404


# ---------------------------------------------------------------------------
# Bearer-token gate on non-admin routes
# ---------------------------------------------------------------------------

async def _probe_read(client_with: Clients, key: str | None = None) -> tuple[int, Any]:
    async with client_with(api_key=key) as client:
        return await answered(client.list_listings_with_http_info())


# A valid signed publication isolates the bearer-token gate from publisher
# authentication. A blocked key fails before dispatch; an accepted key reaches
# the route and creates the listing.
async def _probe_write(client_with: Clients, key: str | None = None) -> tuple[int, Any]:
    listing = publication(
        f"gate-probe-{uuid.uuid4().hex}",
        storefront_url="http://gate-probe/",
        listing_resource={"region": "example"},
        settlement_options=[{
            "option_id": "a" * 64,
            "settlement": {"schema": "example.payment.v1"},
        }],
    )
    async with client_with(api_key=key) as client:
        return await answered(client.publish_listing_with_http_info(listing))


class _GateBase:
    @pytest.fixture(autouse=True)
    def _admin(self, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)

    async def _mint(self, admin, scope="read"):
        created = await admin.create_api_key(ApiKeyCreate(name="user", scope=scope))
        return created.key, created.id


class TestGatesDisabled(_GateBase):
    async def test_reads_and_writes_open_when_both_off(self, client_with, monkeypatch):
        """Default public registry — neither direction needs a key."""
        monkeypatch.setattr(settings, "require_read_api_key", False)
        monkeypatch.setattr(settings, "require_write_api_key", False)
        assert (await _probe_read(client_with))[0] == 200
        assert (await _probe_write(client_with))[0] == 201

    @pytest.mark.parametrize("scope", ["read", "write"])
    async def test_a_read_sending_a_key_is_served_when_the_gate_is_off(
        self, client_with, admin, monkeypatch, scope
    ):
        monkeypatch.setattr(settings, "require_read_api_key", False)
        key, _ = await self._mint(admin, scope=scope)
        status, page = await _probe_read(client_with, key)
        assert (status, page["items"]) == (200, [])


class TestReadGate(_GateBase):
    @pytest.fixture(autouse=True)
    def _gate(self, monkeypatch):
        monkeypatch.setattr(settings, "require_read_api_key", True)
        monkeypatch.setattr(settings, "require_write_api_key", False)

    async def test_401_without_key(self, client_with):
        status, refusal = await _probe_read(client_with)
        assert status == 401
        assert "API key" in refusal["detail"]

    async def test_200_with_read_key(self, client_with, admin):
        key, _ = await self._mint(admin, scope="read")
        assert (await _probe_read(client_with, key))[0] == 200

    async def test_200_with_write_key(self, client_with, admin):
        """A write key implies read access."""
        key, _ = await self._mint(admin, scope="write")
        assert (await _probe_read(client_with, key))[0] == 200

    async def test_401_after_revocation(self, client_with, admin):
        key, key_id = await self._mint(admin, scope="read")
        assert (await _probe_read(client_with, key))[0] == 200

        await admin.revoke_api_key(key_id)
        assert (await _probe_read(client_with, key))[0] == 401

    async def test_writes_open_when_only_read_gated(self, client_with):
        assert (await _probe_write(client_with))[0] == 201


class TestWriteGate(_GateBase):
    @pytest.fixture(autouse=True)
    def _gate(self, monkeypatch):
        # Open-market posture: public discovery, gated publishing.
        monkeypatch.setattr(settings, "require_read_api_key", False)
        monkeypatch.setattr(settings, "require_write_api_key", True)

    async def test_reads_open_when_only_write_gated(self, client_with):
        assert (await _probe_read(client_with))[0] == 200

    async def test_write_without_key_is_refused_naming_the_write_key(self, client_with):
        status, refusal = await _probe_write(client_with)
        assert status == 403
        assert refusal["code"] == "admission_required"
        assert refusal["accepts"] == ["write_key"]

    async def test_write_401_with_an_unknown_key(self, client_with):
        status, refusal = await _probe_write(client_with, "not-a-key")
        assert status == 401
        assert refusal["detail"] == "Invalid or revoked API key"

    async def test_write_403_with_read_key(self, client_with, admin):
        key, _ = await self._mint(admin, scope="read")
        status, refusal = await _probe_write(client_with, key)
        assert status == 403
        assert "write-scoped" in refusal["detail"]

    async def test_write_passes_gate_with_write_key(self, client_with, admin):
        key, _ = await self._mint(admin, scope="write")
        assert (await _probe_write(client_with, key))[0] == 201


class TestHealthAlwaysOpen(_GateBase):
    async def test_health_unaffected_by_gates(self, registry_client, monkeypatch):
        """/health stays open even with both gates on so liveness
        probes don't need credentials."""
        monkeypatch.setattr(settings, "require_read_api_key", True)
        monkeypatch.setattr(settings, "require_write_api_key", True)
        status, _ = await answered(registry_client.check_health_with_http_info())
        assert status == 200


# ---------------------------------------------------------------------------
# The exact-key revoke
# ---------------------------------------------------------------------------

@pytest.fixture
def clock():
    """The process time source, injected and moved by the test, so a later
    revocation's time differs from the first's."""
    before = injected_time.installed()
    installed = InjectedTime(start=1_797_000_000)
    injected_time.install(installed)
    yield installed
    injected_time.install(before)


@pytest.fixture
def authority(registry_authority) -> str:
    return principal_text(registry_authority.identity)


class TestExactKeyRevoke:
    """``DELETE /admin/api-keys/{key_id}``: one conditional write, so a repeat
    keeps the first revocation time; and an optional authority precondition."""

    @pytest.fixture(autouse=True)
    def _admin(self, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)

    async def _issue(self, admin, authority) -> IssuedApiKey | ApiKeyIssuanceReceipt:
        return await admin.issue_api_key(
            "case-revoke-01", authority, ApiKeyIssuanceRequest(name="storefront-a", scope="write")
        )

    async def _mint(self, admin) -> int:
        return (await admin.create_api_key(ApiKeyCreate(name="manual"))).id

    async def test_a_revoke_and_its_repeat_keep_the_first_revocation_time(
        self, admin, authority, clock, caplog
    ):
        caplog.set_level(logging.INFO, logger="core_registry.api.api_key_auth")
        issued = await self._issue(admin, authority)
        first_time = clock.now()

        first = await answered(admin.revoke_api_key_with_http_info(issued.id))
        clock.set(first_time + 60)
        repeat = await answered(admin.revoke_api_key_with_http_info(issued.id))

        assert first == repeat == (204, None)
        (listed,) = await admin.list_api_keys()
        receipt = await self._issue(admin, authority)
        assert _utc(listed.revoked_at) == _utc(receipt.revoked_at) == _at(first_time)
        assert [record.getMessage() for record in caplog.records if "revoked key" in record.getMessage()] == [
            f"[API_KEY] revoked key id={issued.id} name=storefront-a"
        ]

    async def test_an_unknown_key_answers_404(self, admin, authority):
        with pytest.raises(RefusalError) as refused:
            await admin.revoke_api_key(9999, authority)
        assert refused.value.status == 404

    async def test_the_registrys_own_authority_or_none_revokes(self, admin, authority):
        first = await self._mint(admin)
        second = await self._mint(admin)

        await admin.revoke_api_key(first, authority)
        await admin.revoke_api_key(second)

        assert all(row.revoked_at is not None for row in await admin.list_api_keys())

    async def test_another_registrys_authority_is_refused_revoking_nothing(self, admin, authority):
        key_id = await self._mint(admin)

        with pytest.raises(RefusalError) as refused:
            await admin.revoke_api_key(key_id, "ed25519:" + "A" * 43)

        assert refused.value.status == 412
        assert refused.value.body == {
            "code": "authority_mismatch",
            "detail": refused.value.body["detail"],
            "registry_authority": authority,
        }
        (listed,) = await admin.list_api_keys()
        assert listed.revoked_at is None


def _utc(value: str) -> datetime:
    """An answer's or the list's time as an aware UTC instant: the list states
    no zone, its times being UTC."""
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _at(instant: int) -> datetime:
    return datetime.fromtimestamp(instant, UTC)
