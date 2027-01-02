"""How the handlers read the classes generated from the storefront's specification."""

from __future__ import annotations

from typing import TypeVar

import market_core.schemas as market
from pydantic import MISSING

from apicredits_storefront.generated.models import ProvisionTerms, SettlementSelection

T = TypeVar("T")


def stated(member: T) -> T | None:
    """``member`` as its request gave it, ``None`` where it was left out: for a member whose
    absence and whose null say the same."""

    return None if member is MISSING else member


def market_terms(terms: ProvisionTerms) -> market.ProvisionTerms:
    """The terms as the market's own class, which the negotiation runtime reads."""

    return market.ProvisionTerms.model_validate(terms.model_dump(mode="json"))


def market_selection(selection: SettlementSelection | None) -> market.SettlementSelection | None:
    """The settlement selected, as the market's own class."""

    return None if selection is None else market.SettlementSelection.model_validate(selection.model_dump(mode="json"))
