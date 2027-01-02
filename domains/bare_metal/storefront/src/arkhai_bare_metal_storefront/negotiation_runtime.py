"""Bare-metal negotiation, composed onto the kit's negotiation runtime.

The runtime owns the protocol: its order of checks, the transcript, the
source recheck before every seller decision and acceptance, and writing an
acceptance as successful only once its agreement and plan are recorded. This
module supplies what is bare metal's:

- the closed ``bare_metal.v1`` message as the negotiated terms, the requested
  duration as the agreement's, and no requested start, so a lease begins when
  settlement commits it;
- an exact settlement option, of any composed mechanism, accepted at round
  zero at its trusted amount without price policy; a deal that provisions the
  machine is first held to the listing's admission rules;
- an escrow proposal decided by the seller chain (``negotiation.py``);
- the settlement plan built from the same seller wallet and chain configuration
  settlement verification uses, and committed at acceptance with the
  ``BareMetalTerms`` that fulfillment reads;
- no capacity hold: capacity is reserved when settlement starts fulfillment.

A refusal the domain owns carries its HTTP status (``BareMetalNegotiationRefusal``).
See openspec/specs/storefront-publication/spec.md, "Complete bare-metal seller
lifecycle".
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any

import injected_time
from arkhai_bare_metal import BareMetalMessage, BareMetalTerms
from core_storefront.stage_log import stage_event
from market_core import MarketDomainContract, SettlementStageTable
from market_core.schemas import (
    AcceptedEscrow,
    EscrowProposal,
    SettlementObligation,
    SettlementOption,
    SettlementPlan,
    SettlementSelection,
    compute_rate_total,
    rate_scales_by_time,
    Agreement,
)
from market_alkahest.proposals import (
    ReleaseConditionError,
    SettlementPlanMaterializationError,
    UnpinnedEscrowError,
    authorize_escrow_proposal,
)
from market_alkahest.release_authorization import require_pinned_escrow
from market_identity import Identity
from market_negotiation_runtime import (
    Acceptance,
    AcceptanceGuardHook,
    AgreementTerms,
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
from market_policy.listing_source import ListingSourceVerdict
from market_policy.negotiation_middleware import NegotiationDecision
from market_policy.scalar_policies import (
    is_escrow_proposal,
    match_accepted_escrow_entry,
)
from market_settlement_runtime import AcceptedObligationArtifacts
from market_settlement_runtime.rate_servicing import RateServicing, RateServicingUnavailable
from market_settlement_runtime.horizon import RateTermProjections, ResolvedHorizon, resolve_horizon
from market_storefront_kit import TradingPause

from .listing_source_check import ListingSourceCheck
from .negotiation import BareMetalSellerRoundHook, bare_metal_admission_refusal
from .settlement import BareMetalSettlementPlanError
from .settlement_composition import SELLER_STAGES
from .settlement_stages import legacy_alkahest_option

PlanBuilder = Callable[..., dict[str, Any]]
# One curried registry dispatch per composed mechanism: the selection resolves
# the mechanism exactly once and every obligation-shaped decision goes through
# the registration; the domain keeps no per-mechanism conditional arm.
AcceptedObligationDispatch = Mapping[
    str, Callable[[Mapping[str, Any], Mapping[str, Any]], AcceptedObligationArtifacts]
]

#: The strategy an exact-option opening is recorded under.
EXACT_SELECTION_STRATEGY = "bare_metal_exact_selection"
#: What an accepted escrow opening answers with, besides the decision.
_ESCROW_RESPONSE_ARTIFACTS = (
    "settlement_plan",
    "accepted_escrow_proposal",
)


class BareMetalNegotiationRefusal(ValueError):
    """A refusal the bare-metal domain owns, with the HTTP status it answers."""

    def __init__(self, detail: str, *, status_code: int = 409) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


AcceptedAgreementBuilder = Callable[[Mapping[str, Any]], Mapping[str, Any] | None]

#: The reason a proposal selecting nothing the listing now offers is refused
#: (``arkhai_vms_negotiation.storefront_round``'s wording, which both compute
#: storefronts answer with).
PINNED_OPTION_WITHDRAWN = (
    "pinned_option_withdrawn: the listing no longer offers the option the "
    "opening selected"
)


def _with_agreement(
    acceptance: Acceptance,
    artifacts: dict[str, Any],
    *,
    settlement: SettlementOption | None,
    data_dispatch: Mapping[str, AcceptedAgreementBuilder],
) -> dict[str, Any]:
    """Add the accepted Agreement and the selected mechanism's settlement data.

    Both parties keep the exact Agreement bytes; a mechanism that settles from
    the Agreement derives its settlement data from those bytes.
    """

    if acceptance.accepted_at is None or acceptance.agreement.start_utc is None:
        raise NegotiationStateError("accepted Agreement lacks fixed acceptance timestamps")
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
    listing_bytes = json.dumps(
        acceptance.listing_record,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
        default=str,
    ).encode("utf-8")
    selection = artifacts.get("settlement_selection")
    agreement = Agreement(
        negotiation_id=acceptance.negotiation_id,
        listing_id=acceptance.listing_id,
        listing_hash=hashlib.sha256(listing_bytes).hexdigest(),
        buyer=acceptance.buyer_principal.model_dump(mode="json"),
        seller=acceptance.seller_principal.model_dump(mode="json"),
        settlement=settlement,
        settlement_params=(
            SettlementSelection.model_validate(selection).settlement_params
            if selection is not None
            else {}
        ),
        # Bare-metal listings are priced flat: the negotiated scalar is the
        # absolute amount the buyer pays.
        amount=acceptance.negotiated_scalar,
        asset=asset,
        duration_seconds=acceptance.agreement.duration_seconds,
        start_utc=acceptance.agreement.start_utc,
        provision_terms=dict(provision) if isinstance(provision, Mapping) else None,
        accepted_at=acceptance.accepted_at.isoformat().replace("+00:00", "Z"),
    )
    agreement_bytes = agreement.model_dump_json(exclude_none=True).encode("utf-8")
    artifacts["agreement"] = agreement
    artifacts["agreement_bytes"] = base64.b64encode(agreement_bytes).decode("ascii")
    if settlement is not None and settlement.settlement_schema in data_dispatch:
        data = data_dispatch[settlement.settlement_schema](json.loads(agreement_bytes))
        if data is not None:
            artifacts["settlement_data"] = dict(data)
    return artifacts


def exact_selection(
    proposal: Any, settlement_selection: SettlementSelection | None
) -> SettlementSelection | None:
    """The exact option an opening request selects, from either carrier.

    A request may name its option beside the proposal or inside it; both are
    refused when they differ, and a selection beside an escrow proposal is
    refused as mixing incompatible carriers.
    """

    nested: SettlementSelection | None = None
    if isinstance(proposal, Mapping) and proposal.get("settlement_selection") is not None:
        unknown = sorted(set(proposal).difference({"settlement_selection", "fields"}))
        fields = proposal.get("fields", {})
        if unknown or not isinstance(fields, Mapping):
            raise BareMetalNegotiationRefusal(
                "exact settlement proposal has invalid fields", status_code=400
            )
        try:
            nested = SettlementSelection.model_validate(proposal.get("settlement_selection"))
        except (TypeError, ValueError) as exc:
            raise BareMetalNegotiationRefusal(
                "exact settlement proposal has an invalid selection", status_code=400
            ) from exc
    if settlement_selection is not None and isinstance(proposal, Mapping) and nested is None:
        if sorted(set(proposal).difference({"fields"})):
            raise BareMetalNegotiationRefusal(
                "exact settlement proposal mixes incompatible carriers", status_code=400
            )
    if (
        settlement_selection is not None
        and nested is not None
        and settlement_selection != nested
    ):
        raise BareMetalNegotiationRefusal(
            "exact settlement proposal contains ambiguous selections", status_code=400
        )
    return settlement_selection or nested


def _amount(value: Any, *, what: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise BareMetalNegotiationRefusal(
            f"{what} must be a non-negative integer", status_code=400
        )
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise BareMetalNegotiationRefusal(
        f"{what} must be a non-negative integer", status_code=400
    )


def _proposal_amount(proposal: Mapping[str, Any] | None) -> int | None:
    if not isinstance(proposal, Mapping):
        return None
    fields = proposal.get("fields")
    if not isinstance(fields, Mapping):
        return None
    return _amount(fields.get("amount"), what="proposal amount")


def _proposal_from_amount(
    pinned: Mapping[str, Any] | None, amount: int | None
) -> dict[str, Any] | None:
    if pinned is None and amount is None:
        return None
    result = dict(pinned or {})
    if amount is not None:
        result["fields"] = {**dict(result.get("fields") or {}), "amount": str(amount)}
    return result


def _decision_wire(decision: NegotiationDecision) -> dict[str, Any]:
    """The decision as the wire carries it: an amount travels as a decimal string."""

    payload = decision.to_dict()
    proposal = payload.get("proposal")
    if isinstance(proposal, dict):
        fields = proposal.get("fields")
        if isinstance(fields, dict) and isinstance(fields.get("amount"), int):
            payload["proposal"] = {
                **proposal,
                "fields": {**fields, "amount": str(fields["amount"])},
            }
    return payload


def _matching_acceptance(
    listing_record: Mapping[str, Any], proposal: EscrowProposal
) -> AcceptedEscrow | None:
    """The accepted escrow on ``proposal``'s chain at its escrow address, or None.

    No other entry of the listing stands in for it.
    """

    for raw in listing_record.get("accepted_escrows") or []:
        candidate = AcceptedEscrow.model_validate(raw)
        if (
            candidate.chain_name == proposal.chain_name
            and candidate.escrow_address.lower() == proposal.escrow_address.lower()
        ):
            return candidate
    return None


def _priced_acceptance(
    listing_record: Mapping[str, Any], proposal: EscrowProposal
) -> AcceptedEscrow:
    """The accepted escrow whose listed rate prices ``proposal``, or a refusal.

    An opening is priced only from the escrow it names. One naming no escrow
    contract is refused as the kit refuses it (``escrow_contract_unpinned``),
    and one naming a contract the listing does not accept as
    ``escrow_not_in_accepted_set``, before any seller policy runs: the
    escrow-shape guard is a policy a seller may omit, and without it neither
    proposal could be priced from anything but another entry or nothing.
    """

    try:
        require_pinned_escrow(proposal)
    except UnpinnedEscrowError as exc:
        raise BareMetalNegotiationRefusal(str(exc), status_code=409) from exc
    accepted = _matching_acceptance(listing_record, proposal)
    if accepted is None:
        raise BareMetalNegotiationRefusal(
            f"escrow_not_in_accepted_set: (chain={proposal.chain_name!r}, "
            f"address={proposal.escrow_address!r}) not in listing's accepted_escrows",
            status_code=409,
        )
    return accepted


def _escrow_proposal(proposal: Mapping[str, Any] | None) -> EscrowProposal:
    try:
        return EscrowProposal.model_validate(proposal)
    except (TypeError, ValueError) as exc:
        raise BareMetalNegotiationRefusal(
            "proposal is not a valid escrow proposal", status_code=400
        ) from exc


def _authorized_escrow(
    proposal: EscrowProposal, listing: Mapping[str, Any]
) -> EscrowProposal:
    """``proposal`` under the release condition ``listing`` authorizes, or a refusal."""
    try:
        return authorize_escrow_proposal(proposal, listing=listing)
    except ReleaseConditionError as exc:
        raise BareMetalNegotiationRefusal(str(exc), status_code=409) from exc


def _seller_reference_amount(
    accepted: AcceptedEscrow | None,
    *,
    duration_seconds: int,
    buyer_amount: int | None,
) -> int:
    """The listed rate of the escrow pricing the proposal, over the requested duration."""

    if accepted is None:
        return 0
    amount_rates = [rate for rate in accepted.rates if rate.field == "amount"]
    if amount_rates:
        return compute_rate_total(amount_rates[0], duration_seconds)
    if buyer_amount is not None:
        raise BareMetalNegotiationRefusal(
            "scalar listing has no advertised amount rate", status_code=409
        )
    return 0


def _time_scaled_total(option: SettlementOption, duration_seconds: int) -> int | None:
    """What ``option`` charges for ``duration_seconds``, or ``None`` when it names no time price.

    The price is the option's one ``amount`` rate, whatever its position among the
    option's rates, over the duration, truncated to whole base units by the same rule
    the seller's reference amount uses. An option with no ``amount`` rate, more than
    one, or one that scales by a counted unit names no time price here.
    """

    amount_rates = [rate for rate in option.price_rates if rate.field == "amount"]
    if len(amount_rates) != 1 or not rate_scales_by_time(amount_rates[0]):
        return None
    return compute_rate_total(amount_rates[0], duration_seconds)


def _accepted_terms(listing: Any, message: BareMetalMessage, listing_id: str) -> BareMetalTerms:
    """What fulfillment provisions for an accepted deal: the listed host, as asked.

    The same for every settlement mechanism; the trusted listing names the
    machine and the buyer's message says how long and with what access.
    """

    return BareMetalTerms(
        host_id=listing.host_id,
        physical_host_id=listing.physical_host_id,
        duration_seconds=message.duration_seconds,
        access_method=message.access_method,
        ssh_public_key=message.ssh_public_key,
        listing_ref=listing_id,
    )


def build_bare_metal_negotiation_runtime(
    *,
    domain: MarketDomainContract,
    seller_principal: Identity,
    round_hook: BareMetalSellerRoundHook,
    listing_source_check: ListingSourceCheck,
    trading_pause: TradingPause,
    plan_builder: PlanBuilder,
    accepted_obligation_dispatch: AcceptedObligationDispatch,
    chain_config_paths: Mapping[str, str | None] | None = None,
    settlement_data_dispatch: Mapping[str, AcceptedAgreementBuilder] | None = None,
    seller_stages: SettlementStageTable[Any] = SELLER_STAGES,
    rate_servicing: RateServicing | None = None,
    rate_term_projections: RateTermProjections | None = None,
    acceptance_guard: AcceptanceGuardHook | None = None,
) -> NegotiationRuntime:
    """Compose bare metal's hooks onto the kit's negotiation runtime.

    ``plan_builder`` is called with the listing record and
    ``chain_config_paths``, the inputs settlement verification uses, so the plan
    committed at acceptance is the plan settlement verifies, under the release
    condition the listing authorizes. ``acceptance_guard`` is held while an
    acceptance is recorded; ``None`` records each one unguarded.
    """

    chain_paths = dict(chain_config_paths or {})
    data_dispatch = dict(settlement_data_dispatch or {})
    servicing = rate_servicing or RateServicing()

    def require_rate_servicing(option: SettlementOption) -> None:
        try:
            servicing.require_option(option)
        except RateServicingUnavailable as exc:
            raise BareMetalNegotiationRefusal(str(exc), status_code=409) from exc

    def require_domain(binding: Any) -> None:
        if str(binding.domain_identity) != str(domain.identity):
            raise NegotiationStateError(
                "durable negotiation binding does not select the bare-metal contract"
            )

    def decode_terms(raw: Any) -> NegotiationTerms:
        # The wire is the terms as the buyer sent them, the envelope the
        # response returns and the thread records for continuation.
        envelope = raw.model_dump(mode="json") if hasattr(raw, "model_dump") else raw
        try:
            message = domain.codecs.message(envelope)
        except Exception as exc:  # noqa: BLE001 - any codec failure is incompatible terms
            raise BareMetalNegotiationRefusal(
                "incompatible bare-metal provision terms", status_code=400
            ) from exc
        assert isinstance(message, BareMetalMessage)
        return NegotiationTerms(
            decoded=message,
            wire=dict(envelope),
            requested_duration_seconds=message.duration_seconds,
            requested_start_utc=message.start_utc,
        )

    def listing_of(record: Mapping[str, Any]) -> Any:
        try:
            return domain.codecs.listing(record)
        except Exception as exc:  # noqa: BLE001 - an unreadable listing cannot be offered
            raise BareMetalNegotiationRefusal(
                "trusted bare-metal listing is unavailable"
            ) from exc

    async def resolve_opening(repository: Any, listing_id: str) -> ResolvedNegotiation:
        record = await repository.load_listing(listing_id=listing_id)
        if record is None:
            raise BareMetalNegotiationRefusal("listing not found", status_code=404)
        listing_binding = await repository.load_listing_binding(listing_id=listing_id)
        if listing_binding is None:
            raise NegotiationStateError(
                f"listing {listing_id!r} has no immutable storefront binding"
            )
        require_domain(listing_binding.binding)
        return ResolvedNegotiation(
            listing_id=listing_id,
            listing=listing_of(record),
            listing_record=record,
            hooks=hooks,
            binding=listing_binding,
        )

    async def resolve_continuation(
        repository: Any, thread: Mapping[str, Any]
    ) -> ResolvedNegotiation:
        negotiation_id = thread.get("negotiation_id")
        listing_id = thread.get("our_listing_id")
        if not isinstance(negotiation_id, str) or not isinstance(listing_id, str):
            raise NegotiationStateError("negotiation thread has no recorded listing")
        thread_binding = await repository.load_thread_binding(
            negotiation_id=negotiation_id
        )
        if thread_binding.listing_id != listing_id:
            raise NegotiationStateError(
                "negotiation binding does not match its recorded listing"
            )
        require_domain(thread_binding.binding)
        # The negotiation continues on the authority it opened with; a listing
        # since rebound elsewhere is not the listing it negotiated.
        listing_binding = await repository.load_listing_binding(listing_id=listing_id)
        if (
            listing_binding is None
            or listing_binding.binding != thread_binding.binding
            or listing_binding.site_id != thread_binding.site_id
        ):
            raise NegotiationStateError(
                "bare-metal listing binding changed after negotiation creation"
            )
        record = await repository.load_listing(listing_id=listing_id)
        if record is None:
            raise NegotiationStateError(f"listing {listing_id!r} is gone")
        # The negotiation continues, and is accepted, against the record its
        # opening was authorized against, so a listing refreshed in place since
        # cannot change the escrow the buyer funds. The record carries the
        # current status, so a reader of its lifecycle sees the listing as it
        # now is rather than as it was at the opening. A thread with no
        # recorded opening record continues against the current record.
        opened = await repository.load_bare_metal_opening_listing(
            negotiation_id=negotiation_id
        )
        if opened is not None:
            record = {**opened, "status": record.get("status")}
        return ResolvedNegotiation(
            listing_id=listing_id,
            listing=listing_of(record),
            listing_record=record,
            hooks=hooks,
            binding=listing_binding,
        )

    async def validate_continuation(
        repository: Any,
        _listing: Any,
        _record: Mapping[str, Any],
        terms: NegotiationTerms,
        thread: Mapping[str, Any],
        _revised_terms: NegotiationTerms | None,
    ) -> None:
        recorded = await repository.load_bare_metal_message(
            negotiation_id=str(thread["negotiation_id"])
        )
        # Every opening records its message before the seller decides, so a
        # thread without one was not opened completely.
        if recorded is None:
            raise NegotiationStateError(
                "negotiation has no recorded opening message and cannot be resumed"
            )
        if recorded != terms.decoded:
            raise NegotiationStateError(
                "negotiation terms differ from the terms it opened with"
            )
        # A continuation is priced from its opening's record, which cannot show
        # that the listing has since stopped accepting the pinned escrow. This
        # reads the stored listing, in either publication approval mode.
        pinned = thread.get("buyer_escrow_proposal")
        if is_escrow_proposal(pinned):
            listing_id = str(thread["our_listing_id"])
            stored = await repository.load_listing(listing_id=listing_id)
            if match_accepted_escrow_entry(stored, pinned).entry is None:
                raise OfferUnfulfillableError(
                    PINNED_OPTION_WITHDRAWN, listing_id=listing_id
                )

    async def evaluate(request: RoundRequest) -> RoundEvaluation:
        message = request.terms.decoded
        listing_id = str(request.listing_record["listing_id"])
        proposal = request.history[-1].proposal
        if len(request.history) == 1 and isinstance(proposal, Mapping) and (
            proposal.get("settlement_selection") is not None
        ):
            return await evaluate_exact_selection(request, message, listing_id, proposal)
        if message.duration_seconds is None:
            raise BareMetalNegotiationRefusal("reserved duration_seconds is required", status_code=400)
        opening = _escrow_proposal(request.history[0].proposal)
        if not (request.listing_record.get("accepted_escrows") or []):
            raise BareMetalNegotiationRefusal(
                "listing has no accepted escrow contract", status_code=409
            )
        buyer_amount = _proposal_amount(proposal)
        reference = _seller_reference_amount(
            _priced_acceptance(request.listing_record, opening),
            duration_seconds=message.duration_seconds,
            buyer_amount=buyer_amount,
        )
        result = await round_hook(
            listing=request.listing_record,
            message=message,
            history=list(request.history),
            seller_reference_amount=reference,
            listing_ref=listing_id,
            strategy_label=request.strategy_label,
            listing_source=request.listing_source,
        )
        state = dict(result.intermediate or {})
        pinned: dict[str, Any] | None = None
        if len(request.history) == 1 and result.decision.action in ("accept", "counter"):
            # The thread pins the opening escrow under the release condition
            # the listing authorizes, so acceptance and settlement verification
            # materialize that condition; a selection the listing does not
            # authorize refuses the opening, whatever the policy decided.
            pinned = _authorized_escrow(opening, request.listing_record).model_dump(
                mode="json", exclude_none=True
            )
        return RoundEvaluation(
            our_amount=int(result.our_amount),
            strategy_label=result.strategy_label,
            decision=result.decision,
            pinned_proposal=pinned,
            uses_scalar_amount=bool(state.get("uses_scalar_amount", True)),
            buyer_amount=buyer_amount,
            domain_state=state,
        )

    async def evaluate_exact_selection(
        request: RoundRequest,
        message: BareMetalMessage,
        listing_id: str,
        proposal: Mapping[str, Any],
    ) -> RoundEvaluation:
        """Accept one exact option at its trusted amount, without price policy."""

        selection = exact_selection(proposal, None)
        assert selection is not None
        # A mechanism with no seller entry could never settle, so it is never
        # admitted. One with no obligation builder is admitted without a plan
        # only when its entry settles from the Agreement alone; an Alkahest
        # escrow is verified against the plan an escrow proposal materializes
        # under the listing's release condition, which a selection cannot
        # build, so its exact selection is refused.
        if (
            selection.settlement_schema not in seller_stages
            or selection.settlement_schema not in accepted_obligation_dispatch
        ):
            raise BareMetalNegotiationRefusal(
                "exact settlement selection uses an unsupported mechanism",
                status_code=400,
            )
        build_obligation = accepted_obligation_dispatch[selection.settlement_schema]
        if (
            build_obligation is None
            and not seller_stages[selection.settlement_schema].settles_from_agreement
        ):
            raise BareMetalNegotiationRefusal(
                "settlement_selection_requires_plan: "
                f"{selection.settlement_schema} settles only under a settlement plan, "
                "which an exact selection cannot build; open with an escrow proposal",
                status_code=409,
            )
        record = request.listing_record
        if Identity.model_validate(record.get("seller_principal")) != seller_principal:
            raise BareMetalNegotiationRefusal("listing seller identity changed")
        try:
            options = [
                SettlementOption.model_validate(value)
                for value in record.get("settlement_options") or []
            ]
        except (TypeError, ValueError) as exc:
            raise BareMetalNegotiationRefusal(
                "listing settlement options are invalid", status_code=400
            ) from exc
        selected_option = next(
            (
                option
                for option in options
                if option.option_id == selection.option_id
                and option.settlement_schema == selection.settlement_schema
            ),
            None,
        )
        if selected_option is None:
            raise BareMetalNegotiationRefusal(
                "selection does not exact-match one trusted listing option",
                status_code=400,
            )
        require_rate_servicing(selected_option)
        # This preview is for the exact price/build and admission only. The
        # final acceptance hook repeats it with the runtime's fixed clock and
        # rebuilds the plan from that horizon before anything is persisted.
        preview = horizon_for(
            request.listing_record, message, selected_option, injected_time.now_datetime()
        )
        message = message.model_copy(update={"duration_seconds": preview.duration_seconds})
        pricing_seconds = (
            (rate_term_projections or {})[selected_option.settlement_schema](selected_option).period_seconds
            if any(key in selected_option.settlement for key in ("period", "reserve_ahead_seconds"))
            else preview.duration_seconds
        )
        # A deal that provisions the listed machine is held to the same
        # admission rules and records the same terms however it settles.
        provisions = seller_stages[selection.settlement_schema].fulfils_through_capacity
        terms: BareMetalTerms | None = None
        if provisions:
            trusted_listing = await request.repository.load_bare_metal_listing_payload(
                listing_id=listing_id
            )
            if trusted_listing is None:
                raise BareMetalNegotiationRefusal("trusted bare-metal listing is unavailable")
            refusal = bare_metal_admission_refusal(trusted_listing, message)
            if refusal is not None:
                raise BareMetalNegotiationRefusal(refusal, status_code=400)
            terms = _accepted_terms(trusted_listing, message, listing_id)
        built = None
        if build_obligation is not None:
            try:
                built = build_obligation(
                    selected_option.model_dump(mode="json"),
                    {
                        "buyer_principal": request.buyer_principal.model_dump(mode="json"),
                        "seller_principal": seller_principal.model_dump(mode="json"),
                        "expiration_unix": selection.expiration_unix,
                        "duration_seconds": message.duration_seconds,
                        "domain_param_keys": (),
                        "listing_id": listing_id,
                    },
                )
            except (TypeError, ValueError) as exc:
                raise BareMetalNegotiationRefusal(
                    "selected listing option cannot produce an exact accepted plan"
                ) from exc
        fields = proposal.get("fields") or {}
        unknown = sorted(set(fields).difference({"amount"}))
        if unknown:
            raise BareMetalNegotiationRefusal(
                "exact settlement proposal may contain only amount", status_code=400
            )
        proposed_amount = _amount(fields.get("amount"), what="exact settlement amount")
        if built is not None and built.amount is not None:
            if proposed_amount is not None and proposed_amount != built.amount:
                raise BareMetalNegotiationRefusal(
                    "settlement amount differs from the trusted accepted amount",
                    status_code=400,
                )
        elif built is not None and proposed_amount is not None:
            raise BareMetalNegotiationRefusal(
                "selected mechanism does not negotiate a settlement amount",
                status_code=400,
            )
        elif built is None:
            # A mechanism that settles from the Agreement alone builds no obligation
            # to carry an amount, so the Agreement's amount is the whole payment.
            # A time-priced option is accepted only at its own total for the
            # requested duration: a buyer's amount is never taken as given.
            if sum(rate.field == "amount" for rate in selected_option.price_rates) > 1:
                raise BareMetalNegotiationRefusal(
                    "selected option advertises more than one amount rate",
                    status_code=400,
                )
            trusted_amount = _time_scaled_total(selected_option, pricing_seconds)
            if trusted_amount is not None:
                if trusted_amount < 1:
                    raise BareMetalNegotiationRefusal(
                        "selected option prices the requested duration at zero",
                        status_code=400,
                    )
                if proposed_amount is not None and proposed_amount != trusted_amount:
                    raise BareMetalNegotiationRefusal(
                        "settlement amount differs from the trusted accepted amount",
                        status_code=400,
                    )
        plan: SettlementPlan | None = None
        if built is not None:
            try:
                plan = SettlementPlan(
                    buyer_principal=request.buyer_principal.model_dump(mode="json"),
                    seller_principal=seller_principal.model_dump(mode="json"),
                    service_terms=dict(built.service_terms),
                    obligations=[SettlementObligation.model_validate(built.obligation)],
                )
            except (TypeError, ValueError) as exc:
                raise BareMetalNegotiationRefusal(
                    "selected listing option cannot produce an exact accepted plan"
                ) from exc
        agreed_amount = (
            built.amount
            if built is not None and built.amount is not None
            else proposed_amount
            if proposed_amount is not None
            else _time_scaled_total(selected_option, pricing_seconds) or 0
        )
        accepted_proposal = {
            "settlement_selection": selection.model_dump(mode="json"),
            "fields": {"amount": str(agreed_amount)} if agreed_amount else {},
        }
        return RoundEvaluation(
            our_amount=agreed_amount,
            strategy_label=EXACT_SELECTION_STRATEGY,
            decision=NegotiationDecision(action="accept", proposal=accepted_proposal),
            pinned_proposal=accepted_proposal,
            uses_scalar_amount=bool(agreed_amount),
            buyer_amount=agreed_amount,
            domain_state={
                "exact_selection": {
                    "settlement_plan": plan.model_dump(mode="json") if plan is not None else None,
                    "settlement_selection": selection.model_dump(mode="json"),
                    "settlement_option": selected_option.model_dump(mode="json"),
                    "bare_metal_terms": (
                        terms.model_dump(mode="json", exclude_none=True)
                        if terms is not None
                        else None
                    ),
                }
            },
        )


    def reference_amount(
        _listing: Any,
        record: Mapping[str, Any],
        terms: NegotiationTerms,
        scalar: bool,
        pinned: Mapping[str, Any] | None,
    ) -> int:
        if not scalar or pinned is None or "settlement_selection" in pinned:
            return 0
        # Read on every resumed round, exit included, so a pinned escrow matching
        # no entry prices from nothing rather than refusing: a buyer can always
        # leave, and a counter is refused when its round is evaluated.
        return _seller_reference_amount(
            _matching_acceptance(record, _escrow_proposal(pinned)),
            duration_seconds=int(terms.requested_duration_seconds or 0),
            buyer_amount=None,
        )

    def horizon_for(
        record: Mapping[str, Any], message: BareMetalMessage,
        option: SettlementOption | None, accepted_at: datetime,
    ) -> ResolvedHorizon:
        listing = listing_of(record)
        try:
            return resolve_horizon(
                requested_duration_seconds=message.duration_seconds,
                requested_start_utc=message.start_utc,
                accepted_at=accepted_at,
                max_duration_seconds=listing.max_duration_seconds,
                available_until_utc=listing.available_until_utc,
                min_duration_seconds=listing.min_duration_seconds,
                option=option, rate_terms=rate_term_projections or {},
            )
        except ValueError as exc:
            raise BareMetalNegotiationRefusal(str(exc), status_code=400) from exc

    def resolve_acceptance(acceptance: Acceptance) -> Acceptance:
        state = dict(acceptance.policy_state or {})
        exact = state.get("exact_selection")
        option = SettlementOption.model_validate(exact["settlement_option"]) if isinstance(exact, Mapping) else None
        assert acceptance.accepted_at is not None
        horizon = horizon_for(acceptance.listing_record, acceptance.terms.decoded, option, acceptance.accepted_at)
        message = acceptance.terms.decoded.model_copy(update={"duration_seconds": horizon.duration_seconds})
        if isinstance(exact, Mapping):
            assert option is not None
            exact = dict(exact)
            if exact.get("bare_metal_terms") is not None:
                exact["bare_metal_terms"] = {**exact["bare_metal_terms"], "duration_seconds": horizon.duration_seconds}
            build = accepted_obligation_dispatch[option.settlement_schema]
            if build is not None:
                selection = SettlementSelection.model_validate(exact["settlement_selection"])
                try:
                    built = build(option.model_dump(mode="json"), {
                        "buyer_principal": acceptance.buyer_principal.model_dump(mode="json"),
                        "seller_principal": seller_principal.model_dump(mode="json"),
                        "expiration_unix": selection.expiration_unix,
                        "duration_seconds": horizon.duration_seconds,
                        "domain_param_keys": (), "listing_id": acceptance.listing_id,
                    })
                    if built.amount is not None and built.amount != acceptance.negotiated_scalar:
                        raise ValueError("resolved horizon changed the exact accepted price")
                    exact["settlement_plan"] = SettlementPlan(
                        buyer_principal=acceptance.buyer_principal.model_dump(mode="json"),
                        seller_principal=seller_principal.model_dump(mode="json"),
                        service_terms=dict(built.service_terms),
                        obligations=[SettlementObligation.model_validate(built.obligation)],
                    ).model_dump(mode="json")
                except (TypeError, ValueError) as exc:
                    raise BareMetalNegotiationRefusal(str(exc)) from exc
            state["exact_selection"] = exact
        return replace(acceptance,
            agreement=AgreementTerms(duration_seconds=horizon.duration_seconds, start_utc=horizon.start_utc),
            terms=replace(acceptance.terms, decoded=message), policy_state=state,
        )

    def build_artifacts(acceptance: Acceptance, accepted: bool) -> Mapping[str, Any]:
        if not accepted:
            return {}
        state = acceptance.policy_state if isinstance(acceptance.policy_state, Mapping) else {}
        exact = state.get("exact_selection")
        if isinstance(exact, Mapping):
            require_rate_servicing(SettlementOption.model_validate(exact["settlement_option"]))
            response: dict[str, Any] = {
                "settlement_selection": exact["settlement_selection"],
            }
            if exact.get("settlement_plan") is not None:
                response["settlement_plan"] = exact["settlement_plan"]
            return _with_agreement(
                acceptance,
                response,
                settlement=SettlementOption.model_validate(exact["settlement_option"]),
                data_dispatch=data_dispatch,
            )
        if acceptance.pinned_proposal is not None and (
            "settlement_selection" in acceptance.pinned_proposal
        ):
            raise NegotiationStateError(
                "an exact-option negotiation is accepted only when it opens"
            )
        proposal = _escrow_proposal(acceptance.pinned_proposal)
        try:
            artifacts = plan_builder(
                proposal=proposal,
                listing=acceptance.listing_record,
                agreed_amount=acceptance.negotiated_scalar,
                duration_seconds=acceptance.agreement.duration_seconds,
                uses_scalar_amount=acceptance.uses_scalar_amount,
                buyer_principal=acceptance.buyer_principal,
                seller_principal=acceptance.seller_principal,
                chain_config_paths=chain_paths,
            )
        except BareMetalSettlementPlanError as exc:
            raise BareMetalNegotiationRefusal(str(exc)) from exc
        except (ReleaseConditionError, SettlementPlanMaterializationError) as exc:
            # The plan is materialized under the condition the listing record
            # authorizes; one it no longer authorizes, an authorized one the
            # codecs cannot encode, such as one paying an empty seller wallet,
            # and a plan that cannot be materialized refuse like any other.
            raise BareMetalNegotiationRefusal(str(exc), status_code=409) from exc
        response = {
            key: artifacts[key] for key in _ESCROW_RESPONSE_ARTIFACTS if key in artifacts
        }
        response.setdefault(
            "accepted_escrow_proposal",
            proposal.model_dump(mode="json", exclude_none=True),
        )
        # The negotiated escrow is recorded as the Agreement's selected option,
        # so settlement dispatches it through its seller entry like any other.
        settlement = legacy_alkahest_option(
            proposal, response.get("settlement_plan") or {}
        )
        return _with_agreement(
            acceptance, response, settlement=settlement, data_dispatch=data_dispatch
        )

    async def persist_opening(repository: Any, opening: OpeningRecord) -> None:
        copied = await repository.copy_listing_binding_to_thread(
            negotiation_id=opening.negotiation_id,
            listing_id=opening.listing_id,
        )
        require_domain(copied.binding)
        await repository.save_bare_metal_message(
            negotiation_id=opening.negotiation_id, message=opening.terms.decoded
        )
        await repository.save_bare_metal_opening_listing(
            negotiation_id=opening.negotiation_id,
            listing_record=opening.listing_record,
        )

    async def persist_artifacts(
        repository: Any, acceptance: Acceptance, artifacts: Mapping[str, Any]
    ) -> None:
        state = acceptance.policy_state if isinstance(acceptance.policy_state, Mapping) else {}
        exact = state.get("exact_selection")
        if isinstance(exact, Mapping):
            terms = exact.get("bare_metal_terms")
        else:
            listing = await repository.load_bare_metal_listing_payload(
                listing_id=acceptance.listing_id
            )
            if listing is None:
                raise NegotiationStateError("trusted bare-metal listing is unavailable")
            terms = _accepted_terms(listing, acceptance.terms.decoded, acceptance.listing_id)
        if terms is not None:
            await repository.save_bare_metal_terms(
                negotiation_id=acceptance.negotiation_id, terms=terms
            )
        # Every accepted Agreement records its settlement identity, whatever the
        # mechanism: settlement, recovery and refund all start from it.
        await repository.record_bare_metal_settlement_acceptance(
            negotiation_id=acceptance.negotiation_id,
            agreement_bytes=base64.b64decode(artifacts["agreement_bytes"], validate=True),
            settlement_data=artifacts.get("settlement_data"),
        )
        plan = artifacts.get("settlement_plan")
        if isinstance(plan, Mapping):
            await repository.commit_settlement_plan(
                negotiation_id=acceptance.negotiation_id,
                settlement_plan=dict(plan),
                buyer_principal=acceptance.buyer_principal,
                seller_principal=acceptance.seller_principal,
            )

    async def listing_is_paused(repository: Any, listing_id: str) -> bool:
        return bool(await repository.is_listing_paused(listing_id=listing_id))

    async def check_source(
        _repository: Any, resolved: ResolvedNegotiation
    ) -> ListingSourceVerdict:
        return await listing_source_check(resolved.listing_id)

    hooks = NegotiationDomainHooks(
        decode_terms=decode_terms,
        validate_opening=lambda _listing, _record, _terms: None,
        validate_continuation=validate_continuation,
        evaluate_round=evaluate,
        determine_strategy=lambda _listing, _record: None,
        reference_amount=reference_amount,
        amount_from_proposal=_proposal_amount,
        proposal_from_amount=_proposal_from_amount,
        agreement_terms=lambda _listing, _record, terms: AgreementTerms(
            duration_seconds=int(terms.requested_duration_seconds or 0),
            start_utc=terms.requested_start_utc,
        ),
        resolve_acceptance=resolve_acceptance,
        build_artifacts=build_artifacts,
        decision_wire=_decision_wire,
        listing_is_live=lambda record: str(record.get("status") or "") == "open",
        listing_is_paused=listing_is_paused,
        storefront_is_paused=lambda: trading_pause.paused,
        stage_event=stage_event,
        persist_opening=persist_opening,
        persist_artifacts=persist_artifacts,
        check_listing_source=check_source,
        guard_acceptance=acceptance_guard,
    )
    return NegotiationRuntime(
        resolve_opening=resolve_opening,
        resolve_continuation=resolve_continuation,
    )


__all__ = [
    "BareMetalNegotiationRefusal",
    "EXACT_SELECTION_STRATEGY",
    "build_bare_metal_negotiation_runtime",
    "exact_selection",
]
