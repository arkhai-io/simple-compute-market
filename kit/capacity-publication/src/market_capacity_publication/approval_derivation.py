"""What a publication cycle's preview tells the approval routes.

A storefront's derivation hook previews its cycle and keeps, per derivation key
it reaches, the digest its candidate's terms have or why it has none. This
module keeps those and turns them, with the preview's report and the bound
listings, into the per-site derivations the routes read, so both rules -- which
keys a hold covers, and when a site's derivation failed -- have one
implementation. See openspec/specs/storefront-publication/spec.md, "An operator
previews and approves publication".
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .approval_routes import DerivedKey, SiteApprovalDerivation
from .approvals import (
    AWAITING_APPROVAL,
    DISPUTE_AUTHORITIES_UNREAD,
    ApprovedTerms,
    CandidateTerms,
)
from .cycle import APPROVAL_UNREADABLE, SETTLEMENT_MECHANISM_UNKNOWN

class BoundSource(Protocol):
    """The source a listing's binding records."""

    derivation_key: str
    site_id: str
    pool_id: str | None
    physical_resource_id: str | None


@dataclass(frozen=True)
class _Kept:
    #: Where the key's entry is recorded: its site, pool, and so on.
    source: Mapping[str, Any]
    terms_digest: str | None = None
    hold: str | None = None
    detail: Mapping[str, Any] = field(default_factory=dict)


#: The gate's holds of a listing, which name why its key cannot be approved.
_GATE_HOLDS = frozenset({SETTLEMENT_MECHANISM_UNKNOWN, DISPUTE_AUTHORITIES_UNREAD})


def _bound_source(listing_id: str, binding: BoundSource) -> dict[str, Any]:
    """Where a bound listing's key is recorded."""
    return {
        "site_id": binding.site_id,
        "pool_id": binding.pool_id,
        "physical_resource_id": binding.physical_resource_id,
        "listing_id": listing_id,
    }


class ApprovalKeys:
    """The derivation keys one preview reached, as the approval routes read them."""

    def __init__(self) -> None:
        self._keys: dict[str, _Kept] = {}

    def unreadable(self, key: str, source: Mapping[str, Any]) -> None:
        """A key whose terms are about to be read: held until :meth:`note`
        replaces it, so a read that raises leaves the key unavailable rather
        than unknown."""
        self._keys[key] = _Kept(source, hold=APPROVAL_UNREADABLE)

    def underivable(self, key: str, source: Mapping[str, Any], reason: str) -> None:
        """A candidate that has a key but no terms to approve."""
        self._keys[key] = _Kept(source, hold=reason)

    def note(
        self,
        key: str,
        source: Mapping[str, Any],
        fresh: CandidateTerms,
        approved: ApprovedTerms | None = None,
    ) -> None:
        """A candidate's current terms, ``approved`` those of the listing that
        holds its key. Either side's hold holds the key, and a held candidate's
        digest moves with whether a dependency answered, so none is named as its
        current one."""
        held = fresh.hold or (approved.hold if approved is not None else None)
        detail = {
            **(dict(fresh.detail) if fresh.hold else {}),
            **(dict(approved.detail) if approved is not None and approved.hold else {}),
        }
        self._keys[key] = _Kept(source, None if held else fresh.terms.digest, held, detail)

    def site_derivations(
        self,
        actions: Iterable[Mapping[str, Any]],
        *,
        listings: Iterable[tuple[str, BoundSource]],
        site_ids: Sequence[str],
        holding_reports: Collection[str] = (),
    ) -> list[SiteApprovalDerivation]:
        """Each of ``site_ids``' derivation, from the kept keys, the preview's
        ``actions``, and the bound ``listings``.

        A listing the gate holds, for an unknown mechanism or an unread
        registry, holds its key for that reason, whatever kept its payload from
        being built: what the listing waits for is the hold to clear, not a
        repair of the payload. A site held whole -- a hold naming no pool,
        listing, or key -- is a failed derivation. A listing whose key was not
        derived, because its pool or member is held, is held for that reason:
        its terms cannot be derived now. ``holding_reports`` names the reasons of the domain's ``report``
        entries that hold a source as a hold does.
        """
        keys = dict(self._keys)
        awaiting: dict[str, dict[str, Any]] = {}
        failed: dict[str, str] = {}
        source_holds: list[dict[str, Any]] = []
        gate_holds: dict[str, str] = {}
        for item in actions:
            action = item["action"]
            entry = {name: value for name, value in item.items() if name != "action"}
            if action == AWAITING_APPROVAL:
                awaiting[entry["derivation_key"]] = entry
            elif (
                action == "hold"
                and "listing_id" in entry
                and entry.get("reason") in _GATE_HOLDS
            ):
                gate_holds[entry["listing_id"]] = entry["reason"]
            elif action == "hold" and "listing_id" not in entry and "derivation_key" not in entry:
                if entry.get("pool_id") is None:
                    failed[entry["site_id"]] = entry["reason"]
                else:
                    source_holds.append(entry)
            elif action == "report" and entry.get("reason") in holding_reports:
                source_holds.append(entry)

        listing_keys: dict[str, set[str]] = {site_id: set() for site_id in site_ids}
        for listing_id, binding in listings:
            if binding.site_id not in listing_keys:
                continue
            listing_keys[binding.site_id].add(binding.derivation_key)
            if listing_id in gate_holds:
                kept = keys.get(binding.derivation_key)
                keys[binding.derivation_key] = _Kept(
                    kept.source if kept is not None else _bound_source(listing_id, binding),
                    hold=gate_holds[listing_id],
                    detail=kept.detail if kept is not None else {},
                )
            if binding.derivation_key in keys:
                continue
            for hold in source_holds:
                if hold["site_id"] != binding.site_id:
                    continue
                member = hold.get("physical_resource_id")
                if (
                    member == binding.physical_resource_id
                    if member is not None
                    else hold["pool_id"] == binding.pool_id
                ):
                    keys[binding.derivation_key] = _Kept(
                        _bound_source(listing_id, binding), hold=hold["reason"]
                    )
                    break

        return [
            SiteApprovalDerivation(
                site_id=site_id,
                failure=failed.get(site_id),
                candidates=tuple(
                    DerivedKey(
                        derivation_key=key,
                        terms_digest=kept.terms_digest,
                        hold=kept.hold,
                        awaiting=key in awaiting,
                        entry=awaiting.get(key) or {**kept.source, **kept.detail},
                    )
                    for key, kept in keys.items()
                    if kept.source["site_id"] == site_id
                ),
                listing_keys=frozenset(listing_keys[site_id]),
            )
            for site_id in site_ids
        ]


__all__ = ["ApprovalKeys", "BoundSource"]
