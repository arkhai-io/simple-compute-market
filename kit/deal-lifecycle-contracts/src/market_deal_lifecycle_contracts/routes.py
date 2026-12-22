"""Signed lifecycle route declarations shared by clients and HTTP bindings.

Each route names its signed operation, the roles it admits, and how an exact retry
is resolved. A route naming a ``path_resource`` acts on that negotiation, which its
request states as its resource; ``lifecycle_list`` is a collection read with no
target, its page selector travelling as the query its signature covers. Every
lifecycle route re-runs on an exact retry: submit and peer are keyed by their
``operation_key``, and the rest are reads.
"""

from market_identity import ExactRetry

_ID = r"(?P<negotiation_id>[^/]+)"
_BASE = r"/api/v1/negotiations/" + _ID + "/lifecycle"
_ADMIN = r"/api/v1/admin/lifecycle"

LIFECYCLE_ROUTES = (
    {"method": "GET", "path": _ADMIN, "operation": "lifecycle_list", "roles": ("admin",),
     "exact_retry": ExactRetry.RERUN},
    {"method": "POST", "path": _ADMIN + "/" + _ID, "operation": "lifecycle_submit",
     "roles": ("admin",), "path_resource": "negotiation_id", "exact_retry": ExactRetry.RERUN},
    {"method": "GET", "path": _ADMIN + "/" + _ID, "operation": "lifecycle_seller_read",
     "roles": ("admin",), "path_resource": "negotiation_id", "exact_retry": ExactRetry.RERUN},
    {"method": "POST", "path": _BASE, "operation": "lifecycle_peer",
     "roles": ("buyer",), "path_resource": "negotiation_id", "exact_retry": ExactRetry.RERUN},
    {"method": "GET", "path": _BASE, "operation": "lifecycle_buyer_read",
     "roles": ("buyer",), "path_resource": "negotiation_id", "exact_retry": ExactRetry.RERUN},
    {"method": "GET", "path": _BASE + "/delivery", "operation": "lifecycle_buyer_delivery_read",
     "roles": ("buyer",), "path_resource": "negotiation_id", "exact_retry": ExactRetry.RERUN},
)


def lifecycle_route(operation: str) -> dict:
    for declaration in LIFECYCLE_ROUTES:
        if declaration["operation"] == operation:
            return declaration
    raise KeyError(operation)


def has_target(operation: str) -> bool:
    """Whether the operation acts on one negotiation, which its request names."""

    return "path_resource" in lifecycle_route(operation)
