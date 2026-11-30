"""This service's admission core, through which every signed route admits.

The service authenticates in the core's middleware form over one route table: its
own contracts and the site's capacity contracts, each owner's beside the router
that defines its paths. The core is built as the application is, while its replay
store is the one the lifespan binds over the credits database once that database
is found migrated, read per request.
"""

from __future__ import annotations

from market_authenticated_requests import AdmissionCore
from request_replay import Entry, Outcome, ReplayStore, Row

import apicredits_service.container as _container_module
from apicredits_service.config import settings
from apicredits_service.identity import require_signer, trust
from apicredits_service.middleware.route_contracts import CREDITS_TIME_OPERATION


class _ResolvedStore:
    """The replay store the lifespan resolved, step by step."""

    def _store(self) -> ReplayStore:
        store = _container_module.resolved_replay_store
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


credits_core = AdmissionCore(
    signer=require_signer,
    trust=trust,
    store=_ResolvedStore(),
    settings=settings.authenticated_requests,
    max_skew_seconds=int(settings.get("max_timestamp_skew", 300)),
    time_setting_operation=CREDITS_TIME_OPERATION,
)
