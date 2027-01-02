"""Introduction retention on the VM storefront, through its typed clients.

A storefront composing contact exchange discloses its retention window before a
buyer hands anything over, lets an operator delete one introduction's payloads,
and runs the retention sweep as a lifecycle loop an operator can preview and
step. Every check goes through the client a deployed caller uses: the
the administrator's for health, administration, and lifecycle, and the buyer's
for the reveal.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from market_contact_exchange_storefront import IntroductionPayloadsDeletedError
from vm_storefront_client import RefusalError

from tests.admission import preview_cycle, run_cycle
from tests.introduction_deals import (
    CONTACT_PUBLISHABLE,
    accept_introduction,
    deleted_at,
    offer_introduction,
    publish,
    reveal,
)
from tests.publication_app import SITE, SITE_CONTACTS, pool, publication_app

pytestmark = pytest.mark.asyncio

_DEFAULT_WINDOW_DAYS = 30


def _backdate_reveal(db_path: str, obligation_ref: str, *, days: int) -> None:
    """Make one revealed introduction ``days`` old.

    Service-internal precondition state no API can express: the reveal time is
    the storefront's clock when custody stores it, and custody's triggers refuse
    any change to it. The fixture steps around them the way a database owner
    repairing data would, and restores them before the storefront reads again.
    """
    conn = sqlite3.connect(db_path)
    try:
        triggers = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger' "
            "AND tbl_name='custody_introductions'"
        ).fetchall()
        for name, _ in triggers:
            conn.execute(f"DROP TRIGGER {name}")
        conn.execute(
            "UPDATE custody_introductions SET revealed_at=? WHERE introduction_id=?",
            (
                (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                obligation_ref,
            ),
        )
        for _, sql in triggers:
            conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
async def world(tmp_path):
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: SITE_CONTACTS[SITE]},
    ) as app:
        app.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(app, SITE, "broker-a")
        yield app


async def test_readiness_discloses_the_window_the_reveal_carries(world) -> None:
    health = await world.client.get_health()
    disclosure = health.disclosures["introduction_retention"]
    assert disclosure["scope"] == "introduction_record"
    assert disclosure["window_seconds"] == _DEFAULT_WINDOW_DAYS * 86400

    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    revealed = await reveal(world.buyer, negotiation_id, obligation_ref)
    assert revealed.retention == disclosure


async def test_operator_deletion_keeps_the_deal_and_stops_every_reveal(world) -> None:
    listing = (await publish(world))["broker-a"]
    negotiation_id, obligation_ref = await accept_introduction(world, listing)
    await reveal(world.buyer, negotiation_id, obligation_ref)
    deleted = await world.client.delete_introduction_payloads(obligation_ref)
    again = await world.client.delete_introduction_payloads(obligation_ref)
    with pytest.raises(RefusalError) as on_read:
        await world.buyer.read_introduction(obligation_ref)
    with pytest.raises(RefusalError) as on_start:
        await reveal(world.buyer, negotiation_id, obligation_ref)

    assert deleted.redacted is True
    assert again.to_dict() == {**deleted.to_dict(), "redacted": False}
    assert deleted_at(on_read.value) == deleted_at(on_start.value) == deleted.payloads_deleted_at
    # Operator re-delivery reads the durable reveal, so it has nothing to send.
    with pytest.raises(IntroductionPayloadsDeletedError):
        await world.contact_exchange.seller_view(obligation_ref)
    # The deal remains: its obligation record still resolves.
    assert (
        await world.composition.repository.load_settlement_obligation(obligation_ref)
        is not None
    )


async def test_the_retention_sweep_deletes_what_its_preview_named(world) -> None:
    listing = (await publish(world))["broker-a"]
    refs = []
    for _ in range(2):
        negotiation_id, obligation_ref = await accept_introduction(world, listing)
        await reveal(world.buyer, negotiation_id, obligation_ref)
        refs.append(obligation_ref)
    expired, fresh = refs
    _backdate_reveal(world.db.db_path, expired, days=_DEFAULT_WINDOW_DAYS + 1)

    preview = await preview_cycle(world.client, "introduction-retention")
    assert preview["eligible"] == [expired]
    assert await world.buyer.read_introduction(expired)

    stepped = await run_cycle(world.client, "introduction-retention")
    assert (stepped["loop"], stepped["deleted"]) == ("introduction_retention", 1)
    with pytest.raises(RefusalError):
        await world.buyer.read_introduction(expired)
    assert (await world.buyer.read_introduction(fresh)).counterparty_contact == SITE_CONTACTS[SITE]
