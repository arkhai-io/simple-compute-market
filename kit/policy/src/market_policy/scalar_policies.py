"""Alkahest-scalar negotiation middlewares.

The policies for the scalar-amount escrow vocabulary every Alkahest
market domain trades in: ``EscrowProposal``-shaped messages whose
negotiable quantity is ``proposal.fields["amount"]``, advertised through
listing ``accepted_escrows`` entries. Shared by the VM and API-credits
domains (and any future scalar-escrow domain); the generic middleware
chain lives in ``market_policy.negotiation_middleware``.

Importing this module registers the middlewares (``bisection``,
``listed_price``, the escrow-shape guards, the per-kind dispatch), the
same way domain modules register theirs. ``market_alkahest`` is a lazy
call-path import — kit-policy does not hard-depend on kit-alkahest; the
composition roots that load these chains always ship both.

History: extracted verbatim from ``domains.vms.negotiation.policies``
when the API-credits domain became the second plugin; the VM module
re-exports every name from here, so existing import paths keep working.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Optional

from market_core.schemas import settlement_option_schema, settlement_option_rates
from market_policy.negotiation_middleware import (
    NegotiationContext,
    NegotiationDecision,
    NegotiationMiddleware,
    NegotiationRound,
    NegotiationStep,
    load_negotiation_chain,
    register_negotiation_middleware,
    run_negotiation_chain,
    their_last_proposal,
)

logger = logging.getLogger(__name__)

DEFAULT_CONVERGENCE_RATIO = 0.01
DEFAULT_REASONABLE_MULTIPLIER = 1.5

#: The same two bounds as exact integer ratios. A uint256 amount cannot be
#: compared against `our_amount * 1.01` without being pulled through a
#: float first, which discards digits above 2^53-1; `their * 100 <= our * 101`
#: is the same bound and is exact at any magnitude.
_CONVERGENCE_NUM, _CONVERGENCE_DEN = 101, 100
_SHORTFALL_NUM, _SHORTFALL_DEN = 99, 100
_REASONABLE_NUM, _REASONABLE_DEN = 3, 2


class NegotiationAmountError(ValueError):
    """A scalar amount is not a non-negative decimal integer."""


def parse_wire_amount(raw: Any) -> Optional[int]:
    """Read a uint256-domain scalar amount off the wire.

    Payment amounts are EVM ``uint256`` values, and an ordinary 18-decimal
    token amount exceeds both JavaScript's safe-integer range and SQLite's
    signed 64-bit range. So Python evaluates them as arbitrary-precision
    integers, persistence stores decimal text, and canonical JSON carries
    decimal-digit strings: a JSON number above 2^53-1 has no canonical form,
    and the canonicalizer refuses to invent one rather than emit a value the
    other party would read back as a different number.

    ``None`` means the proposal carries no amount at all -- exact escrows
    negotiate no scalar -- which is a different answer from a malformed one.
    Malformed raises instead of rounding: a float, a negative, a boolean, or
    a non-digit string is the two sides disagreeing about the contract.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise NegotiationAmountError("amount must not be a boolean")
    if isinstance(raw, int):
        if raw < 0:
            raise NegotiationAmountError("amount must be non-negative")
        return raw
    if isinstance(raw, float):
        raise NegotiationAmountError(
            "amount must not be a floating-point value: uint256 amounts "
            "travel as decimal-digit strings and a float cannot hold them"
        )
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if not text.isdigit():
            raise NegotiationAmountError(
                f"amount must be a non-negative decimal-digit string, got {raw!r}"
            )
        return int(text)
    raise NegotiationAmountError(f"amount has no uint256 reading: {raw!r}")


def format_wire_amount(amount: Any) -> str:
    """Render a uint256-domain amount in its canonical wire form."""
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise NegotiationAmountError(
            f"wire amounts must be Python integers, got {amount!r}"
        )
    if amount < 0:
        raise NegotiationAmountError("amount must be non-negative")
    return str(amount)


def _exact_amount(value: Any, *, field: str) -> int:
    """Read a context bound as an exact integer, refusing a lossy float.

    Callers used to hand these in as floats and the policies compared them
    that way. At 18 decimals a float has already dropped digits by the time
    it arrives, so accepting one here would make the comparison agree with a
    number neither party proposed. An integral float is allowed through for
    callers that still spell a small bound `10_000.0`; a fractional one is
    not an amount.
    """
    if isinstance(value, bool):
        raise NegotiationAmountError(f"{field} must not be a boolean")
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not value.is_integer():
            raise NegotiationAmountError(
                f"{field} must be a whole number of base units, got {value!r}"
            )
        return int(value)
    parsed = parse_wire_amount(value)
    if parsed is None:
        raise NegotiationAmountError(f"{field} is required")
    return parsed


def amount_from_proposal(proposal: dict[str, Any] | None) -> Optional[int]:
    """Pull the absolute payment amount out of a scalar escrow proposal."""
    if not isinstance(proposal, dict):
        return None
    fields = proposal.get("fields") or {}
    if not isinstance(fields, dict):
        return None
    return parse_wire_amount(fields.get("amount"))


def their_proposed_amount(history: list[NegotiationRound]) -> Optional[int]:
    """Most recent absolute amount the other side proposed. None if not yet."""
    for round_ in reversed(history):
        if round_.sender == "them":
            amount = amount_from_proposal(round_.proposal)
            if amount is not None:
                return amount
    return None


def proposal_escrow_kind(
    proposal: dict[str, Any] | None,
    *,
    chain_config_paths: dict[str, str | None] | None = None,
) -> str | None:
    """Resolve an EscrowProposal-shaped dict to an Alkahest escrow kind."""
    if not isinstance(proposal, dict):
        return None
    chain_name = proposal.get("chain_name")
    escrow_address = proposal.get("escrow_address")
    if not isinstance(chain_name, str) or not chain_name:
        return None
    if not isinstance(escrow_address, str) or not escrow_address:
        return None
    try:
        from market_alkahest.alkahest import address_to_slot

        return address_to_slot(
            chain_name,
            escrow_address,
            config_path=(chain_config_paths or {}).get(chain_name),
        )
    except Exception as exc:
        logger.debug(
            "Could not resolve escrow kind for chain=%r address=%r: %s",
            chain_name,
            escrow_address,
            exc,
        )
        return None


def our_previous_counters(history: list[NegotiationRound]) -> list[int]:
    """Absolute amounts we counter-proposed in earlier rounds, oldest first."""
    out: list[int] = []
    for h in history:
        if h.sender == "us" and h.action == "counter":
            amount = amount_from_proposal(h.proposal)
            if amount is not None:
                out.append(amount)
    return out


def our_first_proposal(history: list[NegotiationRound]) -> Optional[dict[str, Any]]:
    """Our earliest proposal in the transcript."""
    for h in history:
        if h.sender == "us" and h.proposal is not None:
            return h.proposal
    return None


def set_proposal_amount(proposal: dict[str, Any], amount: int) -> dict[str, Any]:
    """Return a copy of a scalar escrow proposal carrying ``amount``."""
    out = dict(proposal)
    fields = dict(out.get("fields") or {})
    # Canonical wire form, not a JSON number: the seller writes the accepted
    # amount the same way, and a number above 2^53-1 cannot be canonicalized
    # for signing at all.
    fields["amount"] = format_wire_amount(amount)
    out["fields"] = fields
    return out


def escrow_shape_uses_scalar_amount(proposal: dict[str, Any] | None) -> bool:
    """Whether this escrow shape is negotiated through a scalar ``amount``.

    The scalar policies' own compatibility knowledge
    (openspec/specs/buyer-orchestration/architecture.md, "Ownership of buyer inputs"):
    payment escrows carry
    ``fields.amount`` (or a fungible token without a tokenId, or a rate
    on the ``amount`` field); exact escrows (a specific NFT) do not, and
    a scalar policy leaves their fields untouched — take-it-or-leave.
    """
    if not isinstance(proposal, dict):
        return False
    fields = proposal.get("fields") or {}
    if "amount" in fields:
        return True
    if "token" in fields and "tokenId" not in fields and "token_id" not in fields:
        return True
    return any(
        (r.get("field") if isinstance(r, dict) else getattr(r, "field", None))
        == "amount"
        for r in (proposal.get("rates") or [])
    )


def _opening_amount(context: NegotiationContext) -> int:
    opening = getattr(context, "our_opening_amount", None)
    return _exact_amount(
        opening if opening is not None else context.our_reference_amount,
        field="our_opening_amount",
    )


def _opening_proposal(context: NegotiationContext) -> dict[str, Any]:
    """The scalar policies' round-0 proposal from a bare context.

    Injects the opening amount only into scalar-amount shapes; exact
    escrows pass through unchanged (the pinned-shape guard is what
    protects them from seller mutation). A selection carries no shape of its
    own, so it is scalar exactly when the listing option it selects bargains
    an amount -- the same test the seller applies to it.
    """
    base = context.our_escrow_proposal or {}
    if escrow_shape_uses_scalar_amount(base) or _selects_scalar_option(
        context.listing or {}, base
    ):
        return set_proposal_amount(base, _opening_amount(context))
    return dict(base)


def _selects_scalar_option(listing: dict[str, Any], proposal: dict[str, Any]) -> bool:
    """Whether ``proposal`` selects a listing option that bargains an amount.

    An unmatched selection is not scalar here: the opening leaves it as it is
    and the seller's selection guard refuses it.
    """
    if not isinstance(proposal.get("settlement_selection"), dict):
        return False
    option = _settlement_option_for_selection(listing, proposal)
    return option is not None and option_uses_scalar_amount(option)


@register_negotiation_middleware("bisection")
def bisection_middleware(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Scalar amount midpoint strategy for VM payment escrow proposals."""
    counters = our_previous_counters(history)

    if len(counters) >= context.max_rounds:
        return NegotiationDecision(action="exit", reason="max_rounds"), context
    if len(counters) >= 2 and counters[-1] == counters[-2]:
        return NegotiationDecision(action="exit", reason="stale_negotiation"), context

    our_amount = _exact_amount(
        context.our_reference_amount, field="our_reference_amount"
    )
    their_amount = their_proposed_amount(history)
    their_proposal = their_last_proposal(history)

    if their_amount is None:
        return (
            NegotiationDecision(action="counter", proposal=_opening_proposal(context)),
            context,
        )

    skeleton = their_proposal or context.our_escrow_proposal or {}
    # Every comparison below is the float bound restated as a cross-multiplied
    # integer one, and every midpoint is a floor division. Nothing in this
    # policy may put a uint256 amount through a float.
    if context.direction == "minimize":
        if their_amount * _CONVERGENCE_DEN <= our_amount * _CONVERGENCE_NUM:
            return (
                NegotiationDecision(
                    action="accept",
                    proposal=set_proposal_amount(skeleton, their_amount),
                    reason="convergence",
                ),
                context,
            )
        if their_amount * _REASONABLE_DEN <= our_amount * _REASONABLE_NUM:
            proposed = min((our_amount + their_amount) // 2, our_amount)
            return (
                NegotiationDecision(
                    action="counter",
                    proposal=set_proposal_amount(skeleton, proposed),
                ),
                context,
            )
        return NegotiationDecision(action="exit", reason="price_unreasonable"), context

    if context.direction == "maximize":
        if their_amount * _SHORTFALL_DEN >= our_amount * _SHORTFALL_NUM:
            return (
                NegotiationDecision(
                    action="accept",
                    proposal=set_proposal_amount(skeleton, their_amount),
                    reason="convergence",
                ),
                context,
            )
        if their_amount * _REASONABLE_NUM >= our_amount * _REASONABLE_DEN:
            proposed = (our_amount + their_amount) // 2
            return (
                NegotiationDecision(
                    action="counter",
                    proposal=set_proposal_amount(skeleton, proposed),
                ),
                context,
            )
        return NegotiationDecision(action="exit", reason="price_unreasonable"), context

    return (
        NegotiationDecision(
            action="reject", reason=f"unknown_direction:{context.direction!r}"
        ),
        context,
    )


@register_negotiation_middleware("erc20_bisection")
@register_negotiation_middleware("native_token_bisection")
@register_negotiation_middleware("erc1155_bisection")
def amount_bisection_middleware(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Escrow-kind named alias for the scalar ``amount`` bisection policy."""
    return bisection_middleware(history, context)


@register_negotiation_middleware("listed_price")
def listed_price_middleware(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Pay the published price: accept within the bound, never haggle.

    The buyer-side default decider (openspec/specs/buyer-orchestration/architecture.md,
    "Ownership of buyer inputs").
    Haggling rounds carry no information today — neither side exchanges
    *reasons* for a new number, so counter-rounds against a seller whose
    floor is already published are wasted traffic. The buyer opens at
    the listing's advertised price (or the caller's explicit bid);
    ``our_reference_amount`` is the bound. Any side that wants actual
    bargaining configures ``bisection`` (or richer) explicitly.

    minimize: accept the counterparty's amount iff it is at or under the
    bound, exit otherwise. maximize mirrors it. An amountless proposal
    from the other side (exact escrows) is accepted as-proposed — the
    pinned-shape guard upstream already vetoed any mutation.
    """
    their_proposal = their_last_proposal(history)
    if their_proposal is None:
        # Round-0 opening (or resume edge with nothing from them yet).
        return (
            NegotiationDecision(action="counter", proposal=_opening_proposal(context)),
            context,
        )

    their_amount = their_proposed_amount(history)
    if their_amount is None:
        return (
            NegotiationDecision(
                action="accept",
                proposal=dict(their_proposal),
                reason="listed_price_amountless",
            ),
            context,
        )

    bound = _exact_amount(context.our_reference_amount, field="our_reference_amount")
    within = (
        their_amount <= bound
        if context.direction == "minimize"
        else their_amount >= bound
    )
    if within:
        return (
            NegotiationDecision(
                action="accept",
                proposal=set_proposal_amount(dict(their_proposal), their_amount),
                reason="listed_price",
            ),
            context,
        )
    return (
        NegotiationDecision(action="exit", reason="price_above_bound"),
        context,
    )


def _escrow_kind_lookup_keys(kind: str) -> list[str]:
    keys = [kind]
    for prefix in (
        "erc20",
        "native_token",
        "erc1155",
        "erc721",
        "token_bundle",
        "attestation",
    ):
        if kind.startswith(prefix):
            keys.append(prefix)
            break
    keys.append("default")
    out: list[str] = []
    for key in keys:
        if key not in out:
            out.append(key)
    return out


def make_escrow_kind_dispatch_middleware(
    policies_by_kind: dict[str, list[str]],
    *,
    chain_config_paths: dict[str, str | None] | None = None,
) -> NegotiationMiddleware:
    """Build a terminal middleware that dispatches by selected escrow kind."""
    normalized: dict[str, list[str]] = {
        str(kind).strip(): [str(name).strip() for name in chain if str(name).strip()]
        for kind, chain in policies_by_kind.items()
        if str(kind).strip()
    }
    chain_cache: dict[str, list[NegotiationMiddleware]] = {}

    def _chain_for(kind: str) -> tuple[str, list[NegotiationMiddleware]] | None:
        for key in _escrow_kind_lookup_keys(kind):
            names = normalized.get(key)
            if not names:
                continue
            if any(name == "escrow_kind_dispatch" for name in names):
                raise RuntimeError("escrow_kind_dispatch cannot dispatch to itself")
            if key not in chain_cache:
                chain_cache[key] = load_negotiation_chain(names)
            return key, chain_cache[key]
        return None

    def escrow_kind_dispatch_middleware(
        history: list[NegotiationRound],
        context: NegotiationContext,
    ) -> NegotiationStep:
        proposal = their_last_proposal(history) or context.our_escrow_proposal
        kind = proposal_escrow_kind(
            proposal,
            chain_config_paths=chain_config_paths,
        )
        if not kind:
            return (
                NegotiationDecision(
                    action="reject",
                    reason="escrow_kind_dispatch:unknown_escrow_kind",
                ),
                context,
            )
        selected = _chain_for(kind)
        if selected is None:
            return (
                NegotiationDecision(
                    action="reject",
                    reason=f"escrow_kind_dispatch:no_policy_for:{kind}",
                ),
                context,
            )
        matched_key, chain = selected
        context.intermediate["escrow_kind"] = kind
        context.intermediate["escrow_kind_policy_key"] = matched_key
        decision = run_negotiation_chain(chain, history, context)
        return decision, context

    escrow_kind_dispatch_middleware.__name__ = "escrow_kind_dispatch_middleware"
    return escrow_kind_dispatch_middleware


def _normalize_escrow_field(value: Any) -> Any:
    if isinstance(value, str) and value.startswith("0x") and len(value) == 42:
        return value.lower()
    return value


def _normalize_exact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _normalize_exact_value(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_normalize_exact_value(v) for v in value]
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("0x"):
            return stripped.lower()
        if stripped.isdigit():
            return int(stripped)
        return value
    return value


def _normalize_rate(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        value = {
            "field": getattr(value, "field", None),
            "per": getattr(value, "per", None),
            "value": getattr(value, "value", None),
        }
    if value.get("field") is None or value.get("value") is None:
        raise ValueError("rate requires field and value")
    return {
        "field": value.get("field"),
        "per": value.get("per", "hour"),
        "value": int(value.get("value")),
    }


def _proposal_requires_exact_amount(matched: dict[str, Any]) -> bool:
    literal_fields = matched.get("literal_fields") or {}
    if isinstance(literal_fields, dict) and "amount" in literal_fields:
        return True
    for rate in matched.get("rates") or []:
        field = (
            rate.get("field")
            if isinstance(rate, dict)
            else getattr(rate, "field", None)
        )
        if field == "amount":
            return True
    return False


def _loads_json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def _normalize_demands_for_chain(value: Any, chain_name: Any) -> list[Any]:
    raw = _loads_json_list(value)
    out = []
    for demand in raw:
        if not isinstance(demand, dict):
            continue
        demand_chain = demand.get("chain_name")
        if demand_chain and demand_chain != chain_name:
            continue
        out.append(_normalize_exact_value(demand))
    return out


def _normalize_selected_demand(proposal: dict[str, Any]) -> Any | None:
    selected = proposal.get("demand")
    if isinstance(selected, dict):
        return _normalize_exact_value(selected)
    legacy = proposal.get("demands")
    if legacy is None:
        return None
    raw = _loads_json_list(legacy)
    if len(raw) > 1:
        raise ValueError(
            "deprecated proposal demands[] may contain at most one selected demand"
        )
    if raw and isinstance(raw[0], dict):
        return _normalize_exact_value(raw[0])
    return None


def _accepted_escrow_for_proposal(
    listing: dict[str, Any],
    proposal: dict[str, Any],
) -> dict[str, Any] | None:
    accepted = _loads_json_list(listing.get("accepted_escrows"))
    proposal_addr_raw = proposal.get("escrow_address")
    if not isinstance(proposal_addr_raw, str) or not proposal_addr_raw:
        return None
    proposal_addr = proposal_addr_raw.lower()
    proposal_chain = proposal.get("chain_name")
    for entry in accepted:
        if not isinstance(entry, dict):
            continue
        entry_addr = entry.get("escrow_address")
        if (
            entry.get("chain_name") == proposal_chain
            and isinstance(entry_addr, str)
            and entry_addr.lower() == proposal_addr
        ):
            return entry
    return None


def _settlement_option_for_selection(
    listing: dict[str, Any],
    proposal: dict[str, Any],
) -> dict[str, Any] | None:
    selection = proposal.get("settlement_selection")
    if not isinstance(selection, dict):
        return None
    option_id = selection.get("option_id")
    mechanism = selection.get("settlement", {}).get("schema")
    for option in _loads_json_list(listing.get("settlement_options")):
        if (
            isinstance(option, dict)
            and option.get("option_id") == option_id
            and settlement_option_schema(option) == mechanism
        ):
            return option
    return None


def _readable_options(listing: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """A listing's settlement options, or None where they cannot be read."""
    options = listing.get("settlement_options")
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except ValueError:
            return None
    if not isinstance(options, list):
        return None
    if not all(isinstance(option, dict) for option in options):
        return None
    return options


def _rate_slot(rate: Any) -> tuple[Any, Any]:
    if not isinstance(rate, dict):
        raise ValueError("a rate is a mapping")
    slot = (rate.get("field"), rate.get("per", "hour"))
    if not all(isinstance(part, str) for part in slot):
        raise ValueError("a rate names its field and unit")
    return slot


def _without_value(rate: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in rate.items() if key != "value"}


def _terms_beside_rate_numbers(option: Mapping[str, Any]) -> str | None:
    """An option's terms with its ID and rate numbers set aside, in a
    comparable form, or None where they cannot be read.

    A rate's number appears in ``price.rates`` and, for an escrow option, again
    in the ``accepted_escrow`` its settlement repeats.
    """
    terms = {
        key: value
        for key, value in option.items()
        if key != "option_id" and value is not None
    }
    try:
        settlement = terms.get("settlement")
        if not isinstance(settlement, dict):
            return None
        price = terms.get("price")
        if price is not None:
            if not isinstance(price, dict) or not isinstance(price.get("rates"), list):
                return None
            slots = {_rate_slot(rate) for rate in price["rates"]}
            terms["price"] = {
                **price,
                "rates": [_without_value(rate) for rate in price["rates"]],
            }
            escrow = settlement.get("accepted_escrow")
            if isinstance(escrow, dict) and isinstance(escrow.get("rates"), list):
                terms["settlement"] = {
                    **settlement,
                    "accepted_escrow": {
                        **escrow,
                        "rates": [
                            _without_value(rate) if _rate_slot(rate) in slots else rate
                            for rate in escrow["rates"]
                        ],
                    },
                }
        return json.dumps(terms, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return None


def settlement_option_counterpart(
    opening_listing: Mapping[str, Any],
    current_listing: Mapping[str, Any],
    selection: Mapping[str, Any],
) -> dict[str, Any] | None:
    """The option of ``current_listing`` that stands for the one an opening
    selected, or None. Neither listing is changed.

    The current option of the selected ID and mechanism is it. An option's ID
    digests its rates, so a repriced option carries another: it is then the
    current option with the opening option's terms, ID and rate numbers aside,
    only where exactly one option of each listing has those terms. Several on
    either side cannot be told apart, and an option nobody can read could be one
    of them.
    """
    proposal = {"settlement_selection": selection}
    current = _settlement_option_for_selection(dict(current_listing), proposal)
    if current is not None:
        return current
    opened = _settlement_option_for_selection(dict(opening_listing), proposal)
    opening_options = _readable_options(opening_listing)
    current_options = _readable_options(current_listing)
    if opened is None or opening_options is None or current_options is None:
        return None
    wanted = _terms_beside_rate_numbers(opened)
    opening_terms = [_terms_beside_rate_numbers(item) for item in opening_options]
    current_terms = [_terms_beside_rate_numbers(item) for item in current_options]
    if wanted is None or None in opening_terms or None in current_terms:
        return None
    if opening_terms.count(wanted) != 1 or current_terms.count(wanted) != 1:
        return None
    return current_options[current_terms.index(wanted)]


@dataclass(frozen=True, slots=True)
class EscrowShapeMatch:
    """A listing's accepted escrow matching a proposal, or why none does."""

    entry: dict[str, Any] | None = None
    refusal: str | None = None


def match_accepted_escrow_entry(
    listing: Mapping[str, Any], proposal: Mapping[str, Any]
) -> EscrowShapeMatch:
    """Match an escrow proposal against a listing's accepted escrow entry.

    The entry is the first on the proposal's chain at the escrow contract it
    names, held to the literal fields that entry states. Neither the rate nor
    the release condition is part of it. An unpinned proposal matches nothing
    whatever the listing accepts.
    """
    if escrow_contract_unpinned(proposal):
        return EscrowShapeMatch(
            refusal=(
                "escrow_contract_unpinned: the escrow proposal names no escrow "
                f"contract on chain {proposal.get('chain_name')!r}"
            )
        )

    not_accepted = EscrowShapeMatch(
        refusal=(
            f"escrow_not_in_accepted_set: "
            f"(chain={proposal.get('chain_name')!r}, "
            f"address={proposal.get('escrow_address')!r}) not in "
            "listing's accepted_escrows"
        )
    )
    matched = _accepted_escrow_for_proposal(listing, proposal)
    if matched is None:
        return not_accepted

    seller_literal = matched.get("literal_fields")
    if seller_literal is None:
        seller_literal = {}
    # Literal fields that are no mapping fix a term nobody can compare, so the
    # entry offers nothing a proposal can be held to.
    if not isinstance(seller_literal, dict):
        return not_accepted

    proposal_literal = proposal.get("literal_fields") or {}
    for key, seller_value in seller_literal.items():
        buyer_value = (
            proposal_literal.get(key) if isinstance(proposal_literal, dict) else None
        )
        if _normalize_escrow_field(buyer_value) != _normalize_escrow_field(
            seller_value
        ):
            return EscrowShapeMatch(
                refusal=(
                    f"escrow_field_mismatch: field {key!r} - buyer "
                    f"proposed {buyer_value!r}, listing requires "
                    f"{seller_value!r}"
                )
            )
    return EscrowShapeMatch(entry=matched)


def match_escrow_shape(
    listing: Mapping[str, Any], proposal: Mapping[str, Any]
) -> EscrowShapeMatch:
    """Match an escrow proposal against what a listing offers.

    The proposal is held to the accepted escrow entry it names
    (``match_accepted_escrow_entry``) and to a release condition the listing
    authorizes on its chain. The rate is no part of it.
    """
    match = match_accepted_escrow_entry(listing, proposal)
    if match.refusal is not None:
        return match

    # An escrow is released only under a condition its listing advertises, so
    # a listing advertising none on the proposal's chain leaves nothing the
    # buyer could select: the match refuses rather than skipping the check.
    listing_demands = _normalize_demands_for_chain(
        listing.get("demands"),
        proposal.get("chain_name"),
    )
    if not listing_demands:
        return EscrowShapeMatch(
            refusal=(
                "release_condition_not_advertised: the listing advertises no "
                f"release condition on chain {proposal.get('chain_name')!r}"
            )
        )
    try:
        selected_demand = _normalize_selected_demand(proposal)
    except ValueError as exc:
        return EscrowShapeMatch(refusal=f"invalid_selected_demand:{exc}")
    if selected_demand not in listing_demands:
        return EscrowShapeMatch(
            refusal=(
                f"selected_demand_not_allowed:"
                f"{selected_demand!r} not in {listing_demands!r}"
            )
        )
    return match


def is_escrow_proposal(proposal: Mapping[str, Any] | None) -> bool:
    """Whether ``proposal`` carries an Alkahest escrow: it states a chain or an escrow address.

    A counter carrying only ``fields`` carries none, and neither does an opening
    carrying only a ``settlement_selection``.
    """
    return isinstance(proposal, Mapping) and (
        "chain_name" in proposal or "escrow_address" in proposal
    )


def escrow_contract_unpinned(proposal: Mapping[str, Any]) -> bool:
    """Whether an escrow proposal names no escrow contract: no address, or the zero address."""
    address = proposal.get("escrow_address")
    digits = address.lower().removeprefix("0x") if isinstance(address, str) else ""
    return not digits or set(digits) <= {"0"}


def pinned_proposal(history: list[NegotiationRound]) -> dict[str, Any] | None:
    """The buyer's opening proposal, which every acceptance of the thread settles.

    A seller prices the option this proposal selects in every round: a counter
    may change the amount, but whatever else it names is not what an acceptance
    settles, so it never changes what the seller negotiates from. None when the
    buyer has sent nothing, or when its opening carried no proposal.
    """
    for round_ in history:
        if round_.sender == "them":
            proposal = round_.proposal
            return dict(proposal) if isinstance(proposal, Mapping) else None
    return None


def selected_settlement_artifact(
    listing: Mapping[str, Any],
    proposal: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    """The accepted escrow or settlement option a buyer's proposal selects.

    A proposal carrying a ``settlement_selection`` selects the listing's option
    with that identity and mechanism; any other proposal selects the accepted
    escrow on its chain at its escrow address. None when ``proposal`` is absent
    or selects nothing the listing offers. A seller negotiates from the selected
    artifact's rate, so every domain answers this question the same way.
    """
    if not isinstance(proposal, Mapping):
        return None
    listing_dict = dict(listing)
    proposal_dict = dict(proposal)
    selection = proposal_dict.get("settlement_selection")
    if isinstance(selection, Mapping):
        proposal_dict["settlement_selection"] = dict(selection)
        return _settlement_option_for_selection(listing_dict, proposal_dict)
    return _accepted_escrow_for_proposal(listing_dict, proposal_dict)


def option_uses_scalar_amount(option: dict[str, Any] | None) -> bool:
    """Whether a published settlement option bargains a scalar ``amount``.

    The option shape is the mechanism's declaration to counterparties: an
    ``amount`` rate means the deal is bargained through ``fields.amount``;
    its absence means take-it-or-leave-it over the option as published.
    """
    if not isinstance(option, dict):
        return True
    for rate in settlement_option_rates(option):
        field = (
            rate.get("field")
            if isinstance(rate, dict)
            else getattr(rate, "field", None)
        )
        if field == "amount":
            return True
    return False


def _is_round_zero(history: list[NegotiationRound]) -> bool:
    return (
        len(history) == 1
        and history[0].round_number == 0
        and history[0].sender == "them"
        and history[0].action == "initial"
    )


def _accepted_entry_uses_scalar_amount(entry: dict[str, Any] | None) -> bool:
    if not isinstance(entry, dict):
        return True
    literal_fields = entry.get("literal_fields") or {}
    if isinstance(literal_fields, dict) and "amount" in literal_fields:
        return True
    for rate in entry.get("rates") or []:
        field = (
            rate.get("field")
            if isinstance(rate, dict)
            else getattr(rate, "field", None)
        )
        if field == "amount":
            return True
    return False


def proposal_uses_scalar_amount(
    listing: dict[str, Any],
    proposal: dict[str, Any] | None,
) -> bool:
    if proposal is None:
        return True
    fields = proposal.get("fields") or {}
    if isinstance(fields, dict) and "amount" in fields:
        return True
    if isinstance(proposal.get("settlement_selection"), dict):
        matched_option = _settlement_option_for_selection(listing, proposal)
        # An unmatched selection stays scalar so the invalid-selection
        # rejection upstream fires instead of an exact-accept shortcut.
        if matched_option is None:
            return True
        return option_uses_scalar_amount(matched_option)
    matched = _accepted_escrow_for_proposal(listing, proposal)
    return _accepted_entry_uses_scalar_amount(matched)


@register_negotiation_middleware("buyer_counter_guard")
def buyer_counter_guard(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Validate and canonicalize buyer counter-round negotiation content.

    Whether the round bargains an amount is read from the buyer's pinned
    opening, which an acceptance settles, never from what a counter names.
    """
    if not history:
        return None, context
    latest = history[-1]
    if latest.sender != "them" or latest.action != "counter":
        return None, context

    listing = context.listing or {}
    pinned = context.our_escrow_proposal
    proposal = latest.proposal if isinstance(latest.proposal, dict) else None
    proposal_for_scalar = proposal or pinned
    opening = pinned_proposal(history)
    uses_scalar_amount = proposal_uses_scalar_amount(
        listing, opening if opening is not None else proposal_for_scalar
    )
    context.intermediate["uses_scalar_amount"] = uses_scalar_amount

    raw_amount = amount_from_proposal(proposal_for_scalar)
    if raw_amount is None:
        if uses_scalar_amount:
            return (
                NegotiationDecision(
                    action="reject",
                    reason="counter_missing_amount",
                ),
                context,
            )
        buyer_amount = 0
    else:
        buyer_amount = raw_amount

    context.intermediate["buyer_amount"] = buyer_amount
    if uses_scalar_amount:
        context.intermediate["buyer_counter_proposal"] = set_proposal_amount(
            pinned if isinstance(pinned, dict) else proposal or {},
            buyer_amount,
        )
    elif proposal is not None:
        context.intermediate["buyer_counter_proposal"] = dict(proposal)
    elif isinstance(pinned, dict):
        context.intermediate["buyer_counter_proposal"] = dict(pinned)

    return None, context


def _peer_proposal(history: list[NegotiationRound]) -> dict[str, Any] | None:
    return their_last_proposal(history)


@register_negotiation_middleware("escrow_shape_guard")
def escrow_shape_guard(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Veto when the buyer's escrow proposal diverges from the listing.

    A round whose proposal carries no escrow (none, only ``fields``, or only a
    settlement selection) passes. An escrow proposal naming no escrow contract
    (no address, or the zero address) is refused whatever the listing accepts.
    Otherwise the escrow must be one the listing accepts (a listing accepting
    none refuses every escrow), its literal fields must equal that entry's, and
    the release condition the proposal selects must be one the listing
    advertises on the proposal's chain; a listing advertising none refuses. The
    seller prices an escrow the listing does not accept from no entry, so this
    refusal is what stops a negotiation against it. It is also the early,
    explained refusal: the seller's plan materialization refuses an unpinned
    contract and holds the release condition to the listing whether or not
    this guard runs.
    """
    proposal = _peer_proposal(history)
    if not is_escrow_proposal(proposal):
        return None, context
    refusal = match_escrow_shape(context.listing or {}, proposal).refusal
    if refusal is not None:
        return NegotiationDecision(action="reject", reason=refusal), context
    return None, context


@register_negotiation_middleware("accept_unpriced_selection")
def accept_unpriced_selection_middleware(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Accept a selection of an option that bargains no amount, as published.

    An option with no ``amount`` rate is take-it-or-leave-it
    (:func:`option_uses_scalar_amount`): there is nothing for a scalar terminal
    policy to bargain, and one that waits for an amount counters it forever. So
    the exact selection of such an option is accepted here, after the guards
    that check the selection and the inventory behind it. Any other proposal
    passes through to the rest of the chain.

    What is judged and accepted is the buyer's opening, which an acceptance
    settles: a counter selecting an unpriced option after a priced opening
    would otherwise be accepted at the counter's amount against the opening.
    """
    opening = pinned_proposal(history)
    if not isinstance(opening, dict) or not isinstance(
        opening.get("settlement_selection"), dict
    ):
        return None, context
    option = _settlement_option_for_selection(context.listing or {}, opening)
    if option is None or option_uses_scalar_amount(option):
        return None, context
    return (
        NegotiationDecision(
            action="accept",
            proposal=dict(opening),
            reason="unpriced_selection",
        ),
        context,
    )


@register_negotiation_middleware("accept_exact_listing")
def accept_exact_listing_middleware(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Accept only the exact advertised listing escrow (take-it-or-leave).

    With no peer proposal yet (the buyer-side round-0 opening), proposes
    our pinned escrow unchanged — exactly what the listing advertised.

    A settlement selection is judged, and accepted, as the peer's opening
    selected it: an acceptance settles the opening, so a counter naming
    another option supplies at most the amount, never the option priced.
    """
    proposal = _peer_proposal(history)
    if not isinstance(proposal, dict):
        if isinstance(context.our_escrow_proposal, dict):
            return (
                NegotiationDecision(
                    action="counter",
                    proposal=dict(context.our_escrow_proposal),
                ),
                context,
            )
        return (
            NegotiationDecision(action="reject", reason="exact_listing:no_proposal"),
            context,
        )

    listing = context.listing or {}
    opening = pinned_proposal(history)
    basis = opening if opening is not None else proposal
    if isinstance(basis.get("settlement_selection"), dict):
        matched_option = _settlement_option_for_selection(listing, basis)
        if matched_option is None:
            return (
                NegotiationDecision(
                    action="reject",
                    reason="exact_listing:selection_not_in_options",
                ),
                context,
            )
        if option_uses_scalar_amount(matched_option):
            expected_amount = _exact_amount(
                context.our_reference_amount, field="our_reference_amount"
            )
            proposed_amount = amount_from_proposal(proposal)
            if proposed_amount is None or proposed_amount != expected_amount:
                return (
                    NegotiationDecision(
                        action="reject",
                        reason=(
                            f"exact_listing:amount_mismatch:"
                            f"{proposed_amount!r}!={expected_amount!r}"
                        ),
                    ),
                    context,
                )
            return (
                NegotiationDecision(
                    action="accept",
                    proposal=set_proposal_amount(basis, expected_amount),
                    reason="exact_listing",
                ),
                context,
            )
        return (
            NegotiationDecision(
                action="accept",
                proposal=dict(basis),
                reason="exact_listing",
            ),
            context,
        )
    matched = _accepted_escrow_for_proposal(listing, proposal)
    if matched is None:
        return (
            NegotiationDecision(
                action="reject",
                reason="exact_listing:escrow_not_in_accepted_set",
            ),
            context,
        )

    expected_literal = _normalize_exact_value(matched.get("literal_fields") or {})
    proposal_literal = _normalize_exact_value(proposal.get("literal_fields") or {})
    if proposal_literal != expected_literal:
        return (
            NegotiationDecision(
                action="reject",
                reason=(
                    f"exact_listing:literal_fields_mismatch:"
                    f"{proposal_literal!r}!={expected_literal!r}"
                ),
            ),
            context,
        )

    proposal_fields = proposal.get("fields") or {}
    if not isinstance(proposal_fields, dict):
        return (
            NegotiationDecision(
                action="reject", reason="exact_listing:fields_not_object"
            ),
            context,
        )
    expected_amount = _exact_amount(
        context.our_reference_amount, field="our_reference_amount"
    )
    requires_amount = _proposal_requires_exact_amount(matched)
    if requires_amount:
        proposed_amount = amount_from_proposal(proposal)
        if proposed_amount is None or proposed_amount != expected_amount:
            return (
                NegotiationDecision(
                    action="reject",
                    reason=(
                        f"exact_listing:amount_mismatch:"
                        f"{proposed_amount!r}!={expected_amount!r}"
                    ),
                ),
                context,
            )
    for key, value in proposal_fields.items():
        if key == "amount" and requires_amount:
            continue
        expected = expected_literal.get(key)
        actual = _normalize_exact_value(value)
        if actual != expected:
            return (
                NegotiationDecision(
                    action="reject",
                    reason=(
                        f"exact_listing:field_mismatch:{key!r}:{actual!r}!={expected!r}"
                    ),
                ),
                context,
            )

    try:
        expected_rates = [
            _normalize_rate(rate) for rate in (matched.get("rates") or [])
        ]
        proposal_rates = [
            _normalize_rate(rate) for rate in (proposal.get("rates") or [])
        ]
    except (TypeError, ValueError) as exc:
        return (
            NegotiationDecision(
                action="reject",
                reason=f"exact_listing:invalid_rates:{exc}",
            ),
            context,
        )
    if proposal_rates != expected_rates:
        return (
            NegotiationDecision(
                action="reject",
                reason=(
                    f"exact_listing:rates_mismatch:"
                    f"{proposal_rates!r}!={expected_rates!r}"
                ),
            ),
            context,
        )

    expected_demands = _normalize_demands_for_chain(
        listing.get("demands"),
        proposal.get("chain_name"),
    )
    try:
        selected_demand = _normalize_selected_demand(proposal)
    except ValueError as exc:
        return (
            NegotiationDecision(
                action="reject",
                reason=f"exact_listing:invalid_selected_demand:{exc}",
            ),
            context,
        )
    if not expected_demands:
        return (
            NegotiationDecision(
                action="reject",
                reason="exact_listing:release_condition_not_advertised",
            ),
            context,
        )
    if selected_demand not in expected_demands:
        return (
            NegotiationDecision(
                action="reject",
                reason=(
                    f"exact_listing:demands_mismatch:"
                    f"{selected_demand!r} not in {expected_demands!r}"
                ),
            ),
            context,
        )

    return (
        NegotiationDecision(
            action="accept",
            proposal=(
                set_proposal_amount(proposal, expected_amount)
                if requires_amount
                else dict(proposal)
            ),
            reason="exact_listing",
        ),
        context,
    )


@register_negotiation_middleware("buyer_escrow_shape_guard")
def buyer_escrow_shape_guard(
    history: list[NegotiationRound],
    context: NegotiationContext,
) -> NegotiationStep:
    """Buyer-side mirror of ``escrow_shape_guard``."""
    their_proposal = _peer_proposal(history)
    if not isinstance(their_proposal, dict):
        return None, context

    pinned = context.our_escrow_proposal
    if not isinstance(pinned, dict):
        return None, context
    pinned_selection = pinned.get("settlement_selection")
    their_selection = their_proposal.get("settlement_selection")
    if pinned_selection is not None or their_selection is not None:
        if _normalize_exact_value(pinned_selection) != _normalize_exact_value(
            their_selection
        ):
            return (
                NegotiationDecision(
                    action="reject",
                    reason="settlement_selection_changed",
                ),
                context,
            )

    if pinned.get("chain_name") != their_proposal.get("chain_name"):
        return (
            NegotiationDecision(
                action="reject",
                reason=(
                    f"chain_name_changed:{pinned.get('chain_name')!r}"
                    f"->{their_proposal.get('chain_name')!r}"
                ),
            ),
            context,
        )
    pinned_addr = (pinned.get("escrow_address") or "").lower()
    their_addr = (their_proposal.get("escrow_address") or "").lower()
    if pinned_addr and their_addr and pinned_addr != their_addr:
        return (
            NegotiationDecision(
                action="reject",
                reason=(
                    f"escrow_address_changed:{pinned.get('escrow_address')!r}"
                    f"->{their_proposal.get('escrow_address')!r}"
                ),
            ),
            context,
        )
    if (
        pinned.get("expiration_unix") is not None
        and their_proposal.get("expiration_unix") is not None
        and int(pinned["expiration_unix"]) != int(their_proposal["expiration_unix"])
    ):
        return (
            NegotiationDecision(
                action="reject",
                reason=(
                    f"expiration_unix_changed:{pinned['expiration_unix']}"
                    f"->{their_proposal['expiration_unix']}"
                ),
            ),
            context,
        )

    pinned_fields = pinned.get("fields") or {}
    their_fields = their_proposal.get("fields") or {}
    for key, pinned_value in pinned_fields.items():
        if key == "amount":
            continue
        their_value = their_fields.get(key) if isinstance(their_fields, dict) else None
        if _normalize_escrow_field(pinned_value) != _normalize_escrow_field(
            their_value
        ):
            return (
                NegotiationDecision(
                    action="reject",
                    reason=(
                        f"escrow_field_changed:{key!r}:{pinned_value!r}"
                        f"->{their_value!r}"
                    ),
                ),
                context,
            )
    try:
        pinned_demand = _normalize_selected_demand(pinned)
        their_demand = _normalize_selected_demand(their_proposal)
    except ValueError as exc:
        return (
            NegotiationDecision(
                action="reject",
                reason=f"invalid_selected_demand:{exc}",
            ),
            context,
        )
    if pinned_demand != their_demand:
        return (
            NegotiationDecision(
                action="reject",
                reason=f"demand_changed:{pinned_demand!r}->{their_demand!r}",
            ),
            context,
        )
    return None, context


__all__ = [
    "amount_from_proposal",
    "set_proposal_amount",
    "escrow_contract_unpinned",
    "is_escrow_proposal",
    "pinned_proposal",
    "selected_settlement_artifact",
    "NegotiationAmountError",
    "format_wire_amount",
    "parse_wire_amount",
    "accept_exact_listing_middleware",
    "amount_bisection_middleware",
    "bisection_middleware",
    "buyer_counter_guard",
    "buyer_escrow_shape_guard",
    "escrow_shape_guard",
    "EscrowShapeMatch",
    "match_escrow_shape",
    "match_accepted_escrow_entry",
    "settlement_option_counterpart",
    "escrow_shape_uses_scalar_amount",
    "make_escrow_kind_dispatch_middleware",
    "our_first_proposal",
    "our_previous_counters",
    "proposal_escrow_kind",
    "option_uses_scalar_amount",
    "proposal_uses_scalar_amount",
    "their_proposed_amount",
]


def _backfill_market_policy_compat_exports() -> None:
    import market_policy.negotiation_middleware as compat

    for name in __all__:
        setattr(compat, name, globals()[name])


_backfill_market_policy_compat_exports()
