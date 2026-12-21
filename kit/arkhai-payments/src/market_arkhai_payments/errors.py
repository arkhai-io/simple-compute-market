"""Errors raised by the Arkhai payments client and mandate checks."""

from __future__ import annotations

#: The service's refusal of an operation key it already holds for another request.
KEY_REUSED_CODE = "request_id_reused"


class PaymentsError(Exception):
    """Base class for errors safe to handle at a payments boundary."""


class MandatePolicyError(PaymentsError, ValueError):
    """The proposed mandate does not satisfy the accepted payment policy."""


class RecordedApprovalMalformed(PaymentsError, ValueError):
    """A recorded approval request cannot be read back as the request it was.

    A resume that cannot read its recorded request must not approve anew: the
    service may already hold an operation under its key.
    """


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


class PaymentsApprovalKeyConflict(PaymentsAPIError):
    """The service holds this approval's operation key for another request.

    A prepared request is sent unchanged under its key, so the service should
    never meet this; it is reported and never answered by sending under another
    key, which would start a second operation.
    """

    def __init__(self, operation_key: str, status_code: int = 409) -> None:
        self.operation_key = operation_key
        super().__init__(status_code, KEY_REUSED_CODE)

    def __str__(self) -> str:
        return (f"payment approval refused ({KEY_REUSED_CODE}): the payments service holds "
                f"operation key {self.operation_key} for another request; nothing was re-sent")


class PaymentsAuthorityMismatch(PaymentsError):
    """An approval prepared for one payments service was about to go to another.

    Raised before anything is sent: the recorded key is known only to the
    service the request was prepared for. Restoring the configuration that names
    ``recorded`` and resuming recovers the original operation.
    """

    def __init__(self, recorded: str, configured: str) -> None:
        self.recorded = recorded
        self.configured = configured
        super().__init__(
            f"the approval was prepared for payments service {recorded}, but the configured "
            f"service is {configured}; nothing was sent. Restore the configuration naming "
            f"{recorded} and resume"
        )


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
