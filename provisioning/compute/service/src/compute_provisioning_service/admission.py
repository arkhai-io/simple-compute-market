"""The provisioning service's admission core, through which every signed route admits.

The core binds each request by the declaration of the route that serves it, before
the application runs, so no handler admits a request itself. The core is built as the
application is, while its signer, its trust and its replay store come from the
container, whose providers the lifespan resolves after the database is found
compatible; each is read through the container per request, so a test's override of a
provider reaches the core too.

Trust is the principal authority's: a request is trusted in a role when its
principal is one the authority holds active for that role.
"""

from __future__ import annotations

from market_authenticated_requests import AdmissionCore, Admitted
from market_authenticated_requests.application import ADMITTED_KEY
from market_identity import Identity, Signer
from request_replay import Entry, Outcome, ReplayStore, Row
from starlette.requests import Request

from compute_provisioning_service.config import settings
from compute_provisioning_service.container import container

#: The operation that sets the service's time, whose request carries the time to set and so
#: is not held to the service's own.
TIME_SETTING_OPERATION = "provisioning_system_time"


class _RoleTrust:
    """Whom the principal authority holds active in one role, read now."""

    def __init__(self, role: str) -> None:
        self._role = role

    def allows(self, identity: Identity) -> bool:
        return container.principal_authority().is_authorized(self._role, identity)


def _signer() -> Signer:
    return container.identity_context().signer


class _ContainerStore:
    """The replay store the container provides, step by step."""

    def _store(self) -> ReplayStore:
        return container.authenticated_request_replay_store()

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


provisioning_core = AdmissionCore(
    signer=_signer,
    trust=_RoleTrust,
    store=_ContainerStore(),
    settings=settings.authenticated_requests,
    max_skew_seconds=int(getattr(settings, "identity_max_timestamp_skew_seconds", 300)),
    time_setting_operation=TIME_SETTING_OPERATION,
)


def admitted(request: Request) -> Admitted:
    """The request the core admitted for the route now handling it."""

    admission = request.scope.get("state", {}).get(ADMITTED_KEY)
    if not isinstance(admission, Admitted):
        raise RuntimeError("the request reached its route without the admission core admitting it")
    return admission


def admitted_principal(request: Request) -> Identity:
    """The principal whose signed request the route handles."""

    return admitted(request).request.principal
