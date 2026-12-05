"""The buyer's payer selection, mandate approval, and seller-settlement trigger for Arkhai payments."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from typing import Any

from arkhai_api_buying.credentials import error_text
from arkhai_api_buying.disputes import buyer_dispute_authorities
from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.orchestration import (
    make_publisher_trust_resolver,
    submit_settlement_request,
    wait_for_settlement,
)
from core_buyer.orchestrator import BuyConfig, BuyResult, NegotiationResult
from market_arkhai_payments import (
    ARKHAI_PAYMENTS_CONFIG_KEY,
    ARKHAI_PAYMENTS_MECHANISM,
    PaymentApproval,
    PaymentApprovalDeclined,
)
from market_arkhai_payments.models import AccountId
from market_arkhai_payments.settlement_config import validate_payment_lifecycle
from market_config.config_loader import load_user_config
from market_core.schemas import Agreement, SettlementOption, SettlementSelection
from market_settlement_runtime import SettlementConfig


def validate_payer_account(value: Any) -> str:
    return AccountId.model_validate(value).root


def configured_payer_account(
    section: str, load_config: Callable[[], Mapping[str, Any]] | None = None,
) -> str:
    """Resolve the buyer account from its ``[<section>]`` table, independently of payment-service policy."""
    settings = (load_config or load_user_config)().get(section, {})
    if not isinstance(settings, Mapping):
        raise ValueError(f"[{section}] must be a table")
    return validate_payer_account(settings.get("payer_account"))


def payment_selection_for_listing(
    policy: Any,
    listing: Mapping[str, Any],
    *,
    expiration_unix: int,
    payer_account: str | None,
    prefer_payment: bool = False,
) -> SettlementSelection | None:
    """Return a selected payment option carrying the buyer's Arkhai account."""
    config = policy.config.mechanism_config(ARKHAI_PAYMENTS_CONFIG_KEY)
    if config is None or not getattr(config, "enabled", False):
        return None
    if prefer_payment:
        candidate = next(
            (
                option
                for registration, option in policy.compatible_options(
                    listing.get("settlement_options") or (), listing=listing,
                )
                if registration.mechanism_id == ARKHAI_PAYMENTS_MECHANISM
            ),
            None,
        )
        if candidate is None:
            return None
        mechanism = candidate.settlement_schema
        option_id = candidate.option_id
    else:
        selected = policy.select(listing, expiration_unix=expiration_unix)
        if (
            selected is None
            or selected.selection.settlement_schema != ARKHAI_PAYMENTS_MECHANISM
        ):
            return None
        mechanism = selected.selection.settlement_schema
        option_id = selected.selection.option_id
    return SettlementSelection(
        option_id=option_id,
        settlement={
            "schema": mechanism,
            "payer_account": validate_payer_account(payer_account),
        },
        expiration_unix=expiration_unix,
    )


def serviceable_payments_config(settlement_config: SettlementConfig) -> Any:
    """The payments section an accepted payment completes under.

    Enablement gates only the selection of new deals: a payment accepted while
    the section was enabled still completes after it is disabled, so only an
    absent section is refused. See openspec/specs/settlement-configuration/spec.md,
    "Recovery follows the accepted settlement option".
    """
    config = settlement_config.mechanism_config(ARKHAI_PAYMENTS_CONFIG_KEY)
    if config is None:
        raise ValueError("buyer Arkhai payments is not configured")
    return config


def settlement_submitted_event(
    negotiation_id: str, settlement_ref: str, response: Any
) -> dict[str, Any]:
    """The public fields of a submit response a progress observer receives.

    A settled response carries the delivered credential, which stays with the
    caller; observers see its status only, as polls do.
    """
    status = response.get("status") if isinstance(response, dict) else None
    return {
        "escrow_uid": negotiation_id,
        "settlement_ref": settlement_ref,
        "body": {"status": status},
    }


def settle_payment(
    *,
    seller_url: str,
    listing: Mapping[str, Any],
    negotiation_id: str,
    buyer: ResolvedBuyerIdentity,
    buy_config: BuyConfig,
    settlement_config: SettlementConfig,
    payer_account: str,
    dispute_interfaces: frozenset[str],
    agreement: Mapping[str, Any],
    agreement_bytes: str,
    settlement_selection: Mapping[str, Any] | SettlementSelection | None,
    settlement_data: Mapping[str, Any] | None,
    poll_interval: float,
    total_timeout: float,
    on_event: Callable[[str, dict[str, Any]], None],
    confirm_payment: Callable[[Any, str], bool] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Approve the seller mandate, then ask the seller to provision from its own poll."""
    if settlement_selection is None:
        raise ValueError("buyer settlement selection is missing for payment approval")
    selected = None
    if settlement_selection is not None:
        selected = SettlementSelection.model_validate(settlement_selection)
        if selected.settlement_schema != ARKHAI_PAYMENTS_MECHANISM:
            raise ValueError("accepted settlement selection is not an Arkhai payment")
    if not agreement_bytes:
        raise ValueError("accepted Agreement bytes are required for payment settlement")
    try:
        raw_agreement = base64.b64decode(agreement_bytes, validate=True)
        agreement_json = json.loads(raw_agreement)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("accepted Agreement bytes are malformed") from exc
    if not isinstance(agreement_json, dict):
        raise ValueError("accepted Agreement bytes must contain a JSON object")
    parsed_agreement = Agreement.model_validate(agreement_json)
    if parsed_agreement.model_dump(mode="json", exclude_none=True) != dict(agreement):
        raise ValueError("accepted Agreement differs from its preserved bytes")
    if selected is None:
        raise ValueError("buyer settlement selection is missing for payment approval")
    if parsed_agreement.listing_id != str(listing.get("listing_id") or ""):
        raise ValueError("accepted Agreement belongs to a different listing")
    raw_options = listing.get("settlement_options")
    if isinstance(raw_options, (list, tuple)):
        advertised_value = next(
            (
                option
                for option in raw_options
                if isinstance(option, Mapping)
                and option.get("option_id") == selected.option_id
            ),
            None,
        )
    else:
        advertised_value = (
            parsed_agreement.settlement.model_dump(mode="json", exclude_none=True)
            if parsed_agreement.settlement is not None
            else None
        )
    if advertised_value is None:
        raise ValueError(
            "selected payment option is unavailable in the trusted listing or accepted Agreement"
        )
    advertised = SettlementOption.model_validate(advertised_value)
    if (
        parsed_agreement.settlement != advertised
        or selected.settlement_schema != advertised.settlement_schema
    ):
        raise ValueError("accepted Agreement differs from the selected listing option")
    if selected is not None and dict(selected.settlement_params or {}) != dict(
        parsed_agreement.settlement_params or {}
    ):
        raise ValueError(
            "accepted Agreement settlement params differ from the buyer selection"
        )

    config = serviceable_payments_config(settlement_config)
    registry = str(listing.get("source_registry_url") or "").rstrip("/")
    by_registry = buyer_dispute_authorities(load_user_config(), buyer, (registry,) if registry else ())
    validate_payment_lifecycle(
        advertised, authorities=by_registry.get(registry, by_registry.get("", ())),
        dispute_interfaces=dispute_interfaces,
    )
    # The kit re-derives the mandate under this buyer's policy, checks the
    # seller's transaction ID, attaches only under the buyer's own
    # attach_agreement, and verifies every receipt. Acceptance already bound
    # the Agreement to the advertised option.
    expected_transaction = PaymentApproval(config, payer_account).approve(
        raw_agreement,
        settlement_data,
        confirm=confirm_payment,
        timeout=total_timeout,
        interval=poll_interval,
    )

    on_event(
        "payment_approved",
        {
            "settlement_ref": expected_transaction,
            "transaction_id": expected_transaction,
        },
    )
    resolve_seller_principals = make_publisher_trust_resolver(
        config=buy_config,
        listing=dict(listing),
        on_update=on_event,
    )
    response = submit_settlement_request(
        seller_url=seller_url,
        escrow_uid=negotiation_id,
        payload={
            "negotiation_id": negotiation_id,
        },
        principal=buyer.principal,
        signer=buyer.signer,
        resolve_seller_principals=resolve_seller_principals,
    )
    on_event(
        "settlement_submitted",
        settlement_submitted_event(negotiation_id, expected_transaction, response),
    )
    final = wait_for_settlement(
        seller_url=seller_url,
        escrow_uid=negotiation_id,
        principal=buyer.principal,
        signer=buyer.signer,
        poll_interval=poll_interval,
        total_timeout=total_timeout,
        on_poll=lambda attempt, body: on_event(
            "settlement_poll",
            {
                "attempt": attempt,
                "settlement_ref": expected_transaction,
                "body": body,
            },
        ),
        resolve_seller_principals=resolve_seller_principals,
    )
    return expected_transaction, final


def settle_negotiation(
    *,
    negotiation: NegotiationResult,
    buyer: ResolvedBuyerIdentity,
    buy_config: BuyConfig,
    settlement_config: SettlementConfig,
    payer_account: str,
    dispute_interfaces: frozenset[str],
    poll_interval: float,
    total_timeout: float,
    on_event: Callable[[str, dict[str, Any]], None],
    confirm_payment: Callable[[Any, str], bool] | None = None,
) -> BuyResult:
    """Settle an agreed payment-backed negotiation."""
    outcome = negotiation.outcome
    match = negotiation.match or {}
    if outcome is None or outcome.agreement is None or outcome.negotiation_id is None:
        return BuyResult(
            status="exited",
            reason="accepted payment Agreement is missing",
            attempts=negotiation.attempts,
        )
    try:
        txid, final = settle_payment(
            seller_url=str(
                match.get("storefront_url")
                or match.get("seller")
                or match.get("seller_url")
                or ""
            ),
            listing=match,
            negotiation_id=outcome.negotiation_id,
            buyer=buyer,
            buy_config=buy_config,
            settlement_config=settlement_config,
            payer_account=payer_account,
            dispute_interfaces=dispute_interfaces,
            agreement=outcome.agreement.model_dump(mode="json", exclude_none=True),
            agreement_bytes=outcome.agreement_bytes or "",
            settlement_selection=outcome.settlement_selection,
            settlement_data=outcome.settlement_data,
            poll_interval=poll_interval,
            total_timeout=total_timeout,
            on_event=on_event,
            confirm_payment=confirm_payment,
        )
    except PaymentApprovalDeclined as exc:
        on_event("payment_approval_declined", {"error": error_text(exc)})
        return BuyResult(
            status="exited",
            negotiation_id=outcome.negotiation_id,
            seller_url=match.get("storefront_url")
            or match.get("seller")
            or match.get("seller_url"),
            agreed_amount=outcome.agreed_amount,
            reason=error_text(exc),
            rounds=outcome.rounds,
            attempts=negotiation.attempts,
        )
    except Exception as exc:
        on_event("settlement_failed", {"error": error_text(exc)})
        return BuyResult(
            status="failed",
            negotiation_id=outcome.negotiation_id,
            seller_url=match.get("storefront_url")
            or match.get("seller")
            or match.get("seller_url"),
            agreed_amount=outcome.agreed_amount,
            reason=error_text(exc),
            rounds=outcome.rounds,
            attempts=negotiation.attempts,
        )
    return BuyResult(
        status=str(final.get("status") or "unknown"),
        negotiation_id=outcome.negotiation_id,
        seller_url=match.get("storefront_url")
        or match.get("seller")
        or match.get("seller_url"),
        agreed_amount=outcome.agreed_amount,
        settlement_ref=txid,
        fulfillment_uid=final.get("fulfillment_uid"),
        connection_details=final.get("connection_details"),
        tenant_credentials=final.get("tenant_credentials"),
        reason=final.get("reason"),
        rounds=outcome.rounds,
        attempts=negotiation.attempts,
    )


__all__ = [
    "configured_payer_account",
    "payment_selection_for_listing",
    "settle_negotiation",
    "serviceable_payments_config",
    "settle_payment",
    "settlement_submitted_event",
    "validate_payer_account",
]
