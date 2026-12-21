"""Synchronous, stateless HTTP client for the Arkhai payments service."""

from __future__ import annotations

import base64
import ipaddress
import json
import re
import ssl
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from market_identity import Identity
from pydantic import BaseModel, ValidationError

from market_arkhai_payments.canonical import agreement_hash, jcs_bytes, wire_json
from market_arkhai_payments.errors import (
    KEY_REUSED_CODE,
    PaymentsAPIError,
    PaymentsApprovalKeyConflict,
    PaymentsAuthorityMismatch,
    PaymentsPollTimeout,
    PaymentsProtocolError,
    PaymentsTransportError,
    RecordedApprovalMalformed,
)
from market_arkhai_payments.mandates import PaymentsOptionParams
from market_arkhai_payments.models import (
    ApiError,
    ApprovalRequest,
    Balance,
    DealAttachment,
    EventCommand,
    Mandate,
    SignedReceipt,
    SignedTransactionSnapshot,
    StoredDealAttachment,
    StoredEvent,
    AccountId,
)
from market_arkhai_payments.receipts import transaction_id

_TRANSACTION_ID = re.compile(r"^[0-9a-f]{64}$")
_ModelT = TypeVar("_ModelT", bound=BaseModel)


def service_origin(service_url: str) -> str:
    """The origin a service URL names, as an authority records it: no trailing slash."""

    try:
        url = httpx.URL(service_url)
    except httpx.InvalidURL as exc:
        raise ValueError("a payments service origin must be a URL") from exc
    if url.scheme not in {"http", "https"} or not url.host:
        raise ValueError("a payments service origin must be an HTTP(S) URL with a host")
    # ``netloc`` keeps an IPv6 host's brackets, which ``host`` drops.
    return f"{url.scheme}://{url.netloc.decode('ascii')}"


@dataclass(frozen=True)
class ServiceAuthority:
    """The payments service an approval is prepared for.

    A key is known only to the service that received it, so a prepared approval
    names the service origin, the service identity that signs its receipts, and
    the mode, and is sent only to a client of that same service. A client built
    without a service identity has ``None`` here, and prepares and sends only
    for itself.

    The origin and the mode must match exactly. The identity names the service
    by its receipt key, which the operator rotates while the service stays one:
    a recorded identity is the same service while it is still among the receipt
    identities the configuration trusts, current or retiring, and another
    service when the configuration does not list it.
    """

    origin: str
    service_identity: Identity | None
    livemode: bool

    def admits(self, recorded: ServiceAuthority, trusted: Sequence[Identity] = ()) -> bool:
        """Whether ``recorded`` names this service, the receipt key it was prepared under included.

        ``trusted`` is every receipt identity this service's configuration lists.
        """

        if recorded.origin != self.origin or recorded.livemode != self.livemode:
            return False
        if recorded.service_identity == self.service_identity:
            return True
        return recorded.service_identity is not None and recorded.service_identity in trusted

    def describe(self) -> str:
        identity = self.service_identity.identifier if self.service_identity is not None else "none"
        return f"{self.origin} (service identity {identity}, livemode {str(self.livemode).lower()})"

    def to_wire(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "service_identity": (
                self.service_identity.model_dump(mode="json")
                if self.service_identity is not None else None
            ),
            "livemode": self.livemode,
        }

    @classmethod
    def from_wire(cls, value: Mapping[str, Any]) -> ServiceAuthority:
        identity = value.get("service_identity")
        livemode = value.get("livemode")
        origin = value.get("origin")
        if not isinstance(origin, str) or not isinstance(livemode, bool):
            raise ValueError("a recorded payments authority names an origin and a mode")
        return cls(
            origin=service_origin(origin),
            service_identity=Identity.model_validate(identity) if identity is not None else None,
            livemode=livemode,
        )


@dataclass(frozen=True)
class PreparedApproval:
    """One approval request, fixed before its first send.

    ``body`` is the exact encoded request every send transmits, under
    ``operation_key``, and only to ``authority``. Nothing rebuilds it: a retry or
    a resume sends these bytes again, so the service answers from the original
    operation whatever the sender's configuration now says of the request.
    """

    operation_key: str
    body: bytes
    authority: ServiceAuthority

    @property
    def request(self) -> ApprovalRequest:
        return ApprovalRequest.model_validate_json(self.body)

    @property
    def transaction_id(self) -> str:
        return self.operation_key.removeprefix("approve-")

    def to_wire(self) -> dict[str, Any]:
        return {
            "operation_key": self.operation_key,
            "body": self.body.decode("utf-8"),
            "authority": self.authority.to_wire(),
        }

    @classmethod
    def from_wire(cls, value: Mapping[str, Any]) -> PreparedApproval:
        key = value.get("operation_key")
        body = value.get("body")
        authority = value.get("authority")
        if not isinstance(key, str) or not isinstance(body, str) or not isinstance(authority, Mapping):
            raise ValueError("a recorded approval request names its key, body and authority")
        prepared = cls(
            operation_key=key, body=body.encode("utf-8"),
            authority=ServiceAuthority.from_wire(authority),
        )
        try:
            request = prepared.request
        except ValidationError as exc:
            raise ValueError("a recorded approval request's body is not an approval request") from exc
        if key != approval_key(transaction_id(request.mandate)):
            raise ValueError("a recorded approval request's key is not its mandate's")
        return prepared


def approval_event_fields(
    negotiation_id: str,
    prepared: PreparedApproval,
    agreement_bytes: bytes,
    settlement_data: Any,
) -> dict[str, Any]:
    """The fields of the run-log event that records an approval request before its first send.

    It holds the request as it will be sent, its key, body and authority, beside
    the accepted Agreement bytes and settlement data it approves. A resume reads
    the request back with :func:`prepared_from_event` and sends it again; the
    acceptance's own events remain where the Agreement and settlement data are
    read from.
    """

    return {
        "negotiation_id": negotiation_id,
        "settlement_request": prepared.to_wire(),
        "agreement_bytes": base64.b64encode(agreement_bytes).decode("ascii"),
        "settlement_data": settlement_data,
    }


def prepared_from_event(settlement_request: Mapping[str, Any] | None) -> PreparedApproval | None:
    """The approval request an event recorded, or ``None`` when the run recorded none.

    A run with none sent nothing, and approves anew. A record that is not the
    request it was, in any field, raises :class:`RecordedApprovalMalformed`.
    """

    if settlement_request is None:
        return None
    try:
        return PreparedApproval.from_wire(settlement_request)
    except (ValueError, TypeError, AttributeError) as exc:
        raise RecordedApprovalMalformed(
            f"malformed recorded approval request: {exc}"
        ) from exc


def approval_key(transaction: str) -> str:
    """The operation key of every approval of one mandate: ``approve-<transaction_id>``."""

    return f"approve-{_transaction_id(transaction)}"


def prepare_approval(
    mandate: Mandate | Mapping[str, Any],
    *,
    agreement: dict[str, Any] | None,
    authority: ServiceAuthority,
) -> PreparedApproval:
    """Fix one approval request for ``authority``; the Agreement, if attached, must be the mandate's."""

    parsed = Mandate.model_validate(mandate)
    attachments = None
    if agreement is not None:
        if agreement_hash(agreement) != wire_json(parsed.deal):
            raise ValueError("agreement hash does not match mandate.deal")
        attachments = [DealAttachment.model_validate({"kind": "deal", "content": agreement})]
    body = ApprovalRequest(mandate=parsed, attachments=attachments)
    return PreparedApproval(
        operation_key=approval_key(transaction_id(parsed)),
        body=jcs_bytes(_json(body)),
        authority=authority,
    )


class PaymentsClient:
    """Authenticated HTTP client with no local transaction or servicing state.

    Use a WorkOS user-scoped API key for normal service calls. The explicit
    ``development_account`` option sends ``X-Account-ID`` in place of a
    credential, for local integration runs; only a service that admits header
    identity accepts it.

    ``ca_bundle`` names a PEM file the client verifies the service against,
    instead of the default trust store; the bundle is loaded here, so one that is
    missing, unreadable or malformed raises ``OSError`` before any request.

    ``service_identity`` and ``livemode`` are the service this client is
    configured to reach, beside its origin: together its ``authority``, which an
    approval is prepared for and sent only to. ``trusted_identities`` are the
    service's other receipt identities the configuration lists, the retiring
    ones included, whose recorded approvals this client still sends.
    """

    def __init__(
        self,
        service_url: str,
        *,
        api_key: str | None = None,
        development_account: str | None = None,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
        ca_bundle: str | None = None,
        service_identity: Identity | None = None,
        livemode: bool = False,
        trusted_identities: Sequence[Identity] = (),
    ) -> None:
        if (api_key is None) == (development_account is None):
            raise ValueError("provide exactly one of api_key or development_account")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        url = httpx.URL(service_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.host
            or url.path not in {"", "/"}
            or url.query
            or url.fragment
        ):
            raise ValueError("service_url must be an HTTP(S) origin without path, query, or fragment")
        if url.username or url.password:
            raise ValueError("service_url must not embed credentials")
        if url.scheme != "https" and not _is_loopback(url.host):
            raise ValueError("WorkOS credentials require HTTPS outside loopback")
        self.authority = ServiceAuthority(
            origin=service_origin(service_url), service_identity=service_identity, livemode=livemode,
        )
        self.trusted_identities = tuple(trusted_identities)
        headers: dict[str, str] = {}
        if api_key is not None:
            if not api_key.strip() or "\r" in api_key or "\n" in api_key:
                raise ValueError("api_key must be a nonempty HTTP header value")
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            parsed_account = AccountId.model_validate(development_account).root
            headers["X-Account-ID"] = parsed_account
        # A context built from the bundle alone is this client's verification.
        # httpx consults SSL_CERT_FILE only when verification is left at its
        # default, so environment proxies still apply off loopback while the
        # process's trust store, and every other client's, stays as it is.
        verify: ssl.SSLContext | bool = True
        if ca_bundle is not None:
            # The ssl module reads an empty cafile as none given and would load
            # the default trust store instead of this bundle alone.
            if not ca_bundle.strip():
                raise ValueError("ca_bundle must name a file")
            verify = ssl.create_default_context(cafile=ca_bundle)
        self._http = httpx.Client(
            base_url=url,
            headers=headers,
            timeout=timeout,
            follow_redirects=False,
            trust_env=not _is_loopback(url.host),
            transport=transport,
            verify=verify,
        )

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""

        self._http.close()

    def __enter__(self) -> PaymentsClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def prepare(
        self,
        mandate: Mandate | Mapping[str, Any],
        agreement: dict[str, Any] | None = None,
    ) -> PreparedApproval:
        """Fix the approval request for this client's service, sending nothing."""

        return prepare_approval(mandate, agreement=agreement, authority=self.authority)

    def send_prepared(self, prepared: PreparedApproval) -> SignedReceipt:
        """Send a prepared approval's exact body under its operation key.

        The one path that sends an approval. It refuses before sending when this
        client's service is not the one the request was prepared for, since the
        key would start a second operation at a service that never received it.
        A refusal of the key as already used for another body is raised naming
        the conflict; it is never answered by sending under another key.
        """

        if not self.authority.admits(prepared.authority, self.trusted_identities):
            raise PaymentsAuthorityMismatch(prepared.authority.describe(), self.authority.describe())
        try:
            payload = self._request(
                "POST", "/transactions",
                headers={"Idempotency-Key": prepared.operation_key, "Content-Type": "application/json"},
                content=prepared.body,
            )
        except PaymentsAPIError as exc:
            if exc.code == KEY_REUSED_CODE:
                raise PaymentsApprovalKeyConflict(prepared.operation_key, exc.status_code) from exc
            raise
        return _validated(SignedReceipt, payload)

    def approve(
        self,
        mandate: Mandate | Mapping[str, Any],
        *,
        agreement: dict[str, Any] | None = None,
    ) -> SignedReceipt:
        """Prepare and send one approval; a caller that must retry or resume keeps the prepared request."""

        return self.send_prepared(self.prepare(mandate, agreement))

    def get_transaction(self, transaction: str) -> SignedTransactionSnapshot:
        """Read one signed point-in-time transaction snapshot by its mandate ID."""

        identifier = _transaction_id(transaction)
        payload = self._request("GET", f"/transactions/{identifier}")
        return _validated(SignedTransactionSnapshot, payload)

    def get_balance(self, account: str) -> Balance:
        """Read one account's balance; the service answers only for the caller's own."""

        identifier = AccountId.model_validate(account).root
        return _validated(Balance, self._request("GET", f"/balances/{identifier}"))

    def poll(
        self,
        transaction: str,
        *,
        timeout: float = 300.0,
        interval: float = 1.0,
    ) -> SignedTransactionSnapshot:
        """Poll until the service has an approval snapshot for this transaction."""

        identifier = _transaction_id(transaction)
        if timeout < 0 or interval <= 0:
            raise ValueError("timeout must be nonnegative and interval must be positive")
        deadline = time.monotonic() + timeout
        while True:
            try:
                snapshot = self.get_transaction(identifier)
            except PaymentsAPIError as exc:
                if exc.code != "transaction_not_found":
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise PaymentsPollTimeout(identifier) from exc
                time.sleep(min(interval, remaining))
                continue
            if snapshot.snapshot.transaction.root != identifier:
                raise PaymentsProtocolError("service returned a snapshot for another transaction")
            return snapshot

    def attach_agreement(
        self, transaction: str, agreement_json: dict[str, Any]
    ) -> StoredDealAttachment:
        """Attach the opaque Agreement for the service's dispute record."""

        identifier = _transaction_id(transaction)
        request = DealAttachment.model_validate({"kind": "deal", "content": agreement_json})
        payload = self._request(
            "POST",
            f"/transactions/{identifier}/attachments",
            json=_json(request),
        )
        return _validated(StoredDealAttachment, payload)

    def ensure_agreement_attached(
        self,
        transaction: str,
        agreement_json: dict[str, Any],
        option: PaymentsOptionParams,
    ) -> StoredDealAttachment | None:
        """Deposit the Agreement when the seller option advertises that setting."""

        if not option.deposit_agreement:
            return None
        identifier = _transaction_id(transaction)
        expected_deal = agreement_hash(agreement_json)
        snapshot = self.get_transaction(identifier).snapshot
        if snapshot.transaction.root != identifier or wire_json(snapshot.receipt.receipt.deal) != expected_deal:
            raise PaymentsProtocolError("transaction does not commit to the supplied Agreement")
        # Every attachment is a deal attachment the service checked against the
        # deal hash, so any other hash means the service broke its contract.
        existing = None
        for attachment in snapshot.attachments:
            if attachment.sha256.root != expected_deal:
                raise PaymentsProtocolError("transaction contains an unexpected deal attachment")
            existing = existing or attachment
        if existing is not None:
            return existing
        return self.attach_agreement(identifier, agreement_json)

    def submit_event(
        self, transaction: str, event: EventCommand | Mapping[str, Any], *, request_id: str,
    ) -> StoredEvent:
        """Submit one authenticated per-part command under a stable retry identity."""

        identifier = _transaction_id(transaction)
        parsed = EventCommand.model_validate(event)
        payload = self._request(
            "POST", f"/transactions/{identifier}/events",
            headers={"Idempotency-Key": request_id}, json=_json(parsed),
        )
        return _validated(StoredEvent, payload)

    def reverse(self, transaction: str) -> StoredEvent:
        """Reverse all still-held parts with a stable transaction-scoped retry ID."""

        identifier = _transaction_id(transaction)
        event = EventCommand.model_validate({"kind": "reverse"})
        payload = self._request(
            "POST",
            f"/transactions/{identifier}/events",
            headers={"Idempotency-Key": f"reverse-{identifier}"},
            json=_json(event),
        )
        return _validated(StoredEvent, payload)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.RequestError as exc:
            raise PaymentsTransportError("payments service request failed") from exc
        if not response.is_success:
            if response.status_code < 400:
                raise PaymentsProtocolError("payments service returned an unexpected redirect")
            try:
                error = ApiError.model_validate(response.json())
                code = error.error.value
            except (ValueError, ValidationError, AttributeError):
                code = "invalid_error_response"
            raise PaymentsAPIError(response.status_code, code)
        try:
            return response.json()
        except ValueError as exc:
            raise PaymentsProtocolError("payments service returned invalid JSON") from exc


def _validated(model: type[_ModelT], value: Any) -> _ModelT:
    try:
        if model is SignedTransactionSnapshot:
            # Signed state must not be normalized (for example text into a
            # number) before the verifier reconstructs its exact signature frame.
            return model.model_validate_json(json.dumps(value), strict=True)
        return model.model_validate(value)
    except ValidationError as exc:
        raise PaymentsProtocolError("payments service response violates the published schema") from exc


def _json(model: BaseModel) -> dict[str, Any]:
    wire: dict[str, Any] = wire_json(model)
    return wire


def _transaction_id(value: str) -> str:
    if not isinstance(value, str) or not _TRANSACTION_ID.fullmatch(value):
        raise ValueError("transaction must be a lowercase SHA-256 hex ID")
    return value


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
