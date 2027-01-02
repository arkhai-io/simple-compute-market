"""VM composition for the kit-owned negotiation lifecycle."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from arkhai_vms.capability_shapes import (
    canonical_vm_shape,
    flatten_vm_shape,
    vm_listing_resource_shape,
)
from arkhai_vms.provision_terms import VM_PROVISION_KIND, VM_PROVISION_VERSION
from core_storefront import (
    StorefrontDomainBinding,
    StorefrontDomainRegistry,
    StorefrontSettlementBuildContext,
)
from arkhai_vms_listings import (
    determine_strategy_from_order,
    extract_compute_from_order,
)
from arkhai_vms_listings.models import Listing
from arkhai_vms_negotiation import storefront_round as vm_storefront_round
from arkhai_vms_negotiation.policies import amount_from_proposal
from arkhai_vms_negotiation.amounts import (
    has_rate_structure,
    multiplier_floor,
    quote_from_multiplier,
    rate_structure_digest,
    same_rate_structure_terms,
    selected_billing_basis,
)
from arkhai_vms_negotiation.storefront_round import SellerRoundHook
from arkhai_vms_settlement.proposals import accepted_escrow_artifacts_from_proposal
from market_alkahest.proposals import (
    ReleaseConditionError,
    SettlementPlanMaterializationError,
)
from market_arkhai_payments import PaymentSellerStage
from market_capacity_publication import (
    RESOURCE_POOL,
    CapacityRuntime,
    SiteProjectionState,
)
from market_core import MarketDomainContract
from market_storefront.settlement_stages import resolve_proposal_stage
from market_storefront.settlement_registry import build_storefront_settlement_registry
from market_core.schemas import (
    Agreement,
    BillingProjection,
    ProvisionTerms,
    SettlementObligation,
    SettlementOption,
    SettlementPlan,
    SettlementSelection,
    settlement_option_schema,
)
from market_settlement_runtime.rate_servicing import RateServicing, RateServicingUnavailable
from market_settlement_runtime.horizon import RateTermProjections, resolve_horizon
from market_identity import Identity
from market_negotiation_runtime import (
    AcceptanceGuardHook,
    Acceptance,
    AgreementTerms,
    ListingSourceCheckHook,
    NegotiationDomainHooks,
    NegotiationRuntime,
    NegotiationStateError,
    NegotiationTerms,
    OfferUnfulfillableError,
    OpeningRecord,
    ResolvedNegotiation,
    RoundEvaluation,
    RoundRequest,
)
from market_policy.negotiation_middleware import NegotiationDecision
from market_policy.listing_source import ListingSourceVerdict
from market_policy.scalar_policies import (
    is_escrow_proposal,
    match_accepted_escrow_entry,
    selected_settlement_artifact,
    settlement_option_counterpart,
)
from market_resource_pools_contracts.hints import capped_hold_seconds
from market_storefront.lifecycle import trading_pause
from market_storefront.services.listing_source_check import check_listing_source
from market_capacity_publication import PublicationBinding
from market_storefront.services.capacity_client import capacity_binding_for_listing
from market_storefront.services.negotiation_shapes import check_requested_shape
from market_storefront.services.vm_job_spec_service import (
    agreed_vm_order,
    compute_capacity_claim_from_order,
)
from market_storefront.utils.config import (
    chain_address_books,
    get_evm_wallet_address,
    settings,
)

logger = logging.getLogger(__name__)

AcceptedObligationDispatch = Mapping[
    str, Callable[[Mapping[str, Any], Mapping[str, Any]], Any] | None
]


#: A continuation whose opening selected an option the listing does not offer,
#: or of which no opening record is kept.
PINNED_OPTION_WITHDRAWN = (
    "pinned_option_withdrawn: the listing no longer offers the option the "
    "opening selected"
)
#: A requested shape asking more of some quantity than the listing advertises.
#: Nothing checks a larger shape against capacity, so the advertised shape is
#: the most a negotiation may ask for.
SHAPE_EXCEEDS_ADVERTISED = "shape_exceeds_advertised"
#: A negotiation round or acceptance over rates other than those its opening
#: was pinned to.
RATE_STRUCTURE_CHANGED_REOPEN = "rate_structure_changed_reopen"
#: A shape-priced listing no configured registry has yet accepted a publish of.
RATE_STRUCTURE_UNPUBLISHED = "rate_structure_unpublished"
#: Configured registries last accepted different rate structures for a listing,
#: or one the listing was sent to holds a structure the seller did not retain.
RATE_STRUCTURE_DIVERGENT = "rate_structure_divergent"


def _published_rate_structure(payload: Mapping[str, Any]) -> Any:
    pricing = payload.get("pricing")
    structure = pricing.get("rate_structure") if isinstance(pricing, Mapping) else None
    return structure or None


async def _published_structures(
    repository: Any, listing_id: str
) -> tuple[dict[str | None, Any], set[str]]:
    """The distinct rate structures the configured registries last accepted,
    by digest, and the registries the listing was sent to whose accepted
    payload is not retained."""
    configured = {str(url) for url in (settings.get("registry.urls") or ())}
    payloads = await repository.load_published_payloads(listing_id=listing_id)
    sent_to = {
        str(row["registry_url"])
        for row in await repository.load_publications(listing_id=listing_id)
    }
    published: dict[str | None, Any] = {}
    for registry_url, payload in payloads.items():
        if registry_url not in configured:
            continue
        structure = _published_rate_structure(payload)
        published[rate_structure_digest({"rate_structure": structure})] = structure
    return published, (sent_to & configured) - payloads.keys()


async def _diverging_in_rates_alone(
    repository: Any, opened: Mapping[str, Any]
) -> bool:
    """Whether every configured registry the listing was sent to is known to
    hold the opening's rate structure, rate numbers aside. Registries that
    disagree only so price no open negotiation differently."""
    published, unseen = await _published_structures(
        repository, str(opened["listing_id"])
    )
    return not unseen and all(
        same_rate_structure_terms(opened, {"rate_structure": structure})
        for structure in published.values()
    )


def _entries(listing: Mapping[str, Any], field: str) -> list[Any]:
    value = listing.get(field)
    if isinstance(value, str):
        value = json.loads(value)
    return list(value or [])


def _at_opening_rates(
    current: Mapping[str, Any],
    opened: Mapping[str, Any],
    pinned: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The current listing with the opening's rates put back.

    Where the opening's option has a counterpart (the option itself, or the one
    differing from it in rate numbers alone), the opening's option stands in its
    place; for an escrow proposal naming no option, the entry it matches takes
    the opening entry's rates; and a rate structure changed in its numbers alone
    is the opening's. Every other term is the current listing's, and what was
    changed otherwise is left for the continuation's checks to refuse.
    """
    record = dict(current)
    selection = pinned.get("settlement_selection") if pinned else None
    if isinstance(selection, Mapping):
        counterpart = settlement_option_counterpart(opened, current, selection)
        option = selected_settlement_artifact(opened, pinned)
        if counterpart is not None and option is not None:
            record["settlement_options"] = [
                option if item == counterpart else item
                for item in _entries(current, "settlement_options")
            ]
    elif pinned is not None and is_escrow_proposal(pinned):
        entry = match_accepted_escrow_entry(current, pinned).entry
        priced = match_accepted_escrow_entry(opened, pinned).entry
        if entry is not None and priced is not None:
            record["accepted_escrows"] = [
                {**item, "rates": priced.get("rates")} if item == entry else item
                for item in _entries(current, "accepted_escrows")
            ]
    if has_rate_structure(opened) and same_rate_structure_terms(opened, current):
        record["rate_structure"] = opened["rate_structure"]
    return record


def _pinned_of(thread: Mapping[str, Any]) -> dict[str, Any] | None:
    """The buyer's opening proposal as the negotiation thread records it."""
    value = thread.get("buyer_escrow_proposal")
    if isinstance(value, str):
        value = json.loads(value)
    return dict(value) if isinstance(value, Mapping) else None


async def _as_last_published(
    repository: Any, record: Mapping[str, Any]
) -> tuple[dict[str, Any], str | None]:
    """The listing record carrying the rates its registries last accepted.

    The seller prices, and pins a negotiation to, what a buyer could read from a
    registry: the rate structure each configured registry's last successful
    publish carried, never a stored rate a failed publish did not deliver.
    Returns the record with that structure in place of its own, and the reason
    a negotiation over it must be refused, or ``None``.

    A registry absent from the configuration is ignored, since publication neither
    reaches nor repairs it. With nothing published, a flat-priced record is
    returned as stored, while a shape-priced one is refused until its first
    successful publish. Registries holding different structures are refused
    until convergence resends the listing to the ones that diverged; a
    continuation whose registries differ from its opening's structure in rate
    numbers alone is not (``_diverging_in_rates_alone``).

    A configured registry the listing was sent to but whose accepted payload is
    not retained may be serving rates the seller cannot see: a publication row
    recorded before accepted payloads were kept looks the same as a first
    publish that has not yet succeeded. While another registry's structure is
    known, a shape-priced listing is refused as divergent until that registry
    accepts a publish. A registry the listing was never sent to serves none, and
    is ignored.
    """
    published, unseen = await _published_structures(
        repository, str(record["listing_id"])
    )
    if not published:
        refusal = RATE_STRUCTURE_UNPUBLISHED if has_rate_structure(record) else None
        return dict(record), refusal
    shape_priced = has_rate_structure(record) or any(
        structure is not None for structure in published.values()
    )
    if len(published) > 1 or (unseen and shape_priced):
        return dict(record), RATE_STRUCTURE_DIVERGENT
    (structure,) = published.values()
    return {**record, "rate_structure": structure}, None


def _quantities_above_advertised(
    requested: Mapping[str, Mapping[str, Any]],
    advertised: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, int]]:
    """Each quantity ``requested`` asks more of than ``advertised`` offers.

    A quantity the advertised shape does not state offers none.
    """
    offered = flatten_vm_shape(advertised).quantities
    return {
        name: {"requested": quantity, "advertised": offered.get(name, 0)}
        for name, quantity in flatten_vm_shape(requested).quantities.items()
        if quantity > offered.get(name, 0)
    }


def _negotiation_settings() -> Any:
    return settings.negotiation


def _extra_policy_paths() -> list[str]:
    return list(getattr(_negotiation_settings(), "extra_policy_paths", []) or [])


def _default_min_price() -> Any:
    return settings.pricing.default_min_price


def discover_file_policies(force: bool = False) -> None:
    vm_storefront_round._discover_file_policies(
        force=force,
        extra_policy_paths=_extra_policy_paths(),
    )


def load_storefront_chain() -> Any:
    return vm_storefront_round._load_storefront_chain(
        negotiation_config=_negotiation_settings(),
        chain_config_paths=_chain_config_paths(),
        extra_policy_paths=_extra_policy_paths(),
    )


def seller_reference_amount(
    listing: Any,
    duration_seconds: int | None,
    proposal: Mapping[str, Any] | None = None,
    requested_shape: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    project_billing: BillingProjection | None = None,
) -> int:
    """The seller's reference amount from the option ``proposal`` selects."""
    try:
        if has_rate_structure(listing):
            return multiplier_floor(_negotiation_settings())
        projection = project_billing or build_storefront_settlement_registry().project_billing
        selected = vm_storefront_round._selected_option(listing, proposal)
        basis = selected_billing_basis(listing, proposal, projection) if selected is not None else None
        return vm_storefront_round._seller_reference_amount(
            listing,
            duration_seconds,
            default_min_price=_default_min_price(),
            proposal=proposal,
            requested_shape=requested_shape,
            **({"price_basis": basis} if basis is not None else {}),
        )
    except ValueError as exc:
        if str(exc).startswith("shape_price_unavailable:"):
            raise OfferUnfulfillableError(str(exc)) from exc
        raise


def _default_seller_round_hook(
    domain: MarketDomainContract, project_billing: BillingProjection | None = None,
) -> SellerRoundHook:
    """Build the default seller policy for a round.

    Built for each round so it reads the current negotiation settings. The
    listing's check against its own source is the negotiation runtime's, and
    reaches the policy with each round.
    """
    policy = domain.storefront
    if policy is None:
        raise RuntimeError(
            f"domain {domain.identity!s} has no storefront negotiation capability"
        )
    return policy.run_negotiation_policy(
        negotiation_config=_negotiation_settings(),
        chain_config_paths=_chain_config_paths(),
        extra_policy_paths=_extra_policy_paths(),
        default_min_price=_default_min_price(),
        project_billing=project_billing or build_storefront_settlement_registry().project_billing,
    )


def _chain_config_paths() -> dict[str, str | None]:
    # The negotiation packages take each chain's book as data; the storefront
    # resolves it through the Alkahest kit.
    return chain_address_books()


def _decode_vm_terms(domain: MarketDomainContract, raw_terms: Any) -> NegotiationTerms:
    if raw_terms is None:
        return NegotiationTerms(decoded=None, wire=None)
    raw = (
        raw_terms.model_dump(mode="json")
        if hasattr(raw_terms, "model_dump")
        else raw_terms
    )
    decoded = domain.codecs.message(raw)
    wire = dict(raw)
    return NegotiationTerms(
        decoded=decoded,
        wire=wire,
        requested_duration_seconds=getattr(decoded, "duration_seconds", None),
        requested_start_utc=getattr(decoded, "start_utc", None),
    )


def _decode_vm_revised_terms(
    domain: MarketDomainContract, previous: NegotiationTerms, raw_terms: Any
) -> NegotiationTerms:
    """Replace only the shape; lease timing and delivery credentials stay pinned."""
    envelope = ProvisionTerms.model_validate(raw_terms)
    if envelope.kind != VM_PROVISION_KIND or envelope.version != VM_PROVISION_VERSION:
        raise ValueError("unsupported VM revised-terms envelope")
    shape = canonical_vm_shape(envelope.payload)
    flat = flatten_vm_shape(shape)
    wire = dict(previous.wire or {})
    payload = dict(wire.get("payload", wire))
    payload["compute_resource"] = {**flat.quantities, **flat.attributes}
    if "payload" in wire:
        wire["payload"] = payload
    else:
        wire = payload
    return _decode_vm_terms(domain, wire)


def _validate_vm_opening(
    _listing: Any,
    _listing_record: Mapping[str, Any],
    _terms: NegotiationTerms,
) -> None:
    """Requested shapes are checked by the round composition before pricing."""


def _proposal_wire(proposal: Any) -> dict[str, Any] | None:
    if proposal is None:
        return None
    if isinstance(proposal, Mapping):
        return dict(proposal)
    if hasattr(proposal, "model_dump"):
        return dict(proposal.model_dump(mode="json"))
    raise NegotiationStateError("VM proposal is not an object")


def _proposal_from_amount(
    pinned: Mapping[str, Any] | None,
    amount: int | None,
) -> dict[str, Any] | None:
    if pinned is None and amount is None:
        return None
    base = dict(pinned) if pinned is not None else {}
    fields = base.get("fields")
    merged = dict(fields) if isinstance(fields, Mapping) else {}
    if amount is not None:
        merged["amount"] = int(amount)
    base["fields"] = merged
    return base


def _amount(proposal: Mapping[str, Any] | None) -> int | None:
    value = amount_from_proposal(proposal)
    return int(value) if value is not None else None


def _decision_wire(decision: NegotiationDecision) -> dict[str, Any]:
    payload = decision.to_dict()
    proposal = payload.get("proposal")
    if not isinstance(proposal, dict):
        return payload
    # A revision is the buyer's instruction for this counter, not an instruction
    # to repeat when accepting the seller's quote of the resulting terms.
    proposal = {key: value for key, value in proposal.items() if key != "provision_terms"}
    payload["proposal"] = proposal
    fields = proposal.get("fields")
    if not isinstance(fields, dict) or not isinstance(fields.get("amount"), int):
        return payload
    payload["proposal"] = {
        **proposal,
        "fields": {**fields, "amount": str(fields["amount"])},
    }
    return payload


def _agreement(
    _listing: Any,
    listing_record: Mapping[str, Any],
    terms: NegotiationTerms,
) -> AgreementTerms:
    return AgreementTerms(
        duration_seconds=int(terms.requested_duration_seconds or 0),
        start_utc=terms.requested_start_utc,
    )


def build_vm_accepted_artifacts(
    *,
    proposal: Any,
    listing: Mapping[str, Any],
    agreed_amount: int,
    duration_seconds: int,
    buyer_principal: Identity,
    seller_principal: Identity,
    uses_scalar_amount: bool = True,
    chain_config_paths: Mapping[str, str | None] | None = None,
    **_unused: Any,
) -> dict[str, Any]:
    """Materialize VM settlement artifacts from domain-owned proposal codecs.

    The escrow settles under the release condition ``listing`` authorizes;
    the kit refuses any other with ``ReleaseConditionError``, and an escrow
    whose plan cannot be materialized with ``SettlementPlanMaterializationError``.
    """

    artifacts = accepted_escrow_artifacts_from_proposal(
        proposal=proposal,
        listing=listing,
        agreed_amount=agreed_amount,
        duration_seconds=duration_seconds,
        uses_scalar_amount=uses_scalar_amount,
        chain_config_paths=(
            dict(chain_config_paths)
            if chain_config_paths is not None
            else _chain_config_paths()
        ),
        heartbeat_interval_seconds=int(
            getattr(settings, "heartbeat_interval_seconds", 60)
        ),
    )
    plan = artifacts.get("settlement_plan")
    if isinstance(plan, dict):
        buyer_wire = buyer_principal.model_dump(mode="json")
        seller_wire = seller_principal.model_dump(mode="json")
        plan["buyer_principal"] = buyer_wire
        plan["seller_principal"] = seller_wire
        for obligation in plan.get("obligations") or []:
            if not isinstance(obligation, dict):
                continue
            obligation["payer_principal"] = (
                buyer_wire if obligation.get("payer") == "buyer" else seller_wire
            )
            obligation["claimant_principal"] = (
                buyer_wire if obligation.get("claimant") == "buyer" else seller_wire
            )
    return artifacts



def _accepted_vm_service_terms(
    *,
    listing: Mapping[str, Any],
    provision_terms: Any,
) -> dict[str, Any]:
    provision = (
        provision_terms.model_dump(mode="json")
        if hasattr(provision_terms, "model_dump")
        else provision_terms
    )
    if not isinstance(provision, Mapping):
        raise OfferUnfulfillableError("selected_vm_provision_terms_unavailable")
    listing_id = listing.get("listing_id")
    if not isinstance(listing_id, str) or not listing_id:
        raise OfferUnfulfillableError("selected_listing_identity_unavailable")
    order = agreed_vm_order(dict(listing), provision_terms)
    return {
        "vm.v1": {
            "listing_id": listing_id,
            "order": order,
            "provision": dict(provision),
        }
    }


def _accepted_selection_artifacts(
    dispatch: AcceptedObligationDispatch,
    *,
    selection: Mapping[str, Any],
    option: Mapping[str, Any],
    agreed_amount: int,
    duration_seconds: int,
    buyer_principal: Identity,
    seller_principal: Identity,
    listing: Mapping[str, Any],
    provision_terms: Any,
    settles_from_agreement: bool,
) -> dict[str, Any]:
    """Build the accepted plan through the selected mechanism's registration.

    The mechanism is resolved exactly once — from the selection — and the
    obligation is built by the composed registry dispatch. The domain keeps
    only domain semantics: the negotiated duration that scales time rates,
    and the plan's ``vm.v1`` service terms. A mechanism the registry builds no
    obligation for is accepted without a plan only when its seller entry
    ``settles_from_agreement``; any other would be accepted with nothing its
    settlement could be verified against, so it is refused.
    """

    accepted = SettlementSelection.model_validate(selection)
    try:
        advertised_option = SettlementOption.model_validate(option)
    except (TypeError, ValueError) as exc:
        raise OfferUnfulfillableError("selected_settlement_option_not_exact") from exc
    if (
        accepted.option_id != advertised_option.option_id
        or accepted.settlement_schema != advertised_option.settlement_schema
    ):
        raise OfferUnfulfillableError("settlement_selection_not_exact")
    if accepted.settlement_schema not in dispatch:
        raise OfferUnfulfillableError("settlement_mechanism_unsupported")
    build_obligation = dispatch[accepted.settlement_schema]
    if build_obligation is None:
        if not settles_from_agreement:
            raise OfferUnfulfillableError("settlement_selection_requires_plan")
        return {
            "settlement_selection": accepted.model_dump(
                mode="json", exclude_none=True
            ),
            "_agreement_settlement_option": advertised_option.model_dump(
                mode="json", exclude_none=True
            ),
        }
    if accepted.expiration_unix is None:
        raise OfferUnfulfillableError("settlement_expiration_required")
    listing_id = listing.get("listing_id")
    if not isinstance(listing_id, str) or not listing_id:
        raise OfferUnfulfillableError("selected_listing_identity_unavailable")
    try:
        built = build_obligation(
            advertised_option.model_dump(mode="json"),
            {
                "buyer_principal": buyer_principal.model_dump(mode="json"),
                "seller_principal": seller_principal.model_dump(mode="json"),
                "expiration_unix": accepted.expiration_unix,
                "duration_seconds": int(duration_seconds),
                "domain_param_keys": (),
                "listing_id": listing_id,
            },
        )
    except (TypeError, ValueError) as exc:
        raise OfferUnfulfillableError("selected_settlement_option_not_exact") from exc
    obligation = dict(built.obligation)
    if built.amount is not None:
        if has_rate_structure(listing):
            obligation["amount"] = agreed_amount
        elif agreed_amount != built.amount:
            raise OfferUnfulfillableError("selected_amount_not_duration_scaled")
    elif agreed_amount:
        raise OfferUnfulfillableError("selection_amount_not_negotiable")
    try:
        plan = SettlementPlan(
            buyer_principal=buyer_principal.model_dump(mode="json"),
            seller_principal=seller_principal.model_dump(mode="json"),
            service_terms={
                **built.service_terms,
                **_accepted_vm_service_terms(
                    listing=listing,
                    provision_terms=provision_terms,
                ),
            },
            obligations=[SettlementObligation.model_validate(obligation)],
        )
    except (TypeError, ValueError) as exc:
        raise OfferUnfulfillableError("selected_settlement_option_not_exact") from exc
    return {
        "settlement_selection": accepted.model_dump(mode="json", exclude_none=True),
        "settlement_plan": plan.model_dump(mode="json"),
        "_agreement_settlement_option": advertised_option.model_dump(
            mode="json", exclude_none=True
        ),
    }


def _accepted_settlement_artifacts(
    dispatch: AcceptedObligationDispatch,
    *,
    domain: MarketDomainContract,
    capacity_binding: PublicationBinding,
    negotiation_id: str,
    listing_id: str,
    proposal: Mapping[str, Any] | None,
    listing: Mapping[str, Any],
    agreed_amount: int,
    duration_seconds: int,
    uses_scalar_amount: bool,
    buyer_principal: Identity,
    seller_principal: Identity,
    provision_terms: Any,
) -> dict[str, Any]:
    try:
        stage = resolve_proposal_stage(domain.settlement.seller_stages, proposal)
    except ValueError as exc:
        raise OfferUnfulfillableError(str(exc)) from exc
    selection = SettlementSelection.model_validate(proposal["settlement_selection"])
    options = listing.get("settlement_options") or []
    if isinstance(options, str):
        options = json.loads(options)
    option = next(
        (
            item
            for item in options
            if isinstance(item, Mapping)
            and item.get("option_id") == selection.option_id
            and settlement_option_schema(item) == selection.settlement_schema
        ),
        None,
    )
    if option is None:
        raise OfferUnfulfillableError("settlement_selection_not_exact")
    context = StorefrontSettlementBuildContext(
        binding=StorefrontDomainBinding(
            offering_mode=capacity_binding.offering_mode,
            domain_identity=domain.identity,
            contract_major=domain.contract_version.major,
            contract_minor=domain.contract_version.minor,
        ),
        negotiation_id=negotiation_id, listing_id=listing_id,
        site_id=capacity_binding.site_id, proposal=proposal,
        agreed_amount=agreed_amount, duration_seconds=duration_seconds,
        buyer_principal=buyer_principal, seller_principal=seller_principal,
        uses_scalar_amount=uses_scalar_amount,
        seller_wallet_address=get_evm_wallet_address() or None,
        chain_config_paths=_chain_config_paths(),
    )
    try:
        artifacts = stage.accepted_artifacts(
            domain=domain, context=context, listing=listing, selection=selection,
            option=option,
            build_selection=lambda: _accepted_selection_artifacts(
                dispatch, selection=selection.model_dump(), option=option,
                agreed_amount=agreed_amount, duration_seconds=duration_seconds,
                listing=listing, provision_terms=provision_terms,
                buyer_principal=buyer_principal, seller_principal=seller_principal,
                settles_from_agreement=getattr(stage, "settles_from_agreement", False),
            ),
        )
    except (ReleaseConditionError, SettlementPlanMaterializationError) as exc:
        # No accepted escrow without the release condition its listing
        # authorizes and the plan its settlement is verified against: the
        # acceptance is refused before anything is recorded.
        raise OfferUnfulfillableError(str(exc)) from exc
    plan = artifacts.get("settlement_plan")
    if isinstance(plan, dict):
        plan["service_terms"] = {
            **plan.get("service_terms", {}),
            **_accepted_vm_service_terms(listing=listing, provision_terms=provision_terms),
        }
    artifacts["settlement_selection"] = selection.model_dump(mode="json", exclude_none=True)
    artifacts["_agreement_settlement_option"] = dict(option)
    return artifacts


def _json_compatible(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return _json_compatible(value.model_dump(mode="json", exclude_none=True))
    if isinstance(value, Mapping):
        return {str(key): _json_compatible(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_compatible(item) for item in value]
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value.isoformat()
    return value


def _with_agreement(
    acceptance: Acceptance,
    artifacts: dict[str, Any],
    payment_amount: int | None = None,
) -> dict[str, Any]:
    settlement_raw = artifacts.pop("_agreement_settlement_option", None)
    settlement = (
        SettlementOption.model_validate(settlement_raw)
        if settlement_raw is not None
        else None
    )
    plan = artifacts.get("settlement_plan")
    asset = settlement.price_asset if settlement is not None else None
    if settlement is None and isinstance(plan, Mapping):
        obligations = plan.get("obligations")
        if isinstance(obligations, list) and obligations and isinstance(obligations[0], Mapping):
            raw_asset = obligations[0].get("asset")
            asset = raw_asset if isinstance(raw_asset, str) else None
    provision = acceptance.terms.wire
    if provision is None and hasattr(acceptance.terms.decoded, "model_dump"):
        provision = acceptance.terms.decoded.model_dump(mode="json", exclude_none=True)
    provision_terms = (
        _json_compatible(provision) if isinstance(provision, Mapping) else None
    )
    listing_bytes = json.dumps(
        _json_compatible(acceptance.listing_record),
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")
    if acceptance.accepted_at is None or acceptance.agreement.start_utc is None:
        raise RuntimeError("accepted Agreement lacks fixed acceptance timestamps")
    agreement = Agreement(
        negotiation_id=acceptance.negotiation_id,
        listing_id=acceptance.listing_id,
        listing_hash=hashlib.sha256(listing_bytes).hexdigest(),
        buyer=acceptance.buyer_principal.model_dump(mode="json"),
        seller=acceptance.seller_principal.model_dump(mode="json"),
        settlement=settlement,
        settlement_params=SettlementSelection.model_validate(
            artifacts["settlement_selection"]
        ).settlement_params
        if artifacts.get("settlement_selection") is not None
        else {},
        amount=acceptance.negotiated_scalar if payment_amount is None else payment_amount,
        asset=asset,
        duration_seconds=acceptance.agreement.duration_seconds,
        start_utc=acceptance.agreement.start_utc,
        provision_terms=provision_terms,
        accepted_at=acceptance.accepted_at.isoformat().replace("+00:00", "Z"),
    )
    agreement_bytes = agreement.model_dump_json(exclude_none=True).encode("utf-8")
    artifacts["agreement"] = agreement
    artifacts["agreement_bytes"] = base64.b64encode(agreement_bytes).decode("ascii")
    return artifacts


def _require_selected_rate_servicing(
    listing: Mapping[str, Any], proposal: Mapping[str, Any] | None,
    servicing: RateServicing | None,
) -> None:
    if proposal is None or "settlement_selection" not in proposal:
        return
    selection = SettlementSelection.model_validate(proposal["settlement_selection"])
    options = listing.get("settlement_options") or []
    if isinstance(options, str):
        options = json.loads(options)
    for option in options:
        if option.get("option_id") == selection.option_id and settlement_option_schema(option) == selection.settlement_schema:
            try:
                (servicing or RateServicing()).require_option(option)
            except RateServicingUnavailable as exc:
                raise OfferUnfulfillableError(str(exc), listing_id=str(listing["listing_id"])) from exc
            return


def _build_response_artifacts(
    domain: MarketDomainContract,
    acceptance: Acceptance,
    accepted: bool,
    dispatch: AcceptedObligationDispatch,
    payments_stage: PaymentSellerStage | None = None,
    project_billing: BillingProjection | None = None,
    rate_servicing: RateServicing | None = None,
) -> Mapping[str, Any]:
    # Settlement artifacts carry the listing's site, mode, and source whatever
    # its backing; only capacity effects ask the backing to admit them.
    if not isinstance(acceptance.binding, PublicationBinding):
        raise RuntimeError("VM negotiation has no frozen listing binding")
    _require_selected_rate_servicing(
        acceptance.listing_record, acceptance.pinned_proposal, rate_servicing,
    )
    project_billing = project_billing or build_storefront_settlement_registry().project_billing
    rate_identity = {"rate_structure_digest": rate_structure_digest(acceptance.listing_record)}
    payment_amount = acceptance.negotiated_scalar
    if acceptance.uses_scalar_amount and has_rate_structure(acceptance.listing_record):
        try:
            if accepted and acceptance.negotiated_scalar < multiplier_floor(_negotiation_settings()):
                raise ValueError("multiplier_below_floor")
            basis = selected_billing_basis(
                acceptance.listing_record, acceptance.pinned_proposal, project_billing,
            )
            # A counter quotes one recurring period, not a made-up service term.
            pricing_seconds = (basis.period_seconds if basis.unit == "per_period"
                               else acceptance.agreement.duration_seconds)
            payment_amount = quote_from_multiplier(
                acceptance.listing_record, acceptance.pinned_proposal,
                acceptance.negotiated_scalar, pricing_seconds,
                vm_listing_resource_shape(acceptance.terms.decoded.compute_resource)
                if getattr(acceptance.terms.decoded, "compute_resource", None) else None,
                price_basis=basis,
            )
        except ValueError as exc:
            raise OfferUnfulfillableError(str(exc)) from exc
    if accepted:
        artifacts = _with_agreement(
            acceptance,
            _accepted_settlement_artifacts(
                dispatch,
                capacity_binding=acceptance.binding,
                negotiation_id=acceptance.negotiation_id,
                listing_id=acceptance.listing_id,
                domain=domain,
                proposal=acceptance.pinned_proposal,
                listing=acceptance.listing_record,
                agreed_amount=payment_amount,
                duration_seconds=acceptance.agreement.duration_seconds,
                uses_scalar_amount=acceptance.uses_scalar_amount,
                buyer_principal=acceptance.buyer_principal,
                seller_principal=acceptance.seller_principal,
                provision_terms=acceptance.terms.decoded,
            ),
            payment_amount=payment_amount,
        )
        if has_rate_structure(acceptance.listing_record):
            # The policy proposal carries the scalar. A materialized escrow's
            # monetary proposal must not overwrite it in the terminal response.
            artifacts.pop("proposal", None)
        agreement = artifacts["agreement"]
        if agreement.settlement is None:
            raise OfferUnfulfillableError("accepted_settlement_unavailable")
        try:
            stage = domain.settlement.seller_stages[agreement.settlement.settlement_schema]
            data = stage.accepted_data(agreement, payments_stage, artifacts=artifacts)
        except (KeyError, ValueError) as exc:
            raise OfferUnfulfillableError(str(exc)) from exc
        if data:
            artifacts["settlement_data"] = data
        if acceptance.uses_scalar_amount and has_rate_structure(acceptance.listing_record):
            artifacts["pricing_pin"] = {
                "multiplier": str(acceptance.negotiated_scalar),
                **rate_identity,
            }
        return {**artifacts, **rate_identity}
    state = acceptance.policy_state
    if not isinstance(state, Mapping):
        return rate_identity
    proposal = state.get("accepted_escrow_proposal")
    if isinstance(proposal, Mapping):
        return {"accepted_escrow_proposal": dict(proposal), **rate_identity}
    selection = state.get("accepted_settlement_selection")
    option = state.get("accepted_settlement_option")
    if isinstance(selection, Mapping) and isinstance(option, Mapping):
        artifacts = _accepted_settlement_artifacts(
            dispatch, domain=domain, capacity_binding=acceptance.binding,
            negotiation_id=acceptance.negotiation_id, listing_id=acceptance.listing_id,
            proposal={"settlement_selection": selection},
            uses_scalar_amount=acceptance.uses_scalar_amount,
            agreed_amount=payment_amount,
            duration_seconds=acceptance.agreement.duration_seconds,
            buyer_principal=acceptance.buyer_principal,
            seller_principal=acceptance.seller_principal,
            listing=acceptance.listing_record,
            provision_terms=acceptance.terms.decoded,
        )
        return {"settlement_selection": artifacts["settlement_selection"], **rate_identity}
    return rate_identity


async def _persist_artifacts(
    repository: Any,
    acceptance: Acceptance,
    artifacts: Mapping[str, Any],
) -> None:
    plan = artifacts.get("settlement_plan")
    if isinstance(plan, dict):
        await repository.commit_settlement_plan(
            negotiation_id=acceptance.negotiation_id,
            settlement_plan=plan,
            buyer_principal=acceptance.buyer_principal,
            seller_principal=acceptance.seller_principal,
        )



def lookup_pool_policy_tags(
    repository: Any,
    listing_id: str | None,
    site_projections: SiteProjectionState,
) -> dict[str, Any]:
    """Return the held policy tags for the pool mapped to a VM listing."""

    if not listing_id:
        return {}
    try:
        from arkhai_vms_listings.reconciler import (
            pool_id_for_listing,
            site_id_for_listing,
        )

        site_id = site_id_for_listing(repository.db_path, listing_id)
        pool_id = pool_id_for_listing(repository.db_path, listing_id)
        if not site_id or not pool_id:
            return {}
        pools = site_projections.values(RESOURCE_POOL).get(site_id) or []
        for pool in pools:
            if str(pool.get("pool_id") or "") == pool_id:
                metadata = pool.get("pool_metadata") or {}
                return dict(metadata.get("policy_tags") or {})
    except Exception:
        return {}
    return {}


@dataclass(frozen=True)
class _HoldAttempt:
    """A reservation attempt's outcome, which may be no reservation.

    Distinct from the ``None`` a backing that admits no hold returns, so a hold
    that was not applicable is never reported as one that was unavailable.
    """

    reservation: Mapping[str, Any] | None


async def _place_capacity_hold(
    repository: Any,
    acceptance: Acceptance,
    *,
    capacity_runtime: CapacityRuntime,
    site_projections: SiteProjectionState,
) -> None:
    """Place the VM domain's best-effort capacity hold after acceptance.

    The binding is resolved by the VM composition root before the negotiation
    lifecycle starts.  Keeping that exact site/offering-mode/source tuple on
    ``Acceptance`` prevents the hold from falling back to an aggregate default
    or escaping the listing's pool-mode validation.
    """

    from core_storefront.stage_log import stage_event
    ttl = float(
        getattr(getattr(settings, "capacity", None), "hold_ttl_seconds", 0) or 0
    )
    if ttl <= 0:
        return
    binding = acceptance.binding
    placement: dict[str, Any] = {}

    async def reserve() -> _HoldAttempt:
        order = agreed_vm_order(dict(acceptance.listing_record), acceptance.terms.decoded)
        claim = compute_capacity_claim_from_order(order)
        capped_ttl = capped_hold_seconds(
            ttl,
            lookup_pool_policy_tags(
                repository, acceptance.listing_id, site_projections
            ),
        )
        # The hold is placed under its own placement key and recorded with the
        # exact request, so delivery can replay it to learn whether a hold
        # whose commit is refused has lapsed or is still live.
        placement.update(
            claim=dict(claim),
            deal_ref={
                "listing_id": acceptance.listing_id,
                "negotiation_id": acceptance.negotiation_id,
            },
            ttl_seconds=capped_ttl,
            lease_start_utc=acceptance.agreement.start_utc,
            lease_duration_seconds=acceptance.agreement.duration_seconds,
        )
        return _HoldAttempt(
            await capacity_runtime.reserve(
                binding,
                placement_key=f"{acceptance.negotiation_id}:hold",
                claim=claim,
                deal_ref=placement["deal_ref"],
                ttl_seconds=capped_ttl,
                lease_start_utc=acceptance.agreement.start_utc,
                lease_duration_seconds=acceptance.agreement.duration_seconds,
            )
        )

    try:
        if not isinstance(binding, PublicationBinding):
            raise RuntimeError("capacity hold requires a durably bound listing")
        attempt = await binding.backing.place_hold(reserve)
    except Exception as exc:
        logger.warning(
            "[NEGOTIATION] Could not place capacity hold for %s: %s",
            acceptance.negotiation_id,
            exc,
        )
        return
    if attempt is None:
        # The listing's backing admits no hold, so there is none to place and
        # nothing has failed.
        stage_event(
            "negotiation",
            "capacity_hold_not_applicable",
            negotiation_id=acceptance.negotiation_id,
            listing_id=acceptance.listing_id,
            capacity_backing=binding.backing.label,
        )
        return
    held = attempt.reservation
    if not held:
        stage_event(
            "negotiation",
            "capacity_hold_unavailable",
            negotiation_id=acceptance.negotiation_id,
            listing_id=acceptance.listing_id,
        )
        return
    await repository.save_capacity_hold(
        negotiation_id=acceptance.negotiation_id,
        listing_id=acceptance.listing_id,
        capacity_reservation_id=str(held["capacity_reservation_id"]),
        payload={**held, "placement": placement},
        expires_at=held.get("hold_expires_at"),
    )
    stage_event(
        "negotiation",
        "capacity_hold_placed",
        negotiation_id=acceptance.negotiation_id,
        listing_id=acceptance.listing_id,
        capacity_reservation_id=held.get("capacity_reservation_id"),
        resource_id=held.get("resource_id"),
        site=held.get("site"),
        hold_expires_at=held.get("hold_expires_at"),
    )


def build_vm_negotiation_runtime(
    domain: MarketDomainContract,
    *,
    registry: StorefrontDomainRegistry,
    binding: StorefrontDomainBinding,
    capacity_runtime: CapacityRuntime,
    site_projections: SiteProjectionState,
    seller_round_hook: SellerRoundHook | None = None,
    project_billing: BillingProjection | None = None,
    accepted_obligation_dispatch: AcceptedObligationDispatch | None = None,
    arkhai_payments_stage: PaymentSellerStage | None = None,
    listing_source_check: ListingSourceCheckHook | None = None,
    source_confirmation_clock: Callable[[], datetime] | None = None,
    rate_servicing: RateServicing | None = None,
    rate_term_projections: RateTermProjections | None = None,
    acceptance_guard: AcceptanceGuardHook | None = None,
) -> NegotiationRuntime:
    """Compose the shared lifecycle with the exact registered VM contract.

    ``listing_source_check`` replaces the check of each listing against its own
    source; by default it reads ``site_projections``, the projections this
    storefront holds, which the capacity hold's pool tags also come from, and
    confirms a listing only from projections polled within the configured
    source-confirmation window, measured at ``source_confirmation_clock``
    (the current UTC time unless given). ``acceptance_guard`` judges each
    acceptance as it is recorded; without one, none is judged.
    """

    project_billing = project_billing or build_storefront_settlement_registry().project_billing
    dispatch = (
        {mechanism: build for mechanism, build in accepted_obligation_dispatch.items()
         if mechanism in domain.settlement.seller_stages}
        if accepted_obligation_dispatch is not None else {}
    )

    if not isinstance(registry, StorefrontDomainRegistry):
        raise TypeError("registry must be a StorefrontDomainRegistry")
    if not isinstance(binding, StorefrontDomainBinding):
        raise TypeError("binding must be a StorefrontDomainBinding")
    if binding.offering_mode != "vm":
        raise RuntimeError(
            "VM negotiation runtime requires offering mode 'vm', "
            f"got {binding.offering_mode!r}"
        )
    if registry.resolve(binding) is not domain:
        raise RuntimeError(
            "VM negotiation runtime requires the exact contract resolved by "
            "its startup registry and binding"
        )
    if registry.registration_for_contract(domain).binding != binding:
        raise RuntimeError(
            "VM negotiation binding does not match its exact startup registration"
        )
    if not isinstance(capacity_runtime, CapacityRuntime):
        raise TypeError("capacity_runtime must be a CapacityRuntime")

    def require_repository_registry(repository: Any) -> None:
        if getattr(repository, "domain_registry", None) is not registry:
            raise RuntimeError(
                "negotiation and repository must share the exact storefront "
                "domain registry object"
            )

    def require_domain_binding(durable_binding: StorefrontDomainBinding) -> None:
        if (
            durable_binding != binding
            or registry.resolve(durable_binding) is not domain
        ):
            raise NegotiationStateError(
                "durable negotiation binding does not select the configured VM contract"
            )

    def require_binding_identity(
        listing_binding: PublicationBinding,
        *,
        site_id: str,
    ) -> None:
        # An identity check: backed and unbacked listings both negotiate.
        if (
            listing_binding.site_id != site_id
            or listing_binding.offering_mode != binding.offering_mode
        ):
            raise NegotiationStateError(
                "listing binding does not match the durable VM site and mode"
            )

    async def resolve_opening(
        repository: Any,
        listing_id: str,
    ) -> ResolvedNegotiation:
        require_repository_registry(repository)
        listing_binding = await repository.load_listing_binding(listing_id=listing_id)
        if listing_binding is None:
            raise NegotiationStateError(
                f"listing {listing_id!r} has no durable storefront binding"
            )
        require_domain_binding(listing_binding.binding)
        record = await repository.load_listing(listing_id=listing_id)
        if not record:
            raise NegotiationStateError(
                f"Order {listing_id} not found locally; seller has no matching listing"
            )
        capacity_binding = await capacity_binding_for_listing(repository, listing_id)
        require_binding_identity(
            capacity_binding,
            site_id=listing_binding.site_id,
        )
        record, refusal = await _as_last_published(repository, record)
        if refusal is not None:
            raise OfferUnfulfillableError(refusal, listing_id=listing_id)
        return ResolvedNegotiation(
            listing_id=listing_id,
            listing=Listing.model_validate(record),
            listing_record=record,
            hooks=hooks,
            binding=capacity_binding,
        )

    async def resolve_continuation(
        repository: Any,
        thread: Mapping[str, Any],
    ) -> ResolvedNegotiation:
        require_repository_registry(repository)
        negotiation_id = thread.get("negotiation_id")
        if not isinstance(negotiation_id, str) or not negotiation_id:
            raise NegotiationStateError("negotiation thread has no durable identity")
        listing_id = thread.get("our_listing_id")
        if not isinstance(listing_id, str) or not listing_id:
            raise NegotiationStateError("negotiation has no recorded VM listing")
        thread_binding = await repository.load_thread_binding(
            negotiation_id=negotiation_id
        )
        if thread_binding.listing_id != listing_id:
            raise NegotiationStateError(
                "negotiation binding does not match its recorded VM listing"
            )
        require_domain_binding(thread_binding.binding)
        listing_binding = await repository.load_listing_binding(listing_id=listing_id)
        if (
            listing_binding is None
            or listing_binding.binding != thread_binding.binding
            or listing_binding.site_id != thread_binding.site_id
        ):
            raise NegotiationStateError(
                "VM listing binding changed after negotiation creation"
            )
        record = await repository.load_listing(listing_id=listing_id)
        if not record:
            raise NegotiationStateError(
                f"Seller's order {listing_id} is gone from local DB"
            )
        capacity_binding = await capacity_binding_for_listing(repository, listing_id)
        require_binding_identity(
            capacity_binding,
            site_id=thread_binding.site_id,
        )
        # Not refused here: a buyer may exit whatever the listing's rates now
        # are. Every validated round and acceptance refuses in
        # validate_continuation instead.
        record, refusal = await _as_last_published(repository, record)
        # Every reader of the continuation takes this one listing, so a
        # republication that changed only rate numbers reprices nothing the
        # negotiation opened on.
        opened = await repository.load_vm_opening_listing(
            negotiation_id=negotiation_id
        )
        if opened is not None:
            if refusal == RATE_STRUCTURE_DIVERGENT and await _diverging_in_rates_alone(
                repository, opened
            ):
                record = {**record, "rate_structure": opened.get("rate_structure")}
            record = _at_opening_rates(record, opened, _pinned_of(thread))
        return ResolvedNegotiation(
            listing_id=listing_id,
            listing=Listing.model_validate(record),
            listing_record=record,
            hooks=hooks,
            binding=capacity_binding,
        )

    async def prepare_requested_shape(
        repository: Any,
        record: Mapping[str, Any],
        terms: NegotiationTerms,
        *,
        partial: bool = False,
    ) -> tuple[Mapping[str, Mapping[str, Any]] | None, NegotiationTerms]:
        requested = getattr(terms.decoded, "compute_resource", None)
        if not requested:
            return None, terms
        advertised = extract_compute_from_order(dict(record))
        # The opening's flat vocabulary permits partial dimensions; grouped
        # revisions are whole shapes and must never inherit omitted families.
        if partial:
            requested = {**advertised, **requested}
        listing_id = str(record["listing_id"])

        def within_advertised(shape: Mapping[str, Mapping[str, Any]]) -> None:
            # Stands in for the authoritative feasibility probe, which is not
            # composed: only the advertised shape is confirmed against its
            # source, so no quantity may exceed it.
            exceeded = _quantities_above_advertised(
                shape, vm_listing_resource_shape(advertised)
            )
            if exceeded:
                raise OfferUnfulfillableError(
                    f"{SHAPE_EXCEEDS_ADVERTISED}: {exceeded}", listing_id=listing_id
                )

        shape = await check_requested_shape(
            repository=repository,
            listing_id=listing_id,
            listing_resource=advertised,
            requested_resource=requested,
            site_projections=site_projections,
            feasibility=within_advertised,
        )
        if not record.get("rate_structure") and shape != vm_listing_resource_shape(advertised):
            raise OfferUnfulfillableError(
                "shape_commercially_infeasible: flat-priced listing is shape-fixed",
                listing_id=listing_id,
            )
        # Persist the complete effective shape so later rounds do not merge
        # a partial opening with a republished listing.
        flat = flatten_vm_shape(shape)
        wire = dict(terms.wire or {})
        payload = dict(wire.get("payload", wire))
        payload["compute_resource"] = {
            **flat.quantities, **flat.attributes,
            **({"region": requested["region"]} if requested.get("region") else {}),
        }
        wire = {**wire, "payload": payload} if "payload" in wire else payload
        return shape, _decode_vm_terms(domain, wire)

    async def evaluate(request: RoundRequest) -> RoundEvaluation:
        proposal = next((round_.proposal for round_ in request.history
                         if round_.proposal and "settlement_selection" in round_.proposal), None)
        _require_selected_rate_servicing(request.listing_record, proposal, rate_servicing)
        shape, terms = await prepare_requested_shape(
            request.repository, request.listing_record, request.terms,
            partial=not any(round_.sender == "us" for round_ in request.history),
        )
        if terms.requested_duration_seconds is None:
            selected = vm_storefront_round._selected_option(request.listing_record, proposal)
            if selected is None or selected_billing_basis(
                request.listing_record, proposal, project_billing,
            ).unit != "per_period":
                raise OfferUnfulfillableError("reserved duration_seconds is required")
        policy = seller_round_hook or _default_seller_round_hook(domain, project_billing)
        try:
            result = await policy(
                listing=request.listing_record,
                history=list(request.history),
                requested_duration_seconds=terms.requested_duration_seconds,
                requested_shape=shape,
                listing_source=request.listing_source,
                **(
                    {"strategy_label": request.strategy_label}
                    if request.strategy_label is not None
                    else {}
                ),
            )
        except ValueError as exc:
            if str(exc).startswith(("shape_price_unavailable:", "shape_price_overflow:")):
                raise OfferUnfulfillableError(str(exc), listing_id=str(request.listing_record["listing_id"])) from exc
            raise
        state = {
            **(result.intermediate or {}),
            "shape_checks": {
                "admissibility": "checked" if shape is not None else "not requested",
                # No probe is composed; the advertised-shape cap stands in.
                "authoritative_feasibility": (
                    "not checked; capped at the advertised shape"
                    if shape is not None else "not requested"
                ),
                "commercial_feasibility": "checked" if shape is not None else "not requested",
            },
        }
        pinned = state.get("accepted_escrow_proposal")
        return RoundEvaluation(
            our_amount=int(result.our_amount),
            strategy_label=result.strategy_label,
            decision=result.decision,
            pinned_proposal=(dict(pinned) if isinstance(pinned, Mapping) else None),
            uses_scalar_amount=bool(state.get("uses_scalar_amount", True)),
            buyer_amount=(
                int(state["buyer_amount"])
                if state.get("buyer_amount") is not None
                else None
            ),
            domain_state=state,
            agreed_terms=terms,
        )

    async def listing_is_paused(repository: Any, listing_id: str) -> bool:
        return bool(await repository.is_listing_paused(listing_id=listing_id))

    async def validate_continuation(
        repository: Any,
        listing: Any,
        listing_record: Mapping[str, Any],
        terms: NegotiationTerms,
        thread: Mapping[str, Any],
        revised_terms: NegotiationTerms | None,
    ) -> None:
        listing_id = str(listing_record["listing_id"])
        # ``listing_record`` is the listing the continuation resolved, at the
        # opening's rates where an opening is recorded. What the listing and its
        # registries hold now is read again to judge it, and never put back over
        # it.
        stored = await repository.load_listing(listing_id=listing_id)
        current, refusal = await _as_last_published(repository, stored)
        opened = await repository.load_vm_opening_listing(
            negotiation_id=thread["negotiation_id"]
        )
        if refusal == RATE_STRUCTURE_DIVERGENT and opened is not None:
            if await _diverging_in_rates_alone(repository, opened):
                refusal = None
        elif (
            refusal is None
            and opened is not None
            and not same_rate_structure_terms(opened, current)
        ):
            # Registries that agree are judged on what they now hold, which
            # may have changed since the continuation was resolved.
            refusal = RATE_STRUCTURE_CHANGED_REOPEN
        if refusal is not None:
            raise OfferUnfulfillableError(refusal, listing_id=listing_id)
        if opened is None:
            raise OfferUnfulfillableError(
                RATE_STRUCTURE_CHANGED_REOPEN
                if has_rate_structure(listing_record)
                else PINNED_OPTION_WITHDRAWN,
                listing_id=listing_id,
            )
        pinned = _pinned_of(thread)
        selection = pinned.get("settlement_selection") if pinned else None
        if isinstance(selection, Mapping) and (
            settlement_option_counterpart(opened, current, selection) is None
        ):
            raise OfferUnfulfillableError(
                PINNED_OPTION_WITHDRAWN, listing_id=listing_id
            )
        pin = await repository.load_domain_artifact(
            negotiation_id=thread["negotiation_id"],
            artifact_slot="message:rate-structure-pin",
            registry=registry,
        )
        if getattr(pin, "rate_structure_digest", None) != rate_structure_digest(
            listing_record
        ):
            raise OfferUnfulfillableError(
                RATE_STRUCTURE_CHANGED_REOPEN, listing_id=listing_id
            )
        await prepare_requested_shape(repository, listing_record, revised_terms or terms)

    async def persist_opening(
        repository: Any,
        opening: OpeningRecord,
    ) -> None:
        copied = await repository.copy_listing_binding_to_thread(
            negotiation_id=opening.negotiation_id,
            listing_id=opening.listing_id,
        )
        require_domain_binding(copied.binding)
        if not isinstance(opening.binding, PublicationBinding):
            raise NegotiationStateError(
                "VM negotiation opening has no listing binding"
            )
        require_binding_identity(
            opening.binding,
            site_id=copied.site_id,
        )
        await repository.save_vm_opening_listing(
            negotiation_id=opening.negotiation_id,
            listing_record=opening.listing_record,
        )
        await repository.save_domain_artifact(
            negotiation_id=opening.negotiation_id,
            artifact_slot="message:rate-structure-pin",
            value={
                "duration_seconds": opening.terms.requested_duration_seconds,
                "rate_structure_digest": rate_structure_digest(opening.listing_record),
            },
            registry=registry,
        )

    def resolve_acceptance(acceptance: Acceptance) -> Acceptance:
        option = vm_storefront_round._selected_option(
            acceptance.listing_record, acceptance.pinned_proposal,
        )
        assert acceptance.accepted_at is not None
        try:
            horizon = resolve_horizon(
                requested_duration_seconds=acceptance.terms.requested_duration_seconds,
                requested_start_utc=acceptance.terms.requested_start_utc,
                accepted_at=acceptance.accepted_at,
                max_duration_seconds=acceptance.listing_record.get("max_duration_seconds"),
                available_until_utc=acceptance.listing_record.get("available_until_utc"),
                option=(SettlementOption.model_validate(option)
                        if option is not None and acceptance.pinned_proposal is not None
                        and "settlement_selection" in acceptance.pinned_proposal else None),
                rate_terms=rate_term_projections or {},
            )
        except ValueError as exc:
            raise OfferUnfulfillableError(str(exc), listing_id=acceptance.listing_id) from exc
        return replace(acceptance, agreement=AgreementTerms(
            duration_seconds=horizon.duration_seconds, start_utc=horizon.start_utc,
        ))

    def storefront_is_paused() -> bool:
        return trading_pause().paused

    async def check_source(
        repository: Any, resolved: ResolvedNegotiation
    ) -> ListingSourceVerdict:
        return await check_listing_source(
            repository=repository,
            listing_record=resolved.listing_record,
            binding=resolved.binding,
            capacity_runtime=capacity_runtime,
            site_projections=site_projections,
            clock=source_confirmation_clock,
        )

    async def place_hold(
        repository: Any,
        acceptance: Acceptance,
    ) -> None:
        await _place_capacity_hold(
            repository,
            acceptance,
            capacity_runtime=capacity_runtime,
            site_projections=site_projections,
        )

    from core_storefront.stage_log import stage_event

    hooks = NegotiationDomainHooks(
        decode_terms=lambda raw: _decode_vm_terms(domain, raw),
        decode_revised_terms=lambda previous, raw: _decode_vm_revised_terms(domain, previous, raw),
        validate_opening=_validate_vm_opening,
        validate_continuation=validate_continuation,
        evaluate_round=evaluate,
        determine_strategy=lambda listing, _record: determine_strategy_from_order(
            listing
        ),
        reference_amount=lambda _listing, record, terms, scalar, pinned: (
            seller_reference_amount(
                record, terms.requested_duration_seconds, pinned,
                requested_shape=(
                    vm_listing_resource_shape(terms.decoded.compute_resource)
                    if getattr(terms.decoded, "compute_resource", None) else None
                ),
                project_billing=project_billing,
            )
            if scalar
            else 0
        ),
        amount_from_proposal=_amount,
        proposal_from_amount=_proposal_from_amount,
        agreement_terms=_agreement,
        resolve_acceptance=resolve_acceptance,
        build_artifacts=lambda acceptance, accepted: _build_response_artifacts(
            domain,
            acceptance,
            accepted,
            dispatch,
            arkhai_payments_stage,
            project_billing,
            rate_servicing,
        ),
        decision_wire=_decision_wire,
        listing_is_live=lambda record: (
            str(record.get("status") or "").strip() == "open"
        ),
        listing_is_paused=listing_is_paused,
        storefront_is_paused=storefront_is_paused,
        stage_event=stage_event,
        place_hold=place_hold,
        persist_artifacts=_persist_artifacts,
        persist_opening=persist_opening,
        check_listing_source=listing_source_check or check_source,
        guard_acceptance=acceptance_guard,
    )
    return NegotiationRuntime(
        resolve_opening=resolve_opening,
        resolve_continuation=resolve_continuation,
    )
