"""The per-option check a storefront applies to a stored contact option.

Exchange builds no option for a listing whose origin has no configured seller
contact, so a storefront judging the options a listing already carries rules
out a stored one for such an origin, as publication would not build it now.
"""

from __future__ import annotations

from collections.abc import Callable

from market_contact_exchange import (
    MECHANISM,
    ContactSettlementConfig,
    resolve_seller_contact,
)
from market_core.schemas import SettlementOption


def seller_contact_check(
    config: object, origin: str | None
) -> Callable[[SettlementOption], None]:
    """A check raising ``ValueError`` for a contact-exchange option of a listing
    from ``origin`` when ``config``, the storefront's contact section, holds no
    contact for it. With no contact section the mechanism's own standing
    decides, so the check refuses nothing."""

    def require_contact(option: SettlementOption) -> None:
        if (
            option.settlement_schema == MECHANISM
            and isinstance(config, ContactSettlementConfig)
            and resolve_seller_contact(config, origin) is None
        ):
            raise ValueError("no seller contact for the listing's origin")

    return require_contact


__all__ = ["seller_contact_check"]
