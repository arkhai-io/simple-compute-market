"""The VM buyer's selection of a priced option negotiates to acceptance.

A fresh VM negotiation names its settlement option explicitly, and a selection
carries no shape of its own: whether it bargains an amount is read from the
option it selects. The production buyer client and the served storefront must
agree on that, or the seller refuses the buyer's opening for a missing amount.

The buyer's acceptance-bound pricing record holds the seller-signed publication
whose ``pricing`` object carries the family rates; the seller's signed acceptance
pins the multiplier and that rate structure's digest, and the buyer verifies both
against the record when it accepts and again from its archived evidence on resume.

A buyer that names no horizon on a recurring option leaves it to the seller to
resolve; the buyer's own checks on the signed acceptance must then admit what the
served storefront signed. A horizon the buyer names must leave room to deliver
after the latest approval, and a refusal names the shortest one that does.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import sqlite3
from dataclasses import asdict

import pytest

from arkhai_vms import (
    make_vm_provision_terms,
    normalize_vm_provision_terms,
    vm_listing_resource_shape,
)
from arkhai_vms_buyer.buyer_client import negotiate_with_seller
from arkhai_vms_buyer.evidence import evidence_store
from arkhai_vms_buyer.pricing_record import (
    retained_pricing_record,
    verify_pricing_acceptance,
    verify_recovered_pricing,
)
from arkhai_vms_buyer.registry_listing import domain_listing_record
from arkhai_vms_buyer.settlement_composition import (
    accepted_listing_record,
    buyer_settlement_registry,
    buyer_stage,
)
from arkhai_vms_negotiation.amounts import (
    quote_from_multiplier,
    rate_structure_digest,
    selected_billing_basis,
)
from core_buyer.profile_service import PROFILE_STORE_ENV
from core_buyer.settlement import SelectedSettlementOption
from market_alkahest.dev_chain import anvil_address_book_path
from market_core.schemas import Agreement, SettlementOption, SettlementSelection
from market_identity import MarketRequest, TrustedIdentitySet, sign_market_request
from market_settlement_runtime.horizon import check_accepted_horizon
from storefront_client import StorefrontClientError

from tests._settings_overrides import settings_overrides, replaced_setting
from market_storefront.utils import config as storefront_config
from tests.fake_site import TEST_MARKETPLACE_SIGNER
from tests.integration.test_publication_approval import _approve
from tests.introduction_deals import publish, vm_provision
from tests.loopback import serving
from tests.publication_app import BUYER_SIGNER, pool, publication_app, settlement_clause
from tests.recurring_world import (
    APPROVAL_WINDOW_SECONDS,
    DELIVERY_DEADLINE_SECONDS,
    MAX_DURATION_SECONDS,
    MECHANISM as RECURRING_MECHANISM,
    PAYEE,
    PERIOD,
    PERIOD_SECONDS,
    SHAPE_PRICING,
    payment_clause,
    recurring_world,
)

# VM may publish Alkahest for an unbacked pool in this composition double.
_ALKAHEST_PUBLISHABLE = {"alkahest.v1": False, "arkhai.payments.v1": True}


def _buyer_chain(tmp_path, monkeypatch, address_book) -> None:
    """The buyer's configured anvil chain, with the address book the seller uses.

    The buyer reads the arbiter's codec from it to check the plan's demand.
    """
    config_dir = tmp_path / "buyer-config" / "arkhai"
    config_dir.mkdir(parents=True)
    (config_dir / "buyer.toml").write_text(
        "[chains.anvil]\n"
        'rpc_url = "http://anvil.test"\n'
        "\n"
        "[Settlement.alkahest]\n"
        f'address_books = {{ anvil = "{address_book}" }}\n'
    )
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_dir.parent))


def _as_published(world, listing: dict) -> dict:
    """The storefront's listing beside its signed publication and trust, as a
    registry returns them. A storefront's local listing alone cannot prove a
    published rate."""
    return {**listing, **_registry_listing(world, listing["listing_id"])}


def _registry_listing(world, listing_id: str) -> dict:
    """The body the storefront published, with nothing of its local listing,
    beside the seller-signed publication proof and publisher trust a registry
    keeps for it. The proof is signed here with the seller's key, standing for
    the registry's retained record of the storefront's signed request."""
    publication = world.registries.to("publish", listing_id)[0][1]
    body = json.dumps(publication).encode()
    publisher = TrustedIdentitySet(identities=(TEST_MARKETPLACE_SIGNER.identity,))
    request = sign_market_request(
        signer=TEST_MARKETPLACE_SIGNER,
        request=MarketRequest(
            method="POST", role="seller", operation="listing.publish", resource=None,
            request_id="buyer-selection-publication", origin=1_793_966_340,
        ),
        # The registry the storefront published to is the audience; any principal
        # stands for it here, since evidence verification checks no audience.
        body=body, created=1_793_966_340, audience=publisher,
    ).record
    assert request is not None
    return {
        **publication,
        "publisher_principals": publisher.model_dump(mode="json"),
        "publication": {
            "body_base64": base64.b64encode(body).decode(),
            "request": request.model_dump(mode="json"),
        },
    }


@contextlib.asynccontextmanager
async def _priced_alkahest_world(tmp_path, monkeypatch, *, shape_priced: bool):
    """An unbacked pool publishing two priced Alkahest options, shape-priced from
    the pool's family rates when ``shape_priced``, beside the buyer's configured
    chain. Yields the world and the storefront's published listing, with the
    settings its negotiation reads in force."""
    book = json.loads(anvil_address_book_path().read_text())
    # Deterministic local contract fixture; never used on a public network.
    book["arbiters_addresses"]["erc20_splitter"] = "0x" + "44" * 20
    address_book = tmp_path / "alkahest.json"
    address_book.write_text(json.dumps(book))
    _buyer_chain(tmp_path, monkeypatch, address_book)
    async with publication_app(
        tmp_path, mechanism_fulfillment=_ALKAHEST_PUBLISHABLE, negotiation=True
    ) as world:
        pricing = ({"gpu": {"H100": {"rates": [{
            "asset": "0x" + "22" * 20, "rate": "100", "per": "hour",
        }]}}} if shape_priced else {})
        clause = settlement_clause()
        if shape_priced:
            clause.pop("rate")
            clause.pop("per")
        world.set_settlement_clauses([clause])
        world.pools.append(pool("broker-a", backing="unbacked", pricing=pricing))
        configured = storefront_config.settlement_config_mapping()
        configured["alkahest"].update(
            release_models=["recipient", "interruptible"],
            address_books={"anvil": str(address_book)},
            interruptible_oracle_addresses=["0x" + "cd" * 20],
        )
        world.composition.settlement_config = world.composition.configuration_registry.resolve(
            configured, role="seller"
        )
        with replaced_setting("settlement", configured):
            listing = (await publish(world))["broker-a"]
        with (
            settings_overrides(**{"capacity.hold_ttl_seconds": 900}),
            replaced_setting("settlement", configured),
        ):
            yield world, listing


def _alkahest_options(listing: dict) -> list[dict]:
    return [
        option
        for option in listing["settlement_options"]
        if option["settlement"]["schema"] == "alkahest.v1"
    ]


def _interruptible_selection(listing: dict) -> SelectedSettlementOption:
    """The buyer's selection of the listing's interruptible Alkahest option."""
    option = SettlementOption.model_validate(_alkahest_options(listing)[1])
    return SelectedSettlementOption(
        option=option,
        selection=SettlementSelection(
            option_id=option.option_id,
            settlement={"schema": option.settlement_schema},
            expiration_unix=1_900_000_000,
        ),
        registration=buyer_settlement_registry().registration(option.settlement_schema),
    )


def _negotiate(
    base_url: str, listing: dict, selected: SelectedSettlementOption, *,
    opening: int | None = None, **kwargs,
):
    """The production buyer client's negotiation of ``selected`` for one hour, up
    to its listed hourly rate, opening at ``opening`` or at that rate."""
    option = selected.option
    hourly = int(option.price_rates[0].value)
    return negotiate_with_seller(
        seller_url=base_url,
        principal=BUYER_SIGNER.identity,
        signer=BUYER_SIGNER,
        listing_id=listing["listing_id"],
        listing=listing,
        resolve_seller_principals=lambda: TrustedIdentitySet(
            identities=(TEST_MARKETPLACE_SIGNER.identity,)
        ),
        initial_price=opening if opening is not None else hourly,
        max_price=hourly,
        provision_terms=make_vm_provision_terms(duration_seconds=3600, ssh_public_key=""),
        settlement_selection=selected.selection,
        policy_params={"_selected_settlement_option": option.model_dump(mode="json")},
        # As `market negotiate` does: the selected entry checks the plan the
        # seller materializes from its selection.
        validate_advertised_plan=buyer_stage(option.settlement_schema).plan_validator(
            listing, selected
        ),
        max_rounds=10,
        **kwargs,
    )


@pytest.mark.parametrize("shape_priced", [False, True])
async def test_a_buyer_selection_of_a_priced_alkahest_option_reaches_acceptance(
    tmp_path, monkeypatch, shape_priced
) -> None:
    async with _priced_alkahest_world(
        tmp_path, monkeypatch, shape_priced=shape_priced,
    ) as (world, listing):
        if shape_priced:
            listing = _as_published(world, listing)
        raw_options = _alkahest_options(listing)
        assert len(raw_options) == 2
        assert len({option["option_id"] for option in raw_options}) == 2
        assert all("lifecycle" not in option for option in raw_options)
        assert "interruptible" not in listing["listing_resource"]
        assert "oracle" in raw_options[1]["settlement"]["accepted_escrow"]["demand"]["demand_data"]
        selected = _interruptible_selection(listing)
        option = selected.option
        hourly = int(option.price_rates[0].value)
        assert bool(listing.get("rate_structure")) == shape_priced
        rounds: list[tuple[int, str | None]] = []

        with serving(world.app) as base_url:
            outcome = await asyncio.to_thread(lambda: _negotiate(
                base_url, listing, selected,
                on_round=lambda number, ours, theirs: rounds.append(
                    (number, theirs.get("action"))
                ),
            ))

    assert outcome.status == "agreed", outcome
    assert outcome.agreed_amount == hourly
    assert outcome.negotiated_scalar == (10000 if shape_priced else hourly)
    assert outcome.settlement_selection.option_id == option.option_id
    assert outcome.accepted_escrow_proposal is not None
    assert rounds[-1][1] == "accept"


def _signed_replies(evidence) -> list[dict]:
    return [json.loads(item.body) for item in evidence.items if item.kind == "signed_response"]


async def test_the_signed_pricing_pin_binds_the_registry_publication_at_acceptance_and_on_resume(
    tmp_path, monkeypatch,
) -> None:
    """A registry serves a shape-priced listing's family rates only in its signed
    ``pricing`` object. The buyer lifts them into its record and opens below the
    seller's floor; the served seller names the published structure's digest on
    every round and pins the multiplier with it in its signed acceptance, which the
    production buyer client verifies as it accepts. The record the buyer
    keeps at acceptance verifies again from the archived exchange, as a resumed
    run does; a changed pin is refused, and a record that kept no publication
    proof fails closed."""
    monkeypatch.setenv(PROFILE_STORE_ENV, str(tmp_path / "profiles" / "profiles.json"))
    async with _priced_alkahest_world(tmp_path, monkeypatch, shape_priced=True) as (world, served):
        published = _registry_listing(world, served["listing_id"])
        listing = domain_listing_record(published)
        selected = _interruptible_selection(listing)
        hourly = int(selected.option.price_rates[0].value)
        with serving(world.app) as base_url:
            outcome = await asyncio.to_thread(lambda: _negotiate(
                base_url, listing, selected, opening=hourly * 9 // 10,
                capture=evidence_store().capture,
            ))
    evidence = await evidence_store().read(outcome.agreement.negotiation_id)

    assert "rate_structure" not in published
    digest = rate_structure_digest({"rate_structure": published["pricing"]["rate_structure"]})
    assert outcome.status == "agreed", outcome
    replies = _signed_replies(evidence)
    assert [reply["action"] for reply in replies][-1] == "accept"
    assert "counter" in [reply["action"] for reply in replies]
    assert {reply["rate_structure_digest"] for reply in replies} == {digest}
    accepted = replies[-1]
    multiplier = outcome.negotiated_scalar
    assert accepted["pricing_pin"] == {"multiplier": str(multiplier), "rate_structure_digest": digest}

    record = accepted_listing_record({**listing, "_selected_settlement": selected}, None)
    project = buyer_settlement_registry().project_billing
    verify_recovered_pricing(
        record, outcome.agreement, outcome.agreement_bytes, evidence, project_billing=project,
    )
    with pytest.raises(ValueError, match="signed pricing multiplier differs from transcript"):
        verify_pricing_acceptance(
            record, outcome.agreement,
            {**accepted, "pricing_pin": {**accepted["pricing_pin"], "multiplier": str(multiplier - 1)}},
            multiplier=multiplier, project_billing=project,
        )
    legacy = {key: value for key, value in record.items() if not key.startswith("publisher_")}
    with pytest.raises(ValueError, match="requires retained seller publication proof"):
        verify_recovered_pricing(
            legacy, outcome.agreement, outcome.agreement_bytes, evidence, project_billing=project,
        )


# A buyer naming no horizon on a recurring option leaves it to the seller to
# resolve; the buyer's own checks on the signed acceptance must then admit what the
# served storefront signed. These cases open through the storefront's typed client
# over ``recurring_world`` and run the buyer's own acceptance checks on the signed
# reply.

#: The buyer's provision terms, naming no duration.
_NO_HORIZON = {"kind": "compute.v1", "version": 1, "payload": {"ssh_public_key": ""}}


async def _published(world) -> dict:
    """The world's one listing after a publication cycle, as one mapping."""
    await world.publish()
    (summary,) = (await world.app.client.list_listings(status="open")).listings
    listing = await world.app.client.get_listing(summary.listing_id)
    return {**listing.extra, **{key: value for key, value in asdict(listing).items() if key != "extra"}}


def _on_demand(listing: dict) -> dict:
    return next(
        option for option in listing["settlement_options"]
        if "period" in option["settlement"]
        and "payee" not in option["lifecycle"]["early_termination"]["entitlements"]
    )


def _recurring_selection(option: dict) -> dict:
    return {
        "option_id": option["option_id"],
        "expiration_unix": 2_147_483_647,
        "settlement": {"schema": RECURRING_MECHANISM, "payer_account": PAYEE},
    }


async def test_an_omitted_horizon_is_accepted_at_the_default_bound_the_buyer_checks(
    tmp_path,
) -> None:
    """The served storefront resolves an omitted horizon to the listing's default
    bound and signs it; the buyer's accepted-horizon check admits that signed
    default against the bounds the served listing advertises."""
    async with recurring_world(tmp_path) as world:
        listing = await _published(world)
        option = _on_demand(listing)
        reply = await world.app.buyer.negotiate_new(
            listing_id=listing["listing_id"],
            # One period at the clause's 2.5 an hour, in base units.
            initial_amount=625_000,
            provision_terms=_NO_HORIZON,
            settlement_selection=_recurring_selection(option),
            selection_only=True,
        )

    assert reply["action"] == "accept"
    agreement = reply["agreement"]
    assert listing["max_duration_seconds"] == MAX_DURATION_SECONDS
    assert agreement["duration_seconds"] == MAX_DURATION_SECONDS
    assert "duration_seconds" not in agreement["provision_terms"]["payload"]
    assert agreement["settlement"] == option
    check_accepted_horizon(
        start_utc=agreement["start_utc"],
        duration_seconds=agreement["duration_seconds"],
        requested_duration_seconds=None,
        max_duration_seconds=listing["max_duration_seconds"],
        available_until_utc=listing["available_until_utc"],
    )


async def test_a_buyer_that_named_no_duration_verifies_the_accepted_pricing(tmp_path) -> None:
    """At the pricing pin: a shape-priced recurring acceptance whose buyer named
    no duration passes the buyer's pricing verification against the Agreement's
    resolved duration, since the provision terms it signed carry none to compare."""
    on_demand = payment_clause(None, recurring={"period": PERIOD, "reserve_ahead_seconds": 1800})
    async with recurring_world(tmp_path, pricing=SHAPE_PRICING, published=[on_demand]) as world:
        listing = _as_published(world.app, await _published(world))
        (option,) = listing["settlement_options"]
        reply = await world.app.buyer.negotiate_new(
            listing_id=listing["listing_id"],
            # The listed rates exactly, as basis points of them.
            initial_amount=10_000,
            provision_terms=_NO_HORIZON,
            settlement_selection=_recurring_selection(option),
            selection_only=True,
        )

    assert listing.get("rate_structure")
    assert reply["action"] == "accept"
    agreement = Agreement.model_validate(reply["agreement"])
    assert agreement.duration_seconds == MAX_DURATION_SECONDS
    verify_pricing_acceptance(
        retained_pricing_record(listing), agreement, reply,
        multiplier=10_000, project_billing=buyer_settlement_registry().project_billing,
    )


async def test_a_shape_priced_pool_publishes_its_mechanism_assets_unheld(tmp_path) -> None:
    """Family rates in the payments mechanism's scaled asset are a mechanism
    asset, not an asking rate: the pool publishes its rate structure and option
    price in ``USD/6`` and is not held."""
    on_demand = payment_clause(None, recurring={"period": PERIOD, "reserve_ahead_seconds": 1800})
    async with recurring_world(tmp_path, pricing=SHAPE_PRICING, published=[on_demand]) as world:
        report = await world.publish()
        (summary,) = (await world.app.client.list_listings(status="open")).listings
        body = world.app.registries.to("publish", summary.listing_id)[0][1]

    assert not [item for item in report["actions"] if item["action"] == "hold"]
    families = body["pricing"]["rate_structure"]
    assert families and {entry["asset"] for entries in families.values() for entry in entries} == {"USD/6"}
    assert [option["price"]["asset"] for option in body["settlement_options"]] == ["USD/6"]


# A horizon the buyer names on a recurring option, which the served storefront
# holds to the runway at acceptance.

#: The shortest recurring horizon the runway admits for a buyer naming no start:
#: the approval window, then the delivery deadline, then one whole period.
_MINIMUM_HORIZON = APPROVAL_WINDOW_SECONDS + DELIVERY_DEADLINE_SECONDS + PERIOD_SECONDS


def _negotiation_rows(db) -> list[tuple]:
    with sqlite3.connect(db.db_path) as connection:
        return connection.execute(
            "SELECT * FROM negotiation_threads ORDER BY negotiation_id"
        ).fetchall()


def _horizon(duration_seconds: int) -> dict:
    return {**_NO_HORIZON, "payload": {**_NO_HORIZON["payload"], "duration_seconds": duration_seconds}}


async def test_a_horizon_leaving_no_runway_is_refused_naming_the_minimum_that_passes(
    tmp_path,
) -> None:
    """A recurring horizon must leave the delivery deadline and one period after
    the latest approval the option permits: 300 + 1200 + 900 seconds here. One
    second short is refused before any negotiation is written, naming the minimum, and
    the buyer re-proposing that minimum is accepted at it."""
    async with recurring_world(tmp_path) as world:
        listing = await _published(world)
        option = _on_demand(listing)
        before = _negotiation_rows(world.app.db)

        async def propose(duration_seconds: int) -> dict:
            return await world.app.buyer.negotiate_new(
                listing_id=listing["listing_id"],
                initial_amount=625_000,
                provision_terms=_horizon(duration_seconds),
                settlement_selection=_recurring_selection(option),
                selection_only=True,
            )

        with pytest.raises(StorefrontClientError) as refused:
            await propose(_MINIMUM_HORIZON - 1)
        refused_rows = _negotiation_rows(world.app.db)
        reply = await propose(_MINIMUM_HORIZON)

    assert (
        f"The horizon leaves no runway: minimum duration_seconds is {_MINIMUM_HORIZON}"
        in str(refused.value)
    )
    assert refused_rows == before
    assert reply["action"] == "accept"
    assert reply["agreement"]["duration_seconds"] == _MINIMUM_HORIZON


# A family-priced listing's rates changing while a negotiation is open: the
# negotiation stays priced, and verifiable, on the publication it opened on.

def _families(gpu: str = "60", cpu: str | None = "5") -> dict:
    asset = "0x" + "22" * 20
    gpu_rates = {"rates": [{"asset": asset, "rate": gpu, "per": "hour"}]}
    return {
        "gpu": {"H100": gpu_rates},
        **({"cpu": {"rates": [{"asset": asset, "rate": cpu, "per": "hour"}]}}
           if cpu is not None else {}),
    }


@contextlib.asynccontextmanager
async def _family_priced_world(tmp_path, mode: str, pricing: dict):
    """A storefront in ``mode`` publishing one family-priced listing over a pool
    whose shape a buyer may shrink. Yields the world, the published listing and
    a step that republishes it under other family rates."""
    book = json.loads(anvil_address_book_path().read_text())
    # Deterministic local contract fixture; never used on a public network.
    book["arbiters_addresses"]["erc20_splitter"] = "0x" + "44" * 20
    address_book = tmp_path / "alkahest.json"
    address_book.write_text(json.dumps(book))
    with replaced_setting("capacity.publication_approval", mode):
        async with publication_app(
            tmp_path, mechanism_fulfillment=_ALKAHEST_PUBLISHABLE, negotiation=True
        ) as world:
            clause = settlement_clause()
            clause.pop("rate")
            clause.pop("per")
            world.set_settlement_clauses([clause])
            world.pools.append(pool(
                "broker-a", backing="unbacked",
                capacity={"gpu_count": 1, "vcpu_count": 8},
                pricing=pricing,
                listing_shapes={"vm": [{
                    "gpu": {"model": "H100", "count": 1},
                    "cpu": {"count": {"offer": 8, "min": 2}},
                }]},
            ))
            configured = storefront_config.settlement_config_mapping()
            configured["alkahest"].update(address_books={"anvil": str(address_book)})
            world.composition.settlement_config = (
                world.composition.configuration_registry.resolve(configured, role="seller")
            )

            async def cycle() -> None:
                await world.client.admin_run_lifecycle_cycle("site-projections")
                report = await world.client.admin_run_lifecycle_cycle("publication")
                awaiting = [
                    entry for entry in report["actions"]
                    if entry["action"] == "awaiting_approval"
                ]
                for entry in awaiting:
                    await _approve(world, entry)
                if awaiting:
                    await world.client.admin_run_lifecycle_cycle("publication")

            async def reprice(families: dict) -> None:
                world.pools[0]["pool_metadata"]["policy_tags"]["pricing"] = families
                await cycle()

            with replaced_setting("settlement", configured):
                await cycle()
                (summary,) = (await world.client.list_listings(status="open")).listings
                listing = await world.db.load_listing(listing_id=summary.listing_id)
                yield world, listing, reprice


def _selection_of(listing: dict) -> dict:
    (option,) = _alkahest_options(listing)[:1]
    return {
        "option_id": option["option_id"],
        "settlement": {"schema": "alkahest.v1"},
        "expiration_unix": 1_900_000_000,
    }


async def _open_below_the_floor(world, listing: dict) -> dict:
    opened = await world.buyer.negotiate_new(
        listing_id=listing["listing_id"],
        initial_amount=9000,
        provision_terms=vm_provision(),
        settlement_selection=_selection_of(listing),
        selection_only=True,
        buyer_agent_url="https://buyer.invalid",
    )
    assert opened["action"] == "counter", opened
    return opened


_SMALLER = {"gpu": {"model": "H100", "count": 1}, "cpu": {"count": 2}}


def _revision(listing: dict, multiplier: int) -> dict:
    return {
        "fields": {"amount": str(multiplier)},
        "settlement_selection": _selection_of(listing),
        "provision_terms": {"kind": "compute.v1", "version": 1, "payload": _SMALLER},
    }


def _payment(record: dict, agreement: Agreement, multiplier: int) -> int:
    """What ``multiplier`` costs for the smaller shape at ``record``'s rates."""
    proposal = {"settlement_selection": _selection_of(record)}
    return quote_from_multiplier(
        record, proposal, multiplier, agreement.duration_seconds,
        vm_listing_resource_shape(
            normalize_vm_provision_terms(agreement.provision_terms).compute_resource
        ),
        price_basis=selected_billing_basis(
            record, proposal, buyer_settlement_registry().project_billing,
        ),
    )


@pytest.mark.parametrize("taken_by", ["seller", "administrator"])
@pytest.mark.parametrize("mode", ["automatic", "operator"])
async def test_a_family_rate_change_prices_an_open_negotiation_at_its_opening(
    tmp_path, mode, taken_by
) -> None:
    async with _family_priced_world(tmp_path, mode, _families()) as (world, listing, reprice):
        record = retained_pricing_record(
            domain_listing_record(_registry_listing(world, listing["listing_id"]))
        )
        opened = await _open_below_the_floor(world, record)
        await reprice(_families(gpu="90", cpu="1"))
        current = await world.db.load_listing(listing_id=listing["listing_id"])
        assert current["rate_structure"] != record["rate_structure"]

        multiplier = 11_000 if taken_by == "seller" else 12_000
        if taken_by == "seller":
            reply = await world.buyer.negotiate_continue(
                opened["negotiation_id"], action="counter",
                proposal=_revision(record, multiplier),
            )
            assert reply["action"] == "accept", reply
        else:
            # The revised shape is the buyer's counter, which the seller
            # answers before the administrator takes a multiplier.
            countered = await world.buyer.negotiate_continue(
                opened["negotiation_id"], action="counter",
                proposal=_revision(record, 9_500),
            )
            assert countered["action"] == "counter", countered
            await world.client.force_accept_negotiation(
                listing["listing_id"], opened["negotiation_id"], amount=multiplier
            )
        row = await world.db.load_negotiation_thread_row(
            negotiation_id=opened["negotiation_id"]
        )

    agreement = Agreement.model_validate_json(row["agreement_bytes"])
    assert int(row["negotiated_scalar"]) == multiplier
    assert agreement.amount == _payment(record, agreement, multiplier)
    assert agreement.amount != _payment(
        {**record, "rate_structure": current["rate_structure"],
         "listing_resource": current["listing_resource"]},
        agreement, multiplier,
    )
    if taken_by == "seller":
        assert reply["pricing_pin"] == {
            "multiplier": str(multiplier),
            "rate_structure_digest": rate_structure_digest(record),
        }
        # The buyer's own check, against the publication it opened on.
        verify_pricing_acceptance(
            record, Agreement.model_validate(reply["agreement"]), reply,
            multiplier=multiplier,
            project_billing=buyer_settlement_registry().project_billing,
        )


@pytest.mark.parametrize(
    "before, after",
    [(_families(cpu=None), _families()), (_families(), _families(cpu=None))],
    ids=["family-added", "family-removed"],
)
@pytest.mark.parametrize("mode", ["automatic", "operator"])
async def test_a_family_added_or_removed_refuses_an_open_negotiation(
    tmp_path, mode, before, after
) -> None:
    async with _family_priced_world(tmp_path, mode, before) as (world, listing, reprice):
        opened = await _open_below_the_floor(world, listing)
        await reprice(after)
        current = await world.db.load_listing(listing_id=listing["listing_id"])
        assert set(current["rate_structure"]) != set(listing["rate_structure"])

        with pytest.raises(StorefrontClientError) as refused:
            await world.buyer.negotiate_continue(
                opened["negotiation_id"], action="accept"
            )

    assert refused.value.status_code == 409
    assert "rate_structure_changed_reopen" in str(refused.value)
