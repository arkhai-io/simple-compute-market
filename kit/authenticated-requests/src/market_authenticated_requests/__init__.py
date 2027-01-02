"""The admission core every authority authenticates its requests through.

An authority builds one :class:`AdmissionCore` over its signer, its trust, the
account issuers it authenticates accounts from (none by default), and a replay
store bound to its own database (:func:`sqlite_replay_store`, or
``market_authenticated_requests.sqlalchemy_support.sqlalchemy_replay_store`` with
the ``sqlalchemy`` extra). It reads the specification its package ships with
:func:`load_specification`, gives its handlers, which :func:`handlers_named` finds, and
its conditions to :class:`ServiceRoutes`, and wraps its application with
:func:`install_service`.
Its migration chain composes the replay table's migration, and its lifespan
:meth:`AdmissionCore.sweeping`. Its settings compose
:class:`AuthenticatedRequestsSettings` as ``authenticated_requests``.
"""

from market_authenticated_requests.answers import answer
from market_authenticated_requests.application import AuthenticatedApplication
from market_authenticated_requests.bodies import body_as
from market_authenticated_requests.core import (
    ADMISSION_UNAVAILABLE_DETAIL,
    DEFAULT_LEASE_SECONDS,
    DEFAULT_MAX_SKEW_SECONDS,
    ROUTE_FAILURE_DETAIL,
    Admitted,
    AdmissionCore,
    Answer,
    PublicAdmitted,
    SignedOutcome,
    Trust,
    Verified,
)
from market_authenticated_requests.migrations import (
    REPLAY_TABLE,
    REPLAY_TABLE_MIGRATION_ID,
    SQLITE_REPLAY_TABLE_MIGRATION,
    replay_table_statements,
    sqlite_replay_store,
)
from market_authenticated_requests.routes import (
    DOCUMENTATION_PATHS,
    MatchedRequest,
    PublicBinding,
    ResourceUnbound,
    RouteBinding,
    RouteNotServed,
)
from market_authenticated_requests.service_routes import (
    ServiceRoutes,
    ServiceRoutesError,
    handlers_named,
    install_service,
)
from market_authenticated_requests.settings import AuthenticatedRequestsSettings
from market_authenticated_requests.specification import (
    Access,
    Operation,
    Specification,
    SpecificationError,
    load_specification,
    read_specification,
)

__all__ = [
    "ADMISSION_UNAVAILABLE_DETAIL",
    "DEFAULT_LEASE_SECONDS",
    "DEFAULT_MAX_SKEW_SECONDS",
    "DOCUMENTATION_PATHS",
    "REPLAY_TABLE",
    "REPLAY_TABLE_MIGRATION_ID",
    "ROUTE_FAILURE_DETAIL",
    "SQLITE_REPLAY_TABLE_MIGRATION",
    "Access",
    "Admitted",
    "AdmissionCore",
    "Answer",
    "AuthenticatedApplication",
    "AuthenticatedRequestsSettings",
    "MatchedRequest",
    "Operation",
    "PublicAdmitted",
    "PublicBinding",
    "ResourceUnbound",
    "RouteBinding",
    "RouteNotServed",
    "ServiceRoutes",
    "ServiceRoutesError",
    "SignedOutcome",
    "Specification",
    "SpecificationError",
    "Trust",
    "Verified",
    "answer",
    "body_as",
    "handlers_named",
    "install_service",
    "load_specification",
    "read_specification",
    "replay_table_statements",
    "sqlite_replay_store",
]
