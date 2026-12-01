"""Each re-run mutation's exact retry changes nothing a later write did.

A route re-runs an exact retry only where its domain recognises the repeat as
applied, so each non-GET re-run operation the service serves -- its own and the
hosted site's -- is proven by a double-dispatch case: the request, a later
write to the same resource, then the request's exact retry, which must leave
the database (the replay table excluded) as the later write left it and answer
what the route answers now. Consume gains a variant whose later write revokes
the key, the precondition its domain answers a recorded repeat before. A
completeness test fails on any non-GET re-run operation of the route tables no
case proves.

Application integration over the composed service under injected time, through
the canonical clients: each repeats a request's origin under the request ID it
is given, so a retry is the client's own call under the same ID, and the route's
current answer is the same call under a new one.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import injected_time
import pytest
from market_authenticated_requests import REPLAY_TABLE
from arkhai_apicredits.settlement.credits_client import CreditsServiceError
from market_identity import ExactRetry
from market_site.auth import CAPACITY_ROUTE_CONTRACTS
from market_site_client.client import SiteCapacityClientError
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch, sqlite_snapshot

from apicredits_service.middleware.route_contracts import CREDITS_ROUTE_CONTRACTS

from .composition import (
    OPERATOR_SIGNER,
    START,
    Service,
    capacity_client,
    credit_request,
    gated_client,
    seed_quota,
    seller_client,
)

QUOTA = "svc-quota"
CLAIM = {"offering_mode": "api_credits", "resource_id": QUOTA, "units": 5}
LEASE_END = datetime.fromtimestamp(START, timezone.utc) + timedelta(days=1)


def _instant(at: datetime) -> str:
    return at.isoformat()


@dataclass
class World:
    """The composed service, and what a case's request left behind."""

    service: Service
    key_id: str = "key-unissued"
    secret: str = "key-unissued.secret"
    reservation_id: str = "reservation-unheld"

    @property
    def app(self) -> Any:
        return self.service.app

    def capacity(self) -> Any:
        return capacity_client(self.app, admin=False)

    async def issue(self, negotiation_id: str) -> None:
        issued = await seller_client(self.app).submit_credit_issuance(credit_request(negotiation_id, 5))
        self.key_id, self.secret = issued.key_id, str(issued.secret)

    async def reserve(self, placement_key: str) -> str:
        reservation = await self.capacity().reserve(placement_key=placement_key, claim=CLAIM)
        self.reservation_id = reservation["capacity_reservation_id"]
        return self.reservation_id


def _case(
    operation: str, call: Callable[[str | None], Awaitable[Any]], later_write: Callable[[], Awaitable[Any]],
    request_id: str,
) -> DoubleDispatchCase:
    """The request under ``request_id``, the later write, the request again
    under the same ID, and the same call under a new one for the current answer."""
    return DoubleDispatchCase(
        operation, lambda: call(request_id), later_write, lambda: call(request_id), lambda: call(None)
    )


async def _credits(call: Awaitable[Any]) -> Any:
    """What a credits call's answer means: its result, or the refusal's status
    and reason."""
    try:
        return await call
    except CreditsServiceError as refused:
        return ("refused", refused.status_code, refused.reason)


async def _site(call: Awaitable[Any]) -> Any:
    """What a capacity call's answer means: the reservation or match, or the
    refusal's status."""
    try:
        return await call
    except SiteCapacityClientError as refused:
        return ("refused", refused.status_code)


# ---------------------------------------------------------------------------
# The credits service's own re-run mutations
# ---------------------------------------------------------------------------


def _issue_case(world: World) -> DoubleDispatchCase:
    """Issuance is keyed by its fulfillment: once its key has been used, a
    re-run rotates no secret and answers the grant as it stands."""
    seller = seller_client(world.app)
    request = credit_request("neg-dd-issue", 5)

    async def issue(request_id: str | None) -> Any:
        issued = await seller.submit_credit_issuance(request, request_id=request_id)
        world.key_id = issued.key_id
        return issued

    async def later_write() -> Any:
        return await gated_client(world.app).consume(key_id=world.key_id, amount=1, idempotency_key="dd-issue-use")

    return _case("credits_issue", issue, later_write, "dd-issue-1")


def _consume_case(world: World) -> DoubleDispatchCase:
    gated = gated_client(world.app)

    async def consume(request_id: str | None) -> Any:
        return await gated.consume(key_id=world.key_id, amount=2, idempotency_key="dd-consume", request_id=request_id)

    async def later_write() -> Any:
        return await gated.consume(key_id=world.key_id, amount=1, idempotency_key="dd-later")

    return _case("credits_key_consume", consume, later_write, "dd-consume-1")


def _consume_after_revocation_case(world: World) -> DoubleDispatchCase:
    """api-credits "A consume is retried after its key was revoked"."""
    gated = gated_client(world.app)

    async def consume(request_id: str | None) -> Any:
        return await gated.consume(key_id=world.key_id, amount=2, idempotency_key="dd-revoked", request_id=request_id)

    async def later_write() -> Any:
        return await seller_client(world.app).revoke_key(world.key_id)

    return _case("credits_key_consume", consume, later_write, "dd-revoked-1")


def _consume_batch_case(world: World) -> DoubleDispatchCase:
    gated = gated_client(world.app)

    async def consume_batch(request_id: str | None) -> Any:
        return await gated.consume_batch(
            [
                {"key_id": world.key_id, "amount": 1, "idempotency_key": "dd-batch-1"},
                {"key_id": world.key_id, "amount": 1, "idempotency_key": "dd-batch-2"},
            ],
            request_id=request_id,
        )

    async def later_write() -> Any:
        return await gated.consume(key_id=world.key_id, amount=1, idempotency_key="dd-batch-3")

    return _case("credits_key_consume_batch", consume_batch, later_write, "dd-batch-1")


def _verify_case(world: World) -> DoubleDispatchCase:
    gated = gated_client(world.app)

    async def verify(request_id: str | None) -> Any:
        return await gated.verify(key_id=world.key_id, secret=world.secret, request_id=request_id)

    async def later_write() -> Any:
        return await gated.consume(key_id=world.key_id, amount=1, idempotency_key="dd-verify")

    return _case("credits_key_verify", verify, later_write, "dd-verify-1")


def _revoke_case(world: World) -> DoubleDispatchCase:
    seller = seller_client(world.app)

    async def revoke(request_id: str | None) -> Any:
        return await seller.revoke_key(world.key_id, request_id=request_id)

    async def later_write() -> Any:
        return await seller.adjust_key_balance(world.key_id, delta=3, reason="after-revoke")

    return _case("credits_key_revoke", revoke, later_write, "dd-revoke-1")


def _time_case(world: World) -> DoubleDispatchCase:
    """The time-set only moves forward: its retry after a later set is refused
    as the current instant's 409, the later instant kept."""
    admin = seller_client(world.app, signer=OPERATOR_SIGNER, role="admin")

    async def set_time(request_id: str | None) -> Any:
        return await _credits(admin.set_time(START + 100, request_id=request_id))

    async def later_write() -> Any:
        return await admin.set_time(START + 200)

    return _case("credits_system_time", set_time, later_write, "dd-time-1")


# ---------------------------------------------------------------------------
# The hosted site's re-run mutations
# ---------------------------------------------------------------------------


def _probe_case(world: World) -> DoubleDispatchCase:
    capacity = world.capacity()

    async def probe(request_id: str | None) -> Any:
        return await _site(capacity.probe(claim=CLAIM, request_id=request_id))

    async def later_write() -> Any:
        return await world.reserve("dd-probe-later")

    return DoubleDispatchCase(
        "capacity_probe", lambda: probe("dd-probe"), later_write, lambda: probe("dd-probe"), lambda: probe(None)
    )


def _reserve_case(world: World) -> DoubleDispatchCase:
    """A reserve is recognised by its placement key: retried after its release,
    it answers the released reservation and holds no new capacity."""
    capacity = world.capacity()

    async def reserve(request_id: str | None) -> Any:
        reservation = await _site(capacity.reserve(placement_key="dd-reserve", claim=CLAIM, request_id=request_id))
        if isinstance(reservation, dict):
            world.reservation_id = reservation["capacity_reservation_id"]
        return reservation

    async def later_write() -> Any:
        return await capacity.release(capacity_reservation_id=world.reservation_id)

    return DoubleDispatchCase(
        "capacity_reserve", lambda: reserve("dd-reserve-1"), later_write, lambda: reserve("dd-reserve-1"),
        lambda: reserve(None),
    )


def _commit_case(world: World) -> DoubleDispatchCase:
    """A commit retried after its reservation's release is refused, as a new
    commit is now."""
    capacity = world.capacity()

    async def commit(request_id: str | None) -> Any:
        return await _site(
            capacity.commit(
                capacity_reservation_id=world.reservation_id, lease_end_utc=_instant(LEASE_END), request_id=request_id
            )
        )

    async def request() -> Any:
        await world.reserve("dd-commit")
        return await commit("dd-commit-1")

    async def later_write() -> Any:
        return await capacity.release(capacity_reservation_id=world.reservation_id)

    return DoubleDispatchCase(
        "capacity_commit", request, later_write, lambda: commit("dd-commit-1"), lambda: commit(None)
    )


def _release_case(world: World) -> DoubleDispatchCase:
    """A release names its reservation: retried after a later reserve on the
    same quota, it answers the released reservation and frees nothing more."""
    capacity = world.capacity()

    async def release(request_id: str | None) -> Any:
        return await _site(capacity.release(capacity_reservation_id=world.reservation_id, request_id=request_id))

    async def request() -> Any:
        await world.reserve("dd-release")
        return await release("dd-release-1")

    async def later_write() -> Any:
        return await capacity.reserve(placement_key="dd-release-later", claim=CLAIM)

    return DoubleDispatchCase(
        "capacity_release", request, later_write, lambda: release("dd-release-1"), lambda: release(None)
    )


async def _leased(world: World, placement_key: str) -> str:
    reservation_id = await world.reserve(placement_key)
    await world.capacity().commit(capacity_reservation_id=reservation_id, lease_end_utc=_instant(LEASE_END))
    return reservation_id


def _activate_case(world: World) -> DoubleDispatchCase:
    """An activation is recorded once: retried after a truncation, it answers
    the lease as it stands, the truncated end kept."""
    capacity = world.capacity()

    async def activate(request_id: str | None) -> Any:
        return await _site(capacity.activate_lease(capacity_reservation_id=world.reservation_id, request_id=request_id))

    async def request() -> Any:
        await _leased(world, "dd-activate")
        return await activate("dd-activate-1")

    async def later_write() -> Any:
        return await capacity.truncate_lease(
            capacity_reservation_id=world.reservation_id, lease_end_utc=_instant(LEASE_END - timedelta(hours=2))
        )

    return DoubleDispatchCase(
        "capacity_activate_lease", request, later_write, lambda: activate("dd-activate-1"), lambda: activate(None)
    )


def _truncate_case(world: World) -> DoubleDispatchCase:
    """A truncation only moves a lease's end earlier: retried after a later,
    earlier truncation, it moves nothing."""
    capacity = world.capacity()

    async def truncate(request_id: str | None) -> Any:
        return await _site(
            capacity.truncate_lease(
                capacity_reservation_id=world.reservation_id,
                lease_end_utc=_instant(LEASE_END - timedelta(hours=1)),
                request_id=request_id,
            )
        )

    async def request() -> Any:
        await _leased(world, "dd-truncate")
        return await truncate("dd-truncate-1")

    async def later_write() -> Any:
        return await capacity.truncate_lease(
            capacity_reservation_id=world.reservation_id, lease_end_utc=_instant(LEASE_END - timedelta(hours=2))
        )

    return DoubleDispatchCase(
        "capacity_truncate_lease", request, later_write, lambda: truncate("dd-truncate-1"), lambda: truncate(None)
    )


#: Each case, and whether it needs an issued key before its request.
CASES: dict[str, tuple[Callable[[World], DoubleDispatchCase], bool]] = {
    "issue": (_issue_case, False),
    "consume": (_consume_case, True),
    "consume-after-revocation": (_consume_after_revocation_case, True),
    "consume-batch": (_consume_batch_case, True),
    "verify": (_verify_case, True),
    "revoke": (_revoke_case, True),
    "time": (_time_case, False),
    "probe": (_probe_case, False),
    "reserve": (_reserve_case, False),
    "commit": (_commit_case, False),
    "release": (_release_case, False),
    "activate-lease": (_activate_case, False),
    "truncate-lease": (_truncate_case, False),
}


def _snapshot(service: Service) -> Callable[[], object]:
    """The service's state: every table but the replay table, and its instant."""

    def snapshot() -> object:
        with sqlite3.connect(service.database) as connection:
            return sqlite_snapshot(connection, exclude={REPLAY_TABLE}), injected_time.now()

    return snapshot


@pytest.mark.parametrize("name", list(CASES))
async def test_an_exact_retry_after_a_later_write_changes_nothing(service: Service, name: str) -> None:
    build, needs_key = CASES[name]
    world = World(service)
    await seed_quota(service.app, resource_id=QUOTA)
    if needs_key:
        await world.issue(f"neg-dd-{name}")
    case = build(world)

    await run_double_dispatch(case, snapshot=_snapshot(service))


def _rerun_mutations() -> set[str]:
    """Every operation of the service's route tables that re-runs an exact
    retry and is not a read."""
    return {
        contract.operation
        for contract in CREDITS_ROUTE_CONTRACTS + CAPACITY_ROUTE_CONTRACTS
        if contract.exact_retry is ExactRetry.RERUN and contract.method != "GET"
    }


def test_every_rerun_mutation_has_a_double_dispatch_case(service: Service) -> None:
    world = World(service)
    cases = [build(world) for build, _ in CASES.values()]

    assert _rerun_mutations() == {
        "credits_issue",
        "credits_key_consume",
        "credits_key_consume_batch",
        "credits_key_verify",
        "credits_key_revoke",
        "credits_system_time",
        "capacity_probe",
        "capacity_reserve",
        "capacity_commit",
        "capacity_release",
        "capacity_activate_lease",
        "capacity_truncate_lease",
    }
    assert_complete(_rerun_mutations(), cases)
