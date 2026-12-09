"""The authority's admission core, through which every signed route admits.

A service root authenticates in the core's middleware form over one route table:
the authority's contracts and the site's capacity contracts. The core is built as
the application is, while its replay store is the one the root's lifespan binds
over the authority's database once that database is found migrated, read per
request.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

from arkhai_api_contracts import operations
from market_authenticated_requests import AdmissionCore, AuthenticatedRequestsSettings, Trust
from market_authenticated_requests.sqlalchemy_support import sqlalchemy_replay_store
from market_identity import Signer
from market_site.auth import CAPACITY_ROUTE_CONTRACTS, SiteRouteContract, SiteRouteTable
from request_replay import Entry, Outcome, ReplayStore, Row
from sqlalchemy import Engine

from arkhai_api_authority.declarations import site_route_contracts


def replay_store(engine: Engine) -> ReplayStore:
    """The replay store over the authority's own database, so a replay is refused
    across a restart. A file-backed engine opens a connection per checkout, so a
    replay step never shares a request's."""

    return sqlalchemy_replay_store(engine)


# A capacity declaration states what the provider holds, which is the
# operator's to declare: a seller's storefront reads the site and declares
# nothing at it.
_OPERATOR_ONLY = frozenset({"capacity_resource_put"})


def capacity_route_contracts() -> tuple[SiteRouteContract, ...]:
    """The site's capacity contracts as the authority serves them, the capacity
    resource declaration admitting the operator alone."""

    return tuple(
        dataclasses.replace(contract, allowed_roles=frozenset())
        if contract.operation in _OPERATOR_ONLY
        else contract
        for contract in CAPACITY_ROUTE_CONTRACTS
    )


def route_table() -> SiteRouteTable:
    """The authority's contracts, then the site's capacity contracts."""

    return SiteRouteTable(site_route_contracts() + capacity_route_contracts())


class ResolvedReplayStore:
    """The replay store a root's lifespan resolved, read at each step."""

    def __init__(self, resolve: Callable[[], ReplayStore | None]) -> None:
        self._resolve = resolve

    def _store(self) -> ReplayStore:
        store = self._resolve()
        if store is None:
            raise RuntimeError("the replay store is not resolved")
        return store

    def claim(self, entry: Entry, *, now: int, expires_at: int, lease_until: int, owner: str) -> Row | None:
        return self._store().claim(entry, now=now, expires_at=expires_at, lease_until=lease_until, owner=owner)

    def reclaim(self, entry: Entry, *, now: int, expires_at: int, lease_until: int, owner: str) -> bool:
        return self._store().reclaim(entry, now=now, expires_at=expires_at, lease_until=lease_until, owner=owner)

    def renew(self, principal: str, request_id: str, owner: str, *, now: int, lease_until: int) -> bool:
        return self._store().renew(principal, request_id, owner, now=now, lease_until=lease_until)

    def conclude(self, entry: Entry, *, now: int) -> Row | None:
        return self._store().conclude(entry, now=now)

    def record(self, principal: str, request_id: str, owner: str, outcome: Outcome) -> bool:
        return self._store().record(principal, request_id, owner, outcome)

    def release(self, principal: str, request_id: str, owner: str) -> bool:
        return self._store().release(principal, request_id, owner)

    def get(self, principal: str, request_id: str, *, now: int) -> Row | None:
        return self._store().get(principal, request_id, now=now)

    def sweep_batch(self, *, now: int, limit: int) -> int:
        return self._store().sweep_batch(now=now, limit=limit)


def admission_core(
    *,
    signer: Callable[[], Signer],
    trust: Callable[[str], Trust],
    resolve_store: Callable[[], ReplayStore | None],
    settings: AuthenticatedRequestsSettings,
    max_skew_seconds: int,
) -> AdmissionCore:
    """The core a root installs, over the replay store ``resolve_store`` answers.

    Requests to the time-setting route alone are verified without their
    timestamp's freshness.
    """

    return AdmissionCore(
        signer=signer,
        trust=trust,
        store=ResolvedReplayStore(resolve_store),
        settings=settings,
        max_skew_seconds=max_skew_seconds,
        time_setting_operation=operations.SYSTEM_TIME,
    )
