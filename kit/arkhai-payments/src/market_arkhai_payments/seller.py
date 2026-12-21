"""Seller-side payment settlement: acceptance data, receipt checks, deposit, reversal.

A storefront maps these outcomes to its own responses; nothing here knows HTTP. The
seller never polls inside a request: each check is one read of the transaction, and
the buyer's settlement retries are the polling loop.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from market_deal_lifecycle.operations import OperationKeys
from market_settlement_runtime.rate_servicing import RateServicing
from market_deal_lifecycle_contracts.models import Accepted, LifecycleCommand, Pending, Rejected, Unknown

from market_arkhai_payments.adapter import PaymentAdapter, pinned_snapshot_verifier
from market_arkhai_payments.agreement import (
    PaymentSettlementData,
    agreement_from_bytes,
    selected_payment_option,
)
from market_arkhai_payments.client import PaymentsClient
from market_arkhai_payments.errors import (
    PaymentsAPIError,
    PaymentsBlocked,
    PaymentsError,
    PaymentsFeeQuoteUnavailable,
    PaymentsIntegrationFault,
    PaymentsTransportError,
    PaymentsUnavailable,
)
from market_arkhai_payments.fee_quotes import (
    FeeQuotePort,
    FeeQuoteRefused,
    VerifiedFeeQuote,
    fee_quote_request,
    parse_fee_quote_answer,
    verify_fee_quote,
)
from market_arkhai_payments.models import SignedReceipt, StoredEvent
from market_arkhai_payments.quote_store import FeeQuoteConflict, SQLiteFeeQuoteStore
from market_arkhai_payments.receipts import SnapshotVerifier, verify_receipt
from market_arkhai_payments.settlement_config import (
    ArkhaiPaymentsConfig,
    ArkhaiPaymentsConfigurationError,
    payments_client_for_owner,
)

ClientForOwner = Callable[[str], PaymentsClient]

# Service codes meaning the transaction exists but no held funds remain to reverse.
_NOTHING_TO_REVERSE = frozenset({"hold_matured", "hold_not_reversible", "insufficient_held_funds"})
# Service codes for failures a retry may clear.
_TRANSIENT_CODES = frozenset({"ledger_unavailable", "account_directory_unavailable", "internal_error"})


def _transient(exc: Exception) -> bool:
    """Whether a failed payments call may succeed if simply retried.

    Transport failures, rate limiting, server errors, and the service's own
    availability codes are transient. Authentication, authorization, missing
    configuration, and responses outside the published contract are not.
    """

    if isinstance(exc, PaymentsTransportError):
        return True
    if isinstance(exc, PaymentsAPIError):
        return (
            exc.status_code == 429
            or exc.status_code >= 500
            or exc.code in _TRANSIENT_CODES
        )
    return False


def _reason(exc: Exception) -> str:
    if isinstance(exc, PaymentsAPIError):
        return f"payments service returned {exc.code}"
    return str(exc)


#: How many times the seller sends one quote request whose outcome stays
#: unknown, such as a response lost in transit, before refusing the acceptance.
#: Each send is the identical request, which the payments service answers with
#: the quote first issued, so a repeat never obtains a second quote.
FEE_QUOTE_ATTEMPTS = 3


@dataclass(frozen=True, slots=True)
class PreparedPayment:
    """A paid acceptance's verified quote and the settlement data derived with its fee."""

    quote: VerifiedFeeQuote
    settlement_data: PaymentSettlementData


def _create_fee_quote(quotes: FeeQuotePort, payee: str, request: Mapping[str, Any]) -> bytes:
    unknown: PaymentsTransportError | None = None
    for _ in range(FEE_QUOTE_ATTEMPTS):
        try:
            return quotes.create(payee, request)
        except PaymentsTransportError as exc:
            unknown = exc
    raise PaymentsFeeQuoteUnavailable(
        f"the payments service did not answer the fee quote request: {unknown}"
    ) from unknown


@dataclass(frozen=True, slots=True)
class ReceiptPending:
    """The service has no transaction for the mandate yet; retrying may verify it."""

    transaction_id: str


@dataclass(frozen=True, slots=True)
class ReceiptVerified:
    """A service-signed receipt proves the exact Agreement and mandate."""

    transaction_id: str
    receipt: SignedReceipt


@dataclass(frozen=True, slots=True)
class ReceiptInvalid:
    """A receipt exists but does not prove the Agreement.

    The buyer cannot cause this: the transaction ID hashes a mandate the seller
    derived. It indicates a stale trust pin, a service fault, or tampering, so a
    storefront records nothing and refuses without inviting a retry.
    """

    transaction_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class ReceiptUnavailable:
    """The service was unreachable or reported a transient failure; retrying may verify it."""

    transaction_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class ReceiptBlocked:
    """The check failed in a way only the seller's operator can repair."""

    transaction_id: str
    reason: str


ReceiptOutcome = (
    ReceiptPending | ReceiptVerified | ReceiptInvalid | ReceiptUnavailable | ReceiptBlocked
)


@dataclass(frozen=True, slots=True)
class Refunded:
    """Every held part is reversed; ``event`` is absent when an earlier call reversed it."""

    transaction_id: str
    event: StoredEvent | None


@dataclass(frozen=True, slots=True)
class NotPaid:
    """No verified payment exists to reverse."""

    transaction_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class NothingToReverse:
    """The payment exists but its hold has matured or was already reversed."""

    transaction_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class RefundUnavailable:
    """The reversal hit a transient failure; retrying may complete it."""

    transaction_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class RefundBlocked:
    """The reversal failed in a way only the seller's operator can repair."""

    transaction_id: str
    reason: str


RefundOutcome = Refunded | NotPaid | NothingToReverse | RefundUnavailable | RefundBlocked


class PaymentSellerStage:
    """One seller's payment settlement operations under its trusted policy.

    Construction needs only what servicing an accepted deal needs: the service
    URL and the pinned receipt identity. Deriving settlement data for a new
    acceptance additionally needs the fee policy and dispute authority, which
    publication readiness guarantees before any option is published.
    """

    def __init__(
        self,
        config: ArkhaiPaymentsConfig,
        *,
        client_for_owner: ClientForOwner | None = None,
        rate_servicing: RateServicing | None = None,
        snapshot_verifier: Callable[[Mapping[str, Any], PaymentSettlementData], SnapshotVerifier] | None = None,
    ) -> None:
        if config.service_url is None or config.service_identity is None:
            raise ArkhaiPaymentsConfigurationError(
                "payments service URL and receipt identity are required for servicing"
            )
        self.config = config
        self.rate_servicing = rate_servicing or RateServicing()
        self._snapshot_verifier = snapshot_verifier or self._verifier_for
        self._client_for_owner: ClientForOwner = client_for_owner or (
            lambda owner: payments_client_for_owner(config, owner)
        )

    def _verifier_for(
        self, agreement: Mapping[str, Any], data: PaymentSettlementData,
    ) -> SnapshotVerifier:
        return pinned_snapshot_verifier(agreement, data, self.config)

    def settlement_data(self, agreement: Mapping[str, Any]) -> PaymentSettlementData:
        """Derive the acceptance artifact returned to the buyer and stored with the thread."""

        return PaymentSettlementData.for_agreement(agreement, self.config, rate_servicing=self.rate_servicing)

    async def prepare_acceptance(
        self,
        agreement: Mapping[str, Any],
        *,
        negotiation_id: str,
        quotes: FeeQuotePort,
        store: SQLiteFeeQuoteStore,
    ) -> PreparedPayment:
        """Obtain, verify and record the fee quote for an accepted Agreement.

        Derives the mandate's pre-fee terms from the Agreement, attesting its
        acceptance instant, ``floor(accepted_at)``, and its option's approval
        term; creates the quote as the payee off the event loop, repeating the
        identical request while its outcome is unknown, within
        :data:`FEE_QUOTE_ATTEMPTS`; derives the mandate with the quote's fee and
        verifies the quote against it; and records the verified quote before
        answering, so the acceptance that follows always has its quote. The
        payee is this storefront's account by derivation: the mandate pays the
        selected option's payee account, and the quote's terms hash binds the
        quote to that mandate, so no separate account check can differ.

        Refuses with the retryable ``PaymentsFeeQuoteUnavailable`` and records
        nothing when no verified quote is obtained; an answer that is not a
        quote, or a quote that does not verify, also carries a
        ``PaymentsIntegrationFault``. No fee is ever taken from configuration.
        """

        option = selected_payment_option(agreement)
        unquoted = PaymentSettlementData.with_fee(
            agreement, fee_bps=0, rate_servicing=self.rate_servicing
        ).mandate
        term_seconds = option.approval_seconds
        # The mandate's approval deadline is floor(accepted_at) plus the
        # option's approval term, so the attested instant is read back from it
        # rather than parsed again from the Agreement.
        at = unquoted.expires - term_seconds
        request = fee_quote_request(unquoted, at=at, term_seconds=term_seconds)
        try:
            body = await asyncio.to_thread(
                _create_fee_quote, quotes, option.payee_account, request
            )
        except PaymentsFeeQuoteUnavailable:
            raise
        except PaymentsError as exc:
            raise PaymentsFeeQuoteUnavailable(
                f"the payments service could not quote: {_reason(exc)}"
            ) from exc
        answer = parse_fee_quote_answer(body)
        if isinstance(answer, FeeQuoteRefused):
            raise _integration_fault(answer.reason)
        if answer.status != "active":
            raise _integration_fault(
                f"the payments service answered a new quote as {answer.status}"
            )
        data = PaymentSettlementData.with_fee(
            agreement, fee_bps=answer.signed.quote.fee.bps, rate_servicing=self.rate_servicing
        )
        verified = verify_fee_quote(
            answer,
            mandate=data.mandate,
            at=at,
            term_seconds=term_seconds,
            trusted=self.config.receipt_trust,
            livemode=self.config.livemode,
        )
        if isinstance(verified, FeeQuoteRefused):
            raise _integration_fault(verified.reason)
        try:
            await store.record(
                negotiation_id=negotiation_id,
                terms_hash=verified.terms_hash,
                transaction_id=verified.transaction_id,
                signed_quote=verified.signed_json,
                deadline=verified.deadline,
            )
        except FeeQuoteConflict:
            raise _integration_fault(
                "the payments service answered another quote for terms it already quoted"
            ) from None
        return PreparedPayment(quote=verified, settlement_data=data)

    def accepted(
        self, agreement_bytes: bytes | str, stored: Any
    ) -> tuple[dict[str, Any], PaymentSettlementData]:
        """Decode stored acceptance state and require the Agreement to derive it exactly."""

        agreement = agreement_from_bytes(agreement_bytes)
        data = PaymentSettlementData.parse(stored)
        data.require_bound_to(agreement)
        return agreement, data

    def receipt_matches(
        self,
        receipt: SignedReceipt | Mapping[str, Any],
        agreement: Mapping[str, Any],
        data: PaymentSettlementData,
    ) -> bool:
        assert self.config.service_identity is not None
        return verify_receipt(
            receipt,
            self.config.receipt_trust,
            mandate=data.mandate,
            agreement_json=dict(agreement),
            livemode=self.config.livemode,
        )

    def check_receipt_now(
        self, agreement: Mapping[str, Any], data: PaymentSettlementData
    ) -> ReceiptOutcome:
        txid = data.transaction_id
        try:
            owner = selected_payment_option(agreement).payee_account
            with self._client_for_owner(owner) as client:
                snapshot = client.get_transaction(txid)
        except PaymentsAPIError as exc:
            if exc.code == "transaction_not_found":
                return ReceiptPending(txid)
            if _transient(exc):
                return ReceiptUnavailable(txid, _reason(exc))
            return ReceiptBlocked(txid, _reason(exc))
        except (PaymentsError, ArkhaiPaymentsConfigurationError) as exc:
            if _transient(exc):
                return ReceiptUnavailable(txid, _reason(exc))
            return ReceiptBlocked(txid, _reason(exc))
        if snapshot.snapshot.transaction.root != txid:
            return ReceiptBlocked(txid, "payments service returned another transaction")
        assert self.config.service_identity is not None
        if not self._snapshot_verifier(agreement, data)(snapshot, 0):
            return ReceiptInvalid(txid, "payments snapshot does not prove the accepted Agreement")
        return ReceiptVerified(txid, snapshot.snapshot.receipt)

    async def check_receipt(
        self, agreement: Mapping[str, Any], data: PaymentSettlementData
    ) -> ReceiptOutcome:
        return await asyncio.to_thread(self.check_receipt_now, agreement, data)

    def deposit_now(self, agreement: Mapping[str, Any], data: PaymentSettlementData) -> None:
        """Attach the Agreement when the selected option advertises deposit.

        Runs after the receipt is recorded and before any delivery effect, so a
        seller never delivers without honoring a term the buyer may have filtered on.
        """

        option = selected_payment_option(agreement)
        if not option.deposit_agreement:
            return
        try:
            with self._client_for_owner(option.payee_account) as client:
                client.ensure_agreement_attached(data.transaction_id, dict(agreement), option)
        except (PaymentsError, ArkhaiPaymentsConfigurationError) as exc:
            if _transient(exc):
                raise PaymentsUnavailable("payments Agreement deposit is unavailable") from exc
            raise PaymentsBlocked(f"payments Agreement deposit failed: {_reason(exc)}") from exc

    async def deposit_if_advertised(
        self, agreement: Mapping[str, Any], data: PaymentSettlementData
    ) -> None:
        await asyncio.to_thread(self.deposit_now, agreement, data)

    def payment_adapter(
        self, agreement: Mapping[str, Any], data: PaymentSettlementData, *, minimum_sequence: int = 0,
    ) -> PaymentAdapter:
        """Bind the payee's lifecycle port without taking ownership of its watch cursor."""

        return PaymentAdapter(
            agreement, data, account=selected_payment_option(agreement).payee_account,
            client_for_owner=self._client_for_owner, verify_snapshot=self._snapshot_verifier(agreement, data),
            minimum_sequence=minimum_sequence, snapshot_freshness_seconds=self.config.snapshot_freshness_seconds,
        )

    def reverse_now(
        self, agreement: Mapping[str, Any], data: PaymentSettlementData,
    ) -> RefundOutcome:
        """Refund through voluntary per-part lifecycle reverses and verified reads.

        A lost answer leaves no local assertion that funds moved. The next call
        reads the authority, recovers the stable operation and finishes any
        remaining parts. Reconciliation uses the same accepted-deal path.
        """

        txid = data.transaction_id
        current = self.check_receipt_now(agreement, data)
        if isinstance(current, ReceiptPending):
            return NotPaid(txid, "no approved payment exists for this deal")
        if isinstance(current, ReceiptInvalid):
            return NotPaid(txid, current.reason)
        if isinstance(current, ReceiptUnavailable):
            return RefundUnavailable(txid, current.reason)
        if isinstance(current, ReceiptBlocked):
            return RefundBlocked(txid, current.reason)
        adapter = self.payment_adapter(agreement, data)
        try:
            before = adapter.snapshot_now().snapshot
            if all(part.status.value == "reversed" for part in before.parts):
                return Refunded(txid, None)
            event = None
            for part in before.parts:
                if int(part.held.root) == 0:
                    continue
                operation_key = f"refund-{txid}-{part.part}"
                keys = OperationKeys(adapter.negotiation_id, operation_key)
                request_id = keys.part_event(str(part.part), "reverse")
                prior = next((entry.root for entry in before.events
                              if isinstance(entry.root, StoredEvent)
                              and entry.root.account.root == adapter.account
                              and entry.root.requestId.root == request_id), None)
                amount = prior.event.amount.root if prior is not None and prior.event.amount else part.held.root
                command = LifecycleCommand(
                    negotiation_id=adapter.negotiation_id, kind="reverse", operation_key=operation_key,
                    payload={"part": str(part.part), "amount": amount},
                )
                outcome = adapter.submit_now(command, keys)
                if isinstance(outcome, Unknown):
                    return RefundUnavailable(txid, outcome.reason)
                if isinstance(outcome, Pending):
                    return NotPaid(txid, outcome.reason)
                if isinstance(outcome, Rejected):
                    if any(code in outcome.reason for code in _NOTHING_TO_REVERSE):
                        return NothingToReverse(txid, outcome.reason)
                    if any(code in outcome.reason for code in _TRANSIENT_CODES):
                        return RefundUnavailable(txid, outcome.reason)
                    return RefundBlocked(txid, outcome.reason)
                assert isinstance(outcome, Accepted)
                after = adapter.snapshot_now().snapshot
                event = next((entry.root for entry in after.events
                              if isinstance(entry.root, StoredEvent)
                              and entry.root.account.root == adapter.account
                              and entry.root.requestId.root == request_id), event)
            final = adapter.snapshot_now().snapshot
            if all(part.status.value == "reversed" for part in final.parts):
                return Refunded(txid, event)
            return NothingToReverse(txid, "not every payment part remains fully reversible")
        except (PaymentsError, ArkhaiPaymentsConfigurationError) as exc:
            if _transient(exc):
                return RefundUnavailable(txid, _reason(exc))
            return RefundBlocked(txid, _reason(exc))

    async def reverse(
        self, agreement: Mapping[str, Any], data: PaymentSettlementData
    ) -> RefundOutcome:
        return await asyncio.to_thread(self.reverse_now, agreement, data)


def servicing_stage(
    section: Any, *, client_for_owner: ClientForOwner | None = None,
    rate_servicing: RateServicing | None = None,
) -> PaymentSellerStage | None:
    """The seller stage for servicing accepted deals, whether or not publishing is enabled.

    A payments section carrying the service URL and receipt identity yields a
    stage even when the mechanism is disabled for new deals, so accepted deals
    keep settling and refunding. Without those fields there is nothing to
    service with, and the caller reports accepted deals as needing an operator.
    ``rate_servicing`` is the composition's declaration, the one its publication
    and acceptance doors read; without one the stage materializes no rate option.
    """

    if section is None:
        return None
    config = ArkhaiPaymentsConfig.model_validate(
        section.model_dump() if hasattr(section, "model_dump") else section
    )
    if config.service_url is None or config.service_identity is None:
        return None
    return PaymentSellerStage(config, client_for_owner=client_for_owner, rate_servicing=rate_servicing)


def _integration_fault(reason: str) -> PaymentsFeeQuoteUnavailable:
    return PaymentsFeeQuoteUnavailable(reason, fault=PaymentsIntegrationFault(reason))


__all__ = [
    "ClientForOwner",
    "FEE_QUOTE_ATTEMPTS",
    "NotPaid",
    "NothingToReverse",
    "PaymentSellerStage",
    "PreparedPayment",
    "ReceiptBlocked",
    "ReceiptInvalid",
    "ReceiptOutcome",
    "ReceiptPending",
    "ReceiptUnavailable",
    "ReceiptVerified",
    "RefundBlocked",
    "RefundOutcome",
    "RefundUnavailable",
    "Refunded",
    "servicing_stage",
]
