"""An in-process stand-in for the payments service's fee-quote routes.

:class:`FeeQuoteDouble` serves :class:`~market_arkhai_payments.fee_quotes.FeeQuotePort`
in a test's own process. It issues a quote at its rate for each new request,
signed over the kit's own frame (:func:`~market_arkhai_payments.fee_quotes.fee_quote_message`),
which no published payments contract defines, and answers an identical request with
the quote first issued. A test programmes, per request, any other answer the
service may give: an unreachable service, a refusal, a ``503``, an empty,
malformed, unknown-status or wrong-kind body, a new quote answered as expired,
a lost response, or a quote altered after signing. Its rate is a generic synthetic rate.
"""

from __future__ import annotations

import base64
import json
import threading
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from market_identity import Signer

from market_arkhai_payments.canonical import jcs_bytes, jcs_sha256
from market_arkhai_payments.errors import PaymentsAPIError, PaymentsTransportError
from market_arkhai_payments.fee_quotes import fee_quote_message
from market_arkhai_payments.receipts import transaction_id

#: The synthetic rate the double quotes unless a test sets another.
SYNTHETIC_FEE_BPS = 175

Answer = Literal[
    "issue",
    "unreachable",
    "refuse",
    "unavailable",
    "empty",
    "malformed",
    "expired",
    "unknown_status",
    "wrong_kind",
    "lost",
]


def sign_fee_quote(signer: Signer, quote: Mapping[str, Any]) -> dict[str, Any]:
    """Sign one quote body over the kit's quote frame."""

    signature = signer.sign(fee_quote_message(quote))
    return {
        "quote": dict(quote),
        "proof": {
            "scheme": signer.identity.scheme.value,
            "value": base64.urlsafe_b64encode(signature).decode().rstrip("="),
        },
    }


@dataclass
class CreateCall:
    """One create request the double received, and the thread that made it."""

    payee: str
    request: dict[str, Any]
    thread_id: int


@dataclass
class FeeQuoteDouble:
    """The payments service's quote routes, in process.

    ``signer`` signs each quote, injected as the receipt fixture's signer is, so
    no key material lives here. ``answers`` holds the answers programmed for the
    next requests, in order;
    a request with none programmed is issued its quote. ``alter`` rewrites a
    quote's body after it is signed, so a test can present a quote that does
    not verify.
    """

    clock: Callable[[], int]
    signer: Signer
    fee_bps: int = SYNTHETIC_FEE_BPS
    livemode: bool = False
    alter: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    answers: deque[Answer] = field(default_factory=deque)
    create_calls: list[CreateCall] = field(default_factory=list)
    issued: dict[bytes, dict[str, Any]] = field(default_factory=dict)

    def answer_next(self, *answers: Answer) -> None:
        """Programme the answers to the next requests, in order."""

        self.answers.extend(answers)

    def _quote(self, request: Mapping[str, Any]) -> dict[str, Any]:
        terms = dict(request["terms"])
        acceptance = request["acceptance"]
        quote = {
            "terms": jcs_sha256(terms),
            "transaction": transaction_id({**terms, "fee": {"bps": self.fee_bps}}),
            "fee": {"bps": self.fee_bps},
            "at": acceptance["at"],
            "termSeconds": acceptance["termSeconds"],
            "expires": terms["expires"],
            "issuedAt": self.clock(),
            "issuer": self.signer.identity.model_dump(mode="json"),
            "livemode": self.livemode,
        }
        signed = sign_fee_quote(self.signer, quote)
        if self.alter is not None:
            signed = {**signed, "quote": self.alter(dict(signed["quote"]))}
        return signed

    def _issue(self, request: Mapping[str, Any]) -> dict[str, Any]:
        # One quote per request: an identical request answers the quote first
        # issued, as the payments service does.
        key = jcs_bytes(dict(request))
        if key not in self.issued:
            self.issued[key] = self._quote(request)
        return self.issued[key]

    def create(self, payee: str, request: Mapping[str, Any]) -> bytes:
        self.create_calls.append(CreateCall(payee, dict(request), threading.get_ident()))
        answer = self.answers.popleft() if self.answers else "issue"
        if answer == "unreachable":
            raise PaymentsTransportError("payments service is unreachable")
        if answer == "refuse":
            raise PaymentsAPIError(409, "fee_quote_refused")
        if answer == "unavailable":
            raise PaymentsAPIError(503, "fee_quotes_unavailable")
        if answer == "empty":
            return b""
        if answer == "malformed":
            return b'{"status": "active", "quote": '
        signed = self._issue(request)
        if answer == "lost":
            raise PaymentsTransportError("payments response was lost")
        if answer == "expired":
            return json.dumps({"status": "expired", "quote": signed}).encode()
        if answer == "unknown_status":
            return json.dumps({"status": "pending", "quote": signed}).encode()
        if answer == "wrong_kind":
            receipt = {"receipt": {"transaction": signed["quote"]["transaction"]},
                       "proof": signed["proof"]}
            return json.dumps({"status": "active", "quote": receipt}).encode()
        return json.dumps({"status": "active", "quote": signed}).encode()

    def read(self, payer: str, terms: str) -> bytes:
        for signed in self.issued.values():
            if signed["quote"]["terms"] == terms:
                status = "active" if self.clock() < signed["quote"]["expires"] else "expired"
                return json.dumps({"status": status, "quote": signed}).encode()
        raise PaymentsAPIError(404, "quote_not_found")


__all__ = [
    "SYNTHETIC_FEE_BPS",
    "CreateCall",
    "FeeQuoteDouble",
    "sign_fee_quote",
]
