"""An authentication or authorization failure a storefront answers with its status."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AuthError(ValueError):
    """Authentication failure with an HTTP-friendly status code."""

    detail: str
    status_code: int = 403

    def __str__(self) -> str:
        return self.detail
