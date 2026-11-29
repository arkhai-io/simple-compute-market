"""What the capacity routes' wire refuses, under the admission core.

Library integration over a real ledger and a real SQLite replay store. Each case
is a rejection path the typed client does not construct, since its signatures
require what these requests omit, so each request is signed raw; each asserts
the refusal's status and that the ledger is unchanged.
"""

from __future__ import annotations

from pathlib import Path

import pytest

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
