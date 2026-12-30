"""Each provisioning operation answers its exact retry as its route declares.

Application integration: the composed service, its real database and the
admission core's replay store over it, every request through a typed client.
An exact retry carries the request ID and the origin of the request it repeats.
A ``recorded`` route answers the retry with the outcome it recorded and runs
nothing; a ``rerun`` route runs again, and its domain recognises what was
already applied, so a retry after a later write changes nothing.

Identities are deterministic development fixtures, never used on a public
network; host addresses are documentation-range placeholders nothing connects
to.
"""

from __future__ import annotations

import httpx
import injected_time
import pytest
import pytest_asyncio
from injected_time import InjectedTime
from market_fulfillment import SettlementRecordState
from market_identity import Ed25519Signer, RotationIntent, sign_rotation
from market_resource_pools_contracts import PoolUpdate

from compute_provisioning.relays.db import Relay
from compute_provisioning_ansible import ssh_connection
from compute_provisioning_client import RefusalError, request_identity
from compute_provisioning_contracts import (
    FulfillmentScheduleRequest,
    HostCreate,
    HostUpdate,
    LeaseTermination,
    RelayCreate,
    RelayGrantKeyActivate,
    RelayTokenRotate,
    RelayUpdate,
)
from compute_provisioning_service import container as _container_module

from .conftest import seller_client, served, stated, STOREFRONT_SIGNER, storefront_site
from .test_fulfillment_api import _reserved_capacity
from .test_leases_api import _aggregate, _committed, seller  # noqa: F401 - a fixture these tests take

pytestmark = pytest.mark.asyncio

#: The instant the injected source starts at, for the tests that move it.
START = 1_794_822_300
#: The admission core's default retention of a recorded outcome.
RETENTION_SECONDS = 86_400


@pytest.fixture
def held_time():
    """The process source, injected at ``START``; a test sets it forward."""
    before = injected_time.installed()
    source = InjectedTime(start=START)
    injected_time.install(source)
    yield source
    injected_time.install(before)


def _relay(**overrides) -> RelayCreate:
    fields = {
        "id": "site-a",
        "relay_addr": "203.0.113.9",
        "relay_port": 7000,
        "vm_port_range_start": 6100,
        "vm_port_range_count": 100,
        "token": "first-token",
    }
    fields.update(overrides)
    return RelayCreate(**fields)


def _stored_token(relay_id: str) -> str | None:
    """The relay's stored token as its ciphertext: encryption is randomised, so
    any rewrite of the token changes it, even to the same value."""
    with _container_module.resolved_session_factory() as db:
        return db.get(Relay, relay_id).relay_token_encrypted


async def _job_total(client) -> int:
    return (await client.list_jobs(limit=1)).total


class TestTermination:
    async def test_an_exact_terminate_retry_runs_again_and_converges(
        self, client_and_queue, seller
    ):
        clients, _ = client_and_queue
        reservation_id = _committed("0xexact-terminate")
        _aggregate(reservation_id, SettlementRecordState.active.value, "fulfillment-exact")

        once = request_identity(request_id="terminate-1", origin=injected_time.now())
        first = await seller.terminate_lease(
            reservation_id, stated(LeaseTermination()), _headers=once
        )
        jobs = await _job_total(clients.operator)
        retried = await seller.terminate_lease(
            reservation_id, stated(LeaseTermination()), _headers=once
        )

        assert retried == first
        assert await _job_total(clients.operator) == jobs
        assert (await clients.operator.get_lease(reservation_id)) == first


class TestRelays:
    async def test_a_create_retried_after_its_relay_moved_is_refused_under_its_id(
        self, client_and_queue
    ):
        operator = client_and_queue[0].operator
        once = request_identity(request_id="create-relay-1", origin=injected_time.now())
        await operator.create_relay(stated(_relay()), _headers=once)
        await operator.update_relay("site-a", stated(RelayUpdate(relay_addr="203.0.113.10", relay_port=7100)))

        with pytest.raises(RefusalError) as refused:
            await operator.create_relay(stated(_relay()), _headers=once)

        assert refused.value.status == 409
        relays = (await operator.list_relays()).relays
        assert [(r.id, r.relay_addr, r.relay_port) for r in relays] == [
            ("site-a", "203.0.113.10", 7100)
        ]

    async def test_a_token_rotation_retried_after_a_later_one_answers_as_recorded(
        self, client_and_queue
    ):
        operator = client_and_queue[0].operator
        await operator.create_relay(stated(_relay()))
        once = request_identity(request_id="rotate-token-1", origin=injected_time.now())
        first = await operator.rotate_relay_token(
            "site-a",
            stated(RelayTokenRotate(token="second-token")),
            _headers=once,
        )
        await operator.rotate_relay_token("site-a", stated(RelayTokenRotate(token="third-token")))
        later = _stored_token("site-a")

        retried = await operator.rotate_relay_token(
            "site-a",
            stated(RelayTokenRotate(token="second-token")),
            _headers=once,
        )

        assert retried == first
        assert _stored_token("site-a") == later

    async def test_a_staging_retried_after_a_later_one_answers_as_recorded(
        self, client_and_queue
    ):
        operator = client_and_queue[0].operator
        await operator.create_relay(stated(_relay()))
        once = request_identity(request_id="stage-1", origin=injected_time.now())
        first = await operator.stage_relay_grant_key("site-a", _headers=once)
        later = await operator.stage_relay_grant_key("site-a")

        retried = await operator.stage_relay_grant_key("site-a", _headers=once)

        assert retried == first
        assert (await operator.get_relay("site-a")).grant_keys.staged.kid == later.kid

    async def test_an_activation_retried_after_a_later_staging_activates_nothing(
        self, client_and_queue
    ):
        operator = client_and_queue[0].operator
        await operator.create_relay(stated(_relay()))
        staged = await operator.stage_relay_grant_key("site-a")
        once = request_identity(request_id="activate-1", origin=injected_time.now())
        await operator.activate_relay_grant_key(
            "site-a", stated(RelayGrantKeyActivate(kid=staged.kid)), _headers=once
        )
        later = await operator.stage_relay_grant_key("site-a")

        with pytest.raises(RefusalError) as refused:
            await operator.activate_relay_grant_key(
                "site-a",
                stated(RelayGrantKeyActivate(kid=staged.kid)),
                _headers=once,
            )

        assert refused.value.status == 409
        keys = (await operator.get_relay("site-a")).grant_keys
        assert (keys.active.kid, keys.staged.kid) == (staged.kid, later.kid)


class TestPrincipalRotation:
    async def test_a_rotation_retried_after_its_intent_expired_answers_the_applied_rotation(
        self, held_time, client_and_queue
    ):
        operator = client_and_queue[0].operator
        replacement = Ed25519Signer(b"\x77" * 32)
        expires_at = START + 300
        request = sign_rotation(
            current_signer=STOREFRONT_SIGNER,
            replacement_signer=replacement,
            intent=RotationIntent(
                current=STOREFRONT_SIGNER.identity,
                replacement=replacement.identity,
                subject="provisioning:storefront",
                authority="provisioning",
                nonce="rotate-seller-1",
                overlap_seconds=60,
                expires_at=expires_at,
            ),
        )
        applied = await operator.rotate_trusted_principal(
            "seller", stated(request), _headers=request_identity(request_id="rotation-1", origin=START)
        )

        held_time.set(expires_at + 1)
        retried = await operator.rotate_trusted_principal(
            "seller", stated(request), _headers=request_identity(request_id="rotation-1", origin=START)
        )

        assert retried == applied


class TestScheduling:
    async def test_a_scheduling_retried_after_its_pool_stopped_delivering_answers_its_assignment(
        self, client_and_queue
    ):
        clients, _ = client_and_queue
        reservation_id = await _reserved_capacity("pool-exact-schedule")
        request = FulfillmentScheduleRequest(capacity_reservation_id=reservation_id, market="vms")
        once = request_identity(request_id="schedule-1", origin=injected_time.now())
        assigned = await clients.operator.schedule_resource(
            stated(request), _headers=once
        )
        await clients.operator.patch_pool(
            "pool-exact-schedule",
            stated(PoolUpdate(policy_tags={
                "advertisable_modes": [], "deliverable_modes": [], "capacity_backing": "backed",
            })),
        )

        retried = await clients.operator.schedule_resource(
            stated(request), _headers=once
        )

        assert retried == assigned


class TestHostJobs:
    async def test_a_capacity_check_retried_answers_its_first_job_and_submits_none(
        self, client_and_queue
    ):
        clients, job_queue = client_and_queue
        await clients.operator.register_host(stated(HostCreate(
            host_id="kvm1", connection=ssh_connection(ssh_host="192.0.2.40", key_path="/keys/id"),
        )))

        once = request_identity(request_id="capacity-1", origin=injected_time.now())
        first = await clients.operator.check_capacity("kvm1", _headers=once)
        await job_queue.wait_until_idle()
        jobs = await _job_total(clients.operator)
        retried = await clients.operator.check_capacity("kvm1", _headers=once)

        assert retried.job_id == first.job_id
        assert await _job_total(clients.operator) == jobs


class TestSiteCapacity:
    @pytest_asyncio.fixture
    async def storefront(self, client_and_queue):
        """The storefront's site client, recording each request it sends."""
        sent: list[httpx.Request] = []

        class Recording(httpx.AsyncBaseTransport):
            def __init__(self) -> None:
                self._inner = served()

            async def handle_async_request(self, request):
                sent.append(request)
                return await self._inner.handle_async_request(request)

        clients, _ = client_and_queue
        await clients.operator.register_host(stated(HostCreate(
            host_id="kvm1", connection=ssh_connection(ssh_host="192.0.2.1", key_path="/keys/id"),
        )))
        await clients.operator.register_resource(
            "compute-kvm1-001", {"pool_id": "default", "total_units": 1, "host_id": "kvm1", "attributes": {}},
        )
        site = storefront_site(Recording())
        return site, sent

    async def test_the_site_client_s_requests_are_admitted_under_version_3(self, storefront):
        site, sent = storefront

        snapshot = await site.snapshot()

        assert [row["resource_id"] for row in snapshot] == ["compute-kvm1-001"]
        (request,) = sent
        assert 'tag="arkhai.market-request-signature.v3"' in request.headers["signature-input"]

    async def test_a_reserve_retried_after_its_release_answers_the_released_reservation(
        self, storefront
    ):
        site, _ = storefront
        placement = {
            "placement_key": "deal-1:hold",
            "claim": {"offering_mode": "vm", "gpu_count": 1, "host_id": "kvm1"},
        }
        once = request_identity(request_id="reserve-1", origin=injected_time.now())
        async with seller_client(served()) as seller:
            reserved = await seller.reserve(placement, _headers=once)
            capacity_reservation_id = reserved.reservation.capacity_reservation_id
            released = await site.release(capacity_reservation_id=capacity_reservation_id)

            retried = await seller.reserve(placement, _headers=once)

        assert retried.reservation.capacity_reservation_id == capacity_reservation_id
        assert retried.reservation.state == released["state"]
        assert await site.list_reservations(state="held") == []
        assert (await site.snapshot())[0]["available_units"] == 1


class TestRouteFailureAfterAuthentication:
    """A route raising after authentication is answered with a signed 500, its
    detail fixed; a ``recorded`` route answers the retry with that 500 and runs
    nothing, while a ``rerun`` route runs again."""

    @pytest.fixture
    def failing_hosts(self, client_and_queue, monkeypatch):
        """The host registry, every read and write of it failing until ``mended``."""
        working = _container_module.resolved_host_authority

        class Failing:
            updates = reads = 0

            def update_host(self, *_args, **_values):
                self.updates += 1
                raise RuntimeError("stored row unreadable: internal detail")

            def get_host(self, *_args):
                self.reads += 1
                raise RuntimeError("stored row unreadable: internal detail")

            def mended(self):
                monkeypatch.setattr(_container_module, "resolved_host_authority", working)

        failing = Failing()
        monkeypatch.setattr(_container_module, "resolved_host_authority", failing)
        return failing

    async def test_a_recorded_route_answers_its_retry_with_the_recorded_500(
        self, client_and_queue, failing_hosts
    ):
        operator = client_and_queue[0].operator

        once = request_identity(request_id="update-1", origin=injected_time.now())
        with pytest.raises(RefusalError) as failed:
            await operator.update_host(
                "kvm1", stated(HostUpdate(enabled=False)), _headers=once
            )
        failing_hosts.mended()
        with pytest.raises(RefusalError) as retried:
            await operator.update_host(
                "kvm1", stated(HostUpdate(enabled=False)), _headers=once
            )

        assert failed.value.unverified is None
        assert failed.value.status == retried.value.status == 500
        assert retried.value.body == failed.value.body
        assert "internal detail" not in str(failed.value.body)
        assert failing_hosts.updates == 1

    async def test_a_rerun_route_runs_its_retry_again(self, client_and_queue, failing_hosts):
        operator = client_and_queue[0].operator

        once = request_identity(request_id="read-1", origin=injected_time.now())
        for _ in range(2):
            with pytest.raises(RefusalError) as failed:
                await operator.get_host("kvm1", _headers=once)
            assert failed.value.unverified is None
            assert failed.value.status == 500

        assert failing_hosts.reads == 2


class TestRetention:
    async def test_a_recorded_retry_past_the_retention_is_answered_410_and_runs_nothing(
        self, held_time, client_and_queue
    ):
        operator = client_and_queue[0].operator
        await operator.create_relay(stated(_relay()))
        await operator.update_relay(
            "site-a",
            stated(RelayUpdate(label="first")),
            _headers=request_identity(request_id="label-1", origin=START),
        )
        await operator.update_relay("site-a", stated(RelayUpdate(label="later")))

        held_time.set(START + RETENTION_SECONDS + 1)
        with pytest.raises(RefusalError) as expired:
            await operator.update_relay(
                "site-a",
                stated(RelayUpdate(label="first")),
                _headers=request_identity(request_id="label-1", origin=START),
            )

        assert expired.value.unverified is None
        assert expired.value.status == 410
        assert expired.value.code == "exact_retry_expired"
        assert (await operator.get_relay("site-a")).label == "later"
