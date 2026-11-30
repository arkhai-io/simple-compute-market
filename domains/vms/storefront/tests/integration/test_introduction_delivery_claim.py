"""An interrupted reveal on the VM storefront delivers to the seller once.

The buyer's first introduction start persists the introduction, then its
completion fails at the settlement runtime and the start answers 503. The
buyer's next start, a new request or the same request resent exactly, completes
the reveal and is the one start that claims the seller-side delivery; every
later start answers the durable reveal and sends nothing. The operator's
explicit re-delivery still sends. Requests go through the production buyer's
``IntroductionTransport`` over loopback HTTP, or, where a start is resent
exactly, the buyer's signing helper the transport signs through, and the
seller's delivery is the delivery kit's own, over one recording sink.
"""

from __future__ import annotations

import contextlib
import threading
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest
from core_buyer import signed_storefront_json
from core_buyer.negotiation_client import AuthenticatedHTTPError
from market_contact_exchange_storefront import INTRODUCTION_COMPLETION_UNAVAILABLE
from market_delivery import ConfiguredSink, DeliveryEvent, SellerIntroductionDelivery
from market_identity import TrustedIdentitySet

import market_storefront.container as container
from market_storefront.contact_exchange import build_vm_contact_exchange
from tests.introduction_deals import (
    BUYER_CONTACT,
    CONTACT_PUBLISHABLE,
    accept_introduction,
    introduction_transport,
    offer_introduction,
    publish,
)
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.loopback import serving
from tests.publication_app import BUYER_SIGNER, SITE, SITE_CONTACTS, pool, publication_app

pytestmark = pytest.mark.asyncio

#: Bound on waiting for the background dispatch to reach the sink.
_SINK_WAIT_SECONDS = 5.0

#: Bound on one loopback request.
_REQUEST_TIMEOUT_SECONDS = 10.0


class RecordingSink:
    """The seller's one configured sink: records each event it is handed."""

    def __init__(self) -> None:
        self.events: list[DeliveryEvent] = []
        self.received = threading.Event()

    def __call__(self, event: DeliveryEvent) -> None:
        self.events.append(event)
        self.received.set()


class CountingDelivery:
    """The seller's delivery, counting the dispatches the reveal schedules.

    The storefront calls the delivery inside the start request and the sinks
    run after it, so the count is settled when a start answers and shows that
    a later start scheduled nothing for the sink to receive.
    """

    def __init__(self, delivery: SellerIntroductionDelivery) -> None:
        self._delivery = delivery
        self.dispatches: list[str] = []

    def __call__(self, projection: Mapping[str, Any], agreement: Any) -> None:
        self.dispatches.append(str(projection["obligation_ref"]))
        self._delivery(projection, agreement)

    def redeliver(self, projection: Mapping[str, Any], agreement: Any):
        return self._delivery.redeliver(projection, agreement)


class CollectFailingOnce:
    """The storefront's settlement runtime, whose first collection fails.

    Every other operation, and every later collection, is the real runtime's
    over the app's database.
    """

    def __init__(self, runtime: Any) -> None:
        self._runtime = runtime
        self.failures: list[str] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._runtime, name)

    async def collect(self, **kwargs: Any) -> Any:
        if not self.failures:
            self.failures.append(kwargs["obligation_ref"])
            raise RuntimeError("settlement store unavailable")
        return await self._runtime.collect(**kwargs)


@dataclass
class InterruptedReveal:
    """An accepted introduction whose first start's completion will fail."""

    world: Any
    contact_exchange: Any
    runtime: CollectFailingOnce
    delivery: CountingDelivery
    sink: RecordingSink
    negotiation_id: str
    obligation_ref: str

    def start_body(self) -> dict[str, Any]:
        return {
            "negotiation_id": self.negotiation_id,
            "obligation_ref": self.obligation_ref,
            "contact_payload": dict(BUYER_CONTACT),
        }


@contextlib.asynccontextmanager
async def interrupted_reveal(tmp_path) -> AsyncIterator[InterruptedReveal]:
    async with publication_app(
        tmp_path,
        mechanism_fulfillment=CONTACT_PUBLISHABLE,
        contacts={SITE: SITE_CONTACTS[SITE]},
    ) as world:
        sink = RecordingSink()
        delivery = CountingDelivery(
            SellerIntroductionDelivery((ConfiguredSink("recording", sink),))
        )
        runtime = CollectFailingOnce(world.composition.runtime)
        # Composed as the lifespan composes it, with the seller's delivery and
        # a settlement runtime whose first collection fails.
        contact_exchange = build_vm_contact_exchange(
            sqlite_client=world.db,
            settlement_composition=SimpleNamespace(
                settlement_config=world.composition.settlement_config,
                repository=world.composition.repository,
                runtime=runtime,
            ),
            known_origins=(SITE,),
            delivery=delivery,
        )
        container.resolved_contact_exchange = contact_exchange
        world.pools.append(pool("broker-a", backing="unbacked"))
        await offer_introduction(world, SITE, "broker-a")
        listing = (await publish(world))["broker-a"]
        negotiation_id, obligation_ref = await accept_introduction(world, listing)
        yield InterruptedReveal(
            world, contact_exchange, runtime, delivery, sink, negotiation_id, obligation_ref
        )


async def test_an_interrupted_reveal_is_delivered_to_the_seller_once(tmp_path) -> None:
    async with interrupted_reveal(tmp_path) as reveal:
        world, contact_exchange = reveal.world, reveal.contact_exchange
        runtime, delivery, sink = reveal.runtime, reveal.delivery, reveal.sink
        negotiation_id, obligation_ref = reveal.negotiation_id, reveal.obligation_ref

        def start() -> dict[str, Any]:
            return introduction_transport(base_url).start(
                negotiation_id=negotiation_id,
                obligation_ref=obligation_ref,
                contact_payload=dict(BUYER_CONTACT),
            )

        with serving(world.app) as base_url:
            with pytest.raises(AuthenticatedHTTPError) as interrupted:
                start()
            assert "503" in str(interrupted.value)
            assert INTRODUCTION_COMPLETION_UNAVAILABLE in str(interrupted.value)
            assert runtime.failures == [obligation_ref]
            assert await contact_exchange.custody.read(obligation_ref, agreement_ref="") is not None
            assert delivery.dispatches == []

            revealed = start()
            assert revealed["revealed"] is True
            assert revealed["counterparty_contact"] == SITE_CONTACTS[SITE]
            assert delivery.dispatches == [obligation_ref]
            assert sink.received.wait(_SINK_WAIT_SECONDS)

            for _ in range(2):
                assert start()["revealed"] is True
            assert delivery.dispatches == [obligation_ref]

        (event,) = sink.events
        assert event.obligation_ref == obligation_ref
        assert event.role == "seller"
        assert event.contact == BUYER_CONTACT

        # The operator's explicit re-delivery reads the durable reveal and
        # sends it again, whatever the claim records.
        outcomes = delivery.redeliver(*await contact_exchange.seller_view(obligation_ref))
        assert [(outcome.sink, outcome.delivered) for outcome in outcomes] == [
            ("recording", True)
        ]
        assert [event.obligation_ref for event in sink.events] == [
            obligation_ref,
            obligation_ref,
        ]
        assert delivery.dispatches == [obligation_ref]


async def test_an_exact_retry_of_an_interrupted_start_completes_the_reveal_once(
    tmp_path,
) -> None:
    """The start that answered 503 is resent with its own request identity:
    the retry runs the start again, completes the reveal and dispatches to the
    seller once; a further exact retry and a new start dispatch nothing."""
    async with interrupted_reveal(tmp_path) as reveal:

        def start_exactly() -> dict[str, Any]:
            return signed_storefront_json(
                base_url + "/api/v1/introductions",
                reveal.start_body(),
                signer=BUYER_SIGNER,
                principal=BUYER_SIGNER.identity,
                method="POST",
                operation="introduction_start",
                resource=reveal.obligation_ref,
                timeout=_REQUEST_TIMEOUT_SECONDS,
                request_id="start-1",
                resolve_response_principals=lambda: TrustedIdentitySet(
                    identities=(TEST_MARKETPLACE_SIGNER.identity,)
                ),
            )

        with serving(reveal.world.app) as base_url:
            with pytest.raises(AuthenticatedHTTPError) as interrupted:
                start_exactly()
            assert interrupted.value.status_code == 503
            assert reveal.delivery.dispatches == []

            retried = start_exactly()
            assert retried["counterparty_contact"] == SITE_CONTACTS[SITE]
            assert reveal.delivery.dispatches == [reveal.obligation_ref]
            assert reveal.sink.received.wait(_SINK_WAIT_SECONDS)

            assert start_exactly() == retried
            assert introduction_transport(base_url).start(**reveal.start_body()) == retried
            assert reveal.delivery.dispatches == [reveal.obligation_ref]

        status = await reveal.runtime.get_status(reveal.negotiation_id)

    assert reveal.runtime.failures == [reveal.obligation_ref]
    assert status.status == "complete"
    (event,) = reveal.sink.events
    assert (event.obligation_ref, event.contact) == (reveal.obligation_ref, BUYER_CONTACT)
