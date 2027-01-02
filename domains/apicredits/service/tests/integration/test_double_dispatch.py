"""Each re-run mutation's exact retry changes nothing a later write did.

A route re-runs an exact retry only where its domain recognises the repeat as
applied, so each non-GET re-run operation the service serves -- its own and the
hosted site's -- is proven by a double-dispatch case: the request, a later
write to the same resource, then the request's exact retry, which must leave
the database (the replay table excluded) as the later write left it and answer
what the route answers now. Consume gains a variant whose later write revokes
the key, the precondition its domain answers a recorded repeat before. A
completeness test fails on any non-GET re-run operation of the specification no
case proves.

Application integration over the composed service under injected time, through its
generated client: a retry is the call given the first one's request ID and origin, and
the route's current answer is the same call under a new ID.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import injected_time
import pytest
from apicredits_service_client import RefusalError
from market_authenticated_requests import REPLAY_TABLE, load_specification
from market_identity import ExactRetry
from request_replay.harness import DoubleDispatchCase, assert_complete, run_double_dispatch, sqlite_snapshot

from .composition import (
    START,
    Service,
    credit_request,
    gated_client,
    operator_client,
    repeating,
    seed_quota,
    seller_client,
)

QUOTA = "svc-quota"
CLAIM = {"offering_mode": "api_credits", "resource_id": QUOTA, "units": 5}
LEASE_END = datetime.fromtimestamp(START, timezone.utc) + timedelta(days=1)


def _instant(at: datetime) -> str:
    return at.isoformat()


def _spend(amount: int, idempotency_key: str) -> dict[str, Any]:
    return {"amount": amount, "idempotency_key": idempotency_key}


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

    async def issue(self, negotiation_id: str) -> None:
        issued = await seller_client(self.app).submit_credit_issuance(credit_request(negotiation_id, 5))
        self.key_id, self.secret = issued.key_id, str(issued.secret)

    async def reserve(self, placement_key: str) -> str:
        placed = await seller_client(self.app).reserve({"placement_key": placement_key, "claim": CLAIM})
        self.reservation_id = placed.reservation.capacity_reservation_id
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


def _request(request_id: str | None) -> dict[str, Any]:
    """The keyword arguments of a call under ``request_id``, or under one of its own."""
    return {} if request_id is None else repeating(request_id)


async def _answer(call: Awaitable[Any]) -> Any:
    """What a call is answered: its result, or the refusal's status and body."""
    try:
        return await call
    except RefusalError as refused:
        return ("refused", refused.status, refused.body)


# ---------------------------------------------------------------------------
# The credits service's own re-run mutations
# ---------------------------------------------------------------------------


def _issue_case(world: World) -> DoubleDispatchCase:
    """Issuance is keyed by its fulfillment: once its key has been used, a
    re-run rotates no secret and answers the grant as it stands."""
    seller = seller_client(world.app)
    request = credit_request("neg-dd-issue", 5)

    async def issue(request_id: str | None) -> Any:
        issued = await seller.submit_credit_issuance(request, **_request(request_id))
        world.key_id = issued.key_id
        return issued

    async def later_write() -> Any:
        return await gated_client(world.app).consume(world.key_id, _spend(1, "dd-issue-use"))

    return _case("credits_issue", issue, later_write, "dd-issue-1")


def _consume_case(world: World) -> DoubleDispatchCase:
    gated = gated_client(world.app)

    async def consume(request_id: str | None) -> Any:
        return await gated.consume(world.key_id, _spend(2, "dd-consume"), **_request(request_id))

    async def later_write() -> Any:
        return await gated.consume(world.key_id, _spend(1, "dd-later"))

    return _case("credits_key_consume", consume, later_write, "dd-consume-1")


def _consume_after_revocation_case(world: World) -> DoubleDispatchCase:
    """api-credits "A consume is retried after its key was revoked"."""
    gated = gated_client(world.app)

    async def consume(request_id: str | None) -> Any:
        return await gated.consume(world.key_id, _spend(2, "dd-revoked"), **_request(request_id))

    async def later_write() -> Any:
        return await seller_client(world.app).revoke_key(world.key_id)

    return _case("credits_key_consume", consume, later_write, "dd-revoked-1")


def _consume_batch_case(world: World) -> DoubleDispatchCase:
    gated = gated_client(world.app)

    async def consume_batch(request_id: str | None) -> Any:
        return await gated.consume_batch(
            {"items": [{"key_id": world.key_id, **_spend(1, name)} for name in ("dd-batch-1", "dd-batch-2")]},
            **_request(request_id),
        )

    async def later_write() -> Any:
        return await gated.consume(world.key_id, _spend(1, "dd-batch-3"))

    return _case("credits_key_consume_batch", consume_batch, later_write, "dd-batch-1")


def _verify_case(world: World) -> DoubleDispatchCase:
    gated = gated_client(world.app)

    async def verify(request_id: str | None) -> Any:
        return await gated.verify(world.key_id, {"secret": world.secret}, **_request(request_id))

    async def later_write() -> Any:
        return await gated.consume(world.key_id, _spend(1, "dd-verify"))

    return _case("credits_key_verify", verify, later_write, "dd-verify-1")


def _revoke_case(world: World) -> DoubleDispatchCase:
    seller = seller_client(world.app)

    async def revoke(request_id: str | None) -> Any:
        return await seller.revoke_key(world.key_id, **_request(request_id))

    async def later_write() -> Any:
        return await seller.adjust_key_balance(world.key_id, {"delta": 3, "reason": "after-revoke"})

    return _case("credits_key_revoke", revoke, later_write, "dd-revoke-1")


def _time_case(world: World) -> DoubleDispatchCase:
    """The time-set only moves forward: its retry after a later set is refused
    as the current instant's 409, the later instant kept."""
    admin = operator_client(world.app)

    async def set_time(request_id: str | None) -> Any:
        return await _answer(admin.set_time({"now": START + 100}, **_request(request_id)))

    async def later_write() -> Any:
        return await admin.set_time({"now": START + 200})

    return _case("credits_system_time", set_time, later_write, "dd-time-1")


# ---------------------------------------------------------------------------
# The hosted site's re-run mutations
# ---------------------------------------------------------------------------


def _probe_case(world: World) -> DoubleDispatchCase:
    site = seller_client(world.app)

    async def probe(request_id: str | None) -> Any:
        return await _answer(site.probe({"claim": CLAIM}, **_request(request_id)))

    async def later_write() -> Any:
        return await world.reserve("dd-probe-later")

    return DoubleDispatchCase(
        "capacity_probe", lambda: probe("dd-probe"), later_write, lambda: probe("dd-probe"), lambda: probe(None)
    )


def _reserve_case(world: World) -> DoubleDispatchCase:
    """A reserve is recognised by its placement key: retried after its release,
    it answers the released reservation and holds no new capacity."""
    site = seller_client(world.app)

    async def reserve(request_id: str | None) -> Any:
        placed = await site.reserve({"placement_key": "dd-reserve", "claim": CLAIM}, **_request(request_id))
        world.reservation_id = placed.reservation.capacity_reservation_id
        return placed

    async def later_write() -> Any:
        return await site.release({"capacity_reservation_id": world.reservation_id})

    return DoubleDispatchCase(
        "capacity_reserve", lambda: reserve("dd-reserve-1"), later_write, lambda: reserve("dd-reserve-1"),
        lambda: reserve(None),
    )


def _commit_case(world: World) -> DoubleDispatchCase:
    """A commit retried after its reservation's release is refused, as a new
    commit is now."""
    site = seller_client(world.app)

    async def commit(request_id: str | None) -> Any:
        return await _answer(
            site.commit(world.reservation_id, {"lease_end_utc": _instant(LEASE_END)}, **_request(request_id))
        )

    async def request() -> Any:
        await world.reserve("dd-commit")
        return await commit("dd-commit-1")

    async def later_write() -> Any:
        return await site.release({"capacity_reservation_id": world.reservation_id})

    return DoubleDispatchCase(
        "capacity_commit", request, later_write, lambda: commit("dd-commit-1"), lambda: commit(None)
    )


def _release_case(world: World) -> DoubleDispatchCase:
    """A release names its reservation: retried after a later reserve on the
    same quota, it answers the released reservation and frees nothing more."""
    site = seller_client(world.app)

    async def release(request_id: str | None) -> Any:
        return await _answer(site.release({"capacity_reservation_id": world.reservation_id}, **_request(request_id)))

    async def request() -> Any:
        await world.reserve("dd-release")
        return await release("dd-release-1")

    async def later_write() -> Any:
        return await site.reserve({"placement_key": "dd-release-later", "claim": CLAIM})

    return DoubleDispatchCase(
        "capacity_release", request, later_write, lambda: release("dd-release-1"), lambda: release(None)
    )


async def _leased(world: World, placement_key: str) -> str:
    reservation_id = await world.reserve(placement_key)
    await seller_client(world.app).commit(reservation_id, {"lease_end_utc": _instant(LEASE_END)})
    return reservation_id


def _activate_case(world: World) -> DoubleDispatchCase:
    """An activation is recorded once: retried after a truncation, it answers
    the lease as it stands, the truncated end kept."""
    site = seller_client(world.app)

    async def activate(request_id: str | None) -> Any:
        return await _answer(site.activate_lease(world.reservation_id, **_request(request_id)))

    async def request() -> Any:
        await _leased(world, "dd-activate")
        return await activate("dd-activate-1")

    async def later_write() -> Any:
        return await site.truncate_lease(
            world.reservation_id, {"lease_end_utc": _instant(LEASE_END - timedelta(hours=2))}
        )

    return DoubleDispatchCase(
        "capacity_activate_lease", request, later_write, lambda: activate("dd-activate-1"), lambda: activate(None)
    )


def _truncate_case(world: World) -> DoubleDispatchCase:
    """A truncation only moves a lease's end earlier: retried after a later,
    earlier truncation, it moves nothing."""
    site = seller_client(world.app)

    async def truncate(request_id: str | None) -> Any:
        return await _answer(
            site.truncate_lease(
                world.reservation_id,
                {"lease_end_utc": _instant(LEASE_END - timedelta(hours=1))},
                **_request(request_id),
            )
        )

    async def request() -> Any:
        await _leased(world, "dd-truncate")
        return await truncate("dd-truncate-1")

    async def later_write() -> Any:
        return await site.truncate_lease(
            world.reservation_id, {"lease_end_utc": _instant(LEASE_END - timedelta(hours=2))}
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
    """Every operation of the service's specification that re-runs an exact
    retry and is not a read."""
    return {
        operation.signed_operation
        for operation in load_specification("apicredits_service").operations
        if operation.exact_retry is ExactRetry.RERUN and operation.method != "GET"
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
