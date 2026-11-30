from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError
from arkhai_vms import make_vm_provision_terms
from fastapi import HTTPException
from market_identity import Ed25519Signer

from compute_delivery import AccessRefused

import market_storefront.container as _container
from market_storefront import delivery_ports
from market_storefront.controllers.settle_controller import SettleController
from market_storefront.domain_runtime import build_vm_storefront_domain
from market_storefront.models.settle_models import VmSettleRequest
from market_storefront.utils import config as storefront_config

_BUYER = Ed25519Signer(b"\x71" * 32).identity
_OTHER_BUYER = Ed25519Signer(b"\x72" * 32).identity
_SELLER = Ed25519Signer(b"\x73" * 32).identity
_ACCEPTED_SSH = "ssh-ed25519 AAAAaccepted buyer@test"


def _admitted(principal=_BUYER) -> SimpleNamespace:
    """A settle request the admission core admitted, signed by ``principal``."""
    return SimpleNamespace(request=SimpleNamespace(principal=principal), exact_retry=False)


def _thread() -> dict:
    return {
        "negotiation_id": "neg-1",
        "terminal_state": "success",
        "agreement_bytes": json.dumps(
            {"settlement": {"settlement": {"schema": "alkahest.v1"}}}
        ).encode(),
        "buyer_principal": _BUYER.model_dump(mode="json"),
        "settlement_data": {
            "accepted_escrow_proposal": {
                "chain_name": "anvil",
                "escrow_address": "0x" + "11" * 20,
                "fields": {"token": "0x" + "22" * 20},
                "expiration_unix": 1_900_000_000,
            },
        },
        "provision_terms": make_vm_provision_terms(
            duration_seconds=3600,
            ssh_public_key=_ACCEPTED_SSH,
        ).model_dump(mode="json"),
    }


def _body(*, buyer=_BUYER) -> VmSettleRequest:
    return VmSettleRequest(
        negotiation_id="neg-1",
        buyer_principal=buyer,
        buyer_evm_address="0x" + "33" * 20,
    )


def _controller(db) -> SettleController:
    controller = object.__new__(SettleController)
    controller._db = db
    return controller


@pytest.mark.asyncio
async def test_settlement_start_rejects_cross_buyer_substitution() -> None:
    db = SimpleNamespace(
        load_negotiation_thread_row=AsyncMock(return_value=_thread()),
        load_escrow=AsyncMock(return_value=None),
        load_vm_settlement_job=AsyncMock(return_value=None),
    )

    with pytest.raises(HTTPException) as exc_info:
        await _controller(db).settle_escrow(
            "escrow-1", _body(buyer=_OTHER_BUYER), _admitted()
        )

    assert exc_info.value.status_code == 403
    assert "persisted owner" in str(exc_info.value.detail)
    db.load_escrow.assert_not_awaited()


@pytest.mark.parametrize(
    "restated",
    [
        pytest.param({"ssh_public_key": "ssh-ed25519 AAAAsubstituted attacker@test"}, id="key"),
        pytest.param({"chain_name": "mainnet"}, id="chain"),
    ],
)
def test_settlement_cannot_restate_negotiated_terms(restated) -> None:
    """The SSH key and chain are read from the accepted negotiation. A request
    carrying either is refused before any lookup, whatever its value."""
    body = {
        "negotiation_id": "neg-1",
        "buyer_principal": _BUYER.model_dump(mode="json"),
        "buyer_evm_address": "0x" + "33" * 20,
        **restated,
    }

    with pytest.raises(ValidationError):
        VmSettleRequest.model_validate(body)


@pytest.mark.asyncio
async def test_settlement_start_passes_only_persisted_inputs_to_coordinator(
    monkeypatch,
) -> None:
    db = SimpleNamespace(
        load_negotiation_thread_row=AsyncMock(return_value=_thread()),
        load_escrow=AsyncMock(return_value=None),
        load_vm_settlement_job=AsyncMock(return_value=None),
    )
    monkeypatch.setattr(_container, "configured_chain_names", lambda: ("anvil",))
    coordinator = SimpleNamespace(
        start=AsyncMock(
            return_value={
                "escrow_uid": "escrow-1",
                "negotiation_id": "neg-1",
                "status": "provisioning",
            }
        )
    )
    composition = SimpleNamespace(
        coordinator=coordinator,
        seller_stages=build_vm_storefront_domain().settlement.seller_stages,
        mechanism_clients={"alkahest.v1": object()},
        local_principal=_SELLER,
    )
    monkeypatch.setattr(_container, "resolved_settlement_composition", composition)
    # A deal still provisioning has nothing to disclose.
    monkeypatch.setattr(
        delivery_ports, "read_vm_credentials",
        AsyncMock(side_effect=AccessRefused("not_available", "the deal is not available")),
    )

    response = await _controller(db).settle_escrow("escrow-1", _body(), _admitted())

    assert response.status_code == 202
    coordinator.start.assert_awaited_once_with(
        escrow_uid="escrow-1",
        negotiation_id="neg-1",
        mechanism_client=composition.mechanism_clients["alkahest.v1"],
        chain_name="anvil",
        request=None,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("configured", "status_code"),
    [
        pytest.param({"anvil": object()}, 503, id="configured-chain-without-a-client-yet"),
        pytest.param({}, 400, id="unconfigured-chain"),
    ],
)
async def test_a_chain_with_no_client_is_retryable_only_when_configured(
    monkeypatch, configured, status_code
) -> None:
    """The chain probe builds each client after startup, so a settle request
    for a configured chain it has not built yet is answered 503 for a retry; a
    chain the storefront does not configure at all is refused."""
    db = SimpleNamespace(
        load_negotiation_thread_row=AsyncMock(return_value=_thread()),
        load_escrow=AsyncMock(return_value=None),
        load_vm_settlement_job=AsyncMock(return_value=None),
    )
    monkeypatch.setattr(_container, "configured_chain_names", lambda: ())
    coordinator = SimpleNamespace(start=AsyncMock())
    composition = SimpleNamespace(
        coordinator=coordinator,
        seller_stages=build_vm_storefront_domain().settlement.seller_stages,
        mechanism_clients={"alkahest.v1": object()},
        local_principal=_SELLER,
    )
    monkeypatch.setattr(_container, "resolved_settlement_composition", composition)

    with patch.dict(storefront_config.CHAINS, configured, clear=True):
        with pytest.raises(HTTPException) as exc_info:
            await _controller(db).settle_escrow("escrow-1", _body(), _admitted())

    assert exc_info.value.status_code == status_code
    coordinator.start.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_deal_settled_by_introduction_is_refused_before_its_stage_starts(
    monkeypatch,
) -> None:
    """The settle route answers from the accepted stage's declaration that it
    completes outside settlement, after the buyer's ownership is checked and
    before anything starts."""
    thread = {
        **_thread(),
        "agreement_bytes": json.dumps(
            {"settlement": {"settlement": {"schema": "contact-exchange.v1"}}}
        ).encode(),
    }
    db = SimpleNamespace(
        load_negotiation_thread_row=AsyncMock(return_value=thread),
        load_escrow=AsyncMock(return_value=None),
        load_vm_settlement_job=AsyncMock(return_value=None),
    )
    coordinator = SimpleNamespace(start=AsyncMock())
    composition = SimpleNamespace(
        coordinator=coordinator,
        seller_stages=build_vm_storefront_domain().settlement.seller_stages,
        mechanism_clients={},
        local_principal=_SELLER,
    )
    monkeypatch.setattr(_container, "resolved_settlement_composition", composition)

    with pytest.raises(HTTPException) as exc_info:
        await _controller(db).settle_escrow("neg-1", _body(), _admitted())

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == (
        "a contact exchange completes by introduction, not settlement"
    )
    coordinator.start.assert_not_awaited()
    db.load_escrow.assert_not_awaited()


def test_the_accepted_escrow_proposal_is_never_the_buyers_opening() -> None:
    """Settlement reads the proposal the seller accepted under the listing's
    release condition; a thread recording only the buyer's opening is refused."""
    stage = build_vm_storefront_domain().settlement.seller_stages["alkahest.v1"]
    accepted = _thread()
    opening_only = {
        **{key: value for key, value in accepted.items() if key != "settlement_data"},
        "buyer_escrow_proposal": accepted["settlement_data"]["accepted_escrow_proposal"],
    }

    assert stage.accepted_proposal(accepted) == (
        accepted["settlement_data"]["accepted_escrow_proposal"]
    )
    with pytest.raises(ValueError, match="no persisted accepted escrow proposal"):
        stage.accepted_proposal(opening_only)


@pytest.mark.asyncio
async def test_a_settle_retried_after_its_chain_left_is_answered_with_its_settlement(
    monkeypatch,
) -> None:
    """A settle the coordinator already started is recognised by its job and
    answered from it, with its credentials read live, before the chain and
    mechanism checks: retried once the escrow's chain is unconfigured,
    it is told how its settlement stands rather than refused."""
    job = {
        "escrow_uid": "escrow-1",
        "negotiation_id": "neg-1",
        "status": "ready",
        "created_at": "2026-01-01T00:00:00Z",
    }
    db = SimpleNamespace(
        load_negotiation_thread_row=AsyncMock(return_value=_thread()),
        load_escrow=AsyncMock(return_value={"negotiation_id": "neg-1"}),
        load_vm_settlement_job=AsyncMock(return_value=job),
    )
    monkeypatch.setattr(_container, "configured_chain_names", lambda: ())
    coordinator = SimpleNamespace(start=AsyncMock())
    monkeypatch.setattr(_container, "resolved_settlement_composition", SimpleNamespace(
        coordinator=coordinator,
        seller_stages=build_vm_storefront_domain().settlement.seller_stages,
        mechanism_clients={},
        local_principal=_SELLER,
    ))
    monkeypatch.setattr(
        delivery_ports, "read_vm_credentials",
        AsyncMock(return_value={"password": "tenant-pw"}),
    )

    with patch.dict(storefront_config.CHAINS, {}, clear=True):
        response = await _controller(db).settle_escrow("escrow-1", _body(), _admitted())

    assert response.status_code == 200
    payload = json.loads(response.body)
    assert payload["status"] == "ready"
    assert payload["tenant_credentials"] == {"password": "tenant-pw"}
    coordinator.start.assert_not_awaited()
