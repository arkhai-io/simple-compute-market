"""The hosted VM deal in Arkhai payments, committed once and read back.

Every VM scenario that runs a hosted once-only deal in ``arkhai.payments.v1``
commits it with ``commit_hosted_deal``, so its body is defined once: a listing
of the scenario's own resource with one Arkhai payments settlement, the
negotiation, the buyer's approval at the lane's payments double, the commit, and
delivery stepped to ``active`` through the mock create gate. It writes what
later stages read: the deal it returns, ``deal_state.lifecycle_purchase`` for the
end and release stages of ``lifecycle_deal.py``, and the handoff the shared
lease-expiry stages of ``compute_deal_stages.py`` read, keyed on the deal's
negotiation as every VM lease is.

The reads beside it are the storefront's lifecycle read as the buyer, through
the storefront's client, and the transaction's payments snapshot, through the
payments kit with the buyer's own token.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any

import injected_time
from market_arkhai_payments import PaymentApproval, PaymentSettlementData
from market_deal_lifecycle_contracts.models import LifecycleRead
from vm_storefront_client import VmStorefrontClient
from vm_storefront_client.generated.models import LifecycleMessageAnswer

from e2e_harness.settings import settings
from tests.e2e.roles.helpers.compute_deal import (
    DealLease, advance_fulfillment_to, wait_for_stage_event,
)
from tests.e2e.roles.helpers.payments import buyer_payments_client, payment_setting
from tests.e2e.roles.scenarios.vms.composed_listing import payments_settlement
from tests.e2e.roles.scenarios.vms.conftest import (
    _buyer_signer, _publisher_trust, capacity_source_for,
)
from tests.e2e.roles.scenarios.vms.lifecycle_deal import LifecyclePurchase
from tests.e2e.roles.scenarios.vms.test_full_deal import OFFER_RESOURCE as _DEAL_RESOURCE
from tests.helpers.storefront import (
    checked_storefront_client, lifecycle_read as read_deal, open_negotiation, wait_for_settlement,
)


@dataclass(frozen=True)
class HostedDeal:
    """A committed hosted deal, delivering."""

    negotiation_id: str
    transaction: str
    listing_id: str
    fulfillment_id: str
    #: The accepted Agreement, as the buyer approved it.
    agreement: dict[str, Any]
    purchase: LifecyclePurchase
    ready: Any


def _buyer() -> VmStorefrontClient:
    return checked_storefront_client(
        str(settings.SELLER.API_URL), signer=_buyer_signer(), role="buyer",
        trusted=_publisher_trust(),
    )


def lifecycle_read(negotiation_id: str) -> LifecycleRead:
    """The storefront's lifecycle read of the deal, as the buyer reads it."""
    with _buyer() as buyer:
        return read_deal(buyer, negotiation_id)


def commit(negotiation_id: str, transaction: str) -> LifecycleMessageAnswer:
    """The buyer's commit of the approved transaction, under its stable key."""
    with _buyer() as buyer:
        return buyer.lifecycle_commit_sync(
            negotiation_id, commitment_ref=transaction, operation_key="commit:" + transaction,
        )


def payment_snapshot(config, transaction: str):
    """The transaction's signed snapshot, read with the buyer's own token."""
    with buyer_payments_client(config, str(payment_setting("BUYER_ACCOUNT"))) as client:
        return client.get_transaction(transaction).snapshot


def commit_hosted_deal(
    payments_config, deal_driver, deal_state, *, resource_id: str, storefront_seller_client,
    storefront_client, storefront_admin_client, registry_client, provisioning_client,
    provisioning_test_client, site_capacity,
) -> HostedDeal:
    """List ``resource_id`` in Arkhai payments, negotiate, approve, commit and
    deliver it to ``active``; the committed deal, its one part held whole.

    ``deal_driver`` is the VM driver over the scenario's own executor, pool and
    resource.
    """
    resource = {**_DEAL_RESOURCE, "resource_id": resource_id}
    deal_driver.seed_supply()
    listing_id = storefront_seller_client.create_listing_sync({
        "listing_resource": resource, "capacity_source": capacity_source_for(resource),
        "max_duration_seconds": 3600,
        "settlements": [payments_settlement(
            seller_account=str(payment_setting("SELLER_ACCOUNT")),
            dispute_window=str(payment_setting("DISPUTE_WINDOW", "P7D")),
        )],
    }).listing_id
    listing = registry_client.get_listing_sync(listing_id).listing
    (option,) = listing.additional_properties["settlement_options"]
    assert option["settlement"]["schema"] == "arkhai.payments.v1"
    assert option["lifecycle"]["adjudication"]["dispute"]["interface"] == "arkhai.mediation.v1"
    opened = open_negotiation(
        storefront_client,
        listing_id=listing_id, initial_amount=1000000, provision_terms=deal_driver.provision_terms(),
        settlement_selection={
            "option_id": option["option_id"],
            "settlement": {"schema": "arkhai.payments.v1",
                           "payer_account": str(payment_setting("BUYER_ACCOUNT"))},
            "expiration_unix": injected_time.now() + 300,
        },
    )
    negotiation_id = opened["negotiation_id"]
    accepted = opened
    if opened["action"] == "counter":
        accepted = storefront_client.negotiate_continue_sync(negotiation_id, {
            "buyer_principal": storefront_client.principal.model_dump(mode="json"),
            "action": "accept",
        }).to_dict()
    assert accepted["action"] == "accept", accepted
    raw = base64.b64decode(accepted["agreement_bytes"], validate=True)
    data = PaymentSettlementData.parse(accepted["settlement_data"])
    approval = PaymentApproval(
        payments_config, str(payment_setting("BUYER_ACCOUNT")),
        client_for_owner=lambda owner: buyer_payments_client(payments_config, owner),
    )
    assert storefront_client.settle_agreement_sync(negotiation_id).status == "pending"
    assert approval.approve(raw, data.to_wire()) == data.transaction_id
    deal_driver.arm_create_gate()
    committed = commit(negotiation_id, data.transaction_id)
    assert committed.outcome.status == "accepted", committed
    wait_for_stage_event(storefront_admin_client, "provision", "job_submitted",
                         negotiation_id=negotiation_id, timeout=30)
    status = storefront_client.get_settle_status_sync(negotiation_id)
    assert status.fulfillment_id, status
    deal_driver.release_create_gate()
    provisioning_test_client.drain(timeout=30)
    advance_fulfillment_to(provisioning_client, status.fulfillment_id, "active")
    ready = wait_for_settlement(storefront_admin_client, negotiation_id, timeout=30)
    assert ready.ready and ready.status == "ready", ready
    assert storefront_client.get_settle_status_sync(negotiation_id).tenant_credentials
    lease = DealLease(provisioning_client, site_capacity, negotiation_id=negotiation_id)
    assert lease.refresh()["status"] == "active"
    purchase = LifecyclePurchase(negotiation_id, status.fulfillment_id, lease.lease_id)
    deal_state.lifecycle_purchase = purchase
    # The handoff the shared lease-expiry stages read: a VM lease is keyed on
    # its negotiation, whatever settled it.
    deal_state.seller_listing_id = listing_id
    deal_state.negotiation_id = negotiation_id
    deal_state.settlement_ref = negotiation_id
    deal_state.fulfillment_id = status.fulfillment_id
    deal_state.deal_lease = lease
    deal_state.lease_id = lease.lease_id
    deal_state.reserved_resource_id = resource_id
    snapshot = payment_snapshot(payments_config, data.transaction_id)
    assert len(snapshot.parts) == 1
    assert all(part.held.root == part.gross.root and part.reversed.root == "0"
               for part in snapshot.parts)
    return HostedDeal(
        negotiation_id=negotiation_id, transaction=data.transaction_id, listing_id=listing_id,
        fulfillment_id=status.fulfillment_id, agreement=json.loads(raw), purchase=purchase,
        ready=ready,
    )
