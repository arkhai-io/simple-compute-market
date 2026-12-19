"""Errors raised by the Arkhai payments client and mandate checks."""

from __future__ import annotations


class PaymentsError(Exception):
    """Base class for errors safe to handle at a payments boundary."""


class MandatePolicyError(PaymentsError, ValueError):
    """The proposed mandate does not satisfy the accepted payment policy."""


class PaymentsAPIError(PaymentsError):
    """An HTTP error returned by the payments service."""

    def __init__(self, status_code: int, code: str) -> None:
        self.status_code = status_code
        self.code = code
        super().__init__(f"payments service returned {status_code}: {code}")


class PaymentApprovalInsufficientFunds(PaymentsAPIError):
    """The payer must fund its account before approving the initial reservation."""

    def __init__(self) -> None:
        super().__init__(409, "insufficient_funds")

    def __str__(self) -> str:
        return ("payment approval refused (insufficient_funds): payer balance cannot cover "
                "the initial reservation; fund the payer account and retry approval")


class PaymentsTransportError(PaymentsError):
    """The service could not be reached or its response could not be read."""


class PaymentsProtocolError(PaymentsError):
    """The service response did not match the published wire contract."""


class PaymentsPollTimeout(PaymentsError, TimeoutError):
    """No transaction appeared before the requested polling deadline."""

    def __init__(self, transaction: str) -> None:
        self.transaction = transaction
        super().__init__(f"timed out waiting for transaction {transaction}")


class PaymentsUnavailable(PaymentsError):
    """The payments service could not complete a call that a retry may complete."""


class PaymentsIntegrationFault(PaymentsError):
    """A payments answer the integration, not the counterparty, must explain.

    Carried by a refusal, as its ``fault``, when an answer was not the kind the
    kit's port reads, or a signed statement did not verify against each party's
    own derivation, so an operator can tell a fault in the integration from a
    service that is down.
    """


class PaymentsFeeQuoteUnavailable(PaymentsUnavailable):
    """No verified fee quote could be obtained for an acceptance.

    Retryable: the acceptance records nothing, and a later acceptance obtains a
    quote again. ``fault`` is set when the answer was not a verified quote.
    """

    code = "payments_fee_quote_unavailable"

    def __init__(self, reason: str, *, fault: PaymentsIntegrationFault | None = None) -> None:
        self.reason = reason
        self.fault = fault
        super().__init__(f"{self.code}: {reason}")


class ReceiptVerificationError(PaymentsError, ValueError):
    """A service receipt does not prove the accepted Agreement and mandate."""


class PaymentApprovalDeclined(PaymentsError):
    """The buyer declined a mandate that otherwise passed every check."""


class PaymentsBlocked(PaymentsError):
    """A payments call failed in a way only the seller's operator can repair.

    Authentication, authorization, missing configuration, and responses outside
    the published contract are not transient: retrying cannot succeed until the
    integration is fixed.
    """
