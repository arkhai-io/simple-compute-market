"""The site ledger an authority hosts, whose capacity declaration leaves a route's alone.

The site's capacity resource declaration replaces a declaration whole: its
attributes, its enablement and its pool. A route's declaration carries the
route's served facts, and one enabled route per service identity is judged
when a route is registered, so a declaration written any other way would
change a route unjudged. This ledger guards `register_resource`, the one
method the site's capacity route writes through: it refuses, as a conflict, a
resource that has an endpoint record, and declares any other as the site does.
The ledger's in-session writers are not guarded. The route registry writes a
route's declaration through them, and a service root serves no other caller of
them, so the guard covers every declaration write a root serves.
"""

from __future__ import annotations

from typing import Any

from market_site.ledger import CapacityConflictError, CapacityLedgerService
from sqlalchemy.orm import Session, sessionmaker

from arkhai_api_authority.keys_service import MUTATION_LOCK
from arkhai_api_authority.models import RouteEndpointRecord


class RouteLedger(CapacityLedgerService):
    """A capacity ledger that declares no resource a route is registered under."""

    def __init__(self, session_factory: sessionmaker[Session], **composition: Any) -> None:
        super().__init__(session_factory, **composition)
        self._route_sessions = session_factory
        self._route_lock = MUTATION_LOCK

    def register_resource(self, *, resource_id: str, **declaration: Any) -> dict[str, Any]:
        # The lock a registration holds, taken before the ledger's
        # serialization as a registration takes them, so a route registered
        # meanwhile is seen and none is registered between the check and the write.
        with self._route_lock, self.serialized():
            with self._route_sessions() as db:
                is_route = db.get(RouteEndpointRecord, resource_id) is not None
            if is_route:
                raise CapacityConflictError(
                    f"resource {resource_id!r} is a route, and a route's declaration is "
                    "written only by registering the route"
                )
            return super().register_resource(resource_id=resource_id, **declaration)
