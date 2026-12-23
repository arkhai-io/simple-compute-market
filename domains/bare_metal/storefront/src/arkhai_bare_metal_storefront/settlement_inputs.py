"""What bare metal's settlement composition is built from, read one way.

The running storefront and ``check``'s settlement preflight compose the same
settlement root from the same settings, so the preflight judges what the
storefront would compose.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from market_alkahest import (
    ALKAHEST_CONFIG_KEY,
    ReleaseModelError,
    alkahest_address_book,
    wallet_account_address,
)
from market_core import MarketDomainContract
from market_identity import Identity, Signer

from .config import BareMetalStorefrontSettings
from .settlement_composition import (
    ALKAHEST_MECHANISM,
    BareMetalStorefrontSettlementComposition,
)


@dataclass(frozen=True)
class SettlementInputs:
    """The settlement section's resolution, the seller's wallet, and each
    chain's address book."""

    section: BareMetalStorefrontSettlementComposition = field(repr=False)
    alkahest_section: Any
    private_key: str = field(repr=False)
    seller_evm_address: str | None
    chain_config_paths: dict[str, str | None]


def settlement_inputs(
    settings: BareMetalStorefrontSettings, *, signer: Signer, principal: Identity
) -> SettlementInputs:
    """Resolve ``[Settlement]`` and the Alkahest inputs beside it.

    Raises ``RuntimeError`` naming what is incoherent, never a value: a section
    that is not strict shared settlement configuration or selects contradictory
    release models, and Alkahest inputs with no Alkahest section.
    """
    try:
        section = BareMetalStorefrontSettlementComposition.from_raw_config(
            settings.settlement,
            resources={"marketplace_signer": signer, "claimant_principal": principal},
        )
    except ReleaseModelError as exc:
        # A section selecting contradictory release models is incoherent: the
        # refusal names the models rather than calling the section malformed.
        raise RuntimeError(str(exc)) from exc
    except (TypeError, ValueError) as exc:
        raise RuntimeError("[Settlement] must be strict shared settlement config") from exc
    # A configured Alkahest section, enabled or not, owns the obligations
    # accepted under it. One that lacks its chains or key, or whose address
    # names another account than its key, cannot settle, which Alkahest
    # readiness reports by name while the storefront's other mechanisms run;
    # with no section, those inputs would be a second, stale statement of what
    # the settlement root says, which is incoherent.
    private_key = settings.wallet.private_key.strip()
    # An omitted address is the account the key signs as.
    seller_evm_address = wallet_account_address(
        {"address": settings.wallet.address, "private_key": private_key}
    )
    supplied = {
        "[Wallet].address": bool(settings.wallet.address.strip()),
        "[Chains]": bool(settings.chains),
        "[Wallet].private_key": bool(private_key),
    }
    if section.configures(ALKAHEST_MECHANISM):
        alkahest_section = section.config.mechanism_config(ALKAHEST_CONFIG_KEY)
        # Each chain's book, resolved once through the Alkahest kit and handed
        # to everything that reads one: client construction, the probe,
        # negotiation's plans, and escrow verification.
        chain_config_paths = {
            name: alkahest_address_book(alkahest_section, name) for name in settings.chains
        }
    else:
        stale = [name for name, present in supplied.items() if present]
        if stale:
            raise RuntimeError(
                "Alkahest inputs are set but the settlement configuration has no "
                "Alkahest section: " + ", ".join(stale)
            )
        alkahest_section, chain_config_paths = None, {}
    return SettlementInputs(
        section=section,
        alkahest_section=alkahest_section,
        private_key=private_key,
        seller_evm_address=seller_evm_address,
        chain_config_paths=chain_config_paths,
    )


def seller_readiness_resources(
    settings: BareMetalStorefrontSettings,
    inputs: SettlementInputs,
    *,
    signer: Signer,
    principal: Identity,
    domain: MarketDomainContract,
) -> dict[str, Any]:
    """The seller composition's resources that configuration alone supplies; the
    running storefront adds its chain clients and probe."""
    stage = domain.settlement.seller_stages.get(ALKAHEST_MECHANISM)
    return {
        "marketplace_signer": signer,
        "claimant_principal": principal,
        # Bare metal signs its settlement transactions with this key, so
        # readiness reports a missing key or chain; the composition's
        # resources are never part of its repr.
        "wallet": {"address": inputs.seller_evm_address, "private_key": inputs.private_key},
        "signs_transactions": True,
        "deliverable_release_models": frozenset(getattr(stage, "release_models", ()) or ()),
        "chains": {
            name: chain.model_dump(exclude_none=True)
            for name, chain in settings.chains.items()
        },
    }
