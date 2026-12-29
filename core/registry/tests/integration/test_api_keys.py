"""Integration tests for the admin /api-keys flow + the bearer-token
gate it protects.

Mints + revokes happen via httpx against the FastAPI app over the
ASGITransport, just like every other integration test in this
suite, on SQLite and on PostgreSQL. Uses ``monkeypatch`` to flip
``settings.admin_api_key`` and the ``settings.require_read_api_key`` /
``require_write_api_key`` toggles per test so each gate's on-vs-off
branches are exercised. A revoke and its repeat keep the first
revocation time, and a revoke stating another registry's authority is
refused, revoking nothing.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

import httpx
import injected_time
import pytest
import pytest_asyncio
from injected_time import InjectedTime
from market_identity import TrustedIdentitySet, principal_text
from registry_client import RegistryClient

from core_registry.config import settings
from tests.integration.conftest import served


@pytest_asyncio.fixture
async def raw_client():
    """A bare httpx.AsyncClient against the registry app — no
    RegistryClient wrapper. Used to send custom Authorization headers
    that the typed client doesn't surface."""
    async with httpx.AsyncClient(
        transport=served(), base_url="http://test",
    ) as c:
        yield c


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------


class TestAdminGate:
    async def test_returns_401_when_admin_key_unset(self, raw_client, monkeypatch):
        """If REGISTRY_ADMIN_API_KEY isn't configured on the server,
        the admin endpoints refuse every request — there's no
        bypass."""
        monkeypatch.setattr(settings, "admin_api_key", None)
        resp = await raw_client.get("/admin/api-keys")
        assert resp.status_code == 401
        assert "disabled" in resp.json()["detail"].lower()

    async def test_returns_401_with_wrong_admin_token(self, raw_client, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", "correct-admin")
        resp = await raw_client.get(
            "/admin/api-keys",
            headers={"Authorization": "Bearer wrong"},
        )
        assert resp.status_code == 401

    async def test_returns_200_with_correct_admin_token(self, raw_client, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", "correct-admin")
        resp = await raw_client.get(
            "/admin/api-keys",
            headers={"Authorization": "Bearer correct-admin"},
        )
        assert resp.status_code == 200
        assert resp.json() == []


class TestApiKeyLifecycle:
    @pytest.fixture(autouse=True)
    def _admin(self, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", "admin-token")

    async def test_create_returns_raw_key_once(self, raw_client):
        """The mint response carries the raw bearer token — operators
        capture it now or never. The DB stores only its hash."""
        resp = await raw_client.post(
            "/admin/api-keys",
            headers={"Authorization": "Bearer admin-token"},
            json={"name": "alice"},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["name"] == "alice"
        assert body["key"] and isinstance(body["key"], str)
        assert body["scope"] == "read"  # least-privilege default
        assert "id" in body and "created_at" in body

        # Subsequent GET must NOT return the raw key — only metadata.
        resp = await raw_client.get(
            "/admin/api-keys",
            headers={"Authorization": "Bearer admin-token"},
        )
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) == 1
        assert "key" not in rows[0]
        assert rows[0]["name"] == "alice"
        assert rows[0]["revoked_at"] is None

    async def test_revoke_marks_key_inactive(self, raw_client):
        create = await raw_client.post(
            "/admin/api-keys",
            headers={"Authorization": "Bearer admin-token"},
            json={"name": "bob"},
        )
        key_id = create.json()["id"]

        revoke = await raw_client.delete(
            f"/admin/api-keys/{key_id}",
            headers={"Authorization": "Bearer admin-token"},
        )
        assert revoke.status_code == 204

        listing = await raw_client.get(
            "/admin/api-keys",
            headers={"Authorization": "Bearer admin-token"},
        )
        assert listing.json()[0]["revoked_at"] is not None

    async def test_revoke_unknown_id_returns_404(self, raw_client):
        resp = await raw_client.delete(
            "/admin/api-keys/9999",
            headers={"Authorization": "Bearer admin-token"},
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Bearer-token gate on non-admin routes
# ---------------------------------------------------------------------------

async def _probe_read(raw_client, headers=None):
    # The suite's fixture signs the raw request as a seller under version 3.
    return await raw_client.get("/listings", headers=dict(headers or {}))


# A valid signed publication isolates the bearer-token gate from publisher
# authentication. A blocked key fails before dispatch; an accepted key reaches
# the route and creates the listing.
async def _probe_write(raw_client, headers=None):
    body = {
        "listing_id": f"gate-probe-{uuid.uuid4().hex}",
        "storefront_url": "http://gate-probe/",
        "listing_resource": {"region": "example"},
        "accepted_escrows": [],
        "settlement_options": [{
            "option_id": "a" * 64,
            "settlement": {"schema": "example.payment.v1"},
        }],
        "demands": [],
        "max_duration_seconds": None,
    }
    return await raw_client.post("/listings", json=body, headers=dict(headers or {}))


class _GateBase:
    @pytest.fixture(autouse=True)
    def _admin(self, monkeypatch):
        monkeypatch.setattr(settings, "admin_api_key", "admin-token")

    async def _mint(self, raw_client, name="user", scope="read"):
        resp = await raw_client.post(
            "/admin/api-keys",
            headers={"Authorization": "Bearer admin-token"},
            json={"name": name, "scope": scope},
        )
        return resp.json()["key"], resp.json()["id"]


class TestGatesDisabled(_GateBase):
    async def test_reads_and_writes_open_when_both_off(self, raw_client, monkeypatch):
        """Default public registry — neither direction needs a key."""
        monkeypatch.setattr(settings, "require_read_api_key", False)
        monkeypatch.setattr(settings, "require_write_api_key", False)
        assert (await _probe_read(raw_client)).status_code == 200
        assert (await _probe_write(raw_client)).status_code == 201

    @pytest.mark.parametrize("scope", ["read", "write"])
    async def test_a_read_sending_a_key_is_served_when_the_gate_is_off(
        self, raw_client, maker_signer, registry_authority, monkeypatch, scope
    ):
        monkeypatch.setattr(settings, "require_read_api_key", False)
        raw, _ = await self._mint(raw_client, scope=scope)
        async with RegistryClient(
            "http://test",
            transport=served(),
            signer=maker_signer,
            caller_role="seller",
            expected_registries=TrustedIdentitySet(identities=(registry_authority.identity,)),
            registry_authority="test-registry",
            api_key=raw,
        ) as client:
            assert (await client.list_listings()).listings == []


class TestReadGate(_GateBase):
    @pytest.fixture(autouse=True)
    def _gate(self, monkeypatch):
        monkeypatch.setattr(settings, "require_read_api_key", True)
        monkeypatch.setattr(settings, "require_write_api_key", False)

    async def test_401_without_key(self, raw_client):
        resp = await _probe_read(raw_client)
        assert resp.status_code == 401
        assert "API key" in resp.json()["detail"]

    async def test_200_with_read_key(self, raw_client):
        raw, _ = await self._mint(raw_client, scope="read")
        resp = await _probe_read(raw_client, headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 200

    async def test_200_with_write_key(self, raw_client):
        """A write key implies read access."""
        raw, _ = await self._mint(raw_client, scope="write")
        resp = await _probe_read(raw_client, headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 200

    async def test_401_after_revocation(self, raw_client):
        raw, key_id = await self._mint(raw_client, scope="read")
        ok = await _probe_read(raw_client, headers={"Authorization": f"Bearer {raw}"})
        assert ok.status_code == 200

        await raw_client.delete(
            f"/admin/api-keys/{key_id}",
            headers={"Authorization": "Bearer admin-token"},
        )
        gone = await _probe_read(raw_client, headers={"Authorization": f"Bearer {raw}"})
        assert gone.status_code == 401

    async def test_writes_open_when_only_read_gated(self, raw_client):
        assert (await _probe_write(raw_client)).status_code == 201


class TestWriteGate(_GateBase):
    @pytest.fixture(autouse=True)
    def _gate(self, monkeypatch):
        # Open-market posture: public discovery, gated publishing.
        monkeypatch.setattr(settings, "require_read_api_key", False)
        monkeypatch.setattr(settings, "require_write_api_key", True)

    async def test_reads_open_when_only_write_gated(self, raw_client):
        assert (await _probe_read(raw_client)).status_code == 200

    async def test_write_without_key_is_refused_naming_the_write_key(self, raw_client):
        resp = await _probe_write(raw_client)
        assert resp.status_code == 403
        assert resp.json()["code"] == "admission_required"
        assert resp.json()["accepts"] == ["write_key"]

    async def test_write_401_with_an_unknown_key(self, raw_client):
        resp = await _probe_write(raw_client, headers={"Authorization": "Bearer not-a-key"})
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Invalid or revoked API key"

    async def test_write_403_with_read_key(self, raw_client):
        raw, _ = await self._mint(raw_client, scope="read")
        resp = await _probe_write(raw_client, headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 403
        assert "write-scoped" in resp.json()["detail"]

    async def test_write_passes_gate_with_write_key(self, raw_client):
        raw, _ = await self._mint(raw_client, scope="write")
        resp = await _probe_write(
            raw_client,
            headers={"Authorization": f"Bearer {raw}"},
        )
        assert resp.status_code == 201


class TestHealthAlwaysOpen(_GateBase):
    async def test_health_unaffected_by_gates(self, raw_client, monkeypatch):
        """/health stays open even with both gates on so liveness
        probes don't need credentials."""
        monkeypatch.setattr(settings, "require_read_api_key", True)
        monkeypatch.setattr(settings, "require_write_api_key", True)
        resp = await raw_client.get("/health")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# The exact-key revoke
# ---------------------------------------------------------------------------

ADMIN = {"Authorization": "Bearer admin-token"}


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
        monkeypatch.setattr(settings, "admin_api_key", "admin-token")

    async def _issued(self, raw_client, authority) -> dict:
        answer = await raw_client.put(
            "/admin/api-keys/issuances/case-revoke-01",
            json={"name": "storefront-a", "scope": "write"},
            headers={**ADMIN, "Expected-Registry-Authority": authority},
        )
        assert answer.status_code == 201, answer.text
        return answer.json()

    async def test_a_revoke_and_its_repeat_keep_the_first_revocation_time(
        self, raw_client, authority, clock, caplog
    ):
        caplog.set_level(logging.INFO, logger="core_registry.api.api_key_auth")
        issued = await self._issued(raw_client, authority)
        first_time = clock.now()

        first = await raw_client.delete(f"/admin/api-keys/{issued['id']}", headers=ADMIN)
        clock.set(first_time + 60)
        repeat = await raw_client.delete(f"/admin/api-keys/{issued['id']}", headers=ADMIN)

        assert (first.status_code, repeat.status_code) == (204, 204)
        assert first.content == repeat.content == b""
        listed = (await raw_client.get("/admin/api-keys", headers=ADMIN)).json()
        receipt = (
            await raw_client.put(
                "/admin/api-keys/issuances/case-revoke-01",
                json={"name": "storefront-a", "scope": "write"},
                headers={**ADMIN, "Expected-Registry-Authority": authority},
            )
        ).json()
        assert _utc(listed[0]["revoked_at"]) == _utc(receipt["revoked_at"]) == _at(first_time)
        assert [record.getMessage() for record in caplog.records if "revoked key" in record.getMessage()] == [
            f"[API_KEY] revoked key id={issued['id']} name=storefront-a"
        ]

    async def test_an_unknown_key_answers_404(self, raw_client, authority):
        answer = await raw_client.delete(
            "/admin/api-keys/9999", headers={**ADMIN, "Expected-Registry-Authority": authority}
        )
        assert answer.status_code == 404

    async def test_the_registrys_own_authority_or_none_revokes(self, raw_client, authority):
        first = await self._mint(raw_client)
        second = await self._mint(raw_client)

        stated = await raw_client.delete(
            f"/admin/api-keys/{first}", headers={**ADMIN, "Expected-Registry-Authority": authority}
        )
        unstated = await raw_client.delete(f"/admin/api-keys/{second}", headers=ADMIN)

        assert (stated.status_code, unstated.status_code) == (204, 204)
        listed = (await raw_client.get("/admin/api-keys", headers=ADMIN)).json()
        assert all(row["revoked_at"] is not None for row in listed)

    async def test_another_registrys_authority_is_refused_revoking_nothing(self, raw_client, authority):
        key_id = await self._mint(raw_client)

        refused = await raw_client.delete(
            f"/admin/api-keys/{key_id}",
            headers={**ADMIN, "Expected-Registry-Authority": "ed25519:" + "A" * 43},
        )

        assert refused.status_code == 412, refused.text
        assert refused.json() == {
            "code": "authority_mismatch",
            "detail": refused.json()["detail"],
            "registry_authority": authority,
        }
        listed = (await raw_client.get("/admin/api-keys", headers=ADMIN)).json()
        assert listed[0]["revoked_at"] is None

    async def _mint(self, raw_client) -> int:
        answer = await raw_client.post("/admin/api-keys", headers=ADMIN, json={"name": "manual"})
        return answer.json()["id"]



def _utc(value: str) -> datetime:
    """An answer's or the list's time as an aware UTC instant: the list states
    no zone, its times being UTC."""
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed


def _at(instant: int) -> datetime:
    return datetime.fromtimestamp(instant, UTC)
