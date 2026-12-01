"""Every request reaches the service's routes through the admission core.

Application integration: the composed service, its real database and the
core's replay store over it. The typed clients sign only what a route admits,
so the refusals here are requests built by hand, signed as each test states
(``sign_raw``), and only their status and signature are asserted; what a
refused request would have written is read back through a typed client.

Identities are deterministic development fixtures, never used on a public
network.
"""

from __future__ import annotations

import json

import httpx
import injected_time
import pytest
import pytest_asyncio
from httpx import ASGITransport
from injected_time import InjectedTime
from market_identity import Ed25519Signer, MarketRequest, TrustedIdentitySet, sign_market_request

from compute_provisioning_client import ComputeProvisioningClient
from compute_provisioning_contracts import RelayCreate, RelayUpdate
from compute_provisioning_service.controllers.system_controller import make_time_router
from compute_provisioning_service.main import api, app, provisioning_route_table
from market_site_client import SiteCapacityClient

from .conftest import (
    ADMIN_SIGNER,
    SERVICE_AUTHORITIES,
    STOREFRONT_SIGNER,
    UNSIGNED_MARKER,
    mount_unless_served,
    sign_raw,
    signed_by_the_service,
)

pytestmark = pytest.mark.asyncio

_STRANGER = Ed25519Signer(b"\x31" * 32)


@pytest_asyncio.fixture
async def raw(client_and_queue):
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        yield http


def _body(document: dict | None) -> bytes:
    return b"" if document is None else json.dumps(document, separators=(",", ":")).encode()


async def _send(
    raw: httpx.AsyncClient,
    method: str,
    path: str,
    document: dict | None = None,
    *,
    sent: dict | None = None,
    **signing,
):
    """Send ``document`` signed as ``signing`` states, with the operation and
    target its route binds; ``sent`` replaces the body after signing."""

    contract, resource = provisioning_route_table.resolve(method, path, document)
    signing.setdefault("operation", contract.operation)
    signing.setdefault("resource", resource)
    body = _body(document)
    headers, binding = sign_raw(method, path, body=body, **signing)
    content = body if sent is None else _body(sent)
    response = await raw.request(method, path, content=content, headers=headers)
    return response, binding


_ADMINISTRATOR_ROUTES = [
    ("POST", "/api/v1/contract/leases/reservation-1/retry-release", {}),
    ("POST", "/api/v1/contract/leases/reservation-1/force-release", {}),
    ("GET", "/api/v1/hosts/definitions/export", None),
    ("POST", "/api/v1/hosts/definitions/import", {"yaml_text": "hosts: []\n"}),
    ("POST", "/api/v1/relays/", {"id": "site-a", "relay_addr": "203.0.113.9", "relay_port": 7000,
                                 "vm_port_range_start": 6100, "vm_port_range_count": 100}),
    ("POST", "/api/v1/relays/site-a/token", {"token": "t"}),
    ("POST", "/api/v1/relays/site-a/disable", {}),
    ("GET", "/api/v1/relays/site-a/leases", None),
    ("POST", "/api/v1/system/check-leases", {}),
]


@pytest.mark.parametrize(("method", "path", "document"), _ADMINISTRATOR_ROUTES)
async def test_an_administrator_s_route_refuses_a_storefront_signed_as_the_seller(
    raw, method, path, document
):
    response, binding = await _send(
        raw, method, path, document, role="seller", signer=STOREFRONT_SIGNER
    )

    assert response.status_code == 403
    assert signed_by_the_service(response, binding)


async def test_a_relay_create_refused_to_the_seller_creates_no_relay(raw, client_and_queue):
    clients, _ = client_and_queue
    method, path, document = _ADMINISTRATOR_ROUTES[4]

    response, _ = await _send(raw, method, path, document, role="seller", signer=STOREFRONT_SIGNER)

    assert response.status_code == 403
    assert (await clients.family.list_relays()).relays == []


@pytest.mark.parametrize(
    ("role", "signer"),
    [("admin", STOREFRONT_SIGNER), ("seller", ADMIN_SIGNER), ("admin", _STRANGER)],
    ids=["storefront-as-admin", "administrator-as-seller", "unknown-principal"],
)
async def test_a_principal_is_admitted_only_in_a_role_the_service_holds_it_in(raw, role, signer):
    response, binding = await _send(
        raw, "GET", "/api/v1/capacity/snapshot", role=role, signer=signer
    )

    assert response.status_code == 403
    assert signed_by_the_service(response, binding)


async def test_a_role_no_route_admits_is_refused(raw):
    response, binding = await _send(
        raw, "POST", "/api/v1/system/check-leases", {}, role="service", signer=ADMIN_SIGNER
    )

    assert response.status_code == 403
    assert signed_by_the_service(response, binding)


async def test_the_capacity_reads_admit_the_storefront_and_the_administrator(client_and_queue):
    clients, _ = client_and_queue
    storefront = SiteCapacityClient(
        "http://test", STOREFRONT_SIGNER, SERVICE_AUTHORITIES, transport=ASGITransport(app=app)
    )

    assert await storefront.snapshot() == await clients.site.snapshot()


async def test_a_body_changed_after_signing_is_refused_and_nothing_written(raw, client_and_queue):
    clients, _ = client_and_queue
    method, path, document = _ADMINISTRATOR_ROUTES[4]

    response, binding = await _send(
        raw, method, path, document, sent={**document, "relay_port": 7001}
    )

    assert response.status_code == 401
    assert signed_by_the_service(response, binding)
    assert (await clients.family.list_relays()).relays == []


async def test_a_request_stating_another_operation_than_its_route_is_refused(raw):
    response, binding = await _send(
        raw, "POST", "/api/v1/system/check-leases", {}, operation="provisioning_lease_watchdog_pause"
    )

    # The refusal names the operation the route binds, not the one stated.
    assert response.status_code == 400
    assert signed_by_the_service(
        response, binding.model_copy(update={"operation": "provisioning_check_leases"})
    )


async def test_a_request_addressed_to_another_authority_is_refused(raw):
    """Rejection path: signed by hand, naming another authority as its audience."""
    other = TrustedIdentitySet(identities=(_STRANGER.identity,))
    contract, _ = provisioning_route_table.resolve("POST", "/api/v1/system/check-leases", {})

    now = injected_time.now()
    request = MarketRequest(
        method="POST", role="admin", operation=contract.operation, resource=None,
        request_id="addressed-elsewhere", origin=now,
    )
    signed = sign_market_request(
        signer=ADMIN_SIGNER, request=request, body=b"{}", created=now, audience=other
    )

    response = await raw.post(
        "/api/v1/system/check-leases",
        content=b"{}",
        headers={**signed.headers, "Content-Type": "application/json"},
    )

    assert response.status_code == 421
    assert signed_by_the_service(response, request.binding)


async def test_a_retired_administrator_key_header_is_refused_unsigned_and_health_stays_open(
    raw, client_and_queue
):
    clients, _ = client_and_queue

    refused = await raw.post(
        "/api/v1/system/check-leases",
        json={},
        headers={UNSIGNED_MARKER: "1", "X-Admin-Key": "retired"},
    )

    assert refused.status_code == 400
    assert "signature" not in refused.headers
    assert (await clients.family.get_health()).status


class TestRecordedRoutes:
    """A ``recorded`` route answers an exact retry with its recorded outcome."""

    async def test_an_exact_retry_after_a_later_write_is_answered_as_first_recorded(
        self, client_and_queue
    ):
        clients, _ = client_and_queue
        family = clients.family
        await family.create_relay(RelayCreate(
            id="site-a", relay_addr="203.0.113.9", relay_port=7000,
            vm_port_range_start=6100, vm_port_range_count=100,
        ))
        first = await family.update_relay("site-a", RelayUpdate(label="first"), request_id="label-1")
        await family.update_relay("site-a", RelayUpdate(label="later"))

        retried = await family.update_relay("site-a", RelayUpdate(label="first"), request_id="label-1")

        assert retried == first
        assert retried.label == "first"
        assert (await family.get_relay("site-a")).label == "later"

    async def test_a_request_id_reused_for_other_content_is_refused(self, raw, client_and_queue):
        clients, _ = client_and_queue
        await clients.family.create_relay(RelayCreate(
            id="site-a", relay_addr="203.0.113.9", relay_port=7000,
            vm_port_range_start=6100, vm_port_range_count=100,
        ))
        await clients.family.update_relay("site-a", RelayUpdate(label="first"), request_id="reused")
        # Rejection path: the typed client refuses to reuse a request ID for
        # other content, so the reuse is signed by hand.
        changed, binding = await _send(
            raw, "PATCH", "/api/v1/relays/site-a", {"label": "changed"}, request_id="reused"
        )

        assert changed.status_code == 409
        assert signed_by_the_service(changed, binding)
        assert (await clients.family.get_relay("site-a")).label == "first"


class TestTheTimeSettingOperation:
    """Under injected time the time-setting operation alone is admitted outside
    the signing skew; under wall time it keeps its freshness, as every other
    operation does."""

    @pytest.fixture
    def installed_source(self):
        before = injected_time.installed()
        yield
        injected_time.install(before)

    @pytest.mark.parametrize("skew", (900, -900))
    async def test_an_injected_service_admits_a_time_setting_signed_outside_the_skew(
        self, raw, installed_source, monkeypatch, skew
    ):
        source = InjectedTime(start=1_794_822_300)
        injected_time.install(source)
        mount_unless_served(api, make_time_router())
        skewed = source.now() + skew

        # Rejection path, signed by hand at the skewed instant: any other
        # operation keeps its freshness. Its answer is signed at the service's
        # instant before the setting moves it.
        pause, pause_binding = await _send(
            raw, "POST", "/api/v1/system/lease-watchdog/pause", {}, created=skewed
        )
        assert pause.status_code == 401
        assert signed_by_the_service(pause, pause_binding)

        # The administrator's client, its clock at the skewed instant: the
        # client reads its signing time from its own clock, the one seam that
        # sets it apart from the service's in one process. It accepts answers
        # signed that far from its own instant.
        monkeypatch.setattr("compute_provisioning_client.base._unix_time", lambda: skewed)
        async with ComputeProvisioningClient(
            "http://test",
            signer=ADMIN_SIGNER,
            caller_role="admin",
            expected_authorities=SERVICE_AUTHORITIES,
            transport=ASGITransport(app=app),
            max_timestamp_skew=abs(skew) + 60,
        ) as administrator:
            target = max(skewed, source.now())
            setting = await administrator.set_time(target)

        assert setting.now == target
        assert source.now() == target

    async def test_a_wall_time_service_keeps_the_time_setting_s_freshness(
        self, raw, installed_source
    ):
        """Rejection path: a time-setting signed by hand outside the skew."""
        injected_time.install(injected_time.WallTime())
        skewed = injected_time.now() + 900

        response, binding = await _send(
            raw, "POST", "/api/v1/system/time", {"now": skewed}, created=skewed
        )

        assert response.status_code == 401
        assert signed_by_the_service(response, binding)
