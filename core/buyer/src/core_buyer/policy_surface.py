"""Buyer-side scalar policy objects.

Concrete ``BuyerPolicy`` registrations for scalar-amount settlement formats
shared by market domains
(openspec/specs/buyer-orchestration/architecture.md, "Ownership of buyer inputs").
Both scalar policies share the same
parameter surface and format compatibility; they differ only in the
middleware terminal:

- ``listed_price`` (the default): pay the published price — open at it,
  accept within the bound, never counter.
- ``bisection``: opt-in haggling — open low, concede toward the
  ceiling at midpoints.

Prices are **per unit**: listings advertise per-unit rates (per lease
hour for VM compute, per token for API credits), and the schema
plugin's verb supplies the unit count that scales them to the absolute
amounts a negotiation runs on — the per-unit→absolute translation is
the plugin's seam, not the policy's.

Importing this module registers the policies, mirroring how middleware
registration works; the buyer CLIs import it during app assembly.
Moved here from the VM buyer when the API-credits domain became the
second schema plugin (one registry — two plugins re-registering the
same names would silently shadow each other).
"""

from __future__ import annotations

import json
from typing import Any, Optional

import typer
from rich.console import Console
from rich.table import Table

from market_policy.buyer_policy import (
    BuyerPolicy,
    PolicyParam,
    register_buyer_policy,
)


def extract_seller_min_price(listing: dict[str, Any]) -> Optional[int]:
    """Return the primary per-unit rate from the first settlement choice.

    The rate is an exact integer of base units: an 18-decimal asset's rate
    exceeds a float's 53-bit mantissa, and a derived price rounded through one
    can fall below the rate it was derived from.
    """
    from market_core.schemas import primary_rate_value

    accepted = listing.get("accepted_escrows") or []
    if isinstance(accepted, str):
        try:
            accepted = json.loads(accepted)
        except (ValueError, TypeError):
            accepted = []
    options = listing.get("settlement_options") or []
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except (ValueError, TypeError):
            options = []
    choices = (
        accepted
        if isinstance(accepted, list) and accepted
        else options
        if isinstance(options, list)
        else []
    )
    if not choices or not isinstance(choices[0], dict):
        return None
    return primary_rate_value(choices[0])


def entry_uses_scalar_amount(entry: dict[str, Any]) -> bool:
    """Whether an ``accepted_escrows`` entry is a scalar-amount format.

    The listing-side mirror of the proposal-shape test in
    ``market_policy.scalar_policies.escrow_shape_uses_scalar_amount``:
    advertised entries carry ``literal_fields`` + ``rates`` rather than
    negotiated ``fields``. A rate on ``amount``, or a fungible token
    literal without a tokenId, marks the format scalar-negotiable.
    """
    if not isinstance(entry, dict):
        return False
    if any(
        (r.get("field") if isinstance(r, dict) else getattr(r, "field", None))
        == "amount"
        for r in (entry.get("rates") or [])
    ):
        return True
    literals = entry.get("literal_fields") or {}
    if not isinstance(literals, dict):
        return False
    return (
        "token" in literals and "tokenId" not in literals and "token_id" not in literals
    )


_SCALAR_PARAMS = (
    PolicyParam(
        name="initial_price",
        help="Opening bid per negotiation in human / whole-token units, "
        "per-unit rate (per hour for compute, per token for API "
        "credits). Scaled by the token's on-chain decimals "
        "before being sent. Optional — when omitted, opens at the "
        "seller's advertised price.",
    ),
    PolicyParam(
        name="max_price",
        help="Ceiling per negotiation in human / whole-token units, "
        "per-unit rate. Optional — when omitted, equals the "
        "advertised price.",
    ),
    PolicyParam(
        name="price_markup",
        annotation=float,
        default=1.5,
        help="Ceiling headroom when --initial-price alone is given "
        "(max = advertised × markup). The listed_price default "
        "needs none.",
    ),
)


def derive_scalar_prices(
    *,
    params: dict[str, Any],
    matches: list[dict],
    console: Console,
    interactive: bool = False,
) -> tuple[Optional[int], Optional[int]]:
    """Fill missing (initial_price, max_price) from the advertised price.

    The scalar policies' shared derivation: with no explicit flags both
    prices ARE the cheapest candidate's advertised per-unit rate — open
    there, bound there. ``interactive`` (the caller's canonical
    disposition, ``core_buyer.cli.interactive_disposition``) asks for
    one confirmation before proceeding: not because the *price* needs
    deriving — it doesn't — but because in a bundled flow like ``buy``
    this table is the user's first sight of what discovery and the
    aggregation policy picked. Declining returns ``(None, None)``.

    Derivation reads only the advertised rate, never the explicit
    flags: advertised rates are base units while explicit flags are
    human units scaled later by the caller — mixing them would cross
    unit systems. ``price_markup`` only matters for opt-in hagglers:
    with ``--initial-price`` given but no ceiling, the ceiling derives
    as ``advertised × markup``.

    Returns ``(None, None)`` if a missing price cannot be derived
    because no candidate carries a usable advertised rate
    (hidden-reserve listings).
    """
    raw_initial_price = params.get("initial_price")
    raw_max_price = params.get("max_price")
    initial_price = int(raw_initial_price) if raw_initial_price is not None else None
    max_price = int(raw_max_price) if raw_max_price is not None else None
    price_markup = float(params.get("price_markup") or 1.5)

    if initial_price is not None and max_price is not None:
        return initial_price, max_price

    anchor: Optional[int] = None
    priced_candidates = [(extract_seller_min_price(m), m) for m in matches]
    # Keep listings with amount=0 (free) as legitimate anchors; only filter
    # out None (hidden reserve) where we genuinely have no price signal.
    priced: list[tuple[int, dict[str, Any]]] = [
        (price, match) for price, match in priced_candidates if price is not None
    ]
    if priced:
        priced.sort(key=lambda item: item[0])
        anchor = priced[0][0]

    if max_price is None and anchor is not None:
        max_price = (
            int(round(anchor * price_markup)) if initial_price is not None else anchor
        )
    if initial_price is None and anchor is not None:
        initial_price = anchor

    if initial_price is None or max_price is None:
        typer.secho(
            "No matched listing carries an advertised price (all hidden-reserve); "
            "pass --initial-price / --max-price explicitly.",
            err=True,
            fg=typer.colors.RED,
        )
        return None, None

    if priced and interactive:
        table = Table(title="Matched listings (per-unit rates)", show_header=True)
        table.add_column("#", justify="right", style="dim")
        table.add_column("Listing ID", overflow="fold")
        table.add_column("Storefront URL", overflow="fold")
        table.add_column("advertised", justify="right")
        for i, (p, m) in enumerate(priced, start=1):
            table.add_row(
                str(i),
                str(m.get("listing_id", "-")),
                str(m.get("storefront_url") or m.get("seller", "-"))[:48],
                str(p),
            )
        console.print(table)
    typer.echo(
        f"Prices: --initial-price={initial_price} --max-price={max_price}"
        + (f" (anchored on advertised={anchor})" if anchor is not None else "")
    )
    if interactive and not typer.confirm(
        "Proceed with these listings at these prices?",
        default=True,
    ):
        return None, None
    return initial_price, max_price


LISTED_PRICE_POLICY = register_buyer_policy(
    BuyerPolicy(
        name="listed_price",
        middlewares=("listed_price",),
        cli_params=_SCALAR_PARAMS,
        compatible=entry_uses_scalar_amount,
        derive_prices=derive_scalar_prices,
    )
)

BISECTION_POLICY = register_buyer_policy(
    BuyerPolicy(
        name="bisection",
        middlewares=("bisection",),
        cli_params=_SCALAR_PARAMS,
        compatible=entry_uses_scalar_amount,
        derive_prices=derive_scalar_prices,
    )
)


def configured_buyer_policy(*, strict: bool = False) -> BuyerPolicy:
    """The policy named by ``[negotiation] policy`` in buyer.toml.

    Default ``listed_price``. An explicit ``[negotiation] policies``
    chain still overrides the policy's middleware list in
    ``load_buyer_chain`` — the policy object then only contributes the
    parameter surface and format compatibility.

    ``strict`` distinguishes the two call sites: app assembly
    (``strict=False``) tolerates a missing/corrupt config and an
    unknown name so ``market --help`` always renders — the default
    surface is shown and the command body surfaces the real error;
    chain loading (``strict=True``) propagates both, because silently
    negotiating under a policy the user never chose is worse than
    failing.
    """
    from market_policy.buyer_policy import DEFAULT_BUYER_POLICY, get_buyer_policy

    from .buyer_config import resolve_config_value

    try:
        name = (
            resolve_config_value(
                toml_path="negotiation.policy",
                default=DEFAULT_BUYER_POLICY,
            ).strip()
            or DEFAULT_BUYER_POLICY
        )
    except Exception:
        if strict:
            raise
        name = DEFAULT_BUYER_POLICY
    try:
        return get_buyer_policy(name)
    except KeyError:
        if strict:
            raise
        return get_buyer_policy(DEFAULT_BUYER_POLICY)
