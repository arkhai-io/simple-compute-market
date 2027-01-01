"""Shared capacity setup for the VM scenarios: pools, executor hosts, declarations.

It also holds which GPUs a VM resource carries (`resource_gpus`), the one rule
a scenario's listing shape and its claims on that supply both follow.

Three separate records must exist before a VM deal can be negotiated, and they live
in three different stores:

- A **resource pool** in the provisioning service groups executors and carries the
  `listing_mode` policy tag deciding whether the storefront publishes one listing
  per member (`specific_resource`) or one aggregated listing per pool (`fungible`).
- An **executor host** is how the provisioner reaches a machine. It carries pool
  membership, and nothing about the machine's hardware or sellable capacity.
- A **capacity declaration** in the site ledger is what `probe` and `reserve` match
  against. `register_resource` is the only thing that creates one, and nothing
  derives one from a host.

The resource-pool projection listing derivation reads is built from declarations,
and every claim path (`has_matching_inventory_guard`'s snapshot, `probe`,
`reserve`) reads capacity buckets, so a scenario registering only a host publishes
and claims nothing. A missing declaration surfaces as `no_matching_inventory`,
several stages downstream of the missing setup. The host matters too: a
declaration in a backed pool is offered only while the host it names is
registered and enabled, so the host is registered before its declaration.

One declaration per executor, and one executor per scenario. A second declaration on
one machine sells the same hardware twice, which the provisioner's inventory loader
refuses outright — and on a shared executor one scenario's declaration would change
what another can reserve. A fungible pool is therefore several executors with one
declaration each, never several declarations on one.

A declaration's own id stays the commercial resource id the scenario's listing
advertises, not the executor's alias: `compute_capacity_claim_from_order` pins the
listing's `offer_resource.resource_id` into the claim, so the declaration must carry
that id to be matched at all. The declaration's `host_id` field names the host it
is delivered through instead.

Registration goes through the admin APIs rather than a mounted host definitions
document: a document is deployment configuration every scenario on the stack
would share, and no scenario declares it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from market_resource_pools_contracts.backing import BACKED
from market_resource_pools_contracts.hints import (
    ADVERTISABLE_MODES_POLICY_TAG,
    CAPACITY_BACKING_POLICY_TAG,
    DELIVERABLE_MODES_POLICY_TAG,
    UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG,
)
from market_resource_pools_contracts import PoolCreate, PoolUpdate
from compute_provisioning_client import ComputeProvisioningError
from market_resource_pools_client import SyncResourcePoolClient
from compute_provisioning_contracts import ConnectionSubmission

from tests.e2e.roles.helpers.hosts import register_e2e_host

#: One executor per scenario, so no scenario's declaration changes what another can
#: reserve, as one declaration per executor requires.
E2E_BUY_HOST = "kvm-buy"
E2E_DEAL_HOST = "kvm-deal"
E2E_DEAL_CLI_HOST = "kvm-deal-cli"
E2E_PAYMENT_DEAL_HOST = "kvm-payment-deal"
E2E_PAYMENT_PURCHASE_HOST = "kvm-payment-purchase"
E2E_ACTIVATION_LAPSE_HOST = "kvm-activation-lapse"
E2E_RECURRING_PURCHASE_HOST = "kvm-recurring-purchase"
E2E_MULTI_REGISTRY_HOST = "kvm-multi"
E2E_NON_ERC20_HOST = "kvm-non-erc20"
E2E_DYNAMIC_HOST = "kvm-dynamic"
E2E_FUNGIBLE_HOSTS = ("kvm-fungible-a", "kvm-fungible-b")
E2E_LISTING_SHAPES_HOST = "kvm-shapes"
E2E_LISTING_SHAPES_CPU_HOST = "kvm-shapes-cpu"
#: The VM dispute scenarios, each on its own deal and so its own executor.
E2E_DISPUTE_RULED_END_HOST = "kvm-dispute-ruled-end"
E2E_DISPUTE_DISCOUNT_HOST = "kvm-dispute-discount"
E2E_DISPUTE_LOST_FILING_HOST = "kvm-dispute-lost-filing"
E2E_DISPUTE_MEDIATION_UNAVAILABLE_HOST = "kvm-dispute-mediation-unavailable"
E2E_DISPUTE_PAYMENTS_HOLD_HOST = "kvm-dispute-payments-hold"
E2E_DISPUTE_HOLD_PASSED_HOST = "kvm-dispute-hold-passed"
#: The VM rate servicing rows, each on its own deal and so its own executor.
E2E_RATE_FUNDS_EXHAUSTED_HOST = "kvm-rate-funds-exhausted"
E2E_RATE_PREEMPTION_HOST = "kvm-rate-preemption"
E2E_RATE_MAXIMUM_TERM_HOST = "kvm-rate-maximum-term"
E2E_RATE_SETUP_BASELINE_HOST = "kvm-rate-setup-baseline"
E2E_RATE_NOTICE_BUYER_STOP_HOST = "kvm-rate-notice-buyer-stop"
E2E_RATE_NOTICE_REFUSED_HOST = "kvm-rate-notice-refused"
E2E_RATE_LATE_START_HOST = "kvm-rate-late-start"
E2E_RATE_UNDELIVERED_HOST = "kvm-rate-undelivered"
E2E_RATE_UNSTARTED_HOST = "kvm-rate-unstarted"
E2E_RATE_UNAVAILABLE_HOST = "kvm-rate-unavailable"
E2E_RATE_UNCONFIRMED_EXHAUSTED_HOST = "kvm-rate-unconfirmed-exhausted"
E2E_RATE_UNCONFIRMED_FUNDED_HOST = "kvm-rate-unconfirmed-funded"
E2E_RATE_UNCONFIRMED_NONE_HOST = "kvm-rate-unconfirmed-none"
#: The VM buyer watchdog's delivered-deal cases, on a deal of their own.
E2E_RATE_WATCHDOG_HOST = "kvm-rate-watchdog"
#: The VM rate-deal dispute rows, each on its own deal and so its own executor.
E2E_RATE_SELLER_FILING_HOST = "kvm-rate-seller-filing"
E2E_RATE_CONTESTED_CASE_HOST = "kvm-rate-contested-case"
E2E_RATE_BUYER_END_UNREACHABLE_HOST = "kvm-rate-buyer-end-unreachable"
E2E_RATE_LOST_FILING_HOST = "kvm-rate-lost-filing"
E2E_RATE_HELD_RULING_HOST = "kvm-rate-held-ruling"
E2E_RATE_SPOT_FILING_HOST = "kvm-rate-spot-filing"
E2E_RATE_PENALTY_ABOVE_HOLDINGS_HOST = "kvm-rate-penalty-above-holdings"
E2E_RATE_SETUP_ALONE_HELD_HOST = "kvm-rate-setup-alone-held"
E2E_RATE_PAID_OUT_HOST = "kvm-rate-paid-out"
E2E_RATE_SELLER_NEVER_FILES_HOST = "kvm-rate-seller-never-files"
E2E_RATE_CONTESTED_EVIDENCE_HOST = "kvm-rate-contested-evidence"
E2E_RATE_EARLIER_EVIDENCE_HOST = "kvm-rate-earlier-evidence"
E2E_RATE_SITE_END_UNHEARD_HOST = "kvm-rate-site-end-unheard"
#: The VM live verification scenarios, each on its own deal and so its own
#: executor.
E2E_LIVE_BUYER_STOP_HOST = "kvm-live-buyer-stop"
E2E_LIVE_FUNDS_EXHAUSTED_HOST = "kvm-live-funds-exhausted"
E2E_LIVE_PREEMPTION_HOST = "kvm-live-preemption"
E2E_LIVE_TERM_END_HOST = "kvm-live-term-end"
E2E_LIVE_SELLER_FILING_HOST = "kvm-live-seller-filing"
E2E_LIVE_CONTESTED_CASE_HOST = "kvm-live-contested-case"
E2E_LIVE_EARLIER_EVIDENCE_HOST = "kvm-live-earlier-evidence"
E2E_LIVE_NOTICE_BUYER_STOP_HOST = "kvm-live-notice-buyer-stop"
E2E_LIVE_LATE_START_HOST = "kvm-live-late-start"
E2E_LIVE_UNDELIVERED_HOST = "kvm-live-undelivered"
E2E_LIVE_SETUP_ALONE_HELD_HOST = "kvm-live-setup-alone-held"
E2E_LIVE_SITE_END_UNHEARD_HOST = "kvm-live-site-end-unheard"
E2E_LIVE_CONTESTED_EVIDENCE_HOST = "kvm-live-contested-evidence"
E2E_LIVE_PAID_OUT_HOST = "kvm-live-paid-out"

#: One pool per scenario, for the same reason as one executor per scenario: a
#: pool's `listing_mode` is resolved per pool, and its structural default flips to
#: `fungible` above one member. Sharing one pool would let adding a scenario
#: silently change how another scenario's listings are published.
E2E_BUY_POOL_ID = "compute-e2e-buy-pool"
E2E_DEAL_POOL_ID = "compute-e2e-deal-pool"
E2E_DEAL_CLI_POOL_ID = "compute-e2e-deal-cli-pool"
E2E_PAYMENT_DEAL_POOL_ID = "compute-e2e-payment-deal-pool"
E2E_PAYMENT_PURCHASE_POOL_ID = "compute-e2e-payment-purchase-pool"
E2E_ACTIVATION_LAPSE_POOL_ID = "compute-e2e-activation-lapse-pool"
E2E_RECURRING_PURCHASE_POOL_ID = "compute-e2e-recurring-purchase-pool"
E2E_MULTI_REGISTRY_POOL_ID = "compute-e2e-multi-pool"
E2E_NON_ERC20_POOL_ID = "compute-e2e-non-erc20-pool"
E2E_LISTING_SHAPES_POOL_ID = "compute-e2e-listing-shapes-pool"
E2E_LISTING_SHAPES_CPU_POOL_ID = "compute-e2e-listing-shapes-cpu-pool"
E2E_DISPUTE_RULED_END_POOL_ID = "compute-e2e-dispute-ruled-end-pool"
E2E_DISPUTE_DISCOUNT_POOL_ID = "compute-e2e-dispute-discount-pool"
E2E_DISPUTE_LOST_FILING_POOL_ID = "compute-e2e-dispute-lost-filing-pool"
E2E_DISPUTE_MEDIATION_UNAVAILABLE_POOL_ID = "compute-e2e-dispute-mediation-unavailable-pool"
E2E_DISPUTE_PAYMENTS_HOLD_POOL_ID = "compute-e2e-dispute-payments-hold-pool"
E2E_DISPUTE_HOLD_PASSED_POOL_ID = "compute-e2e-dispute-hold-passed-pool"
E2E_RATE_FUNDS_EXHAUSTED_POOL_ID = "compute-e2e-rate-funds-exhausted-pool"
E2E_RATE_PREEMPTION_POOL_ID = "compute-e2e-rate-preemption-pool"
E2E_RATE_MAXIMUM_TERM_POOL_ID = "compute-e2e-rate-maximum-term-pool"
E2E_RATE_SETUP_BASELINE_POOL_ID = "compute-e2e-rate-setup-baseline-pool"
E2E_RATE_NOTICE_BUYER_STOP_POOL_ID = "compute-e2e-rate-notice-buyer-stop-pool"
E2E_RATE_NOTICE_REFUSED_POOL_ID = "compute-e2e-rate-notice-refused-pool"
E2E_RATE_LATE_START_POOL_ID = "compute-e2e-rate-late-start-pool"
E2E_RATE_UNDELIVERED_POOL_ID = "compute-e2e-rate-undelivered-pool"
E2E_RATE_UNSTARTED_POOL_ID = "compute-e2e-rate-unstarted-pool"
E2E_RATE_UNAVAILABLE_POOL_ID = "compute-e2e-rate-unavailable-pool"
E2E_RATE_UNCONFIRMED_EXHAUSTED_POOL_ID = "compute-e2e-rate-unconfirmed-exhausted-pool"
E2E_RATE_UNCONFIRMED_FUNDED_POOL_ID = "compute-e2e-rate-unconfirmed-funded-pool"
E2E_RATE_UNCONFIRMED_NONE_POOL_ID = "compute-e2e-rate-unconfirmed-none-pool"
E2E_RATE_WATCHDOG_POOL_ID = "compute-e2e-rate-watchdog-pool"
E2E_RATE_SELLER_FILING_POOL_ID = "compute-e2e-rate-seller-filing-pool"
E2E_RATE_CONTESTED_CASE_POOL_ID = "compute-e2e-rate-contested-case-pool"
E2E_RATE_BUYER_END_UNREACHABLE_POOL_ID = "compute-e2e-rate-buyer-end-unreachable-pool"
E2E_RATE_LOST_FILING_POOL_ID = "compute-e2e-rate-lost-filing-pool"
E2E_RATE_HELD_RULING_POOL_ID = "compute-e2e-rate-held-ruling-pool"
E2E_RATE_SPOT_FILING_POOL_ID = "compute-e2e-rate-spot-filing-pool"
E2E_RATE_PENALTY_ABOVE_HOLDINGS_POOL_ID = "compute-e2e-rate-penalty-above-holdings-pool"
E2E_RATE_SETUP_ALONE_HELD_POOL_ID = "compute-e2e-rate-setup-alone-held-pool"
E2E_RATE_PAID_OUT_POOL_ID = "compute-e2e-rate-paid-out-pool"
E2E_RATE_SELLER_NEVER_FILES_POOL_ID = "compute-e2e-rate-seller-never-files-pool"
E2E_RATE_CONTESTED_EVIDENCE_POOL_ID = "compute-e2e-rate-contested-evidence-pool"
E2E_RATE_EARLIER_EVIDENCE_POOL_ID = "compute-e2e-rate-earlier-evidence-pool"
E2E_RATE_SITE_END_UNHEARD_POOL_ID = "compute-e2e-rate-site-end-unheard-pool"
E2E_LIVE_BUYER_STOP_POOL_ID = "compute-e2e-live-buyer-stop-pool"
E2E_LIVE_FUNDS_EXHAUSTED_POOL_ID = "compute-e2e-live-funds-exhausted-pool"
E2E_LIVE_PREEMPTION_POOL_ID = "compute-e2e-live-preemption-pool"
E2E_LIVE_TERM_END_POOL_ID = "compute-e2e-live-term-end-pool"
E2E_LIVE_SELLER_FILING_POOL_ID = "compute-e2e-live-seller-filing-pool"
E2E_LIVE_CONTESTED_CASE_POOL_ID = "compute-e2e-live-contested-case-pool"
E2E_LIVE_EARLIER_EVIDENCE_POOL_ID = "compute-e2e-live-earlier-evidence-pool"
E2E_LIVE_NOTICE_BUYER_STOP_POOL_ID = "compute-e2e-live-notice-buyer-stop-pool"
E2E_LIVE_LATE_START_POOL_ID = "compute-e2e-live-late-start-pool"
E2E_LIVE_UNDELIVERED_POOL_ID = "compute-e2e-live-undelivered-pool"
E2E_LIVE_SETUP_ALONE_HELD_POOL_ID = "compute-e2e-live-setup-alone-held-pool"
E2E_LIVE_SITE_END_UNHEARD_POOL_ID = "compute-e2e-live-site-end-unheard-pool"
E2E_LIVE_CONTESTED_EVIDENCE_POOL_ID = "compute-e2e-live-contested-evidence-pool"
E2E_LIVE_PAID_OUT_POOL_ID = "compute-e2e-live-paid-out-pool"

#: The resource each VM dispute scenario lists. A listing's binding to its
#: resource outlives the listing, so no two scenarios on one stack list the same.
E2E_DISPUTE_RULED_END_RESOURCE_ID = "compute-e2e-dispute-ruled-end-001"
E2E_DISPUTE_DISCOUNT_RESOURCE_ID = "compute-e2e-dispute-discount-001"
E2E_DISPUTE_LOST_FILING_RESOURCE_ID = "compute-e2e-dispute-lost-filing-001"
E2E_DISPUTE_MEDIATION_UNAVAILABLE_RESOURCE_ID = "compute-e2e-dispute-mediation-unavailable-001"
E2E_DISPUTE_PAYMENTS_HOLD_RESOURCE_ID = "compute-e2e-dispute-payments-hold-001"
E2E_DISPUTE_HOLD_PASSED_RESOURCE_ID = "compute-e2e-dispute-hold-passed-001"
#: The resource each VM rate servicing row, the watchdog cases and each rate-deal
#: dispute row list, and the GPU model no other lane module declares, which the module's
#: ``market buy`` discovers it by. Each model is one the registry's filter spec admits
#: (``core_registry/filter-spec.yaml``): its publication route refuses a listing
#: naming a model outside that list, so the storefront holds the listing open
#: while the registry answers a read of it 404.
E2E_RATE_FUNDS_EXHAUSTED_RESOURCE_ID = "compute-e2e-rate-funds-exhausted-001"
E2E_RATE_PREEMPTION_RESOURCE_ID = "compute-e2e-rate-preemption-001"
E2E_RATE_MAXIMUM_TERM_RESOURCE_ID = "compute-e2e-rate-maximum-term-001"
E2E_RATE_FUNDS_EXHAUSTED_GPU_MODEL = "RTX 4080 Super"
E2E_RATE_PREEMPTION_GPU_MODEL = "RTX 4070 Super"
E2E_RATE_MAXIMUM_TERM_GPU_MODEL = "RTX 4070 Ti"
E2E_RATE_SETUP_BASELINE_RESOURCE_ID = "compute-e2e-rate-setup-baseline-001"
E2E_RATE_SETUP_BASELINE_GPU_MODEL = "A40"
E2E_RATE_NOTICE_BUYER_STOP_RESOURCE_ID = "compute-e2e-rate-notice-buyer-stop-001"
E2E_RATE_NOTICE_BUYER_STOP_GPU_MODEL = "A10"
E2E_RATE_NOTICE_REFUSED_RESOURCE_ID = "compute-e2e-rate-notice-refused-001"
E2E_RATE_NOTICE_REFUSED_GPU_MODEL = "L4"
E2E_RATE_LATE_START_RESOURCE_ID = "compute-e2e-rate-late-start-001"
E2E_RATE_LATE_START_GPU_MODEL = "RTX A5000"
E2E_RATE_UNDELIVERED_RESOURCE_ID = "compute-e2e-rate-undelivered-001"
E2E_RATE_UNDELIVERED_GPU_MODEL = "V100"
E2E_RATE_UNSTARTED_RESOURCE_ID = "compute-e2e-rate-unstarted-001"
E2E_RATE_UNSTARTED_GPU_MODEL = "T4"
E2E_RATE_UNAVAILABLE_RESOURCE_ID = "compute-e2e-rate-unavailable-001"
E2E_RATE_UNAVAILABLE_GPU_MODEL = "RTX A6000"
E2E_RATE_WATCHDOG_RESOURCE_ID = "compute-e2e-rate-watchdog-001"
E2E_RATE_WATCHDOG_GPU_MODEL = "RTX 4070 Ti Super"
E2E_RATE_SELLER_FILING_RESOURCE_ID = "compute-e2e-rate-seller-filing-001"
E2E_RATE_SELLER_FILING_GPU_MODEL = "RTX 5070 Ti"
E2E_RATE_CONTESTED_CASE_RESOURCE_ID = "compute-e2e-rate-contested-case-001"
E2E_RATE_CONTESTED_CASE_GPU_MODEL = "RTX 5070"
E2E_RATE_BUYER_END_UNREACHABLE_RESOURCE_ID = "compute-e2e-rate-buyer-end-unreachable-001"
E2E_RATE_BUYER_END_UNREACHABLE_GPU_MODEL = "RTX A5500"
E2E_RATE_LOST_FILING_RESOURCE_ID = "compute-e2e-rate-lost-filing-001"
E2E_RATE_LOST_FILING_GPU_MODEL = "RTX A4500"
E2E_RATE_HELD_RULING_RESOURCE_ID = "compute-e2e-rate-held-ruling-001"
E2E_RATE_HELD_RULING_GPU_MODEL = "RTX A4000"
E2E_RATE_SPOT_FILING_RESOURCE_ID = "compute-e2e-rate-spot-filing-001"
E2E_RATE_SPOT_FILING_GPU_MODEL = "A100"
E2E_RATE_PENALTY_ABOVE_HOLDINGS_RESOURCE_ID = "compute-e2e-rate-penalty-above-holdings-001"
E2E_RATE_PENALTY_ABOVE_HOLDINGS_GPU_MODEL = "L40"
E2E_RATE_SETUP_ALONE_HELD_RESOURCE_ID = "compute-e2e-rate-setup-alone-held-001"
E2E_RATE_SETUP_ALONE_HELD_GPU_MODEL = "RTX 5090"
E2E_RATE_PAID_OUT_RESOURCE_ID = "compute-e2e-rate-paid-out-001"
E2E_RATE_PAID_OUT_GPU_MODEL = "RTX 6000 Ada"
E2E_RATE_SELLER_NEVER_FILES_RESOURCE_ID = "compute-e2e-rate-seller-never-files-001"
E2E_RATE_SELLER_NEVER_FILES_GPU_MODEL = "B100"
E2E_RATE_CONTESTED_EVIDENCE_RESOURCE_ID = "compute-e2e-rate-contested-evidence-001"
E2E_RATE_CONTESTED_EVIDENCE_GPU_MODEL = "B200"
E2E_RATE_EARLIER_EVIDENCE_RESOURCE_ID = "compute-e2e-rate-earlier-evidence-001"
E2E_RATE_EARLIER_EVIDENCE_GPU_MODEL = "GB10"
E2E_RATE_SITE_END_UNHEARD_RESOURCE_ID = "compute-e2e-rate-site-end-unheard-001"
E2E_RATE_SITE_END_UNHEARD_GPU_MODEL = "RTX 4000 Ada"
E2E_RATE_UNCONFIRMED_EXHAUSTED_RESOURCE_ID = "compute-e2e-rate-unconfirmed-exhausted-001"
E2E_RATE_UNCONFIRMED_EXHAUSTED_GPU_MODEL = "A30"
E2E_RATE_UNCONFIRMED_FUNDED_RESOURCE_ID = "compute-e2e-rate-unconfirmed-funded-001"
E2E_RATE_UNCONFIRMED_FUNDED_GPU_MODEL = "B300"
E2E_RATE_UNCONFIRMED_NONE_RESOURCE_ID = "compute-e2e-rate-unconfirmed-none-001"
E2E_RATE_UNCONFIRMED_NONE_GPU_MODEL = "RTX 4500 Ada"
E2E_LIVE_BUYER_STOP_RESOURCE_ID = "compute-e2e-live-buyer-stop-001"
E2E_LIVE_BUYER_STOP_GPU_MODEL = "RTX 3090 Ti"
E2E_LIVE_FUNDS_EXHAUSTED_RESOURCE_ID = "compute-e2e-live-funds-exhausted-001"
E2E_LIVE_FUNDS_EXHAUSTED_GPU_MODEL = "RTX 3090"
E2E_LIVE_PREEMPTION_RESOURCE_ID = "compute-e2e-live-preemption-001"
E2E_LIVE_PREEMPTION_GPU_MODEL = "RTX 3080 Ti"
E2E_LIVE_TERM_END_RESOURCE_ID = "compute-e2e-live-term-end-001"
E2E_LIVE_TERM_END_GPU_MODEL = "RTX 3080"
E2E_LIVE_SELLER_FILING_RESOURCE_ID = "compute-e2e-live-seller-filing-001"
E2E_LIVE_SELLER_FILING_GPU_MODEL = "RTX 3070 Ti"
E2E_LIVE_CONTESTED_CASE_RESOURCE_ID = "compute-e2e-live-contested-case-001"
E2E_LIVE_CONTESTED_CASE_GPU_MODEL = "RTX 3070"
E2E_LIVE_EARLIER_EVIDENCE_RESOURCE_ID = "compute-e2e-live-earlier-evidence-001"
E2E_LIVE_EARLIER_EVIDENCE_GPU_MODEL = "RTX 5000 Ada"
#: The filter spec admits too few models for every lane row and live module to
#: declare its own, so the live modules below declare their lane twins'. A lane
#: and a live topology are separate stacks: on a lane's, a live module
#: registers none of its supply, its first prerequisite refusing the lane's own
#: payments double before any stage, and a live topology runs only the live modules
#: (``e2e-tests/README.md``, "Live verification"). The live modules' models
#: differ among themselves.
E2E_LIVE_NOTICE_BUYER_STOP_RESOURCE_ID = "compute-e2e-live-notice-buyer-stop-001"
E2E_LIVE_NOTICE_BUYER_STOP_GPU_MODEL = E2E_RATE_NOTICE_BUYER_STOP_GPU_MODEL
E2E_LIVE_LATE_START_RESOURCE_ID = "compute-e2e-live-late-start-001"
E2E_LIVE_LATE_START_GPU_MODEL = E2E_RATE_LATE_START_GPU_MODEL
E2E_LIVE_UNDELIVERED_RESOURCE_ID = "compute-e2e-live-undelivered-001"
E2E_LIVE_UNDELIVERED_GPU_MODEL = E2E_RATE_UNDELIVERED_GPU_MODEL
E2E_LIVE_SETUP_ALONE_HELD_RESOURCE_ID = "compute-e2e-live-setup-alone-held-001"
E2E_LIVE_SETUP_ALONE_HELD_GPU_MODEL = E2E_RATE_SETUP_ALONE_HELD_GPU_MODEL
E2E_LIVE_SITE_END_UNHEARD_RESOURCE_ID = "compute-e2e-live-site-end-unheard-001"
E2E_LIVE_SITE_END_UNHEARD_GPU_MODEL = E2E_RATE_SITE_END_UNHEARD_GPU_MODEL
E2E_LIVE_CONTESTED_EVIDENCE_RESOURCE_ID = "compute-e2e-live-contested-evidence-001"
E2E_LIVE_CONTESTED_EVIDENCE_GPU_MODEL = E2E_RATE_CONTESTED_EVIDENCE_GPU_MODEL
E2E_LIVE_PAID_OUT_RESOURCE_ID = "compute-e2e-live-paid-out-001"
E2E_LIVE_PAID_OUT_GPU_MODEL = E2E_RATE_PAID_OUT_GPU_MODEL


def resource_gpus(resource: dict[str, Any]) -> tuple[int, str] | None:
    """The GPU count and model a VM resource carries, or ``None`` for none.

    A resource carries GPUs only when it states a positive `gpu_count` and a
    `gpu_model`. A shape that declares no GPUs is sold and claimed without the
    GPU family at all: a zero count or a model alone would publish, and claim,
    a GPU dimension the machine does not have.
    """
    count = resource.get("gpu_count")
    model = resource.get("gpu_model")
    if isinstance(count, int) and count > 0 and model:
        return count, str(model)
    return None


def claim_attributes(resource: dict[str, Any], *, resource_id: str) -> dict[str, Any]:
    """What a claim pinned to `resource_id` requires of a resource of this shape.

    The GPU count is required only of a shape that carries GPUs.
    """
    gpus = resource_gpus(resource)
    return {"resource_id": resource_id, **({"gpu_count": gpus[0]} if gpus else {})}


def _pools(provisioning_client: Any) -> SyncResourcePoolClient:
    """Pool administration over the family client's signing transport."""
    return SyncResourcePoolClient(provisioning_client)


def register_e2e_pool(
    provisioning_client: Any,
    *,
    pool_id: str,
    listing_mode: str,
    deliverable_modes: tuple[str, ...] = ("vm",),
    label: str | None = None,
    listing_shapes: dict[str, list[dict[str, Any]]] | None = None,
    pricing: dict[str, Any] | None = None,
    region: str | None = None,
    provider_config: dict[str, Any] | None = None,
    unconfirmed_funding: int | str | None = None,
) -> Any:
    """Create the resource pool, idempotently, and return the pool row.

    `listing_shapes`, when given, is the pool's `listing_shapes` hint: per
    offering mode, the shapes its listings are sold in. Omitted, the pool states
    none and the storefront publishes its default shapes. `pricing`, when given,
    is the pool's `pricing` hint, the durable terms a published listing takes
    ahead of the storefront's configured defaults. `region`, when given, is the
    pool's `region` hint: the region its listings advertise, which a storefront
    takes from the pool rather than from its members, while a reservation matches
    it against each member's declared `region` attribute. `unconfirmed_funding`,
    when given, is the pool's `unconfirmed_funding_seconds` tag: a whole number
    of seconds, or `none`, which a storefront captures for a deal when it first
    registers it. Omitted, the pool states nothing.

    `listing_mode` is a pool policy tag the storefront's publication resolves. It is
    passed explicitly rather than defaulted because the structural fallback —
    `specific_resource` at exactly one member — is only accidentally right for a
    pool about to gain a second member.

    Explicit `provider_config` selects provider-owned routing such as a relay.
    Its playbook remains the provisioning service's configured `vm_playbook_path`, frozen into each job when the job is
    prepared, and its correct value is deployment-specific — `/dev/null` under the
    mock profile, a container path under docker, another under Helm — so a
    scenario never encodes a path belonging to one profile, and reads no other
    pool to learn one.
    """
    # Narrow on purpose: a 404 means "not created yet", which is the point of the
    # lookup. A transport or auth failure means the service is unreachable, and
    # creating on top of that would report success over an error.
    try:
        existing = _pools(provisioning_client).get_pool(pool_id)
    except ComputeProvisioningError:
        existing = None

    if existing is not None:
        # Reconcile rather than accept, the same way the host helper does: a pool
        # surviving an earlier run may carry a different mode, and the mode decides
        # how this scenario's listings are published.
        tags = dict(existing.policy_tags or {})
        wanted = {
            "listing_mode": listing_mode,
            DELIVERABLE_MODES_POLICY_TAG: list(deliverable_modes),
            **_backed_declarations(deliverable_modes),
            **({"listing_shapes": listing_shapes} if listing_shapes is not None else {}),
            **({"pricing": pricing} if pricing is not None else {}),
            **({"region": region} if region is not None else {}),
            **({UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG: unconfirmed_funding}
               if unconfirmed_funding is not None else {}),
        }
        config_changed = provider_config is not None and existing.provider_config != provider_config
        if config_changed or any(tags.get(k) != v for k, v in wanted.items()):
            _pools(provisioning_client).patch_pool(pool_id, PoolUpdate(
                policy_tags={**tags, **wanted},
                **({"provider_config": provider_config} if provider_config is not None else {}),
            ))
            return _pools(provisioning_client).get_pool(pool_id)
        return existing

    _pools(provisioning_client).create_pool(PoolCreate(
        id=pool_id,
        label=label or pool_id,
        provider="vm.ansible",
        policy_tags={
            "listing_mode": listing_mode,
            # A pool must declare the offering modes it delivers; reservation
            # refuses a claim whose mode no matching pool declares. Stored as a
            # list for stable ordering in exported pool documents, though its
            # semantics are a set.
            DELIVERABLE_MODES_POLICY_TAG: list(deliverable_modes),
            **_backed_declarations(deliverable_modes),
            **({"listing_shapes": listing_shapes} if listing_shapes is not None else {}),
            **({"pricing": pricing} if pricing is not None else {}),
            **({"region": region} if region is not None else {}),
            **({UNCONFIRMED_FUNDING_SECONDS_POLICY_TAG: unconfirmed_funding}
               if unconfirmed_funding is not None else {}),
        },
        provider_config=provider_config or {},
    ))
    return _pools(provisioning_client).get_pool(pool_id)


def _backed_declarations(deliverable_modes: tuple[str, ...]) -> dict[str, Any]:
    """The advertisement and backing declarations every pool write requires.

    A scenario pool is ordinary backed supply, so it advertises exactly what it
    delivers: the widest set the backed subset rule accepts.
    """
    return {
        ADVERTISABLE_MODES_POLICY_TAG: list(deliverable_modes),
        CAPACITY_BACKING_POLICY_TAG: BACKED.label,
    }


def declare_e2e_capacity(
    site_admin_client: Any,
    *,
    resource_id: str,
    host_id: str,
    attributes: dict[str, Any],
    pool_id: str,
    sellable_units: int | None,
    capacity: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Declare one executor's sellable capacity in the site ledger.

    `capacity` declares every dimension; its `gpu_count` must equal
    `sellable_units`. Omitted, the declaration states the GPU count only. A
    machine without GPUs passes `sellable_units=None` and a `capacity` naming no
    `gpu_count`: the site then records no GPU mirror for it, rather than zero.

    `sellable_units` has no default on purpose. It must equal what the scenario's
    own seeded resource declares, because that number decides when a slice listing
    closes: reserve one unit against a four-unit declaration and a 1x listing stays
    open, since three remain. A helper-wide default is exactly the wrong shape for
    a value only the scenario knows.

    `pool_id` is passed as the field, never inside `attributes`. The field is what
    admission and both projections read; an attribute of the same name is read by
    nothing.

    `attributes` carry the categorical fields a claim matches by equality —
    `gpu_model` and `region` above all. They are passed in rather than defaulted
    because each scenario declares its own in the listing it publishes, and a
    default here would silently disagree with one of them. A declaration missing
    either reproduces the `no_matching_inventory` refusal this helper prevents.
    """
    # The capacity-admin client is async-only, so the call is driven here
    # rather than making every caller async: these helpers run from synchronous
    # test stages, and one `asyncio.run` at the boundary keeps that so.
    return asyncio.run(
        site_admin_client.register_resource(
            resource_id,
            total_units=sellable_units,
            resource_type="compute.gpu",
            pool_id=pool_id,
            capacity=_declared_capacity(sellable_units, capacity),
            host_id=host_id, attributes={**attributes},
        )
    )


def _declared_capacity(
    sellable_units: int | None, capacity: dict[str, int] | None
) -> dict[str, int]:
    if sellable_units is None:
        if not capacity or "gpu_count" in capacity:
            raise ValueError(
                "a declaration with no sellable GPU units must state a capacity "
                f"naming no gpu_count, not {capacity!r}"
            )
        return dict(capacity)
    if capacity is None:
        return {"gpu_count": sellable_units}
    if capacity.get("gpu_count") != sellable_units:
        raise ValueError(
            f"capacity gpu_count {capacity.get('gpu_count')!r} must equal "
            f"sellable_units {sellable_units}"
        )
    return dict(capacity)


def provision_e2e_executor(
    provisioning_client: Any,
    site_admin_client: Any,
    *,
    host: str,
    resource_id: str,
    attributes: dict[str, Any],
    pool_id: str,
    sellable_units: int | None,
    listing_mode: str = "specific_resource",
    deliverable_modes: tuple[str, ...] = ("vm",),
    listing_shapes: dict[str, list[dict[str, Any]]] | None = None,
    capacity: dict[str, int] | None = None,
    pricing: dict[str, Any] | None = None,
    region: str | None = None,
    connection: ConnectionSubmission | None = None,
    provider_config: dict[str, Any] | None = None,
    unconfirmed_funding: int | str | None = None,
    before_declare: Callable[[Any], Any] | None = None,
) -> Any:
    """Pool, executor host, and its one capacity declaration, in dependency order.

    `listing_shapes`, `pricing`, `region`, `unconfirmed_funding`, and `capacity`
    are passed to the pool and the declaration; see `register_e2e_pool` and
    `declare_e2e_capacity`.
    `connection` is the host's; see `register_e2e_host`.

    `sellable_units` is what the declaration offers and must match the scenario's
    seeded resource: declaring more than its listing sells leaves units
    available after the reserve, so a slice listing never closes. `None` declares
    a machine without GPUs; see `declare_e2e_capacity`.

    The pool must exist before a host can join it, and the host before a
    declaration correlates to it. Most scenarios want exactly this sequence once,
    so they call this rather than the three helpers individually.
    """
    register_e2e_pool(
        provisioning_client,
        pool_id=pool_id,
        listing_mode=listing_mode,
        deliverable_modes=deliverable_modes,
        listing_shapes=listing_shapes,
        pricing=pricing,
        region=region,
        provider_config=provider_config,
        unconfirmed_funding=unconfirmed_funding,
    )
    host_row = register_e2e_host(
        provisioning_client, name=host, pool_id=pool_id, connection=connection
    )
    if before_declare is not None:
        host_row = before_declare(host_row)
    declare_e2e_capacity(
        site_admin_client,
        resource_id=resource_id,
        host_id=host,
        attributes=attributes,
        pool_id=pool_id,
        sellable_units=sellable_units,
        capacity=capacity,
    )
    return host_row


def refresh_storefront_projections(storefront_client: Any) -> dict[str, Any]:
    """Make the storefront pull site projections now, and prove it landed.

    Projections are pull-synchronized on a poller interval. Waiting one out is a
    sleep, and a sleep is slow when it passes and flaky when it does not — so the
    storefront exposes an admin refresh and this asserts on its answer.

    A site reporting `not_loaded`, `unavailable`, or `invalid` has not confirmed its
    projection. That is explicitly not the same as an authoritative empty, and
    treating it as one is how an inventory failure becomes a negotiation failure
    three layers away.
    """
    result = storefront_client.admin_refresh_site_projections()
    sites = result.get("sites") or {}
    assert sites, "storefront reported no capacity sites after a projection refresh"

    unconfirmed = {
        f"{site}/{family}": view.get("state")
        for site, families in sites.items()
        for family, view in families.items()
        if view.get("state") not in {"loaded", "fresh", "ok"}
    }
    assert not unconfirmed, (
        "site projections did not confirm after refresh: "
        f"{unconfirmed}. An unconfirmed projection is not an empty one — "
        "inventory matching downstream cannot tell the difference."
    )
    return sites
