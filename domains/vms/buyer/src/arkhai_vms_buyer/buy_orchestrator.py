"""VM composition of discovery, negotiation and declared settlement stages.

The selected billing basis supplies the core priced-unit count. The selected buyer entry
owns accepted-artifact validation, resource resolution and settlement effects.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from arkhai_vms import VmProvisionTerms
from core_buyer import (  # noqa: F401 — re-exports for existing callers
    DEFAULT_HTTP_TIMEOUT,
    BuyConfig,
    BuyConstraints,
    BuyResult,
    NegotiateFn,
    NegotiationResult,
    SettleFn,
    fetch_listing_dict,
    fetch_listing_dict_multi,
    query_registry_for_matches,
    query_registry_for_matches_multi,
    run_buy,
)
from core_buyer.direct_calls import direct_storefront_calls
from core_buyer.orchestration import (  # noqa: F401 — re-exports
    DEFAULT_SETTLEMENT_POLL_INTERVAL,
    DEFAULT_SETTLEMENT_TIMEOUT,
    BuildEscrowProposalFn,
    RevalidateSettlementFn,
    submit_settlement_request,
    wait_for_settlement,
)
from core_buyer.orchestration import (
    make_negotiate_hook as _core_make_negotiate_hook,
)
from core_buyer.orchestration import (
    make_settle_hook as _core_make_settle_hook,
)
from core_buyer.policy_surface import extract_seller_min_price  # noqa: F401
from market_alkahest.schemas import EscrowProposal
from market_deal_lifecycle_buyer import WaitClock
from market_identity import EnvelopeCapture
from market_settlement_runtime.rate_publication import DefaultRefusal

from .arkhai_payments import AgreedTerms  # noqa: F401 — public VM summary
from .escrow_client import BuildEscrowTermsFn, CreateEscrowFn, encode_escrow_proposal
from .settlement_composition import (
    accepted_listing_record,
    buyer_settlement_stages,
    resolve_buyer_settlement_policy,
    advertised_plan_validator,
    listing_acceptance_validator,
)
from .settlement_stages import BuyerStageContext
from .negotiation_amounts import amount_codec, priced_unit_count


def make_legacy_negotiate_hook(
    *,
    config: BuyConfig,
    constraints: BuyConstraints,
    provision: VmProvisionTerms,
    build_escrow_proposal: BuildEscrowProposalFn,
    max_negotiation_rounds: int,
    derive_prices: Optional[Callable[[dict[str, Any]], tuple[int, int]]],
    chain: Optional[list[Any]],
    revalidate_settlement: RevalidateSettlementFn | None = None,
    capture: EnvelopeCapture | None = None,
    waivers: frozenset[DefaultRefusal] = frozenset(),
) -> NegotiateFn:
    """Build the compute-instantiated negotiate hook over the core stage.

    ``waivers`` are the run's default-refusal waivers, named again in each
    accepted Agreement's disclosure before approval.
    """

    def codec_for(match: dict[str, Any], proposal: Any):
        # The same ceiling the core stage negotiates this match under.
        max_price = derive_prices(match)[1] if derive_prices is not None else constraints.max_price
        return amount_codec(match, proposal, opening_terms=provision, max_price=max_price)

    return _core_make_negotiate_hook(
        config=config,
        storefront_calls=direct_storefront_calls(config.signer, capture=capture),
        constraints=constraints,
        provision=provision,
        unit_count=lambda listing, proposal: priced_unit_count(listing, proposal, provision.duration_seconds),
        build_escrow_proposal=build_escrow_proposal,
        encode_escrow_proposal=encode_escrow_proposal,
        decode_provision_terms=VmProvisionTerms.model_validate,
        decode_escrow_proposal=EscrowProposal.model_validate,
        max_negotiation_rounds=max_negotiation_rounds,
        derive_prices=derive_prices,
        chain=chain,
        revalidate_settlement=revalidate_settlement,
        # Each match's own validator: the horizon is checked against the listing
        # the buyer selected, beside the stage's acceptance check.
        acceptance_validator=listing_acceptance_validator(provision.duration_seconds, waivers=waivers),
        advertised_plan_validator=advertised_plan_validator,
        accepted_listing_record=accepted_listing_record,
        amount_codec_factory=codec_for,
    )


def make_legacy_settle_hook(
    *,
    config: "BuyConfig",
    provision: VmProvisionTerms,
    buyer_evm_address: str = "",
    build_escrow_terms: BuildEscrowTermsFn | None = None,
    create_escrow: CreateEscrowFn | None = None,
    confirm_settlement: Optional[Callable[["AgreedTerms", dict[str, Any]], bool]],
    settlement_poll_interval: float,
    settlement_total_timeout: float,
    sleep: Callable[[float], None],
    settlement_policy=None,
    clock: WaitClock = WaitClock(),
) -> SettleFn:
    """Bind VM stage invocation without constructing unselected resources.

    ``clock`` paces a payment's commit and settlement wait.
    """
    context = BuyerStageContext(
        config=config, provision=provision,
        resolve_policy=lambda: settlement_policy or resolve_buyer_settlement_policy(),
        poll_interval=settlement_poll_interval, timeout=settlement_total_timeout,
        sleep=sleep, confirm=confirm_settlement,
        buyer_evm_address=buyer_evm_address,
        build_escrow_terms=build_escrow_terms, create_escrow=create_escrow,
        clock=clock,
    )
    return _core_make_settle_hook(
        stages=buyer_settlement_stages(),
        invoke=lambda stage, negotiation, on_event: stage.settle(
            context, negotiation, on_event,
        ),
    )
