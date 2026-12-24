"""A listing's settlement terms, resolved field by field through five tiers.

Every storefront that publishes from a pool's ``pricing`` hint resolves the
terms a listing publishes -- its settlement clause list and its legacy
accepted-escrow list -- through one order, highest precedence first:

1. the storefront's own override for the pool;
2. the pool's hint for the listing's model, ``pricing.<family>.<model>``;
3. the pool's hint for the whole pool, ``pricing.settlements``;
4. the storefront's configuration for the listing's model;
5. the storefront's flat configuration.

Each field resolves independently, and whole: the highest tier stating a list
supplies all of it, since merging clauses across tiers would publish a
combination nobody stated. An empty list is a statement and stops the lower
tiers. The model is keyed by data -- the caller names the family whose
attribute value keys it, such as a GPU model -- so this module knows no market's
vocabulary. An accepted-escrow list is a per-model term only: the pool-level
hint states clauses and nothing else.

A hint field of the wrong shape (a clause list that is not a list) is treated as
absent and falls through, as an absent one does: the hint is the pool
operator's, read by every storefront selling from the pool, and the reading
storefront owns validating the clauses themselves when it compiles them. The
override and configuration tiers are the storefront's own, validated where they
are written, so any value they state wins.

``settlement_choices`` answers a different question of the same tiers: whether a
listing's clauses and accepted escrows together are stated, absent, or rest on a
tier that cannot be read. A reader that would act on a listing having no
settlement choice left asks it, because to such a reader a tier it cannot read
is not an absent one.

Capacity bounds are not resolved here: they have their own order, with the
mode-level ``capacity_bounds.<mode>`` hint ahead of any model hint
(``capacity_bounds``). ``model_hint_bounds`` reads the bounds a model hint
states, for a storefront that keeps them as a tier below the mode hint.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
from enum import StrEnum
from typing import Any

from .capacity_bounds import CapacityBounds
from .hints import PRICING_POLICY_TAG, raw_pricing

#: The key, directly under ``pricing``, of the clause list a pool states for
#: every listing it publishes.
POOL_SETTLEMENTS_KEY = "settlements"


@dataclass(frozen=True)
class ListingTerms:
    """One tier's settlement terms for a listing.

    ``None`` on a field means this tier has no opinion, not that the field is
    empty: resolution falls through to the next tier for that field alone.
    """

    accepted_escrows: Any = None
    settlements: Any = None


def _pricing(policy_tags: Mapping[str, Any]) -> Mapping[str, Any] | None:
    pricing = raw_pricing(policy_tags)
    return pricing if isinstance(pricing, Mapping) else None


def model_hint(
    policy_tags: Mapping[str, Any], *, model_family: str, model: str | None
) -> Mapping[str, Any] | None:
    """The pool's ``pricing.<model_family>.<model>`` hint, or None.

    None when no model is given, or when any level of the path is absent or not
    a mapping.
    """
    if not model:
        return None
    pricing = _pricing(policy_tags)
    if pricing is None:
        return None
    family = pricing.get(model_family)
    if not isinstance(family, Mapping):
        return None
    terms = family.get(model)
    return terms if isinstance(terms, Mapping) else None


def pool_hint_terms(policy_tags: Mapping[str, Any]) -> ListingTerms:
    """The terms the pool's hint states for the whole pool."""
    pricing = _pricing(policy_tags)
    if pricing is None:
        return ListingTerms()
    return ListingTerms(settlements=pricing.get(POOL_SETTLEMENTS_KEY))


def model_hint_terms(
    policy_tags: Mapping[str, Any], *, model_family: str, model: str | None
) -> ListingTerms:
    """The terms the pool's hint states for one model."""
    terms = model_hint(policy_tags, model_family=model_family, model=model)
    if terms is None:
        return ListingTerms()
    return ListingTerms(
        accepted_escrows=terms.get("accepted_escrows"),
        settlements=terms.get("settlements"),
    )


def model_hint_bounds(
    policy_tags: Mapping[str, Any], *, model_family: str, model: str | None
) -> CapacityBounds:
    """The capacity bounds the pool's hint states for one model.

    Strict, as every bound tier is: a malformed value raises ``ValueError``
    rather than letting a lower tier's bound stand for it.
    """
    terms = model_hint(policy_tags, model_family=model_family, model=model)
    if terms is None:
        return CapacityBounds()
    return CapacityBounds(
        max_duration_seconds=terms.get("max_duration_seconds"),
        available_until_utc=terms.get("available_until_utc"),
    )


_UNREADABLE = object()


def _descend(container: Any, key: str) -> Any:
    """The mapping under ``key``: None where unstated, ``_UNREADABLE`` where not one."""
    if container is None or container is _UNREADABLE:
        return container
    if key not in container:
        return None
    value = container[key]
    return value if isinstance(value, Mapping) else _UNREADABLE


def _hint_field(container: Any, name: str) -> Any:
    """The list a hint states under ``name``, read as ``_descend`` reads a mapping."""
    if container is None or container is _UNREADABLE:
        return container
    if name not in container:
        return None
    value = container[name]
    return value if isinstance(value, list) else _UNREADABLE


def _tiers(
    policy_tags: Mapping[str, Any],
    *,
    model_family: str,
    model: str | None,
    storefront_override: ListingTerms,
    config_defaults_by_model: Mapping[str, ListingTerms] | None,
    flat_default: ListingTerms,
) -> Callable[[str], tuple[Any, ...]]:
    """One field's value at each of the five tiers, highest first.

    None where a tier states nothing, ``_UNREADABLE`` where the hint cannot be
    read there. The storefront's own tiers give whatever they state.
    """
    pricing = _descend(policy_tags, PRICING_POLICY_TAG)
    # A candidate naming no model has no model tier, however that path is shaped.
    model_terms = _descend(_descend(pricing, model_family), model) if model else None
    config_model = (config_defaults_by_model or {}).get(model) if model else None

    def field_tiers(name: str) -> tuple[Any, ...]:
        return (
            getattr(storefront_override, name),
            _hint_field(model_terms, name),
            # The pool-level hint states clauses and no accepted escrows.
            _hint_field(pricing, name) if name == POOL_SETTLEMENTS_KEY else None,
            getattr(config_model, name) if config_model is not None else None,
            getattr(flat_default, name),
        )

    return field_tiers


def resolve_listing_terms(
    policy_tags: Mapping[str, Any],
    *,
    model_family: str,
    model: str | None,
    storefront_override: ListingTerms = ListingTerms(),
    config_defaults_by_model: Mapping[str, ListingTerms] | None = None,
    flat_default: ListingTerms = ListingTerms(),
) -> ListingTerms:
    """Resolve one listing's terms through the five tiers, field by field.

    ``model`` is the listing's value of the attribute ``model_family`` is keyed
    by, or None for a listing that states none, which resolves only the
    override, the pool-level hint, and the flat configuration.
    """
    tiers = _tiers(
        policy_tags,
        model_family=model_family,
        model=model,
        storefront_override=storefront_override,
        config_defaults_by_model=config_defaults_by_model,
        flat_default=flat_default,
    )

    def resolve(name: str) -> Any:
        for value in tiers(name):
            if value is not None and value is not _UNREADABLE:
                return value
        return None

    return ListingTerms(**{field.name: resolve(field.name) for field in fields(ListingTerms)})


class SettlementChoices(StrEnum):
    """Whether a listing's settlement choices are stated by its terms' tiers."""

    #: Some tier's clauses or accepted escrows supply a choice.
    STATED = "stated"
    #: The highest tier stating each list states an empty one, or none states it.
    ABSENT = "absent"
    #: No choice is stated, and a tier that could state one cannot be read.
    UNREADABLE = "unreadable"


def settlement_choices(
    policy_tags: Mapping[str, Any],
    *,
    model_family: str,
    model: str | None,
    storefront_override: ListingTerms = ListingTerms(),
    config_defaults_by_model: Mapping[str, ListingTerms] | None = None,
    flat_default: ListingTerms = ListingTerms(),
) -> SettlementChoices:
    """Whether the five tiers state any settlement choice for one listing.

    The tiers and their order are ``resolve_listing_terms``'. A list at a
    higher tier stops the lower ones for its field, empty or not. A tier that
    cannot be read, the storefront's own stating something other than a list
    included, may hold a choice, so it keeps the answer from being ``ABSENT``
    unless a higher tier already states the field; a choice stated below it
    still makes the answer ``STATED``.
    """
    tiers = _tiers(
        policy_tags,
        model_family=model_family,
        model=model,
        storefront_override=storefront_override,
        config_defaults_by_model=config_defaults_by_model,
        flat_default=flat_default,
    )
    unreadable = False
    for field in fields(ListingTerms):
        for value in tiers(field.name):
            if value is None:
                continue
            if value is _UNREADABLE or not isinstance(value, (list, tuple)):
                unreadable = True
                continue
            if value:
                return SettlementChoices.STATED
            break
    return SettlementChoices.UNREADABLE if unreadable else SettlementChoices.ABSENT


__all__ = [
    "POOL_SETTLEMENTS_KEY",
    "ListingTerms",
    "SettlementChoices",
    "model_hint",
    "model_hint_bounds",
    "model_hint_terms",
    "pool_hint_terms",
    "resolve_listing_terms",
    "settlement_choices",
]
