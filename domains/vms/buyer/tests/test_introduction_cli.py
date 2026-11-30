"""VM buyers reach settlement by introduction through the mechanism's commands."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
import typer
from arkhai_vms_buyer import deal_helpers, introduction_cli
from arkhai_vms_buyer.cli import register
from arkhai_vms_buyer.run_log import RunLog, read_run
from arkhai_vms_buyer.settlement_composition import buyer_settlement_registry
from identity_helpers import BUYER_SIGNER, SELLER_TRUST
from market_contact_exchange import (
    MECHANISM,
    ContactSettlementConfig,
    contact_accepted_obligation_builder,
)
from market_core.schemas import SettlementPlan, derive_settlement_option_id
from market_identity import Ed25519Signer, TrustedIdentitySet
from market_settlement_runtime import derive_obligation_ref
from typer.testing import CliRunner


def test_the_mechanism_commands_and_request_introduction_are_registered() -> None:

    app = typer.Typer()
    register(app)
    names = {command.name for command in app.registered_commands}
    assert "request-introduction" in names
    contact = buyer_settlement_registry().registration("contact-exchange.v1")
    assert contact.command_group is not None
    commands = {command.name for command in contact.command_group.registered_commands}
    assert commands == {"introduce"}
    (introduction,) = contact.command_group.registered_groups
    assert introduction.name == "introduction"
    assert {command.name for command in introduction.typer_instance.registered_commands} == {
        "end"
    }


_PROFILE_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
#: The publisher set the registry lists once the seller rotated its key.
_ROTATED = TrustedIdentitySet(identities=(Ed25519Signer(b"\x33" * 32).identity,))


def _introduction_plan() -> tuple[dict[str, Any], str]:
    """An accepted introduction deal's settlement plan and its obligation reference."""

    settlement = {
        "schema": MECHANISM,
        "profile": "default",
        "channel": "email",
        "terms": "Quoted per engagement.",
        "claimant_principal": SELLER_TRUST.identities[0].model_dump(mode="json"),
    }
    artifacts = contact_accepted_obligation_builder(
        ContactSettlementConfig(),
        {"option_id": derive_settlement_option_id(settlement=settlement), "settlement": settlement},
        {
            "buyer_principal": BUYER_SIGNER.identity,
            "seller_principal": SELLER_TRUST.identities[0],
            "expiration_unix": 4_000_000_000,
        },
    )
    plan = SettlementPlan.model_validate(
        {"obligations": [artifacts.obligation], "service_terms": dict(artifacts.service_terms)}
    )
    ref = derive_obligation_ref("neg-1", 0, plan.obligations[0].model_dump(mode="json"))
    return plan.model_dump(mode="json"), ref


class _Storefront:
    """Stands where the storefront client's ``authenticated_request`` does."""

    def __init__(self, ref: str) -> None:
        self.ref = ref
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def authenticated_request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        self.calls.append((method, path, kwargs))
        return {
            "obligation_ref": self.ref,
            "mechanism": MECHANISM,
            "revealed": True,
            "introduction": {"listing_id": "listing-1"},
            "counterparty_contact": {"email": "seller@example.test"},
        }


def test_an_introduction_command_verifies_against_the_publisher_set_the_resolver_reads(
    monkeypatch, tmp_path
) -> None:
    """The command's storefront client is built once, from the resolver's current set.

    The run recorded the seller's first publisher set; the registry now lists a
    rotated one. The deal's real publisher trust resolver reads it, records
    ``publisher_trust_refreshed`` in the run's log, and the rotated set is the
    one the command's storefront client verifies the answer against.
    """

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    plan, ref = _introduction_plan()
    log = RunLog.start(profile_id=_PROFILE_ID, principal=BUYER_SIGNER.identity)
    deal = SimpleNamespace(
        negotiation_id="neg-1",
        settlement_plan=plan,
        seller_url="https://seller.invalid",
        listing_id="listing-1",
        publisher_id="publisher-1",
        source_registry_url="https://registry.invalid",
        source_registry_authority="registry-a",
        publisher_principals=SELLER_TRUST,
    )
    identity = SimpleNamespace(signer=BUYER_SIGNER, profile_id=_PROFILE_ID)
    storefront = _Storefront(ref)
    built: list[tuple[str, Any, TrustedIdentitySet]] = []

    def storefront_client(seller_url, signer, publishers):
        built.append((seller_url, signer, publishers))
        return storefront

    monkeypatch.setattr(introduction_cli, "_recovered_deal", lambda run_id: (deal, identity))
    monkeypatch.setattr(introduction_cli, "storefront_client", storefront_client)
    monkeypatch.setattr(deal_helpers, "_publisher_trust_refresh", lambda signer: lambda *_: _ROTATED)
    group = buyer_settlement_registry().registration("contact-exchange.v1").command_group

    result = CliRunner().invoke(group, ["introduction", "--run-id", log.run_id])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["counterparty_contact"] == {"email": "seller@example.test"}
    assert built == [("https://seller.invalid", BUYER_SIGNER, _ROTATED)]
    assert storefront.calls == [
        (
            "GET",
            f"/api/v1/introductions/{ref}",
            {
                "role": "buyer",
                "operation": "introduction_read",
                "resource": ref,
                "request_id": None,
            },
        )
    ]
    events = read_run(log.run_id, signer=BUYER_SIGNER, profile_id=_PROFILE_ID)
    (refreshed,) = [event for event in events if event["event"] == "publisher_trust_refreshed"]
    assert refreshed["publisher_principals"] == _ROTATED.model_dump(mode="json")


def _listing(option: dict) -> dict:
    return {
        "storefront_url": "https://seller.invalid",
        "publisher_id": "publisher-1",
        "publisher_principals": {
            "identities": [{"scheme": "eip191", "identifier": "0x" + "22" * 20}]
        },
        "settlement_options": [option],
    }


def _option(mechanism: str, rates: list) -> dict:

    params = {"profile": "default"}
    return {
        "option_id": derive_settlement_option_id(
            price={"asset": "introduction", "rates": rates},
            settlement={"schema": mechanism, **(params or {})},
        ),
        "price": {"asset": "introduction", "rates": rates},
        "settlement": {"schema": mechanism, **(params or {})},
    }


@pytest.mark.parametrize(
    ("option", "message"),
    [
        (_option("alkahest.v1", []), "not a rateless introduction"),
        (_option("contact-exchange.v1", []), None),
    ],
)
def test_only_an_advertised_rateless_introduction_is_negotiated(
    monkeypatch, option: dict, message: str | None
) -> None:
    identity = SimpleNamespace(profile_id="profile-1", principal=None, signer=object())
    monkeypatch.setattr(introduction_cli, "resolve_fresh_buyer_identity", lambda: identity)
    monkeypatch.setattr(
        introduction_cli,
        "_trusted_listing",
        lambda listing_id, signer: (_listing(option), "https://registry.invalid", "registry-a"),
    )
    negotiated: list[dict] = []

    class Stop(Exception):
        pass

    def fake_negotiate(**kwargs):
        negotiated.append(kwargs)
        raise Stop

    monkeypatch.setattr(introduction_cli, "negotiate_with_seller", fake_negotiate)
    monkeypatch.setattr(
        introduction_cli.RunLog, "start", classmethod(lambda cls, **kwargs: SimpleNamespace())
    )
    if message is not None:
        with pytest.raises(typer.BadParameter, match=message):
            introduction_cli.request_introduction("listing-1", option_id=option["option_id"])
        assert negotiated == []
        return
    with pytest.raises(Stop):
        introduction_cli.request_introduction(
            "listing-1",
            option_id=option["option_id"],
            duration_seconds=3600,
            expiration_seconds=3600,
            max_rounds=10,
        )
    (call,) = negotiated
    assert call["initial_price"] == 0.0 and call["max_price"] == 0.0
    assert call["provision_terms"].ssh_public_key == ""
    assert call["settlement_selection"].settlement_schema == "contact-exchange.v1"
