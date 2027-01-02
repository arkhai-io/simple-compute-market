"""API-credit buyer authority resolution for selection and approval."""

from collections.abc import Mapping, Sequence
import logging
from typing import Any

from core_buyer.buyer_config import ResolvedBuyerIdentity
from core_buyer.registry_config import (
    registry_descriptors, resolve_indexer_urls, resolve_registry_authorities,
)
from market_arkhai_mediation.contract import INTERFACE as MEDIATION_INTERFACE
from market_arkhai_payments import ARKHAI_PAYMENTS_MECHANISM
from market_deal_lifecycle.configuration import (
    DisputeEntry, authorities_by_registry, dispute_config,
)
from market_deal_lifecycle.selection import AuthoritySelection
from market_deal_lifecycle.terms import TermContext


def buyer_dispute_authorities(
    document: Mapping[str, Any], identity: ResolvedBuyerIdentity | None,
    urls: Sequence[str],
) -> dict[str, tuple[DisputeEntry, ...]]:
    config = dispute_config(document, role="buyer")
    descriptors = (
        registry_descriptors(
            signer=identity.signer, urls=list(urls),
            authorities=resolve_registry_authorities(resolve_indexer_urls()),
        )
        if identity is not None and config.use_registry_dispute_authorities else {}
    )
    return authorities_by_registry(
        config,
        {url: descriptor.recommended_dispute_authorities or [] if descriptor else []
         for url, descriptor in descriptors.items()},
        role="buyer", report=logging.getLogger(__name__).warning if identity else lambda _: None,
    )


def buyer_authority_selection(
    authorities: Mapping[str, tuple[DisputeEntry, ...]],
) -> AuthoritySelection:
    """What selection and approval both hold a payment option's dispute terms to."""
    return AuthoritySelection(authorities, contexts={
        ARKHAI_PAYMENTS_MECHANISM: TermContext(
            mechanism=ARKHAI_PAYMENTS_MECHANISM, has_adapter=True,
            dispute_interfaces=frozenset({MEDIATION_INTERFACE}),
        ),
    }, report=logging.getLogger(__name__).info)
