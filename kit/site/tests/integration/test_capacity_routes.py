"""What the capacity routes refuse and answer, under the admission core.

Library integration over a real ledger and a real SQLite replay store. A case
reaches the routes through the typed client, and signs a request raw only for a
rejection path the typed client does not construct, since its signatures require
what that request omits or forbid what it carries; each refusal asserts its
status and that the ledger is unchanged.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from injected_time import InjectedTime
from market_site_client import SiteCapacityClientError

from .site_authority import (
    CLAIM,
    HOST_ID,
    POOL_ID,
    SiteAuthority,
    migrated_ledger,
    migrated_replay_database,
    send_signed,
    start_authority,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("source")]


@pytest.fixture
def authority(tmp_path: Path) -> SiteAuthority:
    ledger = migrated_ledger(tmp_path / "ledger.sqlite3")
    ledger.register_resource(resource_id=HOST_ID, pool_id=POOL_ID, total_units=8, host_id=HOST_ID)
    return start_authority(ledger, migrated_replay_database(tmp_path / "replay.sqlite3"))


@pytest.mark.parametrize(
    "placement",
    [{}, {"placement_key": ""}, {"placement_key": None}],
    ids=["absent", "empty", "null"],
)
async def test_a_reserve_naming_no_placement_is_refused_and_admits_nothing(
    authority: SiteAuthority, placement: dict
):
    # Rejection path: a reserve with no placement key, which the typed client
    # cannot send. A key inside the deal ref names no placement.
    response = await send_signed(
        authority.app,
        "POST",
        "/api/v1/capacity/reservations",
        operation="capacity_reserve",
        request_id="reserve-unplaced",
        body={**placement, "claim": dict(CLAIM), "deal_ref": {"placement_key": "neg-1:settlement"}},
    )

    assert response.status_code == 422
    assert authority.ledger.list_reservations() == []


async def test_a_release_naming_only_an_escrow_is_refused_and_releases_nothing(
    authority: SiteAuthority,
):
    reserved = authority.ledger.reserve(
        placement_key="neg-1:settlement", claim=CLAIM, deal_ref={"escrow_uid": "0xesc"}
    )

    # Rejection path: a release naming an escrow and no reservation, which the
    # typed client cannot send. The release route binds its resource from the
    # body's reservation, so the admission core refuses it before the route.
    response = await send_signed(
        authority.app,
        "POST",
        "/api/v1/capacity/releases",
        operation="capacity_release",
        request_id="release-by-escrow",
        body={"deal_ref": {"escrow_uid": "0xesc"}},
    )

    assert response.status_code == 400
    held = authority.ledger.get_reservation(reserved["capacity_reservation_id"])
    assert held["state"] == "reserved"


# The commit's activation deadline, through the typed client under the admission
# core: application integration of the site's own routes.


async def test_a_commit_above_its_pools_deadline_answers_409_and_records_nothing(
    authority: SiteAuthority,
):
    authority.ledger._pool_facts.change(POOL_ID, delivery_deadline_seconds=900)
    reserved = await authority.client().reserve(
        placement_key="neg-2:settlement", claim=CLAIM, request_id="reserve-above-pool"
    )

    with pytest.raises(SiteCapacityClientError) as refused:
        await authority.client().commit(
            capacity_reservation_id=reserved["capacity_reservation_id"],
            lease_end_utc="2099-01-01T00:00:00+00:00",
            delivery_deadline_seconds=1800,
            request_id="commit-above-pool",
        )

    assert refused.value.status_code == 409
    held = authority.ledger.get_reservation(reserved["capacity_reservation_id"])
    assert (held["state"], held["activation_deadline_utc"]) == ("reserved", None)


async def test_the_commits_signed_answer_carries_the_recorded_deadline(
    authority: SiteAuthority, source: InjectedTime
):
    authority.ledger._pool_facts.change(POOL_ID, delivery_deadline_seconds=1800)
    reserved = await authority.client().reserve(
        placement_key="neg-3:settlement", claim=CLAIM, request_id="reserve-with-deadline"
    )

    committed = await authority.client().commit(
        capacity_reservation_id=reserved["capacity_reservation_id"],
        lease_end_utc="2099-01-01T00:00:00+00:00",
        delivery_deadline_seconds=1200,
        request_id="commit-with-deadline",
    )

    expected = datetime.fromtimestamp(source.now() + 1200, timezone.utc).isoformat()
    assert committed["activation_deadline_utc"] == expected
    assert authority.ledger.get_reservation(reserved["capacity_reservation_id"])[
        "activation_deadline_utc"
    ] == expected


@pytest.mark.parametrize("value", [0, -60])
async def test_a_commit_naming_a_deadline_that_is_not_positive_is_refused(
    authority: SiteAuthority, value: int
):
    reserved = await authority.client().reserve(
        placement_key="neg-4:settlement", claim=CLAIM, request_id=f"reserve-{value}"
    )

    with pytest.raises(SiteCapacityClientError) as refused:
        await authority.client().commit(
            capacity_reservation_id=reserved["capacity_reservation_id"],
            lease_end_utc="2099-01-01T00:00:00+00:00",
            delivery_deadline_seconds=value,
            request_id=f"commit-not-positive-{value}",
        )

    assert refused.value.status_code == 422
    assert authority.ledger.get_reservation(
        reserved["capacity_reservation_id"]
    )["state"] == "reserved"


async def test_a_commit_naming_a_deadline_that_is_not_whole_seconds_is_refused(
    authority: SiteAuthority,
):
    reserved = authority.ledger.reserve(placement_key="neg-5:settlement", claim=CLAIM)
    reservation_id = reserved["capacity_reservation_id"]

    # Rejection path: values the typed client's integer argument does not admit.
    for index, value in enumerate((1.5, "1800", True)):
        response = await send_signed(
            authority.app,
            "POST",
            f"/api/v1/capacity/reservations/{reservation_id}/commit",
            operation="capacity_commit",
            resource=reservation_id,
            request_id=f"commit-malformed-{index}",
            body={"lease_end_utc": "2099-01-01T00:00:00+00:00", "delivery_deadline_seconds": value},
        )
        assert response.status_code == 422

    assert authority.ledger.get_reservation(reservation_id)["state"] == "reserved"
