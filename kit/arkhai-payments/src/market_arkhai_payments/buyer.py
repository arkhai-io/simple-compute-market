"""Buyer-side approval of a seller-derived mandate.

The buyer re-derives the mandate from the exact accepted Agreement bytes under its
own trusted policy and approves only an identical one. It never deposits the
Agreement on the seller's behalf; attachment at approval is the buyer's own policy.

An approval is prepared once, as the exact request for the configured payments
service, and handed to the caller to record before it is first sent. Every send,
a retry or a resume included, sends that recorded request, so the service
answers from one operation.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any

from market_core.schemas import Agreement
from market_settlement_runtime.buyer_terms import BuyerTermsPolicy
from market_settlement_runtime.rate_publication import default_buyer_refusal, default_buyer_refused_terms
from pydantic import ValidationError
from market_deal_lifecycle.terms import TermContext

from market_arkhai_payments.agreement import (
    PaymentSettlementData,
    agreement_from_bytes,
    mandate_policy_for_agreement,
    selected_payment_option,
)
from market_arkhai_payments.client import (
    PaymentsClient, PreparedApproval, ServiceAuthority, prepare_approval, service_origin,
)
from market_arkhai_payments.errors import (
    MandatePolicyError,
    PaymentApprovalDeclined, PaymentApprovalInsufficientFunds, PaymentsAPIError,
    PaymentsAuthorityMismatch, PaymentsTransportError, ReceiptVerificationError,
)
from market_arkhai_payments.mandates import SUPPORTED_PARTIAL_PERIODS, check
from market_arkhai_payments.models import AccountId, Mandate
from market_arkhai_payments.receipts import verify_receipt, verify_snapshot
from market_arkhai_payments.seller import ClientForOwner
from market_arkhai_payments.settlement_config import (
    ARKHAI_PAYMENTS_MECHANISM,
    ArkhaiPaymentsConfig,
    ArkhaiPaymentsConfigurationError,
    payments_client_for_owner,
)

ConfirmPayment = Callable[[Mandate, str], bool]
#: Called with the prepared request before its first send; a caller records it
#: there, so a resume can send it again.
RecordApproval = Callable[[PreparedApproval], None]
#: Sends of one prepared request within one call, the first included, while the
#: service's answer is unknown.
APPROVAL_SEND_ATTEMPTS = 3


def approvable_terms(context: TermContext) -> TermContext:
    """A buyer's payments term context, with the terms this helper can take.

    It approves a rate part that a stop ends, each mandate encoding the stop
    entries and term end its Agreement's partial-period treatments name, so a
    buyer selects exactly the options whose mandate it can re-derive and approve.
    """
    if context.mechanism != ARKHAI_PAYMENTS_MECHANISM:
        raise ValueError(f"{context.mechanism} is not {ARKHAI_PAYMENTS_MECHANISM}")
    return replace(
        context, has_stoppable_part=True, supported_partial_periods=SUPPORTED_PARTIAL_PERIODS,
    )


class PaymentApproval:
    """Approve accepted payment mandates from one buyer Arkhai account."""

    def __init__(
        self,
        config: ArkhaiPaymentsConfig,
        payer_account: str,
        *,
        client_for_owner: ClientForOwner | None = None,
        terms_policy: BuyerTermsPolicy | None = None,
    ) -> None:
        if (
            config.fee_bps is None
            or config.service_identity is None
        ):
            raise ArkhaiPaymentsConfigurationError(
                "payments fee policy and service identity are required"
            )
        self.config = config
        self.terms_policy = terms_policy
        self.payer_account = AccountId.model_validate(payer_account).root
        self._client_for_owner: ClientForOwner = client_for_owner or (
            lambda owner: payments_client_for_owner(config, owner)
        )

    def check(
        self,
        agreement_bytes: bytes | str,
        settlement_data: Any,
    ) -> tuple[dict[str, Any], PaymentSettlementData]:
        """Validate the seller's artifacts against the Agreement and this buyer's policy.

        That the Agreement selected the advertised option is established when the
        buyer accepts the negotiation, for every mechanism; this checks only the
        payment-specific facts.
        """

        agreement = agreement_from_bytes(agreement_bytes)
        try:
            Agreement.model_validate(agreement)
        except ValidationError as exc:
            raise MandatePolicyError("accepted Agreement is malformed") from exc
        selected_payment_option(agreement)
        data = PaymentSettlementData.parse(settlement_data)
        policy = mandate_policy_for_agreement(
            agreement, self.config, expected_payer=self.payer_account
        )
        check(data.mandate, agreement, policy)
        if policy.option.period is not None:
            # Approval refuses the terms a default buyer refuses, less the ones
            # this buyer's run waived. The dispute authority was ranked against
            # the listing's registry at selection, which approval cannot see, and
            # the mandate check above already binds it to the accepted option.
            waivers = self.terms_policy.waivers if self.terms_policy is not None else frozenset()
            refused = [
                term for term in default_buyer_refused_terms(policy.lifecycle, has_adapter=True)
                if term not in waivers
            ]
            if refused:
                raise MandatePolicyError("; ".join(default_buyer_refusal(term) for term in refused))
        return agreement, data

    @property
    def authority(self) -> ServiceAuthority:
        """The configured payments service: its origin, its identity and its mode."""

        if self.config.service_url is None:
            raise ArkhaiPaymentsConfigurationError("payments service_url is not configured")
        return ServiceAuthority(
            origin=service_origin(self.config.service_url),
            service_identity=self.config.service_identity,
            livemode=self.config.livemode,
        )

    def approve(
        self,
        agreement_bytes: bytes | str,
        settlement_data: Any,
        *,
        confirm: ConfirmPayment | None = None,
        record: RecordApproval | None = None,
        timeout: float = 300.0,
        interval: float = 1.0,
    ) -> str:
        """Approve an identical mandate, then wait for its verified receipt; return its ID.

        The request is prepared for the configured service and given to
        ``record`` before the first send; a send whose answer is lost is retried
        with that same request.
        """

        agreement, data = self.check(agreement_bytes, settlement_data)
        if confirm is not None and not confirm(data.mandate, data.transaction_id):
            raise PaymentApprovalDeclined("buyer declined payment approval")
        attachment = agreement if self.config.attach_agreement else None
        prepared = prepare_approval(data.mandate, agreement=attachment, authority=self.authority)
        if record is not None:
            record(prepared)
        with self._client_for_owner(self.payer_account) as client:
            return self._send(client, prepared, agreement, data, timeout=timeout, interval=interval)

    def resend(
        self,
        prepared: PreparedApproval,
        agreement_bytes: bytes | str,
        settlement_data: Any,
        *,
        timeout: float = 300.0,
        interval: float = 1.0,
    ) -> str:
        """Send a recorded approval request again, exactly, to the service it was prepared for.

        Nothing is rebuilt or re-derived under the current configuration: the
        service answers from the original operation. A configured service other
        than the recorded one is refused before anything is sent: the origin and
        the mode match exactly, and the recorded identity must still be one of the
        configured receipt identities, a retiring one included, so a receipt-key
        switch does not strand a recorded approval. The mandate must be the one
        the accepted Agreement binds. The receipt and
        snapshot are verified against the settlement data the run accepted.
        """

        trusted = tuple(item.identity for item in self.config.receipt_trust)
        if not self.authority.admits(prepared.authority, trusted):
            raise PaymentsAuthorityMismatch(prepared.authority.describe(), self.authority.describe())
        agreement = agreement_from_bytes(agreement_bytes)
        data = PaymentSettlementData.parse(settlement_data)
        if (
            prepared.transaction_id != data.transaction_id
            or prepared.request.mandate != data.mandate
        ):
            raise MandatePolicyError("the recorded approval request is not for the accepted mandate")
        # The accepted Agreement binds the mandate, under the fee it was accepted
        # with, whatever the configuration says now.
        data.require_bound_to(agreement)
        with self._client_for_owner(self.payer_account) as client:
            return self._send(client, prepared, agreement, data, timeout=timeout, interval=interval)

    def _send(
        self,
        client: PaymentsClient,
        prepared: PreparedApproval,
        agreement: Mapping[str, Any],
        data: PaymentSettlementData,
        *,
        timeout: float,
        interval: float,
    ) -> str:
        for attempt in range(1, APPROVAL_SEND_ATTEMPTS + 1):
            try:
                approved = client.send_prepared(prepared)
                break
            except PaymentsTransportError:
                if attempt == APPROVAL_SEND_ATTEMPTS:
                    raise
            except PaymentsAPIError as exc:
                if exc.status_code == 409 and exc.code == "insufficient_funds":
                    raise PaymentApprovalInsufficientFunds() from exc
                raise
        self._require_proof(approved, agreement, data, "approval")
        snapshot = client.poll(data.transaction_id, timeout=timeout, interval=interval)
        if not verify_snapshot(
            snapshot, self.config.receipt_trust, mandate=data.mandate,
            agreement_json=dict(agreement), livemode=self.config.livemode,
        ):
            raise ReceiptVerificationError("payments transaction receipt/snapshot does not prove the accepted Agreement")
        return data.transaction_id

    def _require_proof(
        self,
        receipt: Any,
        agreement: Mapping[str, Any],
        data: PaymentSettlementData,
        label: str,
    ) -> None:
        assert self.config.service_identity is not None
        if not verify_receipt(
            receipt,
            self.config.receipt_trust,
            mandate=data.mandate,
            agreement_json=dict(agreement),
            livemode=self.config.livemode,
        ):
            raise ReceiptVerificationError(
                f"payments {label} receipt does not prove the accepted Agreement"
            )


__all__ = ["APPROVAL_SEND_ATTEMPTS", "ConfirmPayment", "PaymentApproval", "RecordApproval"]
