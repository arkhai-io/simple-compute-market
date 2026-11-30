"""Seller-side delivery rides the reveal without ever gating it."""

from __future__ import annotations

import asyncio
import json
import threading
import time

import pytest
from market_contact_exchange_storefront import IntroductionPayloadsDeletedError
from market_delivery import (
    ConfiguredSink,
    DeliveryConfigurationError,
    DeliveryError,
    SellerIntroductionDelivery,
    build_delivery_sinks,
    load_delivery_config,
)
from market_identity import Ed25519Signer

from arkhai_bare_metal_storefront.config import load_storefront_settings
from arkhai_bare_metal_storefront.delivery import storefront_introduction_delivery

from loopback import serving
from storefront_configuration import write_configuration
from test_http_introductions import (
    _BUYER_CONTACT,
    _SELLER_CONTACT,
    _accept_and_start,
    _app,
    _insert_contact_listing,
    _introductions,
    _runtime,
)


def _recording_sink(received, *, name="recorder", timeout_seconds=10.0):
    return ConfiguredSink(
        name=name,
        sink=lambda event: received.append(event),
        timeout_seconds=timeout_seconds,
    )


async def _await_delivery(received: list, *, expected: int = 1) -> None:
    """Background dispatch is fire-and-forget; give it a bounded moment."""

    for _ in range(200):
        if len(received) >= expected:
            return
        await asyncio.sleep(0.01)


async def test_the_reveal_tells_the_seller_its_own_half(tmp_path) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    received: list = []
    object.__setattr__(
        runtime,
        "introduction_delivery",
        SellerIntroductionDelivery((_recording_sink(received),)),
    )
    option = await _insert_contact_listing(runtime)

    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref, projection = await _accept_and_start(base_url, option)
        assert projection["counterparty_contact"] == _SELLER_CONTACT
        await _await_delivery(received)

    (event,) = received
    assert event.role == "seller"
    assert event.contact == _BUYER_CONTACT
    assert event.obligation_ref == obligation_ref
    assert event.agreement_ref == negotiation_id
    assert event.counterparty.startswith("eip191:")
    assert event.context["channel"] == "telegram"
    status = await runtime.settlement_runtime.get_status(negotiation_id)
    assert status.status == "complete"


async def test_every_sink_failing_leaves_the_reveal_and_the_deal_intact(
    tmp_path,
) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))

    def explode(event):
        raise DeliveryError("the operator's endpoint returned status 500")

    object.__setattr__(
        runtime,
        "introduction_delivery",
        SellerIntroductionDelivery(
            (ConfiguredSink(name="broken", sink=explode),)
        ),
    )
    option = await _insert_contact_listing(runtime)

    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref, projection = await _accept_and_start(base_url, option)

    assert projection["revealed"] is True
    assert projection["counterparty_contact"] == _SELLER_CONTACT
    status = await runtime.settlement_runtime.get_status(negotiation_id)
    assert status.status == "complete"
    record = await runtime.contact_exchange.custody.read(obligation_ref, agreement_ref="")
    assert record is not None


async def test_a_hanging_sink_does_not_extend_the_counterparty_request(
    tmp_path,
) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    release = threading.Event()

    def hangs(event):
        release.wait(30)

    object.__setattr__(
        runtime,
        "introduction_delivery",
        SellerIntroductionDelivery(
            (ConfiguredSink(name="hangs", sink=hangs, timeout_seconds=5.0),)
        ),
    )
    option = await _insert_contact_listing(runtime)

    try:
        with serving(_app(runtime)) as base_url:
            started = time.monotonic()
            _, _, projection = await _accept_and_start(base_url, option)
            elapsed = time.monotonic() - started
            assert projection["revealed"] is True
            # The counterparty's request is finished while the sink it
            # triggered is still blocked: delivery is not on that path.
            assert elapsed < 5
            assert not release.is_set()
            release.set()
    finally:
        release.set()


async def test_a_repeat_start_announces_one_introduction_once(tmp_path) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    received: list = []
    object.__setattr__(
        runtime,
        "introduction_delivery",
        SellerIntroductionDelivery((_recording_sink(received),)),
    )
    option = await _insert_contact_listing(runtime)

    with serving(_app(runtime)) as base_url:
        negotiation_id, obligation_ref, _ = await _accept_and_start(base_url, option)
        await _await_delivery(received)
        first = len(received)
        again = _introductions(base_url).start(
            negotiation_id=negotiation_id,
            obligation_ref=obligation_ref,
            contact_payload=dict(_BUYER_CONTACT),
        )
        assert again["revealed"] is True
        await asyncio.sleep(0.2)

    assert first == 1
    assert len(received) == 1


async def test_redelivery_sends_the_same_introduction_again(tmp_path) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        _, obligation_ref, _ = await _accept_and_start(base_url, option)

    received: list = []
    outcomes = SellerIntroductionDelivery((_recording_sink(received),)).redeliver(
        *await runtime.contact_exchange.seller_view(obligation_ref)
    )

    assert [outcome.delivered for outcome in outcomes] == [True]
    assert received[0].contact == _BUYER_CONTACT
    assert received[0].role == "seller"

    with pytest.raises(ValueError, match="not been revealed"):
        await runtime.contact_exchange.seller_view("f" * 64)


async def test_redelivery_of_a_deleted_introduction_contacts_no_sink(tmp_path) -> None:
    runtime = _runtime(str(tmp_path / "storefront.db"))
    option = await _insert_contact_listing(runtime)
    with serving(_app(runtime)) as base_url:
        _, obligation_ref, _ = await _accept_and_start(base_url, option)
    deleted = await runtime.delete_introduction(obligation_ref)
    assert deleted is not None

    received: list = []
    with pytest.raises(IntroductionPayloadsDeletedError) as refused:
        SellerIntroductionDelivery((_recording_sink(received),)).redeliver(
            *await runtime.contact_exchange.seller_view(obligation_ref)
        )
    assert refused.value.payloads_deleted_at == deleted["payloads_deleted_at"]
    assert received == []


def test_delivery_configuration_is_read_from_the_storefronts_configuration_files(
    monkeypatch, tmp_path
) -> None:
    target = tmp_path / "introductions.jsonl"
    write_configuration(
        monkeypatch,
        tmp_path,
        {"Delivery": {"enabled": ["file"], "file": {"path": str(target)}}},
    )

    delivery = storefront_introduction_delivery(
        load_storefront_settings().delivery,
        known_origins={"default"},
        signer=Ed25519Signer(b"s" * 32),
    )

    assert delivery is not None
    assert [sink.name for sink in delivery.sinks] == ["file"]


def test_no_delivery_configured_installs_no_dispatch(monkeypatch, tmp_path) -> None:
    write_configuration(monkeypatch, tmp_path)

    assert (
        storefront_introduction_delivery(
            load_storefront_settings().delivery,
            known_origins={"default"},
            signer=Ed25519Signer(b"s" * 32),
        )
        is None
    )


def test_an_operator_mistake_fails_before_any_deal_exists() -> None:
    with pytest.raises(DeliveryConfigurationError, match="not installed"):
        storefront_introduction_delivery(
            {"enabled": ["pigeon"], "pigeon": {}},
            known_origins={"default"},
            signer=Ed25519Signer(b"s" * 32),
        )


async def test_a_credentialed_sink_stays_out_of_every_public_surface(tmp_path) -> None:
    config = load_delivery_config(
        {
            "enabled": ["webhook"],
            "webhook": {"url": "https://hooks.invalid/T0/secret-token"},
        }
    )
    built = build_delivery_sinks(config)

    runtime = _runtime(str(tmp_path / "storefront.db"))
    object.__setattr__(
        runtime, "introduction_delivery", SellerIntroductionDelivery(built.sinks)
    )
    composition = runtime.settlement_composition
    readiness = await composition.readiness(clauses=())
    published = json.dumps(
        {
            "readiness": [item.model_dump(mode="json") for item in readiness],
            "runtime": repr(runtime),
            "sinks": [sink.name for sink in built.sinks],
        },
        default=str,
    )

    assert "secret-token" not in published


def test_a_multi_site_storefront_must_route_its_deliveries(tmp_path) -> None:
    with pytest.raises(DeliveryConfigurationError, match="Delivery.origins"):
        storefront_introduction_delivery(
            {"enabled": ["file"], "file": {"path": str(tmp_path / "x.jsonl")}},
            known_origins={"rack-a", "rack-b"},
            signer=Ed25519Signer(b"s" * 32),
        )
