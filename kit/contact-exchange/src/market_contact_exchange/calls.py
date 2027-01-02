"""The introduction calls each party makes of a storefront, supplied from that storefront's
client.

A call takes and returns JSON objects. Its answer is verified as the storefront's, and holds
only the members the storefront sent. It raises ``market_signed_http.RefusalError``, with the
refusal's verified body, where the storefront refuses, and an error of its own where no answer
arrives.
"""

from __future__ import annotations

from typing import Any, Protocol


class BuyerIntroductionCalls(Protocol):
    """One buyer's introduction calls to one storefront, each signed as that buyer."""

    def start_introduction(self, body: dict[str, Any]) -> dict[str, Any]: ...

    def read_introduction(self, obligation_ref: str) -> dict[str, Any]: ...

    def end_introduction(self, obligation_ref: str, body: dict[str, Any]) -> dict[str, Any]: ...


class SellerIntroductionCalls(Protocol):
    """One seller's introduction calls to its storefront, each signed as that seller."""

    def read_introduction(self, obligation_ref: str) -> dict[str, Any]: ...

    def end_introduction(self, obligation_ref: str, body: dict[str, Any]) -> dict[str, Any]: ...


class OperatorIntroductionCalls(Protocol):
    """An operator's introduction calls to its storefront, each signed as its administrator."""

    def delete_introduction_payloads(self, obligation_ref: str) -> dict[str, Any]: ...


__all__ = ["BuyerIntroductionCalls", "OperatorIntroductionCalls", "SellerIntroductionCalls"]
