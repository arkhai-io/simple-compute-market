"""The machine-readable reasons the authority refuses a consumption, an issuance's result version or route, or a route's registration with."""

KEY_NOT_FOUND = "key_not_found"
KEY_REVOKED = "key_revoked"
INSUFFICIENT_CREDITS = "insufficient_credits"
# Answered only to a caller that names a service or resource the key's first
# grant does not; an unscoped caller never sees it.
KEY_OUT_OF_SCOPE = "key_out_of_scope"
# Answered when a consume's amount differs from the request charge pinned on
# the key's first grant: a refusal of the call, not of the key or its credit.
CHARGE_MISMATCH = "charge_mismatch"

# The refusals of a key or its credit.
CONSUME_REFUSALS = (KEY_NOT_FOUND, KEY_REVOKED, INSUFFICIENT_CREDITS, KEY_OUT_OF_SCOPE)

# An issuance, or a read of one, naming no result version the authority
# supports; the refusal's body names those it does.
RESULT_VERSION_UNSUPPORTED = "result_version_unsupported"

# The route an issuance names, judged only for a caller accepting the result
# version that carries an address. The resource is declared and awaits the
# operator's registration of its route: retried, the purchase's hold kept.
ROUTE_NOT_REGISTERED = "route_not_registered"
# The resource is not declared, or its route is not enabled and the purchase
# holds no quota: final.
ROUTE_UNAVAILABLE = "route_unavailable"
# The request's service is not the route's registered service identity: final.
ROUTE_SERVICE_MISMATCH = "route_service_mismatch"

ISSUANCE_ROUTE_REFUSALS = (ROUTE_NOT_REGISTERED, ROUTE_UNAVAILABLE, ROUTE_SERVICE_MISMATCH)

# A route's registration. The block is refused by its domain, another domain's
# kind included.
ROUTE_RESOURCE_INVALID = "route_resource_invalid"
# Another enabled route in the pool already has the service identity.
ROUTE_SERVICE_TAKEN = "route_service_taken"
# The route is stored under another service identity.
ROUTE_SERVICE_CHANGED = "route_service_changed"
# The stored declaration states no service identity, and no issuance grant on
# the resource names the one registered.
ROUTE_SERVICE_UNRECORDED = "route_service_unrecorded"
ROUTE_POOL_UNKNOWN = "route_pool_unknown"
# The site ledger refuses the declaration against what it holds.
ROUTE_DECLARATION_CONFLICT = "route_declaration_conflict"

ROUTE_REGISTRATION_REFUSALS = (
    ROUTE_RESOURCE_INVALID,
    ROUTE_SERVICE_TAKEN,
    ROUTE_SERVICE_CHANGED,
    ROUTE_SERVICE_UNRECORDED,
    ROUTE_POOL_UNKNOWN,
    ROUTE_DECLARATION_CONFLICT,
)
