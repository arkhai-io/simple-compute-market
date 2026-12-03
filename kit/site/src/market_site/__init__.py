"""Site-authority scaffold: capacity ledger, tables, and HTTP surface.

The shared half of a site-authority service
(docs/development/ARCHITECTURE.md, "Site authority"):
the unit-counted resource ledger, reservation holds with their lease
tail, the anonymous versioned capacity-event feed, and the
``/capacity`` router mirroring the ``SiteCapacityAuthority`` contract. A
hosting service (the VM provisioning service; the API-credits service)
mounts the tables on its engine and the router on its app.
"""

from .authority import (  # noqa: F401
    LedgerSiteAuthority,
    SiteAuthorityLedger,
    SiteAuthorityPort,
)
from .db import (  # noqa: F401
    HELD_RESERVATION_STATES,
    ReservationState,
    Base,
    CapacityEvent,
    CapacityReservation,
)
from .ledger import (  # noqa: F401
    CapacityConflictError,
    OFFERING_MODE_CLAIM_KEY,
    CapacityLedgerService,
    dict_resource_satisfies_claim,
    parse_utc,
    ResourceFeasibilityView,
    resource_feasibility_view,
    resource_satisfies_requirement,
    CapacityReleaseGuard,
    UndeclaredOfferingModeError,
    UnknownPoolError,
)
from .deliverable_hosts import (  # noqa: F401
    DeliverableHosts,
    declaration_has_usable_host,
)
from .lease_observation import LeaseObservation  # noqa: F401
from .pool_facts import PoolFacts, PoolFactsReader  # noqa: F401
from .declarations import (  # noqa: F401
    CapacityDeclaration,
    CapacityDeclarationFields,
)
from .capacity_definitions import (  # noqa: F401
    CapacityDefinitionProblem,
    CapacityDefinitionsDiff,
    CapacityDefinitionsImportRequest,
    CapacityDefinitionsImportResponse,
    CapacityDefinitionsOutcome,
    parse_capacity_definitions,
    reconcile_capacity_definitions_in_session,
)
from .router import make_capacity_router  # noqa: F401
