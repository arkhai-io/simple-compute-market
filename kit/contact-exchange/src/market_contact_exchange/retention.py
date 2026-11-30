"""Retention of revealed contact payloads: the window and its disclosure.

The window is a policy over everything a storefront holds, not a term of any
deal: the storefront pays for the storage and carries the liability, so it
sets the policy, and a party chooses by choosing a storefront. The policy is
therefore built from the running configuration and applied to every
introduction, including those revealed under an earlier window. See
openspec/specs/contact-exchange-settlement/spec.md, "Contact payloads are
retained for a configured window".

The window is introduction custody's policy and its disclosure custody's
value, built here from the ``[Settlement.contact]`` retention keys, so every
host of introductions discloses one shape. Custody's sweep applies it; a
storefront runs the sweep as one of its lifecycle loops
(:mod:`market_contact_exchange.custody_loops`).
"""

from __future__ import annotations

from typing import Any

from market_introduction_custody import RetentionPolicy
from market_introduction_custody import retention_disclosure as custody_retention_disclosure
from market_introduction_custody_contracts import DISCLOSURE_BASIS, DISCLOSURE_SCOPE

from .settlement_config import ContactSettlementConfig

#: The loop name a storefront registers the sweep under, and the route name its
#: lifecycle controls step and preview it by.
INTRODUCTION_RETENTION_LOOP = "introduction_retention"
INTRODUCTION_RETENTION_ROUTE = "introduction-retention"


def retention_policy(config: ContactSettlementConfig) -> RetentionPolicy:
    """Introduction custody's retention policy for the configured window.

    ``retention_seconds`` is seconds counted from the reveal, or
    ``indefinite`` for no deletion.
    """

    return RetentionPolicy.from_window(config.retention_seconds)


def retention_disclosure(config: ContactSettlementConfig) -> dict[str, Any]:
    """Introduction custody's disclosure of the configured window.

    The same object is served on the storefront's public readiness projection,
    before a buyer commits contact data, and in the reveal itself, so the two
    cannot disagree.
    """

    return custody_retention_disclosure(retention_policy(config))


__all__ = [
    "DISCLOSURE_BASIS",
    "DISCLOSURE_SCOPE",
    "INTRODUCTION_RETENTION_LOOP",
    "INTRODUCTION_RETENTION_ROUTE",
    "retention_disclosure",
    "retention_policy",
]
